"""A day of meals, each at its time. It is a model to follow again and again, without a date."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, time
from typing import TypedDict
from uuid import UUID

from src.domain.exceptions import EmptyDayError, InvalidInputError, RepeatedMealError
from src.domain.model.meal import Meal
from src.domain.model.nutrition import Totals
from src.domain.model.text import clean_name, clean_text

MAX_MEALS = 100


class MealTime(TypedDict):
    """What the owner sends to put a meal in a day."""

    time: time
    meal_id: UUID


class DietDayChanges(TypedDict, total=False):
    """What the owner edits. A missing field stays as it is, and `None` clears it.

    The list of the meals replaces the former one.
    """

    name: str
    description: str | None
    meals: list[MealTime]


@dataclass(frozen=True)
class DayMeal:
    # In hours and minutes, wherever the reader is.
    time: time
    meal: Meal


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


def in_order(meals: Sequence[DayMeal]) -> tuple[DayMeal, ...]:
    """The first created comes first when two meals have the same time."""
    return tuple(
        sorted(meals, key=lambda each: (each.time, each.meal.created_at, each.meal.id.bytes))
    )


def check_meals(meals: Sequence[MealTime]) -> None:
    """The rules on what a day is made of, checked when it is written.

    A day that exists can have lost everything: its meals can be deleted.
    """
    if not meals:
        raise EmptyDayError
    if len(meals) > MAX_MEALS:
        raise InvalidInputError(f"A day holds at most {MAX_MEALS} meals.")
    if len({(each["time"], each["meal_id"]) for each in meals}) < len(meals):
        raise RepeatedMealError
