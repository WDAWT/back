from uuid import UUID

from sqlalchemy import ColumnElement, func, select

from src.adapters.sqlalchemy.models import NotificationRow
from src.adapters.sqlalchemy.repository import SqlAlchemyRepository
from src.domain.model.notification import Notification
from src.domain.model.page import Page
from src.domain.ports.notification_repository import NotificationRepository


class SqlAlchemyNotificationRepository(
    SqlAlchemyRepository[Notification, NotificationRow], NotificationRepository
):
    row_type = NotificationRow
    not_found = "Notification not found"

    async def page(
        self, user_id: UUID, *, unread_only: bool, limit: int, offset: int
    ) -> Page[Notification]:
        conditions = [NotificationRow.user_id == user_id]
        if unread_only:
            conditions.append(NotificationRow.read_at.is_(None))
        # The id only separates two notifications created at the same time, so that the order never
        # changes between pages.
        rows = await self._session.scalars(
            select(NotificationRow)
            .where(*conditions)
            .order_by(NotificationRow.created_at.desc(), NotificationRow.id)
            .limit(limit)
            .offset(offset)
        )
        return Page([self._to_entity(row) for row in rows], await self._count(*conditions))

    async def count_unread(self, user_id: UUID) -> int:
        return await self._count(
            NotificationRow.user_id == user_id, NotificationRow.read_at.is_(None)
        )

    async def _count(self, *conditions: ColumnElement[bool]) -> int:
        count = await self._session.execute(
            select(func.count()).select_from(NotificationRow).where(*conditions)
        )
        return count.scalar_one()

    def _to_row(self, entity: Notification) -> NotificationRow:
        return NotificationRow(
            id=entity.id,
            user_id=entity.user_id,
            supplement_id=entity.supplement_id,
            title=entity.title,
            description=entity.description,
            created_at=entity.created_at,
            read_at=entity.read_at,
        )

    def _to_entity(self, row: NotificationRow) -> Notification:
        return Notification(
            id=row.id,
            user_id=row.user_id,
            supplement_id=row.supplement_id,
            title=row.title,
            description=row.description,
            created_at=row.created_at,
            read_at=row.read_at,
        )
