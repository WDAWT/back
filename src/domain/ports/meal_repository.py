from abc import ABC, abstractmethod
from collections.abc import Collection
from uuid import UUID

from src.domain.model.meal import Meal


class MealRepository(ABC):
    @abstractmethod
    async def get(self, meal_id: UUID) -> Meal | None: ...

    @abstractmethod
    async def lock(self, meal_id: UUID) -> Meal:
        """Reads a meal in order to change it, like `UserRepository.lock`."""

    @abstractmethod
    async def hold(self, meal_ids: Collection[UUID]) -> list[Meal]:
        """Reads meals in order to put them in a day, like `FoodRepository.hold`."""

    @abstractmethod
    async def of_owner(self, owner_id: UUID) -> list[Meal]:
        """From the first added to the last."""

    @abstractmethod
    async def use_food(self, food_id: UUID) -> bool: ...

    @abstractmethod
    async def use_supplement(self, supplement_id: UUID) -> bool: ...

    @abstractmethod
    async def add(self, meal: Meal) -> None: ...

    @abstractmethod
    async def update(self, meal: Meal) -> None:
        """Only after `lock`."""

    @abstractmethod
    async def delete(self, meal_id: UUID) -> None:
        """Also removes it from the days."""
