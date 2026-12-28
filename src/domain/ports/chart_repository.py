from abc import ABC, abstractmethod
from uuid import UUID

from src.domain.model.chart import Chart


class ChartRepository(ABC):
    """What the charts show, and not their numbers. An exercise that is deleted leaves them."""

    @abstractmethod
    async def get(self, chart_id: UUID) -> Chart | None: ...

    @abstractmethod
    async def lock(self, chart_id: UUID) -> Chart:
        """Reads a chart in order to change it, like `UserRepository.lock`."""

    @abstractmethod
    async def lock_all(self, owner_id: UUID) -> list[Chart]:
        """Reads all the charts of an owner in order to change them, in the order of the owner."""

    @abstractmethod
    async def of_owner(self, owner_id: UUID) -> list[Chart]:
        """In the order of the owner."""

    @abstractmethod
    async def add(self, chart: Chart) -> None: ...

    @abstractmethod
    async def update(self, chart: Chart) -> None:
        """Only after `lock` or `lock_all`."""

    @abstractmethod
    async def delete(self, chart_id: UUID) -> None: ...
