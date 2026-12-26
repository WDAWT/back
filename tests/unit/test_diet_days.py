"""Rules on days: their kinds, what they contain, their order and who changes them."""

from collections.abc import Sequence
from dataclasses import replace
from datetime import time, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from src.domain.exceptions import (
    EmptyDayError,
    ForbiddenError,
    InvalidInputError,
    MissingWorkoutError,
    NotFoundError,
    RepeatedMealError,
)
from src.domain.model.diet_day import (
    DayKind,
    DayMeal,
    DayWorkout,
    DietDay,
    DietDayChanges,
    MealTime,
    WorkoutTime,
)
from src.domain.model.meal import Meal
from src.domain.model.nutrition import Totals
from src.domain.model.user import User
from src.domain.model.workout import Workout
from src.domain.services.diet_days import DietDayService
from tests.fakes.clock import FakeClock
from tests.fakes.unit_of_work import InMemoryUnitOfWork
from tests.unit.helpers import ADMIN, ALICE, BOB, CHICKEN, RICE, a_meal, a_workout

BREAKFAST = a_meal(ALICE, "Breakfast", foods=[(RICE, 100)])
LUNCH = a_meal(ALICE, "Lunch", foods=[(RICE, 200), (CHICKEN, 150)])
OF_BOB = a_meal(BOB, foods=[(CHICKEN, 100)])
PUSH, LEGS, PUSH_OF_BOB = a_workout(ALICE, "Push"), a_workout(ALICE), a_workout(BOB)
DIET, BOTH, TRAINING = DayKind


@pytest.fixture
def work() -> InMemoryUnitOfWork:
    work = InMemoryUnitOfWork()
    work.saved_users = {user.id: user for user in (ALICE, BOB, ADMIN)}
    work.saved_foods = {food.id: food for food in (RICE, CHICKEN)}
    work.saved_meals = {meal.id: meal for meal in (BREAKFAST, LUNCH, OF_BOB)}
    work.saved_workouts = {workout.id: workout for workout in (PUSH, LEGS, PUSH_OF_BOB)}
    return work


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def diet_days(work: InMemoryUnitOfWork, clock: FakeClock) -> DietDayService:
    return DietDayService(lambda: work, clock)


def at(hour: int, meal: Meal | UUID, minute: int = 0) -> MealTime:
    meal_id = meal if isinstance(meal, UUID) else meal.id
    return {"time": time(hour, minute), "meal_id": meal_id}


def do(hour: int, workout: Workout | UUID, minute: int = 0) -> WorkoutTime:
    workout_id = workout if isinstance(workout, UUID) else workout.id
    return {"time": time(hour, minute), "workout_id": workout_id}


async def add_day(
    diet_days: DietDayService, name: str = "Training day", owner: User = ALICE
) -> DietDay:
    meal = OF_BOB if owner == BOB else BREAKFAST
    return await diet_days.create(owner, name=name, meals=[at(8, meal)])


def ids(days: Sequence[DietDay]) -> list[UUID]:
    return [day.id for day in days]


async def test_the_meals_are_in_the_order_of_their_times(
    diet_days: DietDayService, clock: FakeClock
) -> None:
    day = await diet_days.create(
        ALICE,
        name=" Training day ",
        description=" Monday\n",
        meals=[at(20, LUNCH), at(8, BREAKFAST), at(12, LUNCH, minute=30), at(16, BREAKFAST)],
    )

    assert day == DietDay(
        id=day.id,
        owner_id=ALICE.id,
        name="Training day",
        description="Monday",
        position=1,
        meals=(
            DayMeal(time(8), BREAKFAST),
            DayMeal(time(12, 30), LUNCH),
            DayMeal(time(16), BREAKFAST),
            DayMeal(time(20), LUNCH),
        ),
        created_at=clock.now(),
        updated_at=clock.now(),
    )
    assert await diet_days.get(day.id) == day


async def test_the_total_of_a_day_is_the_sum_of_its_meals(diet_days: DietDayService) -> None:
    day = await diet_days.create(
        ALICE, name="Training day", meals=[at(8, BREAKFAST), at(12, LUNCH), at(20, BREAKFAST)]
    )

    assert day.totals == Totals(
        energy_kcal=Decimal(836),
        carbs=Decimal("132.8"),
        protein=Decimal("59.89"),
        fiber=Decimal("5.6"),
        fat=Decimal("5.5"),
    )


async def test_two_meals_can_have_the_same_time(diet_days: DietDayService) -> None:
    for meals in ([at(8, LUNCH), at(8, BREAKFAST)], [at(8, BREAKFAST), at(8, LUNCH)]):
        day = await diet_days.create(ALICE, name="Rest day", meals=meals)

        # Always in the same order, whatever was sent.
        assert [each.meal for each in day.meals] == sorted(
            [BREAKFAST, LUNCH], key=lambda meal: meal.id
        )


@pytest.mark.parametrize(
    ("meals", "error", "message"),
    [
        ([], EmptyDayError, "at least one meal"),
        ([at(8, LUNCH), at(12, BREAKFAST), at(8, LUNCH)], RepeatedMealError, "twice"),
        ([at(8, uuid4())], InvalidInputError, "does not exist"),
        ([at(8, LUNCH), at(9, OF_BOB)], InvalidInputError, "does not exist"),
        ([at(0, LUNCH, minute=n % 60) for n in range(101)], InvalidInputError, "at most 100"),
    ],
    ids=["empty", "repeated", "unknown", "meal of Bob", "too many"],
)
async def test_what_a_day_cannot_be_made_of(
    diet_days: DietDayService,
    work: InMemoryUnitOfWork,
    meals: list[MealTime],
    error: type[InvalidInputError],
    message: str,
) -> None:
    with pytest.raises(error, match=message):
        await diet_days.create(ALICE, name="Training day", meals=meals)
    assert work.saved_diet_days == {}

    day = await add_day(diet_days)
    with pytest.raises(error, match=message):
        await diet_days.update(ALICE, day.id, meals=meals)
    assert work.saved_diet_days == {day.id: day}


@pytest.mark.parametrize(
    "changes", [{"name": ""}, {"name": "x" * 101}, {"description": "x" * 2001}]
)
async def test_refused_texts(diet_days: DietDayService, changes: DietDayChanges) -> None:
    day = await add_day(diet_days)

    with pytest.raises(InvalidInputError):
        await diet_days.update(ALICE, day.id, **changes)

    assert await diet_days.get(day.id) == day


async def test_editing_keeps_what_is_not_mentioned_and_clears_what_is_none(
    diet_days: DietDayService, clock: FakeClock
) -> None:
    day = await add_day(diet_days)
    described = await diet_days.update(ALICE, day.id, description="Monday")
    clock.advance(timedelta(minutes=1))

    renamed = await diet_days.update(ALICE, day.id, name="Rest day", description=None)
    moved = await diet_days.update(ALICE, day.id, meals=[at(9, LUNCH)])

    assert described == replace(day, description="Monday")
    assert renamed == replace(day, name="Rest day", updated_at=clock.now())
    assert moved == replace(renamed, meals=(DayMeal(time(9), LUNCH),))


async def test_a_day_that_lost_its_meals_can_still_be_renamed(
    diet_days: DietDayService, work: InMemoryUnitOfWork
) -> None:
    day = await add_day(diet_days)
    work.saved_diet_days[day.id] = replace(day, meals=())

    renamed = await diet_days.update(ALICE, day.id, name="Rest day")

    assert (renamed.name, renamed.meals, renamed.totals) == ("Rest day", (), Totals())


# What each kind of day contains.
MADE_OF: dict[DayKind, DietDayChanges] = {
    DIET: {"kind": DIET, "meals": [at(8, BREAKFAST)], "workout": None},
    BOTH: {"kind": BOTH, "meals": [at(8, BREAKFAST)], "workout": do(18, PUSH, minute=30)},
    TRAINING: {"kind": TRAINING, "meals": [], "workout": do(18, PUSH, minute=30)},
}


async def a_day_of(diet_days: DietDayService, kind: DayKind) -> DietDay:
    made_of = MADE_OF[kind]
    return await diet_days.create(
        ALICE, name="Day", kind=kind, meals=made_of["meals"], workout=made_of["workout"]
    )


async def test_the_kinds_of_days(diet_days: DietDayService) -> None:
    off, on, training = [await a_day_of(diet_days, kind) for kind in DayKind]

    breakfast, push = DayMeal(time(8), BREAKFAST), DayWorkout(time(18, 30), PUSH)
    assert (off.kind, off.meals, off.workout) == (DIET, (breakfast,), None)
    assert (on.kind, on.meals, on.workout) == (BOTH, (breakfast,), push)
    assert (training.kind, training.meals, training.workout) == (TRAINING, (), push)
    # Training does not change what the meals bring.
    assert (on.totals, training.totals) == (off.totals, Totals())
    assert await diet_days.of_user(ALICE.id) == [off, on, training]


@pytest.mark.parametrize(
    ("kind", "changes", "error"),
    [
        (DIET, {"meals": []}, EmptyDayError),
        (DIET, {"workout": do(18, PUSH)}, InvalidInputError),
        (BOTH, {"meals": []}, EmptyDayError),
        (BOTH, {"workout": None}, MissingWorkoutError),
        (TRAINING, {"meals": [at(8, BREAKFAST)]}, InvalidInputError),
        (TRAINING, {"workout": None}, MissingWorkoutError),
        *(
            (kind, {"workout": do(18, workout)}, InvalidInputError)
            for kind in DayKind
            for workout in (PUSH_OF_BOB, uuid4())
        ),
    ],
)
async def test_what_a_kind_of_day_cannot_contain(
    diet_days: DietDayService,
    work: InMemoryUnitOfWork,
    kind: DayKind,
    changes: DietDayChanges,
    error: type[InvalidInputError],
) -> None:
    wrong = MADE_OF[kind] | changes
    with pytest.raises(error) as creating:
        await diet_days.create(
            ALICE, name="Day", kind=kind, meals=wrong["meals"], workout=wrong["workout"]
        )
    assert work.saved_diet_days == {}

    # The same when the day has this kind already, and when it takes it.
    for before in DayKind:
        day = await a_day_of(diet_days, before)
        with pytest.raises(error) as editing:
            await diet_days.update(ALICE, day.id, **wrong)
        assert editing.value.code == creating.value.code
        assert await diet_days.get(day.id) == day
        if before is kind:
            with pytest.raises(error):
                await diet_days.update(ALICE, day.id, **changes)


@pytest.mark.parametrize("after", DayKind)
@pytest.mark.parametrize("before", DayKind)
async def test_a_day_takes_another_kind(
    diet_days: DietDayService, before: DayKind, after: DayKind
) -> None:
    day, expected = [await a_day_of(diet_days, kind) for kind in (before, after)]

    changed = await diet_days.update(ALICE, day.id, **MADE_OF[after])

    assert changed == replace(expected, id=day.id, position=day.position)
    assert await diet_days.get(day.id) == changed


async def test_nothing_disappears_without_a_word(diet_days: DietDayService) -> None:
    """The kind alone is only enough when the day already contains what it needs, and no more."""
    for before in DayKind:
        day = await a_day_of(diet_days, before)
        for after in DayKind:
            if after is before:
                assert await diet_days.update(ALICE, day.id, kind=after) == day
            else:
                with pytest.raises(InvalidInputError):
                    await diet_days.update(ALICE, day.id, kind=after)
        assert await diet_days.get(day.id) == day


async def test_the_workout_changes_alone(diet_days: DietDayService) -> None:
    day = await a_day_of(diet_days, BOTH)

    earlier = await diet_days.update(ALICE, day.id, workout=do(7, PUSH))
    legs = await diet_days.update(ALICE, day.id, workout=do(7, LEGS))
    lunch = await diet_days.update(ALICE, day.id, meals=[at(12, LUNCH)])

    assert earlier == replace(day, workout=DayWorkout(time(7), PUSH))
    assert legs == replace(day, workout=DayWorkout(time(7), LEGS))
    assert lunch == replace(legs, meals=(DayMeal(time(12), LUNCH),))


@pytest.mark.parametrize("kind", [BOTH, TRAINING])
async def test_a_day_outlives_its_workout(
    diet_days: DietDayService, work: InMemoryUnitOfWork, kind: DayKind
) -> None:
    day = await a_day_of(diet_days, kind)
    del work.saved_workouts[PUSH.id]
    left = replace(day, workout=DayWorkout(time(18, 30), None))
    assert await diet_days.get(day.id) == left

    renamed = await diet_days.update(ALICE, day.id, name="Friday")
    # The same kind changes nothing, but another one is a new choice.
    assert await diet_days.update(ALICE, day.id, kind=kind) == renamed
    if kind is BOTH:
        with pytest.raises(MissingWorkoutError):
            await diet_days.update(ALICE, day.id, kind=TRAINING, meals=[])
    legs = await diet_days.update(ALICE, day.id, workout=do(18, LEGS))
    meals_only = await diet_days.update(ALICE, day.id, **MADE_OF[DIET])

    assert renamed == replace(left, name="Friday")
    assert legs == replace(renamed, workout=DayWorkout(time(18), LEGS))
    assert (meals_only.kind, meals_only.workout) == (DIET, None)


async def test_a_new_day_comes_after_the_others(diet_days: DietDayService) -> None:
    first, second, third = [await add_day(diet_days, name) for name in ("One", "Two", "Three")]
    of_bob = await add_day(diet_days, owner=BOB)
    await diet_days.delete(ALICE, second.id)

    fourth = await add_day(diet_days, "Four")

    assert await diet_days.of_user(ALICE.id) == [first, third, fourth]
    assert await diet_days.of_user(BOB.id) == [of_bob]
    assert of_bob.position == 1


async def test_reordering(diet_days: DietDayService, clock: FakeClock) -> None:
    first, second, third = [await add_day(diet_days, name) for name in ("One", "Two", "Three")]
    of_bob = await add_day(diet_days, owner=BOB)
    clock.advance(timedelta(minutes=1))

    ordered = await diet_days.reorder(ALICE, ids([third, second, first]))

    assert ordered == [
        replace(third, position=1, updated_at=clock.now()),
        # It did not move.
        second,
        replace(first, position=3, updated_at=clock.now()),
    ]
    assert await diet_days.of_user(ALICE.id) == ordered
    assert await diet_days.of_user(BOB.id) == [of_bob]


async def test_an_order_needs_each_day_once(diet_days: DietDayService) -> None:
    first, second = [await add_day(diet_days, name) for name in ("One", "Two")]
    of_bob = await add_day(diet_days, owner=BOB)

    for order in (
        [],
        [second.id],
        [second.id, second.id],
        [second.id, first.id, first.id],
        [second.id, first.id, of_bob.id],
        [second.id, uuid4()],
    ):
        with pytest.raises(InvalidInputError, match="each of your days"):
            await diet_days.reorder(ALICE, order)

    assert await diet_days.of_user(ALICE.id) == [first, second]
    assert await diet_days.reorder(ADMIN, []) == []


async def test_the_latest_days_come_with_their_owner(
    diet_days: DietDayService, clock: FakeClock
) -> None:
    days = []
    for owner in (ALICE, BOB, ALICE, BOB):
        days.append(await add_day(diet_days, owner=owner))
        clock.advance(timedelta(minutes=1))
    first, second, third, fourth = days

    assert await diet_days.latest(3, None) == [(fourth, BOB), (third, ALICE), (second, BOB)]
    assert await diet_days.latest(3, BOB.id) == [(third, ALICE), (first, ALICE)]


@pytest.mark.parametrize("stranger", [BOB, ADMIN], ids=["user", "admin"])
async def test_nobody_edits_the_day_of_someone_else(
    diet_days: DietDayService, stranger: User
) -> None:
    day = await add_day(diet_days)

    with pytest.raises(ForbiddenError):
        await diet_days.update(stranger, day.id, name="Hacked")

    assert await diet_days.get(day.id) == day


async def test_only_the_owner_and_an_admin_can_delete_a_day(
    diet_days: DietDayService, work: InMemoryUnitOfWork
) -> None:
    first, second, third = [await add_day(diet_days, name) for name in ("One", "Two", "Three")]

    with pytest.raises(ForbiddenError):
        await diet_days.delete(BOB, first.id)
    await diet_days.delete(ALICE, first.id)
    await diet_days.delete(ADMIN, second.id)

    assert await diet_days.of_user(ALICE.id) == [third]
    assert set(work.saved_meals) == {BREAKFAST.id, LUNCH.id, OF_BOB.id}


async def test_a_deleted_account_cannot_add_a_day(
    diet_days: DietDayService, work: InMemoryUnitOfWork
) -> None:
    del work.saved_users[ALICE.id]

    with pytest.raises(NotFoundError, match="User not found"):
        await add_day(diet_days)
    assert work.saved_diet_days == {}


async def test_what_does_not_exist(diet_days: DietDayService) -> None:
    for attempt in (
        diet_days.get(uuid4()),
        diet_days.update(ALICE, uuid4(), name="Rest day"),
        diet_days.delete(ALICE, uuid4()),
    ):
        with pytest.raises(NotFoundError, match="Diet day not found"):
            await attempt
    with pytest.raises(NotFoundError, match="User not found"):
        await diet_days.of_user(uuid4())
