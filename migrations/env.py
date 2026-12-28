"""Run by every `alembic` command, with the same configuration as the API."""

import asyncio
import logging

from alembic import context
from sqlalchemy import Connection, NullPool
from sqlalchemy.ext.asyncio import create_async_engine

from src.adapters.sqlalchemy.models import Base
from src.config import load_settings


def run(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        # The API still answers meanwhile. The tables that one migration locks are free again before
        # the next one: together, they could block each other with its requests.
        transaction_per_migration=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def main() -> None:
    # The tests give the address of their own database.
    url = context.config.attributes.get("database_url")
    engine = create_async_engine(
        url or load_settings().database_url.get_secret_value(), poolclass=NullPool
    )
    async with engine.connect() as connection:
        await connection.run_sync(run)
    await engine.dispose()


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
asyncio.run(main())
