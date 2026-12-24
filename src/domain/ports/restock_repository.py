from abc import ABC, abstractmethod
from datetime import datetime
from uuid import UUID

from src.domain.model.restock import Restock


class RestockRepository(ABC):
    @abstractmethod
    async def lock(self, restock_id: UUID) -> Restock:
        """Reads a restock in order to change it, like `UserRepository.lock`."""

    @abstractmethod
    async def of_supplement(self, supplement_id: UUID) -> list[Restock]:
        """From the latest purchase to the oldest."""

    @abstractmethod
    async def of_owner(self, owner_id: UUID) -> list[Restock]:
        """What a user bought, all supplements together and in the same order."""

    @abstractmethod
    async def add(self, restock: Restock) -> None: ...

    @abstractmethod
    async def mark_reminded(self, restock_id: UUID, now: datetime) -> bool:
        """Returns False if its reminder already exists, or if it has just been deleted.

        When two servers run the daily job together, only one of them gets True.
        """

    @abstractmethod
    async def delete(self, restock_id: UUID) -> None: ...
