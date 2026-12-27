from abc import ABC, abstractmethod
from uuid import UUID

from src.domain.model.restock_calendar import RestockCalendar


class RestockCalendarRepository(ABC):
    """A user has one calendar at most."""

    @abstractmethod
    async def get(self, user_id: UUID) -> RestockCalendar | None: ...

    @abstractmethod
    async def get_by_token(self, token: str) -> RestockCalendar | None: ...

    @abstractmethod
    async def lock(self, user_id: UUID) -> RestockCalendar:
        """Reads a calendar in order to change it, like `UserRepository.lock`."""

    @abstractmethod
    async def add(self, calendar: RestockCalendar) -> None: ...

    @abstractmethod
    async def update(self, calendar: RestockCalendar) -> None:
        """Only after `lock`."""
