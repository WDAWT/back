from datetime import date

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.adapters.sqlalchemy.models import DailyEmailsRow
from src.domain.ports.daily_email_repository import DailyEmailRepository


class SqlAlchemyDailyEmailRepository(DailyEmailRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def count(self, day: date) -> int:
        sent = await self._session.scalar(
            select(DailyEmailsRow.sent).where(DailyEmailsRow.day == day)
        )
        return sent or 0

    async def add_one(self, day: date, limit: int) -> bool:
        # Checks and writes in one statement, which returns nothing once the limit is reached.
        first = insert(DailyEmailsRow).values(day=day, sent=1)
        sent = await self._session.scalar(
            first.on_conflict_do_update(
                index_elements=[DailyEmailsRow.day],
                set_={"sent": DailyEmailsRow.sent + 1},
                where=DailyEmailsRow.sent < limit,
            ).returning(DailyEmailsRow.sent)
        )
        return sent is not None
