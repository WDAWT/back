"""The connection to PostgreSQL, opened on first use."""

import asyncio
import logging
from collections.abc import Collection
from pathlib import Path

from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Connection
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.adapters.sqlalchemy.unit_of_work import SqlAlchemyUnitOfWork

MIGRATIONS = Path(__file__).parents[3] / "migrations"
# In seconds. A probe needs an answer even when PostgreSQL gives none.
CHECK_TIMEOUT = 2

logger = logging.getLogger(__name__)


class Database:
    def __init__(self, url: str) -> None:
        # pool_pre_ping replaces the connections cut by a restart of PostgreSQL.
        # hide_parameters keeps the values, such as password hashes, out of the errors and the logs.
        self.engine = create_async_engine(url, pool_pre_ping=True, hide_parameters=True)
        self._sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        migrations = ScriptDirectory(str(MIGRATIONS))
        self._latest = migrations.get_current_head()
        self._known = {script.revision for script in migrations.walk_revisions()}

    def unit_of_work(self) -> SqlAlchemyUnitOfWork:
        return SqlAlchemyUnitOfWork(self._sessions)

    async def problem(self) -> str | None:
        """Why the API cannot use the database, or None when it can."""
        try:
            async with asyncio.timeout(CHECK_TIMEOUT), self.engine.connect() as connection:
                revision = await connection.run_sync(_current_revision)
        except Exception as error:
            logger.warning("The database does not answer: %s: %s", type(error).__name__, error)
            return "The database does not answer."
        if is_behind(revision, self._known, self._latest):
            return "The database schema is older than this version of the API."
        return None

    async def close(self) -> None:
        await self.engine.dispose()


def _current_revision(connection: Connection) -> str | None:
    return MigrationContext.configure(connection).get_current_revision()


def is_behind(revision: str | None, known: Collection[str], latest: str | None) -> bool:
    # An unknown revision comes from a newer version. During a deployment, the migrations run
    # before the old pods stop, and these must keep receiving traffic.
    return revision is None or (revision in known and revision != latest)
