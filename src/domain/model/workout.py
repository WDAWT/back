"""A program of exercises to follow again and again. What was really lifted is in `workout_log`."""

from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import TypedDict
from uuid import UUID

from src.domain.exceptions import EmptyWorkoutError, InvalidInputError, InvalidTaskError
from src.domain.model.exercise import Muscle, clean_exercise_name
from src.domain.model.quantity import MAX_QUANTITY, is_storable
from src.domain.model.text import clean_name, clean_text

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
MADE_OF = {
    TrainingMethod.CLASSIC: ((1, 1), (1, MAX_SETS)),
    TrainingMethod.TOP_SET: ((1, 1), (2, MAX_SETS)),
    TrainingMethod.DROP_SET: ((1, 1), (2, MAX_SETS)),
    TrainingMethod.BI_SET: ((2, 2), (1, 1)),
    TrainingMethod.SUPERSET: ((2, 2), (1, 1)),
    TrainingMethod.CIRCUIT: ((2, MAX_EXERCISES), (1, 1)),
}


@dataclass(frozen=True)
class PlannedSet:
    # Or the least of them, with `reps_max`.
    reps: int
    # None at bodyweight.
    weight_kg: Decimal | None = None
    # After this set. Never in a group, where the rest comes after the round.
    rest_seconds: int | None = None
    # For a range, such as 8-12.
    reps_max: int | None = None

    def check(self) -> None:
        check_done(self.reps, self.weight_kg)
        if self.reps_max is not None and not self.reps < self.reps_max <= MAX_REPS:
            raise InvalidInputError(
                f"A range of repetitions goes up, to {MAX_REPS} at most: 8-12, not 12-8."
            )
        if self.rest_seconds is not None:
            check_range("rest, in seconds,", self.rest_seconds, 0, MAX_REST_SECONDS)


@dataclass(frozen=True)
class PlannedExercise:
    """An exercise of the owner, found by its name or created with it when the workout is saved."""

    name: str
    sets: tuple[PlannedSet, ...]
    # What the exercise has. Before saving, the muscle to give it if it has none.
    muscle: Muscle | None = None
    # None before saving.
    exercise_id: UUID | None = None

    def cleaned(self) -> PlannedExercise:
        for each in self.sets:
            each.check()
        return replace(self, name=clean_exercise_name(self.name))


@dataclass(frozen=True)
class WorkoutTask:
    method: TrainingMethod
    # In the order to follow. With `TOP_SET`, the top set is the first one.
    exercises: tuple[PlannedExercise, ...]
    # Both for a group only.
    rounds: int | None = None
    rest_seconds: int | None = None

    def cleaned(self) -> WorkoutTask:
        """Ready to be saved: tidies the names and checks what the method is made of."""
        exercises, sets = MADE_OF[self.method]
        check_range("number of exercises", len(self.exercises), *exercises)
        for exercise in self.exercises:
            check_range("number of sets of each exercise", len(exercise.sets), *sets)
        if self.method.is_group:
            check_range("number of rounds", self.rounds, 1, MAX_SETS)
            check_range("rest, in seconds,", self.rest_seconds, 0, MAX_REST_SECONDS)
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


def check_done(reps: int, weight_kg: Decimal | None) -> None:
    """The rules of a set, planned or done."""
    check_range("number of repetitions", reps, 1, MAX_REPS)
    if weight_kg is not None and not is_storable(weight_kg):
        raise InvalidInputError(
            f"A weight must be more than 0 and at most {MAX_QUANTITY}, with 3 decimals at most."
        )


def check_range(name: str, value: int | None, least: int, most: int) -> None:
    if value is None or not least <= value <= most:
        allowed = f"{least}" if least == most else f"from {least} to {most}"
        raise InvalidInputError(f"The {name} must be {allowed}.")
