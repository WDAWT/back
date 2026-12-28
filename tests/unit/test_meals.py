"""Rules on meals: what they are made of, what they bring and who changes them."""

from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from src.domain.exceptions import (
    EmptyMealError,
    ForbiddenError,
    InvalidInputError,
    InvalidQuantityError,
    NotFoundError,
)
from src.domain.model.food import Food
from src.domain.model.meal import (
    FoodAmount,
    Meal,
    MealChanges,
    MealFood,
    MealSupplement,
    SupplementAmount,
)
from src.domain.model.nutrition import Nutrition, Totals
from src.domain.model.supplement import DoseUnit, Supplement
from src.domain.model.user import User
from src.domain.services.meals import MealService
from tests.fakes.clock import FakeClock
from tests.fakes.unit_of_work import InMemoryUnitOfWork
from tests.unit.helpers import (
    ADMIN,
    ALICE,
    BOB,
    CHICKEN,
    GREEN_BEANS,
    RICE,
    a_supplement,
)

MAGNESIUM = a_supplement(ALICE)
WHEY = replace(
    a_supplement(ALICE, "Whey"),
    dose_unit=DoseUnit.SCOOP,
    nutrition=Nutrition(
        Decimal(113), carbs=Decimal("1.5"), protein=Decimal(24), fat=Decimal("1.2")
    ),
)
OF_BOB = a_supplement(BOB)
SAUCE = replace(RICE, id=uuid4(), name="Sauce", owner_id=ALICE.id, ciqual_code=None, name_en=None)
SAUCE_OF_BOB = replace(SAUCE, id=uuid4(), owner_id=BOB.id)


@pytest.fixture
def work() -> InMemoryUnitOfWork:
    work = InMemoryUnitOfWork()
    work.saved_users = {user.id: user for user in (ALICE, BOB, ADMIN)}
    foods = RICE, CHICKEN, GREEN_BEANS, SAUCE, SAUCE_OF_BOB
    work.saved_foods = {food.id: food for food in foods}
    work.saved_supplements = {each.id: each for each in (MAGNESIUM, WHEY, OF_BOB)}
    return work


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def meals(work: InMemoryUnitOfWork, clock: FakeClock) -> MealService:
    return MealService(lambda: work, clock)


def eat(food: Food | UUID, quantity: str = "100") -> FoodAmount:
    food_id = food if isinstance(food, UUID) else food.id
    return {"food_id": food_id, "quantity": Decimal(quantity)}


def take(supplement: Supplement | UUID, quantity: str = "1") -> SupplementAmount:
    supplement_id = supplement if isinstance(supplement, UUID) else supplement.id
    return {"supplement_id": supplement_id, "quantity": Decimal(quantity)}


async def add_lunch(meals: MealService, owner: User = ALICE) -> Meal:
    return await meals.create(
        owner,
        name="Lunch",
        foods=[eat(RICE, "200"), eat(CHICKEN, "150"), eat(GREEN_BEANS, "350")],
        supplements=[],
    )


async def test_creating_a_meal_keeps_the_order_and_tidies_the_texts(
    meals: MealService, clock: FakeClock
) -> None:
    meal = await meals.create(
        ALICE,
        name=" Shake ",
        description="  ",
        foods=[eat(SAUCE, "12.5"), eat(RICE)],
        supplements=[take(WHEY), take(MAGNESIUM, "2")],
    )

    assert meal == Meal(
        id=meal.id,
        owner_id=ALICE.id,
        name="Shake",
        description=None,
        foods=(MealFood(SAUCE, Decimal("12.5")), MealFood(RICE, Decimal(100))),
        supplements=(
            MealSupplement.of(WHEY, Decimal(1)),
            MealSupplement.of(MAGNESIUM, Decimal(2)),
        ),
        created_at=clock.now(),
        updated_at=clock.now(),
    )
    assert await meals.get(meal.id) == meal


async def test_the_total_of_a_meal(meals: MealService) -> None:
    """The example the maintainer approved: 629 kcal, 77 g, 60 g, 17 g and 4.7 g."""
    assert (await add_lunch(meals)).totals == Totals(
        energy_kcal=Decimal("628.9"),
        carbs=Decimal("76.9"),
        protein=Decimal("60.27"),
        fiber=Decimal("16.8"),
        fat=Decimal("4.695"),
    )


async def test_a_supplement_counts_when_it_has_a_nutrition(meals: MealService) -> None:
    lunch = await add_lunch(meals)

    with_whey = await meals.update(
        ALICE, lunch.id, supplements=[take(WHEY, "2"), take(MAGNESIUM, "2")]
    )

    assert with_whey.foods == lunch.foods
    assert with_whey.totals == Totals(
        energy_kcal=Decimal("854.9"),
        carbs=Decimal("79.9"),
        protein=Decimal("108.27"),
        fiber=Decimal("16.8"),
        fat=Decimal("7.095"),
        # The label of the whey says nothing about it.
        has_unknown_fiber=True,
    )


async def test_a_meal_can_be_made_of_supplements_only(meals: MealService) -> None:
    bedtime = await meals.create(
        ALICE, name="Bedtime", foods=[], supplements=[take(MAGNESIUM, "2")]
    )

    assert bedtime.totals == Totals()


async def test_a_food_can_be_counted(meals: MealService) -> None:
    """The pieces say how it was entered. What it brings always comes from the quantity."""
    weighed = await meals.create(ALICE, name="Weighed", foods=[eat(RICE, "150")], supplements=[])
    counted = await meals.create(
        ALICE, name="Counted", foods=[eat(RICE, "150") | {"pieces": Decimal(3)}], supplements=[]
    )

    assert [each.pieces for each in weighed.foods + counted.foods] == [None, 3]
    assert counted.totals == weighed.totals

    renamed = await meals.update(ALICE, counted.id, name="Eggs")
    weighed_again = await meals.update(ALICE, counted.id, foods=[eat(RICE, "150")])

    assert renamed.foods == counted.foods
    assert weighed_again.foods == weighed.foods


async def test_correcting_a_food_or_a_supplement_corrects_the_meals(
    meals: MealService, work: InMemoryUnitOfWork
) -> None:
    meal = await meals.create(ALICE, name="Snack", foods=[eat(SAUCE)], supplements=[take(WHEY)])
    corrected = replace(SAUCE.nutrition, energy_kcal=Decimal(43))
    work.saved_foods[SAUCE.id] = replace(SAUCE, nutrition=corrected)
    work.saved_supplements[WHEY.id] = replace(WHEY, nutrition=None)

    assert (await meals.get(meal.id)).totals.energy_kcal == 43


@pytest.mark.parametrize(
    ("foods", "supplements", "error", "message"),
    [
        ([], [], EmptyMealError, "at least one"),
        ([eat(RICE, "0")], [], InvalidQuantityError, "more than 0"),
        ([eat(RICE, "0.0001")], [], InvalidQuantityError, "3 decimals"),
        ([], [take(WHEY, "-1")], InvalidQuantityError, "more than 0"),
        (
            [eat(RICE) | {"pieces": Decimal(0)}],
            [],
            InvalidQuantityError,
            "number of pieces must be more than 0",
        ),
        ([eat(RICE), eat(RICE, "50")], [], InvalidInputError, "same food"),
        ([], [take(WHEY), take(WHEY)], InvalidInputError, "same supplement"),
        ([eat(uuid4())], [], InvalidInputError, "food does not exist"),
        ([eat(RICE), eat(SAUCE_OF_BOB)], [], InvalidInputError, "food does not exist"),
        ([], [take(uuid4())], InvalidInputError, "supplement does not exist"),
        ([], [take(WHEY), take(OF_BOB)], InvalidInputError, "supplement does not exist"),
        (
            [eat(uuid4()) for _ in range(60)],
            [take(uuid4()) for _ in range(41)],
            InvalidInputError,
            "at most 100",
        ),
    ],
    ids=[
        *("empty", "no food", "4 decimals", "negative", "no piece"),
        *("food twice", "supplement twice"),
        *("unknown food", "food of Bob", "unknown supplement", "supplement of Bob", "too many"),
    ],
)
async def test_what_a_meal_cannot_be_made_of(
    meals: MealService,
    work: InMemoryUnitOfWork,
    foods: list[FoodAmount],
    supplements: list[SupplementAmount],
    error: type[InvalidInputError],
    message: str,
) -> None:
    with pytest.raises(error, match=message):
        await meals.create(ALICE, name="Lunch", foods=foods, supplements=supplements)
    assert work.saved_meals == {}


@pytest.mark.parametrize(
    ("changes", "error"),
    [
        ({"foods": []}, EmptyMealError),
        ({"foods": [eat(RICE, "0")]}, InvalidQuantityError),
        ({"foods": [eat(RICE), eat(RICE)]}, InvalidInputError),
        ({"foods": [eat(SAUCE_OF_BOB)]}, InvalidInputError),
        ({"supplements": [take(OF_BOB)]}, InvalidInputError),
        ({"name": " "}, InvalidInputError),
        ({"name": "x" * 101}, InvalidInputError),
        ({"description": "x" * 2001}, InvalidInputError),
    ],
    ids=["empty", "no food", "twice", "food of Bob", "supplement of Bob", "name", "long", "text"],
)
async def test_a_refused_change_saves_nothing(
    meals: MealService,
    work: InMemoryUnitOfWork,
    changes: MealChanges,
    error: type[InvalidInputError],
) -> None:
    lunch = await add_lunch(meals)

    with pytest.raises(error):
        await meals.update(ALICE, lunch.id, **changes)

    assert work.saved_meals == {lunch.id: lunch}


async def test_a_list_can_be_emptied_when_the_other_one_is_not(meals: MealService) -> None:
    lunch = await add_lunch(meals)

    await meals.update(ALICE, lunch.id, supplements=[take(WHEY)])
    only_whey = await meals.update(ALICE, lunch.id, foods=[])
    with pytest.raises(EmptyMealError):
        await meals.update(ALICE, lunch.id, supplements=[])
    swapped = await meals.update(ALICE, lunch.id, foods=[eat(RICE)], supplements=[])

    assert (only_whey.foods, len(only_whey.supplements)) == ((), 1)
    assert (len(swapped.foods), swapped.supplements) == (1, ())


async def test_editing_keeps_what_is_not_mentioned_and_clears_what_is_none(
    meals: MealService, clock: FakeClock
) -> None:
    lunch = await add_lunch(meals)
    described = await meals.update(ALICE, lunch.id, description="Steam the beans.")
    clock.advance(timedelta(minutes=1))

    renamed = await meals.update(ALICE, lunch.id, name="Dinner")
    cleared = await meals.update(ALICE, lunch.id, description=None)

    assert described == replace(lunch, description="Steam the beans.")
    assert renamed == replace(described, name="Dinner", updated_at=clock.now())
    assert cleared == replace(renamed, description=None)


async def test_a_meal_that_lost_everything_can_still_be_renamed(
    meals: MealService, work: InMemoryUnitOfWork
) -> None:
    lunch = await add_lunch(meals)
    work.saved_meals[lunch.id] = replace(lunch, foods=())

    renamed = await meals.update(ALICE, lunch.id, name="Dinner")

    assert (renamed.name, renamed.foods, renamed.totals) == ("Dinner", (), Totals())


@pytest.mark.parametrize("stranger", [BOB, ADMIN], ids=["user", "admin"])
async def test_nobody_edits_the_meal_of_someone_else(meals: MealService, stranger: User) -> None:
    lunch = await add_lunch(meals)

    with pytest.raises(ForbiddenError):
        await meals.update(stranger, lunch.id, name="Hacked")

    assert await meals.get(lunch.id) == lunch


async def test_only_the_owner_and_an_admin_can_delete_a_meal(meals: MealService) -> None:
    lunch, dinner, kept = [await add_lunch(meals) for _ in range(3)]

    with pytest.raises(ForbiddenError):
        await meals.delete(BOB, lunch.id)
    await meals.delete(ALICE, lunch.id)
    await meals.delete(ADMIN, dinner.id)

    assert await meals.of_user(ALICE.id) == [kept]


async def test_the_meals_of_a_user_go_from_the_first_to_the_last(meals: MealService) -> None:
    lunch, dinner = await add_lunch(meals), await add_lunch(meals)
    await add_lunch(meals, BOB)

    assert await meals.of_user(ALICE.id) == [lunch, dinner]
    assert await meals.of_user(ADMIN.id) == []
    with pytest.raises(NotFoundError, match="User not found"):
        await meals.of_user(uuid4())


async def test_a_deleted_account_cannot_add_a_meal(
    meals: MealService, work: InMemoryUnitOfWork
) -> None:
    del work.saved_users[ALICE.id]

    with pytest.raises(NotFoundError, match="User not found"):
        await add_lunch(meals)
    assert work.saved_meals == {}


async def test_a_meal_that_does_not_exist(meals: MealService) -> None:
    for attempt in (
        meals.get(uuid4()),
        meals.update(ALICE, uuid4(), name="Lunch"),
        meals.delete(ALICE, uuid4()),
    ):
        with pytest.raises(NotFoundError, match="Meal not found"):
            await attempt
