import asyncio

from alembic import command
from sqlalchemy import NullPool, inspect, text
from sqlalchemy.ext.asyncio import create_async_engine

from src.adapters.sqlalchemy.models import Base
from tests.integration.helpers import alembic_config

CHECKS = text(
    "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint"
    " WHERE contype = 'c' AND connamespace = current_schema()::regnamespace ORDER BY conname"
)


def tables(url: str) -> set[str]:
    async def read() -> set[str]:
        engine = create_async_engine(url, poolclass=NullPool)
        async with engine.connect() as connection:
            return set(await connection.run_sync(lambda sync: inspect(sync).get_table_names()))

    return asyncio.run(read())


def test_up_down_and_up_again(empty_database_url: str) -> None:
    config = alembic_config(empty_database_url)
    expected = {*Base.metadata.tables, "alembic_version"}

    command.upgrade(config, "head")
    assert tables(empty_database_url) == expected

    command.downgrade(config, "base")
    assert tables(empty_database_url) == {"alembic_version"}

    command.upgrade(config, "head")
    assert tables(empty_database_url) == expected


V0_6 = """
INSERT INTO users (id, email, username, password_hash, roles, restock_reminders_enabled,
    created_at, updated_at)
SELECT id, lower(name) || '@example.com', name, 'hash', '{user}', false, now(), now()
FROM (VALUES (uuidv7(), 'Alice'), (uuidv7(), 'Bob')) AS members (id, name);
INSERT INTO workouts (id, owner_id, name, created_at, updated_at)
SELECT gen_random_uuid(), users.id, title, timestamptz '2027-01-01' + days * interval '1 day', now()
FROM (VALUES ('Alice', 'Push', 2), ('Alice', 'Legs', 1), ('Bob', 'Mine', 3))
    AS created (member, title, days)
JOIN users ON users.username = member;
INSERT INTO workout_tasks (id, workout_id, position, method)
SELECT gen_random_uuid(), id, position, 'classic' FROM workouts, generate_series(1, 2) AS position;
INSERT INTO workout_exercises (id, task_id, position, name)
SELECT gen_random_uuid(), workout_tasks.id, 1, planned.name
FROM (VALUES
    ('Push', 1, 'BENCH press'), ('Push', 2, 'Dips'),
    ('Legs', 1, 'Bench press'), ('Legs', 2, 'bench press'),
    ('Mine', 1, 'dips'), ('Mine', 2, 'Développé couché')
) AS planned (workout, position, name)
JOIN workouts ON workouts.name = planned.workout
JOIN workout_tasks ON workout_id = workouts.id AND workout_tasks.position = planned.position
"""
PLANNED = """
SELECT username, workouts.name, workout_tasks.position, {name}
FROM workout_exercises
JOIN workout_tasks ON workout_tasks.id = task_id
JOIN workouts ON workouts.id = workout_id
JOIN users ON users.id = workouts.owner_id
{join}
ORDER BY 1, 2, 3
"""


def run(url: str, *statements: str) -> list[tuple[object, ...]]:
    """Returns what the last one found."""

    async def execute() -> list[tuple[object, ...]]:
        engine = create_async_engine(url, poolclass=NullPool)
        async with engine.begin() as connection:
            for statement in statements:
                found = await connection.execute(text(statement))
            return [tuple(row) for row in found] if found.returns_rows else []

    return asyncio.run(execute())


def test_the_names_already_typed_become_exercises(empty_database_url: str) -> None:
    config = alembic_config(empty_database_url)
    command.upgrade(config, "4e1a7d93b5c2")
    run(empty_database_url, *V0_6.split(";"))

    command.upgrade(config, "b3f60d2e8a47")

    exercises = "SELECT username, name, muscle, hidden FROM exercises JOIN users ON users.id = "
    assert run(empty_database_url, exercises + "owner_id ORDER BY 1, 2") == [
        # Written as in the oldest workout, and each member has their own.
        ("Alice", "Bench press", None, False),
        ("Alice", "Dips", None, False),
        ("Bob", "Développé couché", None, False),
        ("Bob", "dips", None, False),
    ]
    linked = PLANNED.format(
        name="exercises.name", join="JOIN exercises ON exercises.id = exercise_id"
    )
    planned = [
        ("Alice", "Legs", 1, "Bench press"),
        ("Alice", "Legs", 2, "Bench press"),
        ("Alice", "Push", 1, "Bench press"),
        ("Alice", "Push", 2, "Dips"),
        ("Bob", "Mine", 1, "dips"),
        ("Bob", "Mine", 2, "Développé couché"),
    ]
    assert run(empty_database_url, linked) == planned

    # Going back gives each exercise its last name.
    run(empty_database_url, "UPDATE exercises SET name = 'Bench' WHERE name = 'Bench press'")
    command.downgrade(config, "4e1a7d93b5c2")
    assert run(empty_database_url, PLANNED.format(name="workout_exercises.name", join="")) == [
        (member, workout, position, "Bench" if name == "Bench press" else name)
        for member, workout, position, name in planned
    ]


def test_the_models_match_the_migrations(database_url: str) -> None:
    # Raises an error that lists the differences.
    command.check(alembic_config(database_url))


async def test_the_check_constraints_match_too(database_url: str) -> None:
    """`alembic check` ignores them, so a new dose unit could miss its migration."""
    engine = create_async_engine(database_url, poolclass=NullPool)
    async with engine.connect() as connection:
        from_migrations = (await connection.execute(CHECKS)).all()

        # The same tables, built from the models in a schema that is rolled back.
        await connection.execute(text("CREATE SCHEMA from_models"))
        await connection.execute(text("SET LOCAL search_path TO from_models"))
        await connection.run_sync(Base.metadata.create_all)
        from_models = (await connection.execute(CHECKS)).all()

    assert from_migrations
    assert from_models == from_migrations
