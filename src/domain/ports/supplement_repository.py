from abc import ABC, abstractmethod
from collections.abc import Collection, Mapping
from datetime import datetime
from uuid import UUID

from src.domain.model.supplement import Supplement


class SupplementRepository(ABC):
    @abstractmethod
    async def get(self, supplement_id: UUID) -> Supplement | None: ...

    @abstractmethod
    async def lock(self, supplement_id: UUID) -> Supplement:
        """Reads a supplement in order to change it, like `UserRepository.lock`."""

    @abstractmethod
    async def hold(self, supplement_ids: Collection[UUID]) -> list[Supplement]:
        """Reads supplements in order to put them in a meal, like `FoodRepository.hold`."""

    @abstractmethod
    async def of_owner(self, owner_id: UUID) -> list[Supplement]:
        """From the first added to the last."""

    @abstractmethod
    async def with_reminders(self) -> list[Supplement]:
        """Those of every user who wants to be warned before running out."""

    @abstractmethod
    async def mark_emailed(self, moments: Mapping[UUID, datetime | None]) -> None:
        """Writes when an e-mail said to buy each of them again. `None` forgets it."""

    @abstractmethod
    async def add(self, supplement: Supplement) -> None: ...

    @abstractmethod
    async def update(self, supplement: Supplement) -> None:
        """Only after `lock`."""

    @abstractmethod
    async def delete(self, supplement_id: UUID) -> None:
        """Also deletes its doses, its restocks and the notifications about it.

        The meals that use it lose it.
        """
