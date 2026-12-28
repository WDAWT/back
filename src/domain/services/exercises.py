"""The exercises of each member. The list is private: the others only see the workouts."""

from collections.abc import Callable, Collection, Sequence
from dataclasses import replace
from datetime import datetime
from typing import Unpack
from uuid import UUID, uuid4

from src.domain.exceptions import (
    ExerciseExistsError,
    ExerciseInUseError,
    InvalidInputError,
    NotFoundError,
)
from src.domain.model.exercise import (
    Exercise,
    ExerciseChanges,
    ExerciseSummary,
    Muscle,
    clean_exercise_name,
)
from src.domain.model.user import User
from src.domain.model.workout import PlannedExercise, WorkoutTask
from src.domain.ports.clock import Clock
from src.domain.ports.unit_of_work import UnitOfWork


class ExerciseService:
    """Every change locks the owner first, like those of the workouts. Nothing can then use an
    exercise while it is renamed, merged or deleted, and what is read after this lock stays true.
    """

    def __init__(self, unit_of_work: Callable[[], UnitOfWork], clock: Clock) -> None:
        self._unit_of_work = unit_of_work
        self._clock = clock

    async def of_user(self, user: User) -> list[ExerciseSummary]:
        """In alphabetical order, with what they did of each."""
        async with self._unit_of_work() as work:
            await work.snapshot()
            return await work.exercises.summaries(user.id)

    async def create(self, owner: User, *, name: str, muscle: Muscle | None = None) -> Exercise:
        """One that left the list comes back, with its history."""
        name, now = clean_exercise_name(name), self._clock.now()
        async with self._unit_of_work() as work:
            await work.users.lock(owner.id)
            former = (await work.exercises.named(owner.id, [name])).get(name)
            if former is not None:
                if not former.hidden:
                    raise ExerciseExistsError
                exercise = replace(
                    await work.exercises.lock(former.id),
                    name=name,
                    muscle=muscle or former.muscle,
                    hidden=False,
                    updated_at=now,
                )
                await work.exercises.update(exercise)
            else:
                exercise = _new(owner.id, name, muscle, now)
                await work.exercises.add(exercise)
            await work.commit()
        return exercise

    async def update(
        self, user: User, exercise_id: UUID, **changes: Unpack[ExerciseChanges]
    ) -> Exercise:
        """A new name shows everywhere, the workouts already validated included."""
        async with self._unit_of_work() as work:
            exercise = await _lock_own(work, user, exercise_id)
            updated = replace(exercise, **changes, updated_at=self._clock.now()).cleaned()
            await work.exercises.update(updated)
            await work.commit()
        return updated

    async def set_muscles(self, user: User, muscles: Sequence[tuple[UUID, Muscle]]) -> None:
        """Of several exercises, all at once or not at all."""
        chosen = dict(muscles)
        if len(chosen) != len(muscles):
            raise InvalidInputError("Send each exercise once.")
        async with self._unit_of_work() as work:
            await work.users.lock(user.id)
            own = {each.id: each for each in await work.exercises.lock_all(user.id)}
            if not own.keys() >= chosen.keys():
                raise InvalidInputError("An exercise does not exist, or belongs to someone else.")
            now = self._clock.now()
            for exercise_id, muscle in chosen.items():
                await work.exercises.update(
                    replace(own[exercise_id], muscle=muscle, updated_at=now)
                )
            await work.commit()

    async def merge(self, user: User, exercise_id: UUID, name: str) -> Exercise:
        """Into the exercise that has this name, which keeps its own spelling and its own muscle."""
        async with self._unit_of_work() as work:
            merged = await _lock_own(work, user, exercise_id)
            name = clean_exercise_name(name)
            kept = (await work.exercises.named(user.id, [name])).get(name)
            if kept is None or kept.id == merged.id:
                raise InvalidInputError("You have no other exercise with this name.")
            kept = replace(
                await work.exercises.lock(kept.id),
                muscle=kept.muscle or merged.muscle,
                hidden=kept.hidden and merged.hidden,
                updated_at=self._clock.now(),
            )
            await work.exercises.update(kept)
            await work.exercises.replace(merged.id, by=kept.id)
            for chart in await work.charts.lock_all(user.id):
                settings = chart.settings.merging(merged.id, into=kept.id)
                if settings != chart.settings:
                    await work.charts.update(replace(chart, settings=settings))
            await work.exercises.delete(merged.id)
            await work.commit()
        return kept

    async def delete(self, user: User, exercise_id: UUID) -> None:
        """One that was already done only leaves the list: its history stays."""
        async with self._unit_of_work() as work:
            exercise = await _lock_own(work, user, exercise_id)
            if await work.exercises.is_planned(exercise_id):
                raise ExerciseInUseError
            if await work.exercises.was_done(exercise_id):
                await work.exercises.update(
                    replace(exercise, hidden=True, updated_at=self._clock.now())
                )
            else:
                await work.exercises.delete(exercise_id)
            await work.commit()


async def with_own_exercises(
    work: UnitOfWork, owner_id: UUID, tasks: tuple[WorkoutTask, ...], now: datetime
) -> tuple[WorkoutTask, ...]:
    """The same tasks, with the exercises that their owner has or that they are given here.

    Only once the owner is locked: two workouts saved together would create the same one twice.
    """
    planned = [exercise for task in tasks for exercise in task.exercises]
    own = dict(await work.exercises.named(owner_id, {each.name for each in planned}))
    for each in planned:
        exercise = own.get(each.name)
        if exercise is None:
            # Perhaps one just created here, in another case. Only the database compares the names:
            # Python would not write all of them the same in lower case.
            exercise = (await work.exercises.named(owner_id, [each.name])).get(each.name)
        if exercise is None:
            exercise = _new(owner_id, each.name, each.muscle, now)
            await work.exercises.add(exercise)
        elif exercise.hidden or (exercise.muscle is None and each.muscle is not None):
            exercise = replace(
                await work.exercises.lock(exercise.id),
                muscle=exercise.muscle or each.muscle,
                # Used again, so it comes back in the list.
                hidden=False,
                updated_at=now,
            )
            await work.exercises.update(exercise)
            own |= {name: exercise for name, same in own.items() if same.id == exercise.id}
        own[each.name] = exercise

    def owned(each: PlannedExercise) -> PlannedExercise:
        exercise = own[each.name]
        return replace(each, name=exercise.name, muscle=exercise.muscle, exercise_id=exercise.id)

    return tuple(replace(task, exercises=tuple(map(owned, task.exercises))) for task in tasks)


async def hold_own_exercises(
    work: UnitOfWork, user: User, exercise_ids: Collection[UUID]
) -> dict[UUID, Exercise]:
    """Those that left the list are accepted: a workout done long ago can be corrected."""
    asked = set(exercise_ids)
    held = await work.exercises.hold_own(user.id, asked)
    found = {exercise.id: exercise for exercise in held}
    if len(found) != len(asked):
        raise InvalidInputError("An exercise does not exist, or belongs to someone else.")
    return found


def _new(owner_id: UUID, name: str, muscle: Muscle | None, now: datetime) -> Exercise:
    return Exercise(
        id=uuid4(), owner_id=owner_id, name=name, muscle=muscle, created_at=now, updated_at=now
    )


async def _lock_own(work: UnitOfWork, user: User, exercise_id: UUID) -> Exercise:
    """The answer is the same for the exercise of someone else: the list is private."""
    await work.users.lock(user.id)
    # Before locking anything that belongs to someone else.
    exercise = await work.exercises.get(exercise_id)
    if exercise is None or exercise.owner_id != user.id:
        raise NotFoundError("Exercise not found")
    return await work.exercises.lock(exercise_id)
