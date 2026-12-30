from abc import ABC, abstractmethod
from collections.abc import Collection
from datetime import date
from uuid import UUID

from src.domain.model.health_entry import HealthEntry, HealthPeriod
from src.domain.model.page import Page


class HealthEntryRepository(ABC):
    @abstractmethod
    async def get(self, entry_id: UUID) -> HealthEntry | None: ...

    @abstractmethod
    async def lock(self, entry_id: UUID) -> HealthEntry:
        """Reads an entry in order to change it, like `UserRepository.lock`."""

    @abstractmethod
    async def page(self, owner_id: UUID, limit: int, offset: int) -> Page[HealthEntry]:
        """From the newest to the oldest. A week comes before its Monday."""

    @abstractmethod
    async def of_owner(self, owner_id: UUID) -> list[HealthEntry]:
        """All of them, from the oldest to the newest."""

    @abstractmethod
    async def starting_on(
        self, owner_id: UUID, period: HealthPeriod, days: Collection[date]
    ) -> list[HealthEntry]:
        """In no particular order. The days without an entry are left out."""

    @abstractmethod
    async def add(self, entry: HealthEntry) -> None:
        """Raises `HealthEntryExistsError`."""

    @abstractmethod
    async def update(self, entry: HealthEntry) -> None:
        """Only after `lock`."""

    @abstractmethod
    async def delete(self, entry_id: UUID) -> None: ...
