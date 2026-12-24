"""Reading and clearing your own notifications."""

from collections.abc import Callable
from dataclasses import replace
from uuid import UUID

from src.domain.exceptions import ForbiddenError
from src.domain.model.notification import Inbox, Notification
from src.domain.model.user import User
from src.domain.ports.clock import Clock
from src.domain.ports.unit_of_work import UnitOfWork


class NotificationService:
    def __init__(self, unit_of_work: Callable[[], UnitOfWork], clock: Clock) -> None:
        self._unit_of_work = unit_of_work
        self._clock = clock

    async def inbox(self, user: User, *, unread_only: bool, limit: int, offset: int) -> Inbox:
        """From the newest to the oldest. `offset` is the number of notifications to skip."""
        async with self._unit_of_work() as work:
            page = await work.notifications.page(
                user.id, unread_only=unread_only, limit=limit, offset=offset
            )
            unread = await work.notifications.count_unread(user.id)
            supplements = {each.id: each for each in await work.supplements.of_owner(user.id)}
        return Inbox(
            items=[
                (each, supplements.get(each.supplement_id) if each.supplement_id else None)
                for each in page.items
            ],
            total=page.total,
            unread=unread,
        )

    async def mark_read(self, user: User, notification_id: UUID) -> None:
        """Does nothing if it is already read."""
        async with self._unit_of_work() as work:
            notification = await self._lock(work, user, notification_id)
            if notification.read_at is None:
                await work.notifications.update(replace(notification, read_at=self._clock.now()))
                await work.commit()

    async def delete(self, user: User, notification_id: UUID) -> None:
        async with self._unit_of_work() as work:
            await self._lock(work, user, notification_id)
            await work.notifications.delete(notification_id)
            await work.commit()

    async def _lock(self, work: UnitOfWork, user: User, notification_id: UUID) -> Notification:
        notification = await work.notifications.lock(notification_id)
        if notification.user_id != user.id:
            raise ForbiddenError("This notification belongs to someone else.")
        return notification
