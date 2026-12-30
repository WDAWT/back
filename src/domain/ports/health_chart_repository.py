from abc import ABC, abstractmethod
from uuid import UUID

from src.domain.model.health_chart import HealthChart


class HealthChartRepository(ABC):
    """What the charts show, and not their numbers."""

    @abstractmethod
    async def get(self, chart_id: UUID) -> HealthChart | None: ...

    @abstractmethod
    async def lock(self, chart_id: UUID) -> HealthChart:
        """Reads a chart in order to change it, like `UserRepository.lock`."""

    @abstractmethod
    async def lock_all(self, owner_id: UUID) -> list[HealthChart]:
        """Reads all the charts of an owner in order to change them, in the order of the owner."""

    @abstractmethod
    async def of_owner(self, owner_id: UUID) -> list[HealthChart]:
        """In the order of the owner."""

    @abstractmethod
    async def add(self, chart: HealthChart) -> None: ...

    @abstractmethod
    async def update(self, chart: HealthChart) -> None:
        """Only after `lock` or `lock_all`."""

    @abstractmethod
    async def delete(self, chart_id: UUID) -> None: ...
