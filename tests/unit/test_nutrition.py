"""What foods and supplements bring, and how it adds up."""

from decimal import Decimal

import pytest

from src.domain.exceptions import InvalidNutritionError
from src.domain.model.nutrition import Nutrition, Totals
from src.domain.model.supplement import DoseUnit, brought_by


def a_nutrition(
    energy: str = "0", carbs: str = "0", protein: str = "0", fat: str = "0", fiber: str | None = "0"
) -> Nutrition:
    return Nutrition(
        energy_kcal=Decimal(energy),
        carbs=Decimal(carbs),
        protein=Decimal(protein),
        fat=Decimal(fat),
        fiber=None if fiber is None else Decimal(fiber),
    )


WHEY = a_nutrition("113", "1.5", "24", "1.2")


@pytest.mark.parametrize(
    "nutrition",
    [
        a_nutrition(),
        a_nutrition(fiber=None),
        a_nutrition("900", "0", "0", "100"),
        a_nutrition("0.001", "0.001", "0.001", "0.001", "0.001"),
        a_nutrition("62.000", "100", "100.0", "100", "100"),
    ],
)
def test_accepted_values(nutrition: Nutrition) -> None:
    nutrition.check(for_100=True)
    nutrition.check(for_100=False)


@pytest.mark.parametrize("value", ["-1", "-0.001", "0.0001", "1.2345", "1e-999999"])
@pytest.mark.parametrize("field", ["energy", "carbs", "protein", "fat", "fiber"])
@pytest.mark.parametrize("for_100", [True, False])
def test_a_value_is_never_negative_and_has_3_decimals_at_most(
    field: str, value: str, for_100: bool
) -> None:
    with pytest.raises(InvalidNutritionError, match=f"The {field} must"):
        a_nutrition(**{field: value}).check(for_100=for_100)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("energy", "900.001"),
        *((field, "100.001") for field in ("carbs", "protein", "fat", "fiber")),
    ],
)
def test_100_g_cannot_bring_more_than_pure_fat(field: str, value: str) -> None:
    too_much = a_nutrition(**{field: value})

    with pytest.raises(InvalidNutritionError, match=f"The {field} must be from 0 to"):
        too_much.check(for_100=True)
    # One scoop can weigh more than 100 g.
    too_much.check(for_100=False)


@pytest.mark.parametrize("value", ["10000000", "1e999999"])
def test_a_value_fits_in_its_column(value: str) -> None:
    with pytest.raises(InvalidNutritionError):
        a_nutrition(value).check(for_100=False)


@pytest.mark.parametrize("unit", DoseUnit)
def test_a_supplement_counts_for_each_unit_or_for_100_when_it_is_measured(unit: DoseUnit) -> None:
    brought = brought_by(WHEY, unit, Decimal(30))

    measured = unit in ("gram", "milliliter")
    assert brought.protein == (Decimal("7.2") if measured else Decimal(720))


def test_totals_are_exact() -> None:
    third = a_nutrition("0.1", "0.2", "0.3", "0.001", "33.333")

    total = Totals.of([third.times(Decimal("0.001"))] * 3)

    assert total == Totals(
        energy_kcal=Decimal("0.0003"),
        carbs=Decimal("0.0006"),
        protein=Decimal("0.0009"),
        fat=Decimal("0.000003"),
        fiber=Decimal("0.099999"),
    )


def test_an_unknown_fiber_counts_for_nothing_but_is_not_forgotten() -> None:
    known, unknown = a_nutrition(fiber="2"), a_nutrition(fiber=None)

    assert not Totals.of([known]).has_unknown_fiber
    partial = Totals.of([known, unknown.times(Decimal(3)), known])
    assert partial.fiber == 4
    assert partial.has_unknown_fiber
    assert (partial + Totals.of([known])).has_unknown_fiber
    assert (Totals.of([known]) + partial).has_unknown_fiber


def test_nothing_brings_nothing() -> None:
    assert Totals.of([]) == Totals()
