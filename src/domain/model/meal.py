"""What someone eats and takes together, and what it brings."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from typing import NotRequired, TypedDict
from uuid import UUID

from src.domain.exceptions import EmptyMealError, InvalidInputError
from src.domain.model.food import Food
from src.domain.model.nutrition import Nutrition, Totals
from src.domain.model.quantity import check_quantity
from src.domain.model.supplement import DoseUnit, Supplement, brought_by
from src.domain.model.text import clean_name, clean_text

MAX_ITEMS = 100


class FoodAmount(TypedDict):
    """What the owner sends to put a food in a meal."""

    food_id: UUID
    quantity: Decimal
    pieces: NotRequired[Decimal | None]


class SupplementAmount(TypedDict):
    supplement_id: UUID
    quantity: Decimal


class MealChanges(TypedDict, total=False):
    """What the owner edits. A missing field stays as it is, and `None` clears it.

    Each list replaces the former one.
    """

    name: str
    description: str | None
    foods: list[FoodAmount]
    supplements: list[SupplementAmount]


@dataclass(frozen=True)
class MealFood:
    food: Food
    # In the unit of the food, even when it was counted: this is what brings something.
    quantity: Decimal
    # How many of them make this quantity, such as 3 eggs. None when it was weighed.
    pieces: Decimal | None = None

    @property
    def nutrition(self) -> Nutrition:
        return self.food.brings(self.quantity)


@dataclass(frozen=True)
class MealSupplement:
    """Everyone reads a meal: it holds nothing of the doses, the purchases or the stock."""

    supplement_id: UUID
    name: str
    image_key: str | None
    default_image: str | None
    dose_unit: DoseUnit
    # Of the supplement itself, not of this quantity.
    unit_nutrition: Nutrition | None
    # In the unit of the supplement.
    quantity: Decimal

    @staticmethod
    def of(supplement: Supplement, quantity: Decimal) -> MealSupplement:
        return MealSupplement(
            supplement_id=supplement.id,
            name=supplement.name,
            image_key=supplement.image_key,
            default_image=supplement.default_image,
            dose_unit=supplement.dose_unit,
            unit_nutrition=supplement.nutrition,
            quantity=quantity,
        )

    @property
    def nutrition(self) -> Nutrition | None:
        if self.unit_nutrition is None:
            return None
        return brought_by(self.unit_nutrition, self.dose_unit, self.quantity)


@dataclass(frozen=True)
class Meal:
    id: UUID
    owner_id: UUID
    name: str
    # Both in the order chosen by the owner.
    foods: tuple[MealFood, ...]
    supplements: tuple[MealSupplement, ...]
    created_at: datetime
    updated_at: datetime
    description: str | None = None

    @property
    def totals(self) -> Totals:
        """Supplements without nutrition count for nothing."""
        taken = [each.nutrition for each in self.supplements]
        return Totals.of(
            [
                *(each.nutrition for each in self.foods),
                *(nutrition for nutrition in taken if nutrition is not None),
            ]
        )

    def cleaned(self) -> Meal:
        """Ready to be saved: tidies the texts and checks the rules on them."""
        return replace(
            self,
            name=clean_name(self.name),
            description=clean_text("description", self.description, 2000),
        )


def check_items(foods: Sequence[FoodAmount], supplements: Sequence[SupplementAmount]) -> None:
    """The rules on what a meal is made of, checked when it is written.

    A meal that exists can have lost everything: its foods can be deleted.
    """
    if not foods and not supplements:
        raise EmptyMealError
    if len(foods) + len(supplements) > MAX_ITEMS:
        raise InvalidInputError(f"A meal holds at most {MAX_ITEMS} foods and supplements.")
    if len({each["food_id"] for each in foods}) < len(foods):
        raise InvalidInputError("The same food is there twice: add up its quantities.")
    if len({each["supplement_id"] for each in supplements}) < len(supplements):
        raise InvalidInputError("The same supplement is there twice: add up its quantities.")
    for each in (*foods, *supplements):
        check_quantity(each["quantity"])
    for food in foods:
        pieces = food.get("pieces")
        if pieces is not None:
            check_quantity(pieces, "number of pieces")
