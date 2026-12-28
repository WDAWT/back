"""The meals of each user, open to everyone and edited by their owner."""

from collections.abc import Callable, Sequence
from dataclasses import replace
from typing import Unpack
from uuid import UUID, uuid4

from src.domain.exceptions import ForbiddenError, InvalidInputError, NotFoundError
from src.domain.model.meal import (
    FoodAmount,
    Meal,
    MealChanges,
    MealFood,
    MealSupplement,
    SupplementAmount,
    check_items,
)
from src.domain.model.user import Role, User
from src.domain.ports.clock import Clock
from src.domain.ports.unit_of_work import UnitOfWork


class MealService:
    def __init__(self, unit_of_work: Callable[[], UnitOfWork], clock: Clock) -> None:
        self._unit_of_work = unit_of_work
        self._clock = clock

    async def of_user(self, user_id: UUID) -> list[Meal]:
        async with self._unit_of_work() as work:
            if await work.users.get(user_id) is None:
                raise NotFoundError("User not found")
            return await work.meals.of_owner(user_id)

    async def get(self, meal_id: UUID) -> Meal:
        async with self._unit_of_work() as work:
            meal = await work.meals.get(meal_id)
        if meal is None:
            raise NotFoundError("Meal not found")
        return meal

    async def create(
        self,
        owner: User,
        *,
        name: str,
        foods: Sequence[FoodAmount],
        supplements: Sequence[SupplementAmount],
        description: str | None = None,
    ) -> Meal:
        now = self._clock.now()
        meal = Meal(
            id=uuid4(),
            owner_id=owner.id,
            name=name,
            description=description,
            foods=(),
            supplements=(),
            created_at=now,
            updated_at=now,
        ).cleaned()
        check_items(foods, supplements)
        async with self._unit_of_work() as work:
            # Stops here if the account has been deleted since the request started.
            await work.users.lock(owner.id)
            meal = replace(
                meal,
                supplements=await _hold_supplements(work, owner, supplements),
                foods=await _hold_foods(work, owner, foods),
            )
            await work.meals.add(meal)
            await work.commit()
        return meal

    async def update(self, user: User, meal_id: UUID, **changes: Unpack[MealChanges]) -> Meal:
        # Before locking anything that belongs to someone else.
        _check_owner(await self.get(meal_id), user)
        foods, supplements = changes.get("foods"), changes.get("supplements")
        async with self._unit_of_work() as work:
            # The owner first: neither this account nor what the meal contains can be deleted
            # meanwhile.
            await work.users.lock(user.id)
            new_supplements = await _hold_supplements(work, user, supplements or ())
            new_foods = await _hold_foods(work, user, foods or ())
            meal = await work.meals.lock(meal_id)
            if foods is not None or supplements is not None:
                check_items(
                    _amounts_of_foods(meal) if foods is None else foods,
                    _amounts_of_supplements(meal) if supplements is None else supplements,
                )
            updated = replace(
                meal,
                name=changes.get("name", meal.name),
                description=changes.get("description", meal.description),
                foods=meal.foods if foods is None else new_foods,
                supplements=meal.supplements if supplements is None else new_supplements,
                updated_at=self._clock.now(),
            ).cleaned()
            await work.meals.update(updated)
            await work.commit()
        return updated

    async def delete(self, user: User, meal_id: UUID) -> None:
        meal = await self.get(meal_id)
        if Role.ADMIN not in user.roles:
            _check_owner(meal, user)
        async with self._unit_of_work() as work:
            await work.users.lock(meal.owner_id)
            await work.meals.lock(meal_id)
            await work.meals.delete(meal_id)
            await work.commit()


async def _hold_foods(
    work: UnitOfWork, owner: User, amounts: Sequence[FoodAmount]
) -> tuple[MealFood, ...]:
    """Held until the meal is saved: the unit of its quantities cannot change before."""
    found = {food.id: food for food in await work.foods.hold([a["food_id"] for a in amounts])}
    if any(
        a["food_id"] not in found or found[a["food_id"]].owner_id not in (None, owner.id)
        for a in amounts
    ):
        raise InvalidInputError("A food does not exist, or belongs to someone else.")
    return tuple(MealFood(found[a["food_id"]], a["quantity"], a.get("pieces")) for a in amounts)


async def _hold_supplements(
    work: UnitOfWork, owner: User, amounts: Sequence[SupplementAmount]
) -> tuple[MealSupplement, ...]:
    """Like `_hold_foods`."""
    held = await work.supplements.hold([a["supplement_id"] for a in amounts])
    found = {supplement.id: supplement for supplement in held if supplement.owner_id == owner.id}
    if any(a["supplement_id"] not in found for a in amounts):
        raise InvalidInputError("A supplement does not exist, or belongs to someone else.")
    return tuple(MealSupplement.of(found[a["supplement_id"]], a["quantity"]) for a in amounts)


def _amounts_of_foods(meal: Meal) -> list[FoodAmount]:
    return [
        {"food_id": each.food.id, "quantity": each.quantity, "pieces": each.pieces}
        for each in meal.foods
    ]


def _amounts_of_supplements(meal: Meal) -> list[SupplementAmount]:
    return [
        {"supplement_id": each.supplement_id, "quantity": each.quantity}
        for each in meal.supplements
    ]


def _check_owner(meal: Meal, user: User) -> None:
    if meal.owner_id != user.id:
        raise ForbiddenError("This meal belongs to someone else.")
