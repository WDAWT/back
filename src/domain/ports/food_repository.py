from abc import ABC, abstractmethod
from collections.abc import Collection, Sequence
from uuid import UUID

from src.domain.model.food import Food


class FoodRepository(ABC):
    @abstractmethod
    async def lock(self, food_id: UUID) -> Food:
        """Reads a food in order to change it, like `UserRepository.lock`."""

    @abstractmethod
    async def hold(self, food_ids: Collection[UUID]) -> list[Food]:
        """Reads foods in order to put them in a meal. Those that do not exist are left out.

        Nobody can change or delete them before the end of the transaction, but others can hold
        them too.
        """

    @abstractmethod
    async def of_owner(self, owner_id: UUID) -> list[Food]:
        """From the first added to the last."""

    @abstractmethod
    async def search(
        self, words: Sequence[Collection[str]], owner_id: UUID, limit: int
    ) -> list[Food]:
        """Foods of the catalogue and of this owner, never those of someone else.

        For each word typed, a word of the name starts with one of its forms. The foods of the owner
        come first, then the names that start with the first word, then the shortest ones.
        """

    @abstractmethod
    async def add(self, food: Food) -> None: ...

    @abstractmethod
    async def update(self, food: Food) -> None:
        """Only after `lock`."""

    @abstractmethod
    async def delete(self, food_id: UUID) -> None:
        """Also removes it from the meals."""
