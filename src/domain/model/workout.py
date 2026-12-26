"""A program of exercises to follow again and again. It says nothing of what was really lifted."""

from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import TypedDict
from uuid import UUID

from src.domain.exceptions import EmptyWorkoutError, InvalidInputError, InvalidTaskError
from src.domain.model.quantity import MAX_QUANTITY, is_storable
from src.domain.model.text import clean_name, clean_required, clean_text

MAX_TASKS = 50
MAX_EXERCISES = 20
# Or rounds, which are the sets of a group.
MAX_SETS = 50
MAX_REPS = 1000
MAX_REST_SECONDS = 60 * 60


class TrainingMethod(StrEnum):
    """How a task is done, which decides what it is made of."""

    CLASSIC = "classic"
    # One heavy set, then lighter ones: the back-off sets.
    TOP_SET = "top_set"
    # The weight should go down at each set. The front end warns when it does not.
    DROP_SET = "drop_set"
    # Both work in the same way: for the same muscle, or for opposite ones.
    BI_SET = "bi_set"
    SUPERSET = "superset"
    CIRCUIT = "circuit"

    @property
    def is_group(self) -> bool:
        """Whether several exercises follow each other without rest, once at each round."""
        return self in (TrainingMethod.BI_SET, TrainingMethod.SUPERSET, TrainingMethod.CIRCUIT)


# The least and the most exercises, then sets of each exercise.
_MADE_OF = {
    TrainingMethod.CLASSIC: ((1, 1), (1, MAX_SETS)),
    TrainingMethod.TOP_SET: ((1, 1), (2, MAX_SETS)),
    TrainingMethod.DROP_SET: ((1, 1), (2, MAX_SETS)),
    TrainingMethod.BI_SET: ((2, 2), (1, 1)),
    TrainingMethod.SUPERSET: ((2, 2), (1, 1)),
    TrainingMethod.CIRCUIT: ((2, MAX_EXERCISES), (1, 1)),
}


@dataclass(frozen=True)
class ExerciseSet:
    reps: int
    # None at bodyweight.
    weight_kg: Decimal | None = None
    # After this set. Never in a group, where the rest comes after the round.
    rest_seconds: int | None = None

    def check(self) -> None:
        _check_range("number of repetitions", self.reps, 1, MAX_REPS)
        if self.weight_kg is not None and not is_storable(self.weight_kg):
            raise InvalidInputError(
                f"A weight must be more than 0 and at most {MAX_QUANTITY}, with 3 decimals at most."
            )
        if self.rest_seconds is not None:
            _check_range("rest, in seconds,", self.rest_seconds, 0, MAX_REST_SECONDS)


@dataclass(frozen=True)
class Exercise:
    name: str
    sets: tuple[ExerciseSet, ...]

    def cleaned(self) -> Exercise:
        for each in self.sets:
            each.check()
        return replace(self, name=clean_required("name of an exercise", self.name, 100))


@dataclass(frozen=True)
class WorkoutTask:
    method: TrainingMethod
    # In the order to follow. With `TOP_SET`, the top set is the first one.
    exercises: tuple[Exercise, ...]
    # Both for a group only.
    rounds: int | None = None
    rest_seconds: int | None = None

    def cleaned(self) -> WorkoutTask:
        """Ready to be saved: tidies the names and checks what the method is made of."""
        exercises, sets = _MADE_OF[self.method]
        _check_range("number of exercises", len(self.exercises), *exercises)
        for exercise in self.exercises:
            _check_range("number of sets of each exercise", len(exercise.sets), *sets)
        if self.method.is_group:
            _check_range("number of rounds", self.rounds, 1, MAX_SETS)
            _check_range("rest, in seconds,", self.rest_seconds, 0, MAX_REST_SECONDS)
            if any(each.rest_seconds is not None for ex in self.exercises for each in ex.sets):
                raise InvalidInputError("The rest comes after the round, not after an exercise.")
        elif self.rounds is not None or self.rest_seconds is not None:
            raise InvalidInputError("The rest comes after each set, and there are no rounds.")
        return replace(
            self,
            exercises=tuple(each.cleaned() for each in self.exercises),
        )


class WorkoutChanges(TypedDict, total=False):
    """What the owner edits. A missing field stays as it is, and `None` clears it.

    The tasks replace the former ones.
    """

    name: str
    description: str | None
    tasks: tuple[WorkoutTask, ...]


@dataclass(frozen=True)
class Workout:
    id: UUID
    owner_id: UUID
    name: str
    # In the order chosen by the owner.
    tasks: tuple[WorkoutTask, ...]
    created_at: datetime
    updated_at: datetime
    description: str | None = None

    def cleaned(self) -> Workout:
        """Ready to be saved: tidies the texts and checks the rules."""
        if not self.tasks:
            raise EmptyWorkoutError
        if len(self.tasks) > MAX_TASKS:
            raise InvalidInputError(f"A workout holds at most {MAX_TASKS} tasks.")
        return replace(
            self,
            name=clean_name(self.name),
            description=clean_text("description", self.description, 2000),
            tasks=tuple(_cleaned(number, task) for number, task in enumerate(self.tasks, start=1)),
        )


def _cleaned(number: int, task: WorkoutTask) -> WorkoutTask:
    try:
        return task.cleaned()
    except InvalidInputError as error:
        raise InvalidTaskError(number, error.message) from None


def _check_range(name: str, value: int | None, least: int, most: int) -> None:
    if value is None or not least <= value <= most:
        allowed = f"{least}" if least == most else f"from {least} to {most}"
        raise InvalidInputError(f"The {name} must be {allowed}.")
