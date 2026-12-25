"""What foods and supplements bring, and how it adds up.

The rules and an example are in docs/database.md, under "Nutrition".
"""

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from src.domain.exceptions import InvalidNutritionError
from src.domain.model.quantity import MAX_QUANTITY, is_storable

HUNDRED = Decimal(100)
# Pure fat, the richest food, has 900 kcal for 100 g.
MAX_ENERGY = Decimal(900)


@dataclass(frozen=True)
class Nutrition:
    """For 100 g or 100 ml, or for one unit of a supplement that is counted in units."""

    energy_kcal: Decimal
    # In grams, like the next ones.
    carbs: Decimal
    protein: Decimal
    fat: Decimal
    # Labels do not always give it.
    fiber: Decimal | None = None

    def check(self, *, for_100: bool) -> None:
        """The rules to respect before saving it. 100 g cannot hold more than 100 g of something."""
        max_energy, max_grams = (MAX_ENERGY, HUNDRED) if for_100 else (MAX_QUANTITY, MAX_QUANTITY)
        _check("energy", self.energy_kcal, max_energy)
        _check("carbs", self.carbs, max_grams)
        _check("protein", self.protein, max_grams)
        _check("fat", self.fat, max_grams)
        if self.fiber is not None:
            _check("fiber", self.fiber, max_grams)

    def times(self, factor: Decimal) -> Nutrition:
        return Nutrition(
            energy_kcal=self.energy_kcal * factor,
            carbs=self.carbs * factor,
            protein=self.protein * factor,
            fat=self.fat * factor,
            fiber=None if self.fiber is None else self.fiber * factor,
        )


@dataclass(frozen=True)
class Totals:
    """Exact: only what shows them rounds them."""

    energy_kcal: Decimal = Decimal(0)
    carbs: Decimal = Decimal(0)
    protein: Decimal = Decimal(0)
    fat: Decimal = Decimal(0)
    # At least this much when `has_unknown_fiber` is true.
    fiber: Decimal = Decimal(0)
    has_unknown_fiber: bool = False

    def __add__(self, other: Totals) -> Totals:
        return Totals(
            energy_kcal=self.energy_kcal + other.energy_kcal,
            carbs=self.carbs + other.carbs,
            protein=self.protein + other.protein,
            fat=self.fat + other.fat,
            fiber=self.fiber + other.fiber,
            has_unknown_fiber=self.has_unknown_fiber or other.has_unknown_fiber,
        )

    @staticmethod
    def of(parts: Iterable[Nutrition]) -> Totals:
        return sum(
            (
                Totals(
                    energy_kcal=part.energy_kcal,
                    carbs=part.carbs,
                    protein=part.protein,
                    fat=part.fat,
                    fiber=part.fiber or Decimal(0),
                    has_unknown_fiber=part.fiber is None,
                )
                for part in parts
            ),
            start=Totals(),
        )


def _check(field: str, value: Decimal, maximum: Decimal) -> None:
    if value != 0 and not (is_storable(value) and value <= maximum):
        raise InvalidNutritionError(
            f"The {field} must be from 0 to {maximum}, with 3 decimals at most."
        )
