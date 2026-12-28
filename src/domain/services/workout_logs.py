"""The workouts that members validate: what they really lifted, and on which day."""

from collections.abc import Callable, Iterable
from dataclasses import replace
from datetime import date
from typing import Unpack
from uuid import UUID, uuid4

from src.domain.exceptions import ForbiddenError, NotFoundError
from src.domain.model.exercise import Exercise
from src.domain.model.page import Page
from src.domain.model.user import User
from src.domain.model.workout import Workout
from src.domain.model.workout_log import (
    LoggedTask,
    Performance,
    ReviewedLog,
    WorkoutLog,
    WorkoutLogChanges,
    last_performances,
)
from src.domain.ports.clock import Clock
from src.domain.ports.unit_of_work import UnitOfWork
from src.domain.services.exercises import hold_own_exercises


class WorkoutLogService:
    """Only for the member who did them. No role gives a right here: the validated workout of
    someone else gives the same answer as one that does not exist.
    """

    def __init__(self, unit_of_work: Callable[[], UnitOfWork], clock: Clock) -> None:
        self._unit_of_work = unit_of_work
        self._clock = clock

    async def page(
        self,
        user: User,
        limit: int,
        offset: int,
        *,
        workout_id: UUID | None = None,
        workout_name: str | None = None,
    ) -> tuple[Page[ReviewedLog], list[str]]:
        """From the newest to the oldest, with the names of all the workouts to choose from."""
        async with self._unit_of_work() as work:
            await work.snapshot()
            page = await work.workout_logs.page(
                user.id, limit, offset, workout_id=workout_id, workout_name=workout_name
            )
            before = await work.workout_logs.before(page.items)
            names = await work.workout_logs.workout_names(user.id)
        return Page([ReviewedLog(log, before[log.id]) for log in page.items], page.total), names

    async def get(self, user: User, log_id: UUID) -> ReviewedLog:
        async with self._unit_of_work() as work:
            await work.snapshot()
            return await _review(work, await _own_log(work, user, log_id))

    async def last_performances(
        self, user: User, workout_id: UUID, until: date | None = None
    ) -> tuple[Workout, list[Performance | None]]:
        """What to start from when validating a workout: for each of its exercises, the last time up
        to this day, or up to today. With the same method if possible, or with any other.
        """
        async with self._unit_of_work() as work:
            await work.snapshot()
            workout = await _own_workout(work, user, workout_id)
            planned = [
                (exercise.exercise_id, task.method)
                for task in workout.tasks
                for exercise in task.exercises
                if exercise.exercise_id is not None
            ]
            last_times = await work.workout_logs.last_times(
                set(planned), until or self._clock.today()
            )
        return workout, last_performances(planned, last_times)

    async def last_performances_before(
        self, user: User, log_id: UUID, until: date | None = None
    ) -> tuple[WorkoutLog, list[Performance | None]]:
        """The same when correcting a validated workout, for each of its exercises: as it is, or as
        if it had been done on this day.
        """
        async with self._unit_of_work() as work:
            await work.snapshot()
            log = await _own_log(work, user, log_id)
            done = [(exercise.exercise_id, method) for method, exercise in log.exercises]
            last_times = await work.workout_logs.last_times(
                set(done), until or log.done_on, before=log
            )
        return log, last_performances(done, last_times)

    async def create(
        self, user: User, workout_id: UUID, *, done_on: date, tasks: tuple[LoggedTask, ...]
    ) -> ReviewedLog:
        """The workout itself does not change, whatever was lifted."""
        now = self._clock.now()
        async with self._unit_of_work() as work:
            # Stops here if the account has been deleted since the request started. Neither the
            # workout nor the exercises can change before the end.
            await work.users.lock(user.id)
            workout = await _own_workout(work, user, workout_id)
            log = WorkoutLog(
                id=uuid4(),
                owner_id=user.id,
                workout_id=workout.id,
                workout_name=workout.name,
                done_on=done_on,
                tasks=tasks,
                created_at=now,
                updated_at=now,
            )
            log.check(self._clock.today())
            log = log.naming(await _exercises_of(work, user, tasks))
            await work.workout_logs.add(log)
            reviewed = await _review(work, log)
            await work.commit()
        return reviewed

    async def update(
        self, user: User, log_id: UUID, **changes: Unpack[WorkoutLogChanges]
    ) -> ReviewedLog:
        async with self._unit_of_work() as work:
            log = await _lock_own(work, user, log_id)
            updated = replace(log, **changes, updated_at=self._clock.now())
            updated.check(self._clock.today())
            updated = updated.naming(await _exercises_of(work, user, updated.tasks))
            await work.workout_logs.update(updated)
            reviewed = await _review(work, updated)
            await work.commit()
        return reviewed

    async def delete(self, user: User, log_id: UUID) -> None:
        async with self._unit_of_work() as work:
            await _lock_own(work, user, log_id)
            await work.workout_logs.delete(log_id)
            await work.commit()


async def _review(work: UnitOfWork, log: WorkoutLog) -> ReviewedLog:
    return ReviewedLog(log, (await work.workout_logs.before([log]))[log.id])


async def _exercises_of(
    work: UnitOfWork, user: User, tasks: Iterable[LoggedTask]
) -> dict[UUID, Exercise]:
    asked = {exercise.exercise_id for task in tasks for exercise in task.exercises}
    return await hold_own_exercises(work, user, asked)


async def _lock_own(work: UnitOfWork, user: User, log_id: UUID) -> WorkoutLog:
    # The owner first, like every use case that changes an exercise.
    await work.users.lock(user.id)
    # Before locking anything that belongs to someone else.
    await _own_log(work, user, log_id)
    return await work.workout_logs.lock(log_id)


async def _own_log(work: UnitOfWork, user: User, log_id: UUID) -> WorkoutLog:
    log = await work.workout_logs.get(log_id)
    if log is None or log.owner_id != user.id:
        raise NotFoundError("Validated workout not found")
    return log


async def _own_workout(work: UnitOfWork, user: User, workout_id: UUID) -> Workout:
    workout = await work.workouts.get(workout_id)
    if workout is None:
        raise NotFoundError("Workout not found")
    if workout.owner_id != user.id:
        raise ForbiddenError("This workout belongs to someone else.")
    return workout
