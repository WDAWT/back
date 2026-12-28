"""Rules on foods: what is accepted, who finds them and who changes them."""

import csv
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest

from src.domain.exceptions import (
    FoodUnitInUseError,
    ForbiddenError,
    InvalidInputError,
    InvalidNutritionError,
    InvalidQuantityError,
    NotFoundError,
)
from src.domain.model.food import Food, FoodUnit, search_words, searchable
from src.domain.model.nutrition import Nutrition
from src.domain.model.user import User
from src.domain.services.foods import FoodService
from tests.fakes.clock import FakeClock
from tests.fakes.unit_of_work import InMemoryUnitOfWork
from tests.unit.helpers import ADMIN, ALICE, BOB, RICE, a_meal

SKYR = Nutrition(Decimal(62), carbs=Decimal(4), protein=Decimal(11), fat=Decimal("0.2"))
CATALOGUE = Path("migrations/data/ciqual-2025.csv")
WEIGHTS = Path("migrations/data/piece-weights.csv")


@pytest.fixture
def work() -> InMemoryUnitOfWork:
    work = InMemoryUnitOfWork()
    work.saved_users = {user.id: user for user in (ALICE, BOB, ADMIN)}
    work.saved_foods = {RICE.id: RICE}
    return work


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def foods(work: InMemoryUnitOfWork, clock: FakeClock) -> FoodService:
    return FoodService(lambda: work, clock)


async def add_skyr(foods: FoodService, owner: User = ALICE, name: str = "Skyr nature") -> Food:
    return await foods.create(owner, name=name, unit=FoodUnit.GRAM, nutrition=SKYR)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Œuf, à la coque", "oeuf a la coque"),
        ("  CRÈME   brûlée !", "creme brulee"),
        ("Pâtes (al dente)/sauce_tomate", "pates al dente sauce tomate"),
        ("Weißbier & Smørrebrød", "weissbier smørrebrød"),
        ("7Up 33cl", "7up 33cl"),
        ("Кефир", "кефир"),
        ("100 % _\\'", "100"),
        ("...", ""),
    ],
)
def test_the_search_ignores_accents_case_and_punctuation(text: str, expected: str) -> None:
    assert searchable(text) == expected


def test_the_catalogue_was_written_with_the_same_function() -> None:
    with CATALOGUE.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))

    assert len(rows) == 3323
    for row in rows:
        assert searchable(f"{row['name']} {row['name_en']}") == row["search_text"], row["name"]


@pytest.mark.parametrize(
    ("typed", "words"),
    [
        ("Haricots", [{"haricots", "haricot"}]),
        ("choux", [{"choux", "chou"}]),
        # Too short: "ris" is not the plural of "ri".
        ("noix riz ris", [{"noix"}, {"riz"}, {"ris"}]),
        ("Pâtes  complètes", [{"pates", "pate"}, {"completes", "complete"}]),
        (" , ", []),
    ],
)
def test_a_plural_also_finds_its_singular(typed: str, words: list[set[str]]) -> None:
    assert search_words(typed) == words


async def test_creating_a_food(foods: FoodService, clock: FakeClock) -> None:
    skyr = await add_skyr(foods, name=" Skyr nature ")

    assert skyr == Food(
        id=skyr.id,
        owner_id=ALICE.id,
        name="Skyr nature",
        unit=FoodUnit.GRAM,
        nutrition=SKYR,
        created_at=clock.now(),
        updated_at=clock.now(),
    )
    assert skyr.search_text == "skyr nature"
    assert await foods.of_user(ALICE) == [skyr]
    assert await foods.of_user(BOB) == []


@pytest.mark.parametrize("name", ["", "  ", "x" * 101])
async def test_a_food_needs_a_name_that_is_not_too_long(
    foods: FoodService, work: InMemoryUnitOfWork, name: str
) -> None:
    with pytest.raises(InvalidInputError, match="name"):
        await add_skyr(foods, name=name)
    assert work.saved_foods == {RICE.id: RICE}


async def test_a_label_in_kilojoules_is_refused(foods: FoodService) -> None:
    skyr = await add_skyr(foods)
    in_kilojoules = replace(SKYR, energy_kcal=Decimal(901))

    with pytest.raises(InvalidNutritionError, match="energy must be from 0 to 900"):
        await foods.create(ALICE, name="Oil", unit=FoodUnit.MILLILITER, nutrition=in_kilojoules)
    with pytest.raises(InvalidNutritionError):
        await foods.update(ALICE, skyr.id, nutrition=in_kilojoules)

    assert await foods.of_user(ALICE) == [skyr]


async def test_the_search_shows_the_catalogue_and_your_own_foods_only(foods: FoodService) -> None:
    skyr = await add_skyr(foods)
    of_bob = await add_skyr(foods, BOB)

    assert await foods.search(ALICE, "SKYRS", limit=10) == [skyr]
    assert await foods.search(BOB, "skyr nat", limit=10) == [of_bob]
    assert await foods.search(ALICE, "riz", limit=10) == [RICE]
    assert await foods.search(ALICE, "kyr", limit=10) == []


async def test_a_search_without_any_word_finds_nothing(foods: FoodService) -> None:
    assert await foods.search(ALICE, " % ", limit=10) == []


async def test_editing_keeps_what_is_not_mentioned(foods: FoodService, clock: FakeClock) -> None:
    skyr = await add_skyr(foods)
    clock.advance(timedelta(minutes=1))

    renamed = await foods.update(ALICE, skyr.id, name="Skyr vanille ")
    corrected = await foods.update(ALICE, skyr.id, nutrition=replace(SKYR, fiber=Decimal(1)))

    assert renamed == replace(skyr, name="Skyr vanille", updated_at=clock.now())
    assert renamed.search_text == "skyr vanille"
    assert corrected == replace(renamed, nutrition=replace(SKYR, fiber=Decimal(1)))


async def test_the_weight_of_a_piece(foods: FoodService) -> None:
    skyr = await foods.create(
        ALICE, name="Skyr", unit=FoodUnit.GRAM, nutrition=SKYR, piece_weight=Decimal(140)
    )

    renamed = await foods.update(ALICE, skyr.id, name="Skyr nature")
    lighter = await foods.update(ALICE, skyr.id, piece_weight=Decimal("99.5"))
    with pytest.raises(InvalidQuantityError, match="weight of a piece must be more than 0"):
        await foods.update(ALICE, skyr.id, piece_weight=Decimal(0))
    with pytest.raises(InvalidQuantityError):
        await foods.create(
            ALICE, name="Oil", unit=FoodUnit.GRAM, nutrition=SKYR, piece_weight=Decimal(-1)
        )

    assert [each.piece_weight for each in (skyr, renamed, lighter)] == [140, 140, Decimal("99.5")]
    assert await foods.of_user(ALICE) == [lighter]
    assert (await foods.update(ALICE, skyr.id, piece_weight=None)).piece_weight is None


def test_the_weights_of_the_catalogue() -> None:
    """Each line is a food of the catalogue, with the same name so that a wrong code shows."""
    with CATALOGUE.open(encoding="utf-8", newline="") as file:
        names = {row["ciqual_code"]: row["name"] for row in csv.DictReader(file)}
    with WEIGHTS.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))

    assert len({row["ciqual_code"] for row in rows}) == len(rows) == 118
    for row in rows:
        assert row["name"] == names[row["ciqual_code"]]
        assert 0 < Decimal(row["piece_weight"]) < 500
    # An egg, its white, its yolk, a banana, and an average tomato.
    weights = {row["ciqual_code"]: row["piece_weight"] for row in rows}
    eaten = [weights[code] for code in ("22000", "22001", "22002", "13005", "20385")]
    assert eaten == ["50", "33", "17", "118", "123"]


async def test_the_unit_is_locked_once_a_meal_uses_the_food(
    foods: FoodService, work: InMemoryUnitOfWork
) -> None:
    skyr = await add_skyr(foods)
    changed = await foods.update(ALICE, skyr.id, unit=FoodUnit.MILLILITER)
    assert changed.unit == FoodUnit.MILLILITER

    meal = a_meal(ALICE, foods=[(changed, 150)])
    work.saved_meals[meal.id] = meal

    with pytest.raises(FoodUnitInUseError):
        await foods.update(ALICE, skyr.id, unit=FoodUnit.GRAM)
    # Sending the same unit is not a change.
    await foods.update(ALICE, skyr.id, unit=FoodUnit.MILLILITER, name="Kefir")


@pytest.mark.parametrize("stranger", [BOB, ADMIN], ids=["user", "admin"])
async def test_nobody_changes_the_food_of_someone_else(foods: FoodService, stranger: User) -> None:
    skyr = await add_skyr(foods)

    with pytest.raises(ForbiddenError, match="someone else"):
        await foods.update(stranger, skyr.id, name="Hacked")
    with pytest.raises(ForbiddenError, match="someone else"):
        await foods.delete(stranger, skyr.id)

    assert await foods.of_user(ALICE) == [skyr]


@pytest.mark.parametrize("user", [ALICE, ADMIN], ids=["user", "admin"])
async def test_nobody_changes_the_catalogue(
    foods: FoodService, work: InMemoryUnitOfWork, user: User
) -> None:
    with pytest.raises(ForbiddenError, match="catalogue"):
        await foods.update(user, RICE.id, name="Hacked")
    with pytest.raises(ForbiddenError, match="catalogue"):
        await foods.delete(user, RICE.id)

    assert work.saved_foods == {RICE.id: RICE}


async def test_deleting_a_food_removes_it_from_the_meals(
    foods: FoodService, work: InMemoryUnitOfWork
) -> None:
    skyr = await add_skyr(foods)
    meal = a_meal(ALICE, foods=[(skyr, 150), (RICE, 200)])
    work.saved_meals[meal.id] = meal

    await foods.delete(ALICE, skyr.id)

    assert await foods.of_user(ALICE) == []
    assert [each.food for each in work.saved_meals[meal.id].foods] == [RICE]


async def test_a_deleted_account_cannot_add_a_food(
    foods: FoodService, work: InMemoryUnitOfWork
) -> None:
    del work.saved_users[ALICE.id]

    with pytest.raises(NotFoundError, match="User not found"):
        await add_skyr(foods)
    assert work.saved_foods == {RICE.id: RICE}


async def test_a_food_that_does_not_exist(foods: FoodService) -> None:
    for attempt in (foods.update(ALICE, uuid4(), name="Skyr"), foods.delete(ALICE, uuid4())):
        with pytest.raises(NotFoundError, match="Food not found"):
            await attempt


async def test_the_catalogue_is_found_by_its_english_name_too(foods: FoodService) -> None:
    assert RICE.search_text == "riz blanc cuit sans sel ajoute rice white cooked no added salt"
    assert await foods.search(ALICE, "white rice", limit=10) == [RICE]
