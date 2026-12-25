from abc import ABC, abstractmethod
from collections.abc import Callable, Collection, Mapping
from typing import ClassVar
from uuid import UUID

from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters.sqlalchemy.models import Base
from src.domain.exceptions import ConflictError, NotFoundError


class SqlAlchemyRepository[Entity, Row: Base](ABC):
    """What the repositories share: reading and writing one entity, and the translation to its row.

    A repository never commits: the unit of work does it once, for the whole use case.
    """

    row_type: type[Row]
    # What the user reads when `lock` finds nothing.
    not_found: ClassVar[str]
    # The business error to raise when a unique constraint is broken. Only the database can tell:
    # two simultaneous requests would both pass a check made before writing.
    conflicts: ClassVar[Mapping[str, Callable[[], ConflictError]]] = {}

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        # The session forgets the rows that nobody holds. `update` would then read them again, one
        # by one, instead of comparing with what `lock` read.
        self._locked: list[Row] = []

    @abstractmethod
    def _to_row(self, entity: Entity) -> Row: ...

    @abstractmethod
    def _to_entity(self, row: Row) -> Entity: ...

    async def get(self, entity_id: UUID) -> Entity | None:
        row = await self._session.get(self.row_type, entity_id)
        return None if row is None else self._to_entity(row)

    async def lock(self, entity_id: UUID) -> Entity:
        # FOR NO KEY UPDATE, the lock of an ordinary update: rows that refer to this one can still
        # be added.
        row = await self._session.get(self.row_type, entity_id, with_for_update={"key_share": True})
        if row is None:
            raise NotFoundError(self.not_found)
        self._locked.append(row)
        return self._to_entity(row)

    async def hold(self, entity_ids: Collection[UUID]) -> list[Entity]:
        if not entity_ids:
            return []
        # FOR SHARE: a change or a deletion waits, but not another reader. Always in the same order,
        # so that two transactions never wait for each other.
        key = inspect(self.row_type).primary_key[0]
        rows = await self._session.scalars(
            select(self.row_type)
            .where(key.in_(entity_ids))
            .order_by(key)
            .with_for_update(read=True, of=self.row_type)
        )
        return [self._to_entity(row) for row in rows]

    async def add(self, entity: Entity) -> None:
        self._session.add(self._to_row(entity))
        await self._write()

    async def update(self, entity: Entity) -> None:
        # Only writes the columns that changed since `lock`.
        await self._session.merge(self._to_row(entity))
        await self._write()

    async def delete(self, entity_id: UUID) -> None:
        row = await self._session.get(self.row_type, entity_id)
        if row is not None:
            await self._session.delete(row)
            await self._write()

    async def _write(self) -> None:
        # Sends the change now: a broken constraint stops the use case here, not at the commit.
        try:
            await self._session.flush()
        except IntegrityError as error:
            cause = getattr(error.orig, "driver_exception", None)
            broken = getattr(cause, "constraint_name", None) or getattr(cause, "column_name", None)
            conflict = self.conflicts.get(str(broken))
            if conflict is not None:
                raise conflict() from None
            # The original message holds the whole row, password hash included: keep it out of logs.
            raise RuntimeError(f"Refused by the database: {broken}") from None
