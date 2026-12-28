"""The catalogue, open to every user, and the foods that each of them adds to it for themselves."""

from collections.abc import Callable
from dataclasses import replace
from decimal import Decimal
from typing import Unpack
from uuid import UUID, uuid4

from src.domain.exceptions import FoodUnitInUseError, ForbiddenError
from src.domain.model.food import Food, FoodChanges, FoodUnit, search_words
from src.domain.model.nutrition import Nutrition
from src.domain.model.user import User
from src.domain.ports.clock import Clock
from src.domain.ports.unit_of_work import UnitOfWork


class FoodService:
    def __init__(self, unit_of_work: Callable[[], UnitOfWork], clock: Clock) -> None:
        self._unit_of_work = unit_of_work
        self._clock = clock

    async def search(self, user: User, text: str, limit: int) -> list[Food]:
        """In the catalogue and among the foods of this user."""
        words = search_words(text)
        if not words:
            return []
        async with self._unit_of_work() as work:
            return await work.foods.search(words, user.id, limit)

    async def of_user(self, user: User) -> list[Food]:
        async with self._unit_of_work() as work:
            return await work.foods.of_owner(user.id)

    async def create(
        self,
        owner: User,
        *,
        name: str,
        unit: FoodUnit,
        nutrition: Nutrition,
        piece_weight: Decimal | None = None,
    ) -> Food:
        now = self._clock.now()
        food = Food(
            id=uuid4(),
            owner_id=owner.id,
            name=name,
            unit=unit,
            nutrition=nutrition,
            piece_weight=piece_weight,
            created_at=now,
            updated_at=now,
        ).cleaned()
        async with self._unit_of_work() as work:
            # Stops here if the account has been deleted since the request started.
            await work.users.lock(owner.id)
            await work.foods.add(food)
            await work.commit()
        return food

    async def update(self, user: User, food_id: UUID, **changes: Unpack[FoodChanges]) -> Food:
        """The meals that use it follow: their totals are computed at each read."""
        async with self._unit_of_work() as work:
            food = await work.foods.lock(food_id)
            _check_owner(food, user)
            updated = replace(food.edited(changes), updated_at=self._clock.now())
            if updated.unit != food.unit and await work.meals.use_food(food_id):
                raise FoodUnitInUseError
            await work.foods.update(updated)
            await work.commit()
        return updated

    async def delete(self, user: User, food_id: UUID) -> None:
        async with self._unit_of_work() as work:
            # The owner first: no meal can change meanwhile.
            await work.users.lock(user.id)
            _check_owner(await work.foods.lock(food_id), user)
            await work.foods.delete(food_id)
            await work.commit()


def _check_owner(food: Food, user: User) -> None:
    if food.owner_id is None:
        raise ForbiddenError("Nobody can change the catalogue.")
    if food.owner_id != user.id:
        raise ForbiddenError("This food belongs to someone else.")
