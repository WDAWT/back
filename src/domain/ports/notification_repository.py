from abc import ABC, abstractmethod
from uuid import UUID

from src.domain.model.notification import Notification
from src.domain.model.page import Page


class NotificationRepository(ABC):
    @abstractmethod
    async def lock(self, notification_id: UUID) -> Notification:
        """Reads a notification in order to change it, like `UserRepository.lock`."""

    @abstractmethod
    async def page(
        self, user_id: UUID, *, unread_only: bool, limit: int, offset: int
    ) -> Page[Notification]:
        """At most `limit` notifications after skipping `offset`, from the newest to the oldest."""

    @abstractmethod
    async def count_unread(self, user_id: UUID) -> int: ...

    @abstractmethod
    async def add(self, notification: Notification) -> None: ...

    @abstractmethod
    async def update(self, notification: Notification) -> None:
        """Only after `lock`."""

    @abstractmethod
    async def delete(self, notification_id: UUID) -> None: ...
