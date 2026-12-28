"""What was really done on a day. The program of `workout` says what to do, and never changes it."""

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import TypedDict
from uuid import UUID

from src.domain.exceptions import (
    EmptyWorkoutLogError,
    FutureWorkoutError,
    InvalidInputError,
    InvalidTaskError,
)
from src.domain.model.exercise import Exercise, LoggedSet, Muscle
from src.domain.model.workout import (
    MADE_OF,
    MAX_SETS,
    MAX_TASKS,
    TrainingMethod,
    check_done,
    check_range,
)

# A year typed with two digits would stretch the charts over twenty centuries.
FIRST_DAY = date(2000, 1, 1)
# Less than any set.
_NOTHING = Decimal(0), 0


class LiftMethod(StrEnum):
    """The training method, where the top set and its back-off sets are two different things.

    100 kg then 80 kg on the same curve would look like a loss of strength.
    """

    TOP_SET = "top_set"
    BACK_OFF = "back_off"
    CLASSIC = "classic"
    DROP_SET = "drop_set"
    BI_SET = "bi_set"
    SUPERSET = "superset"
    CIRCUIT = "circuit"

    @classmethod
    def of(cls, method: TrainingMethod, position: int) -> LiftMethod:
        """Of a set, from its place among those of the exercise. The first one is 1."""
        if method is TrainingMethod.TOP_SET and position > 1:
            return cls.BACK_OFF
        return cls(method)


@dataclass(frozen=True)
class LoggedExercise:
    exercise_id: UUID
    sets: tuple[LoggedSet, ...]
    # What the exercise is called now, which its owner can change at any time. Not saved here.
    name: str = ""
    muscle: Muscle | None = None


@dataclass(frozen=True)
class LoggedTask:
    method: TrainingMethod
    # What was skipped is left out. With `TOP_SET`, the first set is the top set.
    exercises: tuple[LoggedExercise, ...]

    def check(self) -> None:
        """Less than the program is fine: a set can be missed, and so can half of a superset."""
        (_, most), _ = MADE_OF[self.method]
        check_range("number of exercises", len(self.exercises), 1, most)
        for exercise in self.exercises:
            check_range("number of sets of each exercise", len(exercise.sets), 1, MAX_SETS)
            for each in exercise.sets:
                check_done(each.reps, each.weight_kg)


class WorkoutLogChanges(TypedDict, total=False):
    """What the owner corrects. A missing field stays as it is. `tasks` replaces the whole list."""

    done_on: date
    tasks: tuple[LoggedTask, ...]


@dataclass(frozen=True)
class WorkoutLog:
    id: UUID
    owner_id: UUID
    # None once the workout is deleted.
    workout_id: UUID | None
    # That of the workout on that day.
    workout_name: str
    done_on: date
    # In the order of the workout.
    tasks: tuple[LoggedTask, ...]
    created_at: datetime
    updated_at: datetime

    @property
    def exercises(self) -> list[tuple[TrainingMethod, LoggedExercise]]:
        return [(task.method, exercise) for task in self.tasks for exercise in task.exercises]

    def check(self, today: date) -> None:
        if self.done_on > today:
            raise FutureWorkoutError
        if self.done_on < FIRST_DAY:
            raise InvalidInputError(f"The date cannot be before {FIRST_DAY}.")
        if not self.tasks:
            raise EmptyWorkoutLogError
        if len(self.tasks) > MAX_TASKS:
            raise InvalidInputError(f"A workout holds at most {MAX_TASKS} tasks.")
        for number, task in enumerate(self.tasks, start=1):
            try:
                task.check()
            except InvalidInputError as error:
                raise InvalidTaskError(number, error.message) from None

    def naming(self, exercises: Mapping[UUID, Exercise]) -> WorkoutLog:
        """With the name and the muscle that each exercise has now."""

        def named(each: LoggedExercise) -> LoggedExercise:
            exercise = exercises[each.exercise_id]
            return replace(each, name=exercise.name, muscle=exercise.muscle)

        tasks = (replace(each, exercises=tuple(map(named, each.exercises))) for each in self.tasks)
        return replace(self, tasks=tuple(tasks))


@dataclass(frozen=True)
class Performance:
    """What was done of an exercise, once."""

    done_on: date
    method: TrainingMethod
    sets: tuple[LoggedSet, ...]


@dataclass(frozen=True)
class LastTime:
    """The last workout that contained an exercise, before another one or up to a day."""

    # One for each task that contained it. There can be two: heavy, then light.
    performances: tuple[Performance, ...]

    def of_turn(self, number: int) -> Performance:
        """What to compare with, the nth time that a workout contains the exercise. From 0."""
        return self.performances[min(number, len(self.performances) - 1)]


@dataclass(frozen=True)
class Best:
    """The most that was ever done of an exercise with one method."""

    # None when it was always done at bodyweight.
    weight_kg: Decimal | None
    # In one set at bodyweight. None when there was always a weight.
    reps: int | None

    def is_beaten_by(self, each: LoggedSet) -> bool:
        """By a heavier set. Without any weight on either side, by one with more repetitions."""
        if each.weight_kg is not None:
            return self.weight_kg is None or each.weight_kg > self.weight_kg
        return self.weight_kg is None and self.reps is not None and each.reps > self.reps


@dataclass(frozen=True)
class Before:
    """What the owner had already done before a workout. What is missing had never been done."""

    bests: Mapping[tuple[UUID, LiftMethod], Best] = field(default_factory=dict)
    last_times: Mapping[tuple[UUID, TrainingMethod], LastTime] = field(default_factory=dict)


@dataclass(frozen=True)
class Record:
    """A set that beats everything done before with this exercise and this method."""

    exercise_id: UUID
    name: str
    method: LiftMethod
    best: LoggedSet
    # The task, the exercise and the set, from 0.
    place: tuple[int, int, int]


@dataclass(frozen=True)
class ReviewedLog:
    """A validated workout next to what came before. Nothing of this is saved: correcting or
    deleting a workout changes the review of those that follow.
    """

    log: WorkoutLog
    before: Before

    @property
    def set_count(self) -> int:
        return sum(len(exercise.sets) for _, exercise in self.log.exercises)

    @property
    def sets_by_muscle(self) -> list[tuple[Muscle, int]]:
        """From the most worked to the least. Every set counts as one, whatever its weight."""
        return count_by_muscle(
            (exercise.muscle, len(exercise.sets)) for _, exercise in self.log.exercises
        )

    @property
    def records(self) -> list[Record]:
        """In the order of the workout. One for each exercise and method: the best set.

        The first time is not a record: there was nothing to beat.
        """
        done: dict[tuple[UUID, LiftMethod], Record] = {}
        for i, task in enumerate(self.log.tasks):
            for j, exercise in enumerate(task.exercises):
                for k, each in enumerate(exercise.sets):
                    key = exercise.exercise_id, LiftMethod.of(task.method, k + 1)
                    if key not in done or each.rank > done[key].best.rank:
                        done[key] = Record(key[0], exercise.name, key[1], each, (i, j, k))
        beaten = (
            record
            for key, record in done.items()
            if key in self.before.bests and self.before.bests[key].is_beaten_by(record.best)
        )
        return sorted(beaten, key=lambda record: record.place)

    @property
    def improved(self) -> int:
        """How many exercises had a better best set than the last time with the same method."""
        tops: dict[tuple[UUID, TrainingMethod], tuple[Decimal, int]] = {}
        for method, exercise in self.log.exercises:
            key = exercise.exercise_id, method
            tops[key] = max(tops.get(key, _NOTHING), _top(exercise.sets))
        better = {
            exercise_id
            for (exercise_id, method), top in tops.items()
            if (last := self.before.last_times.get((exercise_id, method)))
            and top > max(_top(each.sets) for each in last.performances)
        }
        return len(better)

    @property
    def previous(self) -> list[Performance | None]:
        """For each exercise, in order, the last time with the same method."""
        return last_performances(
            [(exercise.exercise_id, method) for method, exercise in self.log.exercises],
            self.before.last_times,
        )


def last_performances(
    exercises: Iterable[tuple[UUID, TrainingMethod]],
    last_times: Mapping[tuple[UUID, TrainingMethod], LastTime],
) -> list[Performance | None]:
    """For each exercise of a workout, in order. None when it was never done."""
    turns: Counter[tuple[UUID, TrainingMethod]] = Counter()
    found = []
    for key in exercises:
        last = last_times.get(key)
        found.append(None if last is None else last.of_turn(turns[key]))
        turns[key] += 1
    return found


def count_by_muscle(sets: Iterable[tuple[Muscle | None, int]]) -> list[tuple[Muscle, int]]:
    count: Counter[Muscle] = Counter()
    for muscle, number in sets:
        if muscle is not None:
            count[muscle] += number
    order = list(Muscle)
    return sorted(count.items(), key=lambda each: (-each[1], order.index(each[0])))


def _top(sets: tuple[LoggedSet, ...]) -> tuple[Decimal, int]:
    return max(each.rank for each in sets)
