"""A day of meals, of training or of both. It is a model to follow again, without a date."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, time
from enum import StrEnum
from typing import TypedDict
from uuid import UUID

from src.domain.exceptions import (
    EmptyDayError,
    InvalidInputError,
    MissingWorkoutError,
    RepeatedMealError,
)
from src.domain.model.meal import Meal
from src.domain.model.nutrition import Totals
from src.domain.model.text import clean_name, clean_text
from src.domain.model.workout import Workout

MAX_MEALS = 100


class DayKind(StrEnum):
    """What a day is made of. It stays the same when its meals or its workout are deleted."""

    # OFF.
    DIET = "diet"
    # ON.
    DIET_AND_TRAINING = "diet_and_training"
    TRAINING = "training"

    @property
    def has_meals(self) -> bool:
        return self is not DayKind.TRAINING

    @property
    def has_workout(self) -> bool:
        return self is not DayKind.DIET


class MealTime(TypedDict):
    """What the owner sends to put a meal in a day."""

    time: time
    meal_id: UUID


class WorkoutTime(TypedDict):
    time: time
    workout_id: UUID


class DietDayChanges(TypedDict, total=False):
    """What the owner edits. A missing field stays as it is, and `None` clears it.

    The list of the meals replaces the former one.
    """

    name: str
    description: str | None
    kind: DayKind
    meals: list[MealTime]
    workout: WorkoutTime | None


@dataclass(frozen=True)
class DayMeal:
    # In hours and minutes, wherever the reader is.
    time: time
    meal: Meal


@dataclass(frozen=True)
class DayWorkout:
    time: time
    # None once it is deleted: the owner has to choose another one.
    workout: Workout | None


@dataclass(frozen=True)
class DietDay:
    id: UUID
    owner_id: UUID
    name: str
    # Rank among the days of the owner.
    position: int
    # In the order of their times.
    meals: tuple[DayMeal, ...]
    created_at: datetime
    updated_at: datetime
    description: str | None = None
    kind: DayKind = DayKind.DIET
    # None for a diet day, and only then.
    workout: DayWorkout | None = None

    @property
    def totals(self) -> Totals:
        return sum((each.meal.totals for each in self.meals), start=Totals())

    def cleaned(self) -> DietDay:
        """Ready to be saved: sorts the meals, tidies the texts and checks the rules on them."""
        return replace(
            self,
            name=clean_name(self.name),
            description=clean_text("description", self.description, 2000),
            meals=in_order(self.meals),
        )

    def check_meals(self) -> None:
        """Only when the meals or the kind are written.

        A day that exists can have lost everything: its meals can be deleted.
        """
        if not self.kind.has_meals:
            if self.meals:
                raise InvalidInputError("A training day has no meals.")
            return
        if not self.meals:
            raise EmptyDayError
        if len(self.meals) > MAX_MEALS:
            raise InvalidInputError(f"A day holds at most {MAX_MEALS} meals.")
        if len({(each.time, each.meal.id) for each in self.meals}) < len(self.meals):
            raise RepeatedMealError

    def check_workout(self) -> None:
        """Like `check_meals`: the workout can be deleted too."""
        if not self.kind.has_workout:
            if self.workout is not None:
                raise InvalidInputError("A diet day has no workout.")
        elif self.workout is None or self.workout.workout is None:
            raise MissingWorkoutError


def in_order(meals: Sequence[DayMeal]) -> tuple[DayMeal, ...]:
    """The first created comes first when two meals have the same time."""
    return tuple(
        sorted(meals, key=lambda each: (each.time, each.meal.created_at, each.meal.id.bytes))
    )
