"""The workouts of each user, open to everyone and edited by their owner."""

from collections.abc import Callable
from dataclasses import replace
from typing import Unpack
from uuid import UUID, uuid4

from src.domain.exceptions import ForbiddenError, NotFoundError
from src.domain.model.user import Role, User
from src.domain.model.workout import Workout, WorkoutChanges, WorkoutTask
from src.domain.ports.clock import Clock
from src.domain.ports.unit_of_work import UnitOfWork
from src.domain.services.exercises import with_own_exercises


class WorkoutService:
    """A workout is read in one snapshot: its tasks can be replaced at the same moment."""

    def __init__(self, unit_of_work: Callable[[], UnitOfWork], clock: Clock) -> None:
        self._unit_of_work = unit_of_work
        self._clock = clock

    async def of_user(self, user_id: UUID) -> list[Workout]:
        async with self._unit_of_work() as work:
            await work.snapshot()
            if await work.users.get(user_id) is None:
                raise NotFoundError("User not found")
            return await work.workouts.of_owner(user_id)

    async def get(self, workout_id: UUID) -> Workout:
        async with self._unit_of_work() as work:
            await work.snapshot()
            workout = await work.workouts.get(workout_id)
        if workout is None:
            raise NotFoundError("Workout not found")
        return workout

    async def create(
        self,
        owner: User,
        *,
        name: str,
        tasks: tuple[WorkoutTask, ...],
        description: str | None = None,
    ) -> Workout:
        now = self._clock.now()
        workout = Workout(
            id=uuid4(),
            owner_id=owner.id,
            name=name,
            description=description,
            tasks=tasks,
            created_at=now,
            updated_at=now,
        ).cleaned()
        async with self._unit_of_work() as work:
            # Stops here if the account has been deleted since the request started.
            await work.users.lock(owner.id)
            tasks = await with_own_exercises(work, owner.id, workout.tasks, now)
            workout = replace(workout, tasks=tasks)
            await work.workouts.add(workout)
            await work.commit()
        return workout

    async def update(
        self, user: User, workout_id: UUID, **changes: Unpack[WorkoutChanges]
    ) -> Workout:
        # Before locking anything that belongs to someone else.
        _check_owner(await self.get(workout_id), user)
        async with self._unit_of_work() as work:
            # The owner first, like everything that a day contains.
            await work.users.lock(user.id)
            workout = await work.workouts.lock(workout_id)
            now = self._clock.now()
            updated = replace(workout, **changes, updated_at=now).cleaned()
            if "tasks" in changes:
                tasks = await with_own_exercises(work, user.id, updated.tasks, now)
                updated = replace(updated, tasks=tasks)
            await work.workouts.update(updated)
            await work.commit()
        return updated

    async def delete(self, user: User, workout_id: UUID) -> None:
        workout = await self.get(workout_id)
        if Role.ADMIN not in user.roles:
            _check_owner(workout, user)
        async with self._unit_of_work() as work:
            await work.users.lock(workout.owner_id)
            await work.workouts.lock(workout_id)
            await work.workouts.delete(workout_id)
            await work.commit()


def _check_owner(workout: Workout, user: User) -> None:
    if workout.owner_id != user.id:
        raise ForbiddenError("This workout belongs to someone else.")
