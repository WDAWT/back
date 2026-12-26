"""The days of each user, open to everyone, edited and put in order by their owner."""

from collections.abc import Callable, Sequence
from dataclasses import replace
from typing import Unpack
from uuid import UUID, uuid4

from src.domain.exceptions import ForbiddenError, InvalidInputError, NotFoundError
from src.domain.model.diet_day import (
    DayKind,
    DayMeal,
    DayWorkout,
    DietDay,
    DietDayChanges,
    MealTime,
    WorkoutTime,
)
from src.domain.model.user import Role, User
from src.domain.ports.clock import Clock
from src.domain.ports.unit_of_work import UnitOfWork


class DietDayService:
    """A day is read in one snapshot: what it contains can change at the same moment."""

    def __init__(self, unit_of_work: Callable[[], UnitOfWork], clock: Clock) -> None:
        self._unit_of_work = unit_of_work
        self._clock = clock

    async def of_user(self, user_id: UUID) -> list[DietDay]:
        """In the order of their owner."""
        async with self._unit_of_work() as work:
            await work.snapshot()
            if await work.users.get(user_id) is None:
                raise NotFoundError("User not found")
            return await work.diet_days.of_owner(user_id)

    async def latest(self, limit: int, exclude_owner_id: UUID | None) -> list[tuple[DietDay, User]]:
        """Each with its owner, from the newest to the oldest."""
        async with self._unit_of_work() as work:
            await work.snapshot()
            days = await work.diet_days.latest(limit, exclude_owner_id)
            users = await work.users.get_all({day.owner_id for day in days})
        owners = {user.id: user for user in users}
        return [(day, owners[day.owner_id]) for day in days]

    async def get(self, diet_day_id: UUID) -> DietDay:
        async with self._unit_of_work() as work:
            await work.snapshot()
            diet_day = await work.diet_days.get(diet_day_id)
        if diet_day is None:
            raise NotFoundError("Diet day not found")
        return diet_day

    async def create(
        self,
        owner: User,
        *,
        name: str,
        meals: Sequence[MealTime],
        description: str | None = None,
        kind: DayKind = DayKind.DIET,
        workout: WorkoutTime | None = None,
    ) -> DietDay:
        """After the other days of its owner."""
        now = self._clock.now()
        async with self._unit_of_work() as work:
            # Stops here if the account has been deleted since the request started. Two new days
            # cannot get the same position either.
            await work.users.lock(owner.id)
            diet_day = DietDay(
                id=uuid4(),
                owner_id=owner.id,
                name=name,
                description=description,
                kind=kind,
                meals=await _hold_meals(work, owner, meals),
                workout=await _hold_workout(work, owner, workout),
                position=await work.diet_days.last_position(owner.id) + 1,
                created_at=now,
                updated_at=now,
            ).cleaned()
            diet_day.check_meals()
            diet_day.check_workout()
            await work.diet_days.add(diet_day)
            await work.commit()
        return diet_day

    async def update(
        self, user: User, diet_day_id: UUID, **changes: Unpack[DietDayChanges]
    ) -> DietDay:
        # Before locking anything that belongs to someone else.
        _check_owner(await self.get(diet_day_id), user)
        async with self._unit_of_work() as work:
            # The owner first: neither this account nor what the day contains can be deleted
            # meanwhile.
            await work.users.lock(user.id)
            meals = await _hold_meals(work, user, changes.get("meals", ()))
            workout = await _hold_workout(work, user, changes.get("workout"))
            diet_day = await work.diet_days.lock(diet_day_id)
            updated = replace(
                diet_day,
                name=changes.get("name", diet_day.name),
                description=changes.get("description", diet_day.description),
                kind=changes.get("kind", diet_day.kind),
                meals=meals if "meals" in changes else diet_day.meals,
                workout=workout if "workout" in changes else diet_day.workout,
                updated_at=self._clock.now(),
            ).cleaned()
            # Otherwise, a day that lost its meals or its workout could not even be renamed.
            other_kind = updated.kind is not diet_day.kind
            if other_kind or "meals" in changes:
                updated.check_meals()
            if other_kind or "workout" in changes:
                updated.check_workout()
            await work.diet_days.update(updated)
            await work.commit()
        return updated

    async def reorder(self, user: User, diet_day_ids: Sequence[UUID]) -> list[DietDay]:
        """All the days of a user, in the order they want."""
        async with self._unit_of_work() as work:
            # No day can be added meanwhile.
            await work.users.lock(user.id)
            days = {day.id: day for day in await work.diet_days.lock_all(user.id)}
            if len(diet_day_ids) != len(days) or set(diet_day_ids) != set(days):
                raise InvalidInputError("Send the identifier of each of your days, once.")
            now = self._clock.now()
            ordered = []
            for position, diet_day_id in enumerate(diet_day_ids, start=1):
                day = days[diet_day_id]
                if day.position != position:
                    day = replace(day, position=position, updated_at=now)
                    await work.diet_days.update(day)
                ordered.append(day)
            await work.commit()
        return ordered

    async def delete(self, user: User, diet_day_id: UUID) -> None:
        diet_day = await self.get(diet_day_id)
        if Role.ADMIN not in user.roles:
            _check_owner(diet_day, user)
        async with self._unit_of_work() as work:
            await work.users.lock(diet_day.owner_id)
            await work.diet_days.lock(diet_day_id)
            await work.diet_days.delete(diet_day_id)
            await work.commit()


async def _hold_meals(
    work: UnitOfWork, owner: User, meals: Sequence[MealTime]
) -> tuple[DayMeal, ...]:
    """Held until the day is saved: they cannot be deleted before."""
    held = await work.meals.hold({each["meal_id"] for each in meals})
    found = {meal.id: meal for meal in held if meal.owner_id == owner.id}
    if any(each["meal_id"] not in found for each in meals):
        raise InvalidInputError("A meal does not exist, or belongs to someone else.")
    return tuple(DayMeal(each["time"], found[each["meal_id"]]) for each in meals)


async def _hold_workout(
    work: UnitOfWork, owner: User, chosen: WorkoutTime | None
) -> DayWorkout | None:
    """Like `_hold_meals`."""
    if chosen is None:
        return None
    held = await work.workouts.hold([chosen["workout_id"]])
    if not held or held[0].owner_id != owner.id:
        raise InvalidInputError("The workout does not exist, or belongs to someone else.")
    return DayWorkout(chosen["time"], held[0])


def _check_owner(diet_day: DietDay, user: User) -> None:
    if diet_day.owner_id != user.id:
        raise ForbiddenError("This day belongs to someone else.")
