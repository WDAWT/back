from abc import ABC, abstractmethod
from uuid import UUID

from src.domain.model.diet_day import DietDay


class DietDayRepository(ABC):
    @abstractmethod
    async def get(self, diet_day_id: UUID) -> DietDay | None: ...

    @abstractmethod
    async def lock(self, diet_day_id: UUID) -> DietDay:
        """Reads a day in order to change it, like `UserRepository.lock`."""

    @abstractmethod
    async def lock_all(self, owner_id: UUID) -> list[DietDay]:
        """Reads all the days of an owner in order to change them, in the order of the owner."""

    @abstractmethod
    async def of_owner(self, owner_id: UUID) -> list[DietDay]:
        """In the order of the owner."""

    @abstractmethod
    async def last_position(self, owner_id: UUID) -> int:
        """0 without any day."""

    @abstractmethod
    async def latest(self, limit: int, exclude_owner_id: UUID | None) -> list[DietDay]:
        """Of everyone, from the newest to the oldest."""

    @abstractmethod
    async def add(self, diet_day: DietDay) -> None: ...

    @abstractmethod
    async def update(self, diet_day: DietDay) -> None:
        """Only after `lock`."""

    @abstractmethod
    async def delete(self, diet_day_id: UUID) -> None:
        """Its meals and its workout stay."""
