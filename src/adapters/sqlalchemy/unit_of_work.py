from typing import Self

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.domain.ports.unit_of_work import UnitOfWork


class SqlAlchemyUnitOfWork(UnitOfWork):
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def __aenter__(self) -> Self:
        self._session = self._sessions()
        # The repositories are created here, lot by lot, with this session.
        return self

    async def __aexit__(self, *error: object) -> None:
        # Closing a session rolls back everything that was not committed.
        await self._session.close()

    async def commit(self) -> None:
        await self._session.commit()
