"""What a member trains with. An exercise belongs to them, not to the workouts it is in."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import TypedDict
from uuid import UUID

from src.domain.model.text import clean_required


class Muscle(StrEnum):
    """In the order to show them."""

    CHEST = "chest"
    BACK = "back"
    SHOULDERS = "shoulders"
    TRAPS = "traps"
    BICEPS = "biceps"
    TRICEPS = "triceps"
    FOREARMS = "forearms"
    ABS = "abs"
    QUADS = "quads"
    HAMSTRINGS = "hamstrings"
    GLUTES = "glutes"
    CALVES = "calves"
    OTHER = "other"


class ExerciseChanges(TypedDict, total=False):
    """What the owner edits. A missing field stays as it is, and `None` clears it."""

    name: str
    muscle: Muscle | None


@dataclass(frozen=True)
class Exercise:
    id: UUID
    owner_id: UUID
    # A member has one exercise with this name in their list, whatever its case. Those that left the
    # list can have it too, each with its own muscle and its own history.
    name: str
    created_at: datetime
    updated_at: datetime
    # The main one, which its sets count for. None until its owner says it.
    muscle: Muscle | None = None
    # Removed from the list of its owner, who still has its history.
    hidden: bool = False

    def cleaned(self) -> Exercise:
        """Ready to be saved."""
        return replace(self, name=clean_exercise_name(self.name))


@dataclass(frozen=True)
class LoggedSet:
    """What was really done, once."""

    reps: int
    # None at bodyweight.
    weight_kg: Decimal | None = None

    @property
    def rank(self) -> tuple[Decimal, int]:
        """The heaviest set is the best one, then the one with the most repetitions."""
        return self.weight_kg or Decimal(0), self.reps


@dataclass(frozen=True)
class ExerciseSummary:
    """An exercise in the list of its owner, with what they did of it."""

    exercise: Exercise
    # The names of the workouts it is in, from the first created to the last.
    workouts: tuple[str, ...]
    # In how many validated workouts.
    times_done: int = 0
    last_done_on: date | None = None
    # Of all the methods.
    best: LoggedSet | None = None


def same_exercise(named: Sequence[Exercise], muscle: Muscle | None) -> Exercise | None:
    """Of those that have a name, as `ExerciseRepository.named` sorts them, the one that its owner
    means with this muscle. `None` when they did not say it.

    It is the one in their list. Without it, it is one that left the list, unless it works another
    muscle: this is then another exercise, and what was done stays with the former one.
    """
    if named and (muscle is None or not named[0].hidden):
        return named[0]
    return next(
        (each for wanted in (muscle, None) for each in named if each.muscle is wanted), None
    )


def clean_exercise_name(name: str) -> str:
    return clean_required("name of an exercise", name, 100)
