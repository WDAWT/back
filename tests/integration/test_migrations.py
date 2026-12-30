import asyncio
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest
from alembic import command
from sqlalchemy import NullPool, inspect, text
from sqlalchemy.ext.asyncio import create_async_engine

from src.adapters.sqlalchemy.models import Base
from tests.integration.helpers import alembic_config

RULES = text(
    "SELECT conname AS name, pg_get_constraintdef(oid) FROM pg_constraint"
    " WHERE contype = 'c' AND connamespace = current_schema()::regnamespace"
    " UNION ALL SELECT indexname, replace(indexdef, schemaname || '.', '') FROM pg_indexes"
    " WHERE schemaname = current_schema() AND tablename <> 'alembic_version' ORDER BY name"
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


V0_7_2 = """
INSERT INTO users (id, email, username, password_hash, roles, restock_reminders_enabled,
    created_at, updated_at)
VALUES (uuidv7(), 'alice@example.com', 'Alice', 'hash', '{user}', false, now(), now());
INSERT INTO exercises (id, owner_id, name, muscle, hidden, created_at, updated_at)
SELECT ('00000000-0000-7000-8000-00000000000' || day)::uuid, users.id, title, trained, removed,
    now(), timestamptz '2027-01-01' + day * interval '1 day'
FROM users, (VALUES
    (1, 'Pull', 'back', true), (2, 'PULL', 'biceps', false), (3, 'pull', 'chest', true),
    (4, repeat('x', 100), 'back', true), (5, repeat('X', 100), 'chest', true),
    (6, 'Dips', 'chest', true)
) AS created (day, title, trained, removed)
"""


def test_going_back_keeps_every_exercise(empty_database_url: str) -> None:
    """Several with the same name can have left the list, and the former index refuses them."""
    config = alembic_config(empty_database_url)
    command.upgrade(config, "c4e81b6f03da")
    run(empty_database_url, *V0_7_2.split(";"))

    command.downgrade(config, "7a0c52e9d1b6")

    names = "SELECT name, muscle, hidden FROM exercises ORDER BY id"
    kept = [
        ("Pull (000000000001)", "back", True),
        ("PULL", "biceps", False),
        ("pull (000000000003)", "chest", True),
        ("x" * 85 + " (000000000004)", "back", True),
        ("X" * 100, "chest", True),
        ("Dips", "chest", True),
    ]
    assert run(empty_database_url, names) == kept
    command.upgrade(config, "head")
    assert run(empty_database_url, names) == kept


A_DOSE = """
INSERT INTO users (id, email, username, password_hash, roles, restock_reminders_enabled,
    created_at, updated_at)
VALUES (uuidv7(), 'alice@example.com', 'Alice', 'hash', '{user}', false, now(), now());
INSERT INTO supplements (id, owner_id, name, dose_unit, created_at, updated_at)
SELECT gen_random_uuid(), id, 'Zinc', 'capsule', now(), now() FROM users;
INSERT INTO doses (supplement_id, starts_on, dose_amount, intakes_per_day, days_per_week)
SELECT id, date '2027-01-01' + days, 1.5, 2, days
FROM supplements, unnest(ARRAY[1, 3, 7]) AS days
"""


def test_a_number_of_days_becomes_the_first_days_of_the_week(empty_database_url: str) -> None:
    config = alembic_config(empty_database_url)
    command.upgrade(config, "c4e81b6f03da")
    run(empty_database_url, *A_DOSE.split(";"))
    kept = "SELECT starts_on, dose_amount, intakes_per_day, days_per_week FROM doses ORDER BY 1"
    before = run(empty_database_url, kept)

    command.upgrade(config, "1d9e4b7c2a50")

    days = "SELECT array_to_string(weekdays, ' ') FROM doses ORDER BY starts_on"
    week = "monday tuesday wednesday thursday friday saturday sunday"
    assert run(empty_database_url, days) == [("monday",), ("monday tuesday wednesday",), (week,)]
    assert run(empty_database_url, kept) == before

    # Going back only loses which days they are.
    command.downgrade(config, "c4e81b6f03da")
    assert run(empty_database_url, kept) == before


SOME_ENTRIES = """
INSERT INTO users (id, email, username, password_hash, roles, restock_reminders_enabled,
    created_at, updated_at)
VALUES (uuidv7(), 'alice@example.com', 'Alice', 'hash', '{user}', false, now(), now());
INSERT INTO health_entries (id, owner_id, period, starts_on, weight_kg, sleep_minutes, created_at,
    updated_at)
SELECT gen_random_uuid(), users.id, 'day', date '2027-01-01' + day, weight, sleep, now(), now()
FROM users, (VALUES (1, 72.4, 440), (2, 72.5, NULL), (3, NULL, 0)) AS typed (day, weight, sleep)
"""


def test_going_back_only_loses_the_weights(empty_database_url: str) -> None:
    """An entry that holds nothing else goes too: it would say nothing any more."""
    config = alembic_config(empty_database_url)
    command.upgrade(config, "6a3f08d5e9b1")
    run(empty_database_url, *SOME_ENTRIES.split(";"))

    command.downgrade(config, "1d9e4b7c2a50")

    kept = "SELECT extract(day FROM starts_on)::int, sleep_minutes FROM health_entries ORDER BY 1"
    assert run(empty_database_url, kept) == [(2, 440), (4, 0)]
    command.upgrade(config, "head")
    assert run(empty_database_url, "SELECT count(weight_kg) FROM health_entries") == [(0,)]


def test_the_catalogue_says_what_a_piece_weighs(empty_database_url: str) -> None:
    config = alembic_config(empty_database_url)
    weights = "SELECT count(*), count(piece_weight), sum(piece_weight) FROM foods"

    command.upgrade(config, "7a0c52e9d1b6")
    assert run(empty_database_url, weights) == [(3323, 118, Decimal("11855.3"))]

    # The meals lose nothing but the number of pieces.
    command.downgrade(config, "b3f60d2e8a47")
    assert run(empty_database_url, "SELECT count(*) FROM foods") == [(3323,)]


UNTIL_IT_WAITS = """
DO $$ BEGIN
    WHILE NOT EXISTS (
        SELECT FROM pg_stat_activity WHERE datname = current_database() AND wait_event_type = 'Lock'
    ) LOOP
        PERFORM pg_sleep(0.01), pg_stat_clear_snapshot();
    END LOOP;
END $$
"""


@pytest.mark.parametrize("tables", [("meal_foods", "foods"), ("foods", "meal_foods")])
def test_a_request_goes_on_during_the_migration(
    empty_database_url: str, tables: tuple[str, str]
) -> None:
    """The API reads a meal in one order and writes it in the other. Neither of them may end in a
    deadlock with the migration, which would answer 500.
    """
    config = alembic_config(empty_database_url)
    command.upgrade(config, "b3f60d2e8a47")

    async def request() -> None:
        engine = create_async_engine(empty_database_url, poolclass=NullPool)
        async with engine.connect() as connection, engine.connect() as other:
            await connection.execute(text(f"LOCK TABLE {tables[0]} IN ROW EXCLUSIVE MODE"))
            migration = executor.submit(command.upgrade, config, "7a0c52e9d1b6")
            # Until it waits for this request.
            async with asyncio.timeout(20):
                await other.execute(text(UNTIL_IT_WAITS))
                await connection.execute(text(f"LOCK TABLE {tables[1]} IN ROW EXCLUSIVE MODE"))
            assert not migration.done()
            await connection.commit()
            await asyncio.wrap_future(migration)

    with ThreadPoolExecutor() as executor:
        asyncio.run(request())
    assert run(empty_database_url, "SELECT count(piece_weight) FROM foods") == [(118,)]


def test_the_models_match_the_migrations(database_url: str) -> None:
    # Raises an error that lists the differences.
    command.check(alembic_config(database_url))


async def test_the_constraints_and_the_indexes_match_too(database_url: str) -> None:
    """`alembic check` ignores the checks, so a new dose unit could miss its migration, and which
    rows an index covers.
    """
    engine = create_async_engine(database_url, poolclass=NullPool)
    async with engine.connect() as connection:
        from_migrations = (await connection.execute(RULES)).all()

        # The same tables, built from the models in a schema that is rolled back.
        await connection.execute(text("CREATE SCHEMA from_models"))
        await connection.execute(text("SET LOCAL search_path TO from_models"))
        await connection.run_sync(Base.metadata.create_all)
        from_models = (await connection.execute(RULES)).all()

    assert from_migrations
    assert from_models == from_migrations
