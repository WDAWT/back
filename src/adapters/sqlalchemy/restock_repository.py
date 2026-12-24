from datetime import datetime
from uuid import UUID

from sqlalchemy import ColumnElement, select, update

from src.adapters.sqlalchemy.models import RestockRow, SupplementRow
from src.adapters.sqlalchemy.repository import SqlAlchemyRepository
from src.domain.model.restock import Restock
from src.domain.ports.restock_repository import RestockRepository


class SqlAlchemyRestockRepository(SqlAlchemyRepository[Restock, RestockRow], RestockRepository):
    row_type = RestockRow
    not_found = "Restock not found"

    async def of_supplement(self, supplement_id: UUID) -> list[Restock]:
        return await self._read(RestockRow.supplement_id == supplement_id)

    async def of_owner(self, owner_id: UUID) -> list[Restock]:
        supplements = select(SupplementRow.id).where(SupplementRow.owner_id == owner_id)
        return await self._read(RestockRow.supplement_id.in_(supplements))

    async def mark_reminded(self, restock_id: UUID, now: datetime) -> bool:
        # Checks and writes in one statement. A second server waits for the first one to commit,
        # then sees that the reminder exists.
        marked = await self._session.scalar(
            update(RestockRow)
            .where(RestockRow.id == restock_id, RestockRow.reminded_at.is_(None))
            .values(reminded_at=now)
            .returning(RestockRow.id)
        )
        return marked is not None

    async def _read(self, condition: ColumnElement[bool]) -> list[Restock]:
        rows = await self._session.scalars(
            select(RestockRow)
            .where(condition)
            .order_by(RestockRow.purchased_on.desc(), RestockRow.created_at.desc(), RestockRow.id)
        )
        return [self._to_entity(row) for row in rows]

    def _to_row(self, entity: Restock) -> RestockRow:
        return RestockRow(
            id=entity.id,
            supplement_id=entity.supplement_id,
            purchased_on=entity.purchased_on,
            quantity=entity.quantity,
            reminded_at=entity.reminded_at,
            created_at=entity.created_at,
        )

    def _to_entity(self, row: RestockRow) -> Restock:
        return Restock(
            id=row.id,
            supplement_id=row.supplement_id,
            purchased_on=row.purchased_on,
            quantity=row.quantity,
            reminded_at=row.reminded_at,
            created_at=row.created_at,
        )
