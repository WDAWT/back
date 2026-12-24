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
