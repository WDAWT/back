from sqlalchemy import select

from src.adapters.sqlalchemy.models import RestockCalendarRow
from src.adapters.sqlalchemy.repository import SqlAlchemyRepository
from src.domain.model.restock_calendar import RestockCalendar
from src.domain.ports.restock_calendar_repository import RestockCalendarRepository


class SqlAlchemyRestockCalendarRepository(
    SqlAlchemyRepository[RestockCalendar, RestockCalendarRow], RestockCalendarRepository
):
    row_type = RestockCalendarRow
    not_found = "Calendar not found"

    async def get_by_token(self, token: str) -> RestockCalendar | None:
        row = await self._session.scalar(
            select(RestockCalendarRow).where(RestockCalendarRow.token == token)
        )
        return None if row is None else self._to_entity(row)

    def _to_row(self, entity: RestockCalendar) -> RestockCalendarRow:
        return RestockCalendarRow(
            user_id=entity.user_id,
            token=entity.token,
            read_at=entity.read_at,
            file_date=entity.file_date,
            created_at=entity.created_at,
        )

    def _to_entity(self, row: RestockCalendarRow) -> RestockCalendar:
        return RestockCalendar(
            user_id=row.user_id,
            token=row.token,
            read_at=row.read_at,
            file_date=row.file_date,
            created_at=row.created_at,
        )
