"""Rules on charts: what can be saved, who sees them, and the numbers they show."""

from collections.abc import Callable
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import pytest

from src.domain.exceptions import InvalidInputError, NotFoundError, NothingToDrawError
from src.domain.model.chart import (
    MAX_CHARTS,
    ChartForm,
    ChartSettings,
    ChartUnit,
    Indicator,
    Period,
    Split,
    Step,
    settled,
)
from src.domain.model.chart_data import ChartData, Curve, estimated_strength
from src.domain.model.exercise import Exercise, LoggedSet, Muscle
from src.domain.model.user import User
from src.domain.model.workout import TrainingMethod, Workout
from src.domain.model.workout_log import LiftMethod
from src.domain.services.charts import ChartService
from src.domain.services.exercises import ExerciseService
from tests.fakes.clock import FakeClock
from tests.fakes.unit_of_work import InMemoryUnitOfWork
from tests.unit.helpers import ADMIN, ALICE, BOB, CREATED, a_log, done

CLASSIC, TOP_SET, DROP_SET, BI_SET, SUPERSET, CIRCUIT = TrainingMethod
HEAVIEST, STRENGTH, INTENSITY, VOLUME, BEST_SET, TOTAL, WORKOUTS = Indicator
LINE, BAR, WEEK_FORM = ChartForm
# A Friday. The week started on the 11th.
TODAY = date(2027, 1, 15)
MONDAY = date(2027, 1, 11)
TWELVE_WEEKS = Period.TWELVE_WEEKS


def weeks_ago(number: int, day: int = 0) -> date:
    """0 is this Monday, and `day` is counted from the Monday."""
    return MONDAY - timedelta(weeks=number) + timedelta(days=day)


def an_exercise(name: str, muscle: Muscle | None = None, owner: User = ALICE) -> Exercise:
    return Exercise(uuid4(), owner.id, name, CREATED, CREATED, muscle)


BENCH, FLY = an_exercise("Bench", Muscle.CHEST), an_exercise("Fly", Muscle.CHEST)
SQUAT, DIPS = an_exercise("Squat", Muscle.QUADS), an_exercise("Dips")
OF_BOB = an_exercise("Bench", owner=BOB)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def work() -> InMemoryUnitOfWork:
    work = InMemoryUnitOfWork()
    work.saved_users = {user.id: user for user in (ALICE, BOB, ADMIN)}
    work.saved_exercises = {each.id: each for each in (BENCH, FLY, SQUAT, DIPS, OF_BOB)}
    return work


@pytest.fixture
def charts(work: InMemoryUnitOfWork, clock: FakeClock) -> ChartService:
    return ChartService(lambda: work, clock)


type DoIt = Callable[..., UUID]


@pytest.fixture
def do(work: InMemoryUnitOfWork) -> DoIt:
    """Validates a workout made of one exercise."""

    def do(
        exercise: Exercise,
        done_on: date,
        *each: tuple[float | None, int],
        method: TrainingMethod = CLASSIC,
        name: str = "Push",
        owner: User = ALICE,
    ) -> UUID:
        log = a_log(owner, (method, {exercise.id: done(*each)}), done_on=done_on, name=name)
        work.saved_workout_logs[log.id] = log
        return log.id

    return do


def of(*exercises: Exercise, show: Indicator | tuple[Indicator, ...] = HEAVIEST) -> ChartSettings:
    indicators = show if isinstance(show, tuple) else (show,)
    return ChartSettings(tuple(each.id for each in exercises), indicators=indicators)


def values(curve: Curve, indicator: int = 0) -> list[tuple[date, float]]:
    return [(point.day, round(point.value, 2)) for point in curve.points[indicator]]


def keys(data: ChartData) -> list[str]:
    return [curve.key for curve in data.curves]


# What is behind each number


async def test_each_indicator(charts: ChartService, do: DoIt) -> None:
    day = weeks_ago(1, 2)
    do(BENCH, day, (60, 5), (50, 12), (50, 9), (None, 20))

    found = {}
    for indicator in Indicator:
        settings = replace(of(BENCH, show=indicator), by=Step.SESSION)
        [curve] = (await charts.preview(ALICE, settings, TWELVE_WEEKS)).curves
        [point] = curve.points[0]
        assert (point.day, point.change) == (day, 0)
        found[indicator] = round(point.value, 2), point.best

    assert found == {
        HEAVIEST: (60, LoggedSet(5, Decimal(60))),
        # 60 kg five times is worth 70 kg once, and 50 kg twelve times is worth the same.
        STRENGTH: (70, LoggedSet(5, Decimal(60))),
        # On average, 53.33 kg out of 70 kg. The set at bodyweight does not count.
        INTENSITY: (76.19, None),
        VOLUME: (4, None),
        BEST_SET: (20, LoggedSet(20)),
        TOTAL: (46, None),
        WORKOUTS: (1, None),
    }


async def test_the_heavier_of_two_sets_with_the_same_repetitions(
    charts: ChartService, do: DoIt
) -> None:
    """In two workouts of the same week."""
    for days, weight in ((3, 10), (2, 20), (1, 15)):
        do(BENCH, weeks_ago(1, days), (weight, 12))
    settings = replace(of(BENCH, show=BEST_SET), by=Step.WEEK)

    [curve] = (await charts.preview(ALICE, settings, TWELVE_WEEKS)).curves

    assert [point.best for point in curve.points[0]] == [LoggedSet(12, Decimal(20))]


@pytest.mark.parametrize(
    ("each", "strength"),
    [((100, 1), 100), ((100, 2), 106.667), ((60, 5), 70), ((60, 30), 120), ((None, 30), 0)],
)
def test_the_estimated_strength(each: tuple[float | None, int], strength: float) -> None:
    [one] = done(each)
    assert estimated_strength(one) == pytest.approx(strength, abs=0.001)


async def test_the_intensity_compares_with_the_strength_of_that_day(
    charts: ChartService, do: DoIt
) -> None:
    settings = replace(of(BENCH, show=INTENSITY), by=Step.SESSION)
    # Two workouts on the same day, the heavy one last.
    do(BENCH, weeks_ago(3), (50, 1))
    do(BENCH, weeks_ago(3), (100, 1), method=TOP_SET)
    # A back-off set is light next to the best of any method, even if that was long ago.
    do(BENCH, weeks_ago(2), (80, 1))
    # And getting stronger does not change what was done before.
    do(BENCH, weeks_ago(1), (200, 1))

    [curve] = (await charts.preview(ALICE, settings, Period.FOUR_WEEKS)).curves

    assert values(curve) == [(weeks_ago(3), 75), (weeks_ago(2), 80), (weeks_ago(1), 100)]


async def test_what_needs_a_weight_has_no_point_without_any(charts: ChartService, do: DoIt) -> None:
    do(DIPS, weeks_ago(1), (None, 12))

    data = await charts.preview(ALICE, of(DIPS, show=(HEAVIEST, BEST_SET)), TWELVE_WEEKS)
    [mixed] = (await charts.preview(ALICE, of(DIPS, show=INTENSITY), TWELVE_WEEKS)).curves

    [curve] = data.curves
    assert curve.points[0] == ()
    assert values(curve, 1) == [(weeks_ago(1), 12)]
    assert mixed.points == ((),)


# What each curve stands for


async def test_a_curve_for_each_method(charts: ChartService, do: DoIt) -> None:
    first, second = weeks_ago(2), weeks_ago(1)
    do(BENCH, first, (100, 3), (80, 8), (80, 7), method=TOP_SET)
    do(BENCH, second, (60, 10))
    do(BENCH, second, (102.5, 3), (80, 8), method=TOP_SET)

    data = await charts.preview(ALICE, of(BENCH), TWELVE_WEEKS)

    # 80 kg after 100 kg is not a loss of strength.
    assert [(curve.method, values(curve)) for curve in data.curves] == [
        (LiftMethod.TOP_SET, [(first, 100), (second, 102.5)]),
        (LiftMethod.BACK_OFF, [(first, 80), (second, 80)]),
        (LiftMethod.CLASSIC, [(second, 60)]),
    ]
    assert keys(data) == [f"{BENCH.id}:{method}" for method in ("top_set", "back_off", "classic")]
    assert {(c.exercise, c.muscle, c.has_other_methods) for c in data.curves} == {
        (BENCH, None, False)
    }
    assert data.methods == (LiftMethod.TOP_SET, LiftMethod.BACK_OFF, LiftMethod.CLASSIC)

    only = replace(of(BENCH), methods=(LiftMethod.BACK_OFF,))
    data = await charts.preview(ALICE, only, TWELVE_WEEKS)
    assert [curve.method for curve in data.curves] == [LiftMethod.BACK_OFF]
    # The others can still be chosen.
    assert len(data.methods) == 3


async def test_the_curve_of_a_whole_exercise_follows_its_heaviest_method(
    charts: ChartService, do: DoIt
) -> None:
    for number, weight in ((3, 100), (1, 105)):
        do(BENCH, weeks_ago(number), (weight, 3), (80, 8), method=TOP_SET)
    do(BENCH, weeks_ago(2), (60, 10))
    do(SQUAT, weeks_ago(2), (140, 5))
    # Done more often without a weight, and with more repetitions than kilograms.
    do(DIPS, weeks_ago(3), (None, 40))
    do(DIPS, weeks_ago(2), (None, 40))
    do(DIPS, weeks_ago(1), (5, 6), method=DROP_SET)

    settings = replace(of(SQUAT, BENCH, DIPS), split=Split.EXERCISE)
    data = await charts.preview(ALICE, settings, TWELVE_WEEKS)

    assert [
        (curve.exercise, curve.method, curve.has_other_methods, values(curve))
        for curve in data.curves
    ] == [
        (SQUAT, LiftMethod.CLASSIC, False, [(weeks_ago(2), 140)]),
        # Without the 60 kg of the classic sets, which would look like a fall.
        (BENCH, LiftMethod.TOP_SET, True, [(weeks_ago(3), 100), (weeks_ago(1), 105)]),
        (DIPS, LiftMethod.DROP_SET, True, [(weeks_ago(1), 5)]),
    ]
    # The volume adds everything up.
    volume = replace(settings, indicators=(VOLUME,), form=BAR)
    data = await charts.preview(ALICE, volume, TWELVE_WEEKS)
    assert [(c.method, c.has_other_methods, len(c.points[0])) for c in data.curves] == [
        (None, False, 1),
        (None, False, 3),
        (None, False, 3),
    ]


async def test_an_exercise_always_done_at_bodyweight(charts: ChartService, do: DoIt) -> None:
    do(DIPS, weeks_ago(2), (None, 8))
    do(DIPS, weeks_ago(1), (None, 12), method=DROP_SET)

    settings = replace(of(DIPS, show=BEST_SET), split=Split.EXERCISE)
    [curve] = (await charts.preview(ALICE, settings, TWELVE_WEEKS)).curves

    # The one with the most repetitions.
    assert (curve.method, values(curve)) == (LiftMethod.DROP_SET, [(weeks_ago(1), 12)])


async def test_two_indicators_that_do_not_add_up_the_same_way(
    charts: ChartService, do: DoIt
) -> None:
    day = weeks_ago(1)
    do(BENCH, day, (100, 3), (80, 8), method=TOP_SET)

    settings = replace(of(BENCH, show=(HEAVIEST, VOLUME)), split=Split.EXERCISE)
    [curve] = (await charts.preview(ALICE, settings, TWELVE_WEEKS)).curves

    # The weight of the top set, and the volume of the two methods.
    assert (values(curve), values(curve, 1)) == ([(day, 100)], [(day, 2)])


async def test_a_curve_for_each_muscle(charts: ChartService, do: DoIt) -> None:
    day = weeks_ago(1)
    for exercise, count in ((BENCH, 3), (FLY, 2), (SQUAT, 4), (DIPS, 5)):
        do(exercise, day, *[(20, 10)] * count)

    async def drawn(*exercises: Exercise, muscles: tuple[Muscle, ...] = ()) -> ChartData:
        settings = replace(
            of(*exercises, show=VOLUME), muscles=muscles, split=Split.MUSCLE, form=BAR
        )
        return await charts.preview(ALICE, settings, TWELVE_WEEKS)

    everything = await drawn()
    assert [(curve.muscle, values(curve)) for curve in everything.curves] == [
        (Muscle.CHEST, [(day, 5)]),
        (Muscle.QUADS, [(day, 4)]),
    ]
    assert keys(everything) == ["muscle:chest", "muscle:quads"]
    # Its owner is told what does not count.
    assert everything.without_muscle == (DIPS,)
    # But not when the muscles do not matter.
    by_exercise = replace(of(show=VOLUME), split=Split.EXERCISE, form=BAR)
    assert (await charts.preview(ALICE, by_exercise, TWELVE_WEEKS)).without_muscle == ()

    # The exercise next to its muscle, which counts it too.
    both = await drawn(SQUAT, BENCH, muscles=(Muscle.CHEST,))
    assert [(c.muscle, c.exercise, values(c)) for c in both.curves] == [
        (Muscle.CHEST, None, [(day, 5)]),
        (None, SQUAT, [(day, 4)]),
        (None, BENCH, [(day, 3)]),
    ]
    assert both.without_muscle == ()
    # A muscle that has no exercise yet has no curve.
    assert (await drawn(muscles=(Muscle.ABS,))).curves == ()

    # Exercises only: each one counts for its muscle, or on its own when it has none.
    chosen = await drawn(DIPS, SQUAT, BENCH)
    assert [(c.muscle, c.exercise, values(c)) for c in chosen.curves] == [
        (Muscle.CHEST, None, [(day, 3)]),
        (Muscle.QUADS, None, [(day, 4)]),
        (None, DIPS, [(day, 5)]),
    ]
    assert chosen.without_muscle == ()


async def test_the_weights_of_a_muscle_are_those_of_its_exercises(
    charts: ChartService, do: DoIt
) -> None:
    do(FLY, weeks_ago(1), (14, 12))
    do(BENCH, weeks_ago(1), (60, 5))
    do(BENCH, weeks_ago(2), (60, 5))
    do(SQUAT, weeks_ago(1), (100, 5))

    data = await charts.preview(ALICE, ChartSettings(muscles=(Muscle.CHEST,)), TWELVE_WEEKS)

    # Never the heaviest of the two. The most practised one comes first.
    assert (data.settled.split, [curve.exercise for curve in data.curves]) == (
        Split.EXERCISE,
        [BENCH, FLY],
    )


async def test_a_curve_for_each_workout(
    charts: ChartService, do: DoIt, work: InMemoryUnitOfWork
) -> None:
    do(BENCH, weeks_ago(2), (60, 5), name="Upper")
    do(BENCH, weeks_ago(1), (100, 5), name="Push")
    do(BENCH, weeks_ago(2), (100, 5), name="Push")

    settings = replace(of(BENCH), split=Split.WORKOUT)
    data = await charts.preview(ALICE, settings, TWELVE_WEEKS)

    assert keys(data) == ["workout:Push", "workout:Upper"]
    assert [(c.workout_name, c.exercise, len(c.points[0])) for c in data.curves] == [
        ("Push", None, 2),
        ("Upper", None, 1),
    ]
    # Those of these logs do not exist any more.
    assert data.workouts == (("Push", True), ("Upper", True))
    only = replace(of(BENCH), workouts=("Upper",))
    data = await charts.preview(ALICE, only, TWELVE_WEEKS)
    assert [values(curve) for curve in data.curves] == [[(weeks_ago(2), 60)]]
    assert len(data.workouts) == 2


async def test_a_workout_is_deleted_once_none_has_its_name(
    charts: ChartService, do: DoIt, work: InMemoryUnitOfWork
) -> None:
    """Two workouts can have the same name, and one of them can be gone."""
    kept = Workout(uuid4(), ALICE.id, "Push", (), CREATED, CREATED)
    work.saved_workouts[kept.id] = kept
    for exercise, method in ((BENCH, DROP_SET), (SQUAT, CLASSIC), (FLY, CLASSIC)):
        do(exercise, weeks_ago(1), (60, 5), method=method)
    mine = do(SQUAT, weeks_ago(1), (60, 5))
    work.saved_workout_logs[mine] = replace(work.saved_workout_logs[mine], workout_id=kept.id)

    data = await charts.preview(ALICE, of(BENCH, SQUAT, FLY), TWELVE_WEEKS)

    assert data.workouts == (("Push", False),)


async def test_the_day_changes_at_midnight_in_france(
    charts: ChartService, clock: FakeClock
) -> None:
    # 23:30 on Sunday in UTC, half past midnight on Monday in Paris.
    clock.advance(timedelta(days=2, hours=11, minutes=30))

    data = await charts.preview(ALICE, of(show=VOLUME), TWELVE_WEEKS)

    assert data.week is not None
    assert (data.ends_on, data.week.starts_on) == (date(2027, 1, 18), date(2027, 1, 18))


async def test_all_the_workouts_together(charts: ChartService, do: DoIt) -> None:
    for exercise, name in ((BENCH, "Push"), (SQUAT, "Legs"), (DIPS, "Push")):
        do(exercise, weeks_ago(1), (20, 10), name=name)

    data = await charts.preview(ALICE, ChartSettings(indicators=(WORKOUTS,)), TWELVE_WEEKS)

    assert (data.settled.split, data.settled.form, data.settled.by) == (Split.ALL, BAR, Step.WEEK)
    assert [(c.key, c.exercise, c.muscle, values(c)) for c in data.curves] == [
        ("all", None, None, [(weeks_ago(1), 3)])
    ]


async def test_a_workout_counts_once_whatever_it_contains(
    charts: ChartService, work: InMemoryUnitOfWork
) -> None:
    log = a_log(
        ALICE,
        (TOP_SET, {BENCH.id: done((100, 3), (80, 8))}),
        (SUPERSET, {FLY.id: done((14, 12)), BENCH.id: done((60, 5))}),
        done_on=weeks_ago(1),
    )
    work.saved_workout_logs[log.id] = log

    settings = replace(ChartSettings(muscles=(Muscle.CHEST,)), indicators=(WORKOUTS, VOLUME))
    [curve] = (await charts.preview(ALICE, settings, TWELVE_WEEKS)).curves

    assert (values(curve), values(curve, 1)) == ([(weeks_ago(1), 1)], [(weeks_ago(1), 4)])


async def test_at_most_six_curves(charts: ChartService, do: DoIt, work: InMemoryUnitOfWork) -> None:
    many = [an_exercise(f"E{n}") for n in range(8)]
    work.saved_exercises |= {each.id: each for each in many}
    for each in many:
        do(each, weeks_ago(1), (20, 10))

    data = await charts.preview(ALICE, of(*reversed(many)), TWELVE_WEEKS)

    # In the order chosen by the owner.
    assert [c.exercise and c.exercise.name for c in data.curves] == [f"E{7 - n}" for n in range(6)]
    assert data.hidden_curves == 2


# The days


async def test_what_each_point_brings_together(charts: ChartService, do: DoIt) -> None:
    # A Tuesday and a Thursday of the same week, then the next month.
    for day, weight in ((date(2026, 12, 1), 60), (date(2026, 12, 3), 65), (date(2027, 1, 4), 70)):
        do(BENCH, day, (weight, 5))
        do(BENCH, day, (50, 5))

    async def drawn(by: Step) -> list[tuple[date, float]]:
        settings = replace(of(BENCH), by=by)
        return values((await charts.preview(ALICE, settings, TWELVE_WEEKS)).curves[0])

    assert await drawn(Step.SESSION) == [
        (date(2026, 12, 1), 60),
        (date(2026, 12, 3), 65),
        (date(2027, 1, 4), 70),
    ]
    assert await drawn(Step.WEEK) == [(date(2026, 11, 30), 65), (date(2027, 1, 4), 70)]
    assert await drawn(Step.MONTH) == [(date(2026, 12, 1), 65), (date(2027, 1, 1), 70)]


@pytest.mark.parametrize(
    ("period", "by", "starts_on"),
    [
        (Period.FOUR_WEEKS, None, weeks_ago(3)),
        (Period.TWELVE_WEEKS, None, weeks_ago(11)),
        (Period.SIX_MONTHS, None, weeks_ago(25)),
        (Period.ONE_YEAR, None, weeks_ago(51)),
        # The Monday of the first workout.
        (Period.ALL, None, weeks_ago(100)),
        # The first month is whole.
        (Period.FOUR_WEEKS, Step.MONTH, date(2026, 12, 1)),
        (Period.ALL, Step.MONTH, date(2025, 2, 1)),
    ],
)
async def test_the_period(
    charts: ChartService, do: DoIt, period: Period, by: Step | None, starts_on: date
) -> None:
    if period is not Period.ALL:
        do(BENCH, starts_on - timedelta(days=1), (50, 5))
    do(BENCH, max(starts_on, weeks_ago(100, 3)), (60, 5))
    settings = replace(of(BENCH), by=by)

    data = await charts.preview(ALICE, settings, period)
    # That of the chart comes before that of the page.
    own = await charts.preview(ALICE, replace(settings, period=period), Period.FOUR_WEEKS)

    assert (data.period, data.starts_on, data.ends_on) == (period, starts_on, TODAY)
    assert own == data
    assert [value for _, value in values(data.curves[0])] == [60]


async def test_nothing_in_the_period(charts: ChartService, do: DoIt) -> None:
    never = await charts.preview(ALICE, of(BENCH), Period.ALL)
    do(BENCH, weeks_ago(20), (60, 5))
    before = await charts.preview(ALICE, of(BENCH), TWELVE_WEEKS)

    assert (never.curves, never.has_history, never.starts_on) == ((), False, weeks_ago(3))
    assert (before.curves, before.has_history) == ((), True)
    assert before.methods == (LiftMethod.CLASSIC,)


async def test_a_week_off_is_a_zero_and_not_a_gap(charts: ChartService, do: DoIt) -> None:
    settings = replace(of(BENCH, show=(VOLUME, INTENSITY)), form=LINE)
    do(BENCH, weeks_ago(3, 2), (60, 1), (60, 1))
    do(BENCH, weeks_ago(1, 4), (30, 1))
    do(BENCH, MONDAY, (60, 1))

    [curve] = (await charts.preview(ALICE, settings, TWELVE_WEEKS)).curves

    # This week waits for its end: it would look like a fall.
    assert values(curve) == [(weeks_ago(3), 2), (weeks_ago(2), 0), (weeks_ago(1), 1)]
    # Nothing was lifted that week, which does not make it easy.
    assert values(curve, 1) == [(weeks_ago(3), 100), (weeks_ago(1), 50)]

    # The weeks without anything at the start of the period are zeros too, when something was done
    # before it.
    do(BENCH, weeks_ago(30), (60, 1))
    [curve] = (await charts.preview(ALICE, settings, Period.SIX_MONTHS)).curves
    assert len(curve.points[0]) == 25
    assert values(curve)[:2] == [(weeks_ago(25), 0), (weeks_ago(24), 0)]
    # 0 cannot be compared with anything.
    assert [p.change for p in curve.points[0]][-4:] == [None, 0, -100, -50]

    # A bar of this week can grow: nobody takes it for a fall.
    [curve] = (await charts.preview(ALICE, replace(settings, form=BAR), TWELVE_WEEKS)).curves
    assert values(curve) == [(weeks_ago(3), 2), (weeks_ago(1), 1), (MONDAY, 1)]


async def test_a_month_that_has_just_started(charts: ChartService, do: DoIt) -> None:
    settings = replace(of(BENCH, show=VOLUME), form=LINE, by=Step.MONTH)
    do(BENCH, date(2026, 11, 20), (60, 1), (60, 1))
    do(BENCH, date(2027, 1, 4), (60, 1))

    [curve] = (await charts.preview(ALICE, settings, TWELVE_WEEKS)).curves

    assert values(curve) == [(date(2026, 11, 1), 2), (date(2026, 12, 1), 0)]


async def test_the_very_first_week_is_shown(charts: ChartService, do: DoIt) -> None:
    do(BENCH, MONDAY, (60, 5))

    settings = replace(of(BENCH, show=VOLUME), form=LINE)
    [curve] = (await charts.preview(ALICE, settings, TWELVE_WEEKS)).curves

    # Better a point too low than an empty chart.
    assert values(curve) == [(MONDAY, 1)]


async def test_the_change_since_the_first_point(charts: ChartService, do: DoIt) -> None:
    for number, weight in ((3, 80), (2, 100), (1, 60)):
        do(BENCH, weeks_ago(number), (weight, 5))

    [curve] = (await charts.preview(ALICE, of(BENCH), TWELVE_WEEKS)).curves

    assert [round(point.change or 0, 2) for point in curve.points[0]] == [0, 25, -25]


# A week, muscle by muscle


async def test_the_sets_of_the_week(charts: ChartService, do: DoIt) -> None:
    settings = ChartSettings(indicators=(VOLUME,))
    # Three weeks ago, then a week off, then last week, then this one.
    do(BENCH, weeks_ago(3, 6), *[(60, 5)] * 6)
    do(SQUAT, weeks_ago(3), *[(100, 5)] * 3)
    do(BENCH, weeks_ago(1), *[(60, 5)] * 3)
    do(BENCH, MONDAY, *[(60, 5)] * 2)
    do(FLY, MONDAY, *[(14, 12)] * 4)
    # A drop set counts each of its steps.
    do(FLY, TODAY, (14, 12), (10, 8), method=DROP_SET)
    do(DIPS, TODAY, (None, 10))

    data = await charts.preview(ALICE, settings, TWELVE_WEEKS)

    assert (data.settled.form, data.curves, data.without_muscle) == (WEEK_FORM, (), (DIPS,))
    assert data.week is not None
    assert (data.week.starts_on, data.week.has_earlier) == (MONDAY, True)
    assert [(row.muscle, row.set_count, row.exercises) for row in data.week.muscles] == [
        (Muscle.CHEST, 8, (("Fly", 6), ("Bench", 2))),
        (Muscle.QUADS, 0, ()),
    ]
    # The three weeks since the first one, without this one.
    assert [row.usual for row in data.week.muscles] == [3, 1]
    # The week goes muscle by muscle, whatever the split.
    assert (
        await charts.preview(ALICE, replace(settings, split=Split.ALL), TWELVE_WEEKS)
    ).without_muscle == (DIPS,)


async def test_an_earlier_week(charts: ChartService, do: DoIt) -> None:
    settings = replace(ChartSettings(indicators=(VOLUME,)), muscles=(Muscle.ABS, Muscle.CHEST))
    settings = replace(settings, form=WEEK_FORM)
    do(BENCH, weeks_ago(20), *[(60, 5)] * 7)
    do(BENCH, weeks_ago(2), *[(60, 5)] * 11)

    async def drawn(week: date | None) -> tuple[date, bool, list[tuple[int, float | None]]]:
        week_data = (await charts.preview(ALICE, settings, TWELVE_WEEKS, week)).week
        assert week_data is not None
        # Those that were chosen are always there.
        assert [row.muscle for row in week_data.muscles] == [Muscle.CHEST, Muscle.ABS]
        rows = [(row.set_count, row.usual) for row in week_data.muscles]
        return week_data.starts_on, week_data.has_earlier, rows

    # The usual week stays that of the period.
    assert await drawn(None) == (MONDAY, True, [(0, 1), (0, 0)])
    assert await drawn(weeks_ago(2, 5)) == (weeks_ago(2), True, [(11, 1), (0, 0)])
    # Older than the period, but not than the first workout.
    assert await drawn(weeks_ago(15)) == (weeks_ago(15), True, [(0, 1), (0, 0)])
    assert await drawn(weeks_ago(20, 6)) == (weeks_ago(20), False, [(7, 1), (0, 0)])
    # The future is this week.
    assert await drawn(date(9999, 12, 31)) == await drawn(None)


async def test_the_first_week_has_no_usual_one(charts: ChartService, do: DoIt) -> None:
    settings = ChartSettings(indicators=(VOLUME,))
    empty = (await charts.preview(ALICE, settings, TWELVE_WEEKS)).week
    do(BENCH, TODAY, (60, 5))
    first = (await charts.preview(ALICE, settings, Period.ALL)).week

    assert empty is not None
    assert (empty.muscles, empty.has_earlier) == ((), False)
    assert first is not None
    assert [(row.set_count, row.usual) for row in first.muscles] == [(1, None)]
    assert first.has_earlier is False


# What a chart shows when nothing else was chosen


@pytest.mark.parametrize(
    ("settings", "split", "form", "by"),
    [
        (of(BENCH), Split.METHOD, LINE, Step.SESSION),
        (of(BENCH, SQUAT), Split.METHOD, LINE, Step.SESSION),
        (ChartSettings(muscles=(Muscle.CHEST,)), Split.EXERCISE, LINE, Step.SESSION),
        (of(show=VOLUME), Split.MUSCLE, WEEK_FORM, Step.WEEK),
        (of(BENCH, show=VOLUME), Split.EXERCISE, BAR, Step.WEEK),
        (of(show=WORKOUTS), Split.ALL, BAR, Step.WEEK),
        (of(show=INTENSITY), Split.ALL, LINE, Step.WEEK),
        (of(show=(VOLUME, INTENSITY)), Split.ALL, LINE, Step.WEEK),
        (of(show=(VOLUME, WORKOUTS)), Split.ALL, BAR, Step.WEEK),
        (of(BENCH, show=(HEAVIEST, VOLUME)), Split.METHOD, LINE, Step.SESSION),
        (
            replace(of(show=VOLUME), muscles=(Muscle.CHEST,)),
            Split.MUSCLE,
            BAR,
            Step.WEEK,
        ),
        (
            replace(of(show=VOLUME), muscles=(Muscle.CHEST, Muscle.ABS)),
            Split.MUSCLE,
            WEEK_FORM,
            Step.WEEK,
        ),
        # What the owner chose.
        (replace(of(BENCH), split=Split.WORKOUT), Split.WORKOUT, LINE, Step.WEEK),
        (replace(of(BENCH), form=BAR), Split.METHOD, BAR, Step.WEEK),
        (replace(of(BENCH), form=BAR, by=Step.MONTH), Split.METHOD, BAR, Step.MONTH),
        # What does not make sense here.
        (replace(of(BENCH), form=WEEK_FORM), Split.METHOD, LINE, Step.SESSION),
        (replace(of(BENCH), split=Split.ALL), Split.METHOD, LINE, Step.SESSION),
        (replace(of(BENCH), split=Split.MUSCLE), Split.METHOD, LINE, Step.SESSION),
        (replace(of(BENCH, SQUAT), split=Split.WORKOUT), Split.METHOD, LINE, Step.SESSION),
        (
            replace(of(BENCH), muscles=(Muscle.QUADS,), split=Split.WORKOUT),
            Split.EXERCISE,
            LINE,
            Step.SESSION,
        ),
    ],
)
def test_what_is_left_open(
    settings: ChartSettings, split: Split, form: ChartForm, by: Step
) -> None:
    found = settled(settings)

    assert (found.split, found.form, found.by) == (split, form, by)
    assert found.split in found.splits
    assert found.form in found.forms


# What can be saved


async def test_creating_a_chart(charts: ChartService, clock: FakeClock, do: DoIt) -> None:
    do(BENCH, weeks_ago(1), (60, 5))
    settings = ChartSettings(
        exercise_ids=(BENCH.id, SQUAT.id),
        muscles=(Muscle.CHEST,),
        methods=(LiftMethod.CLASSIC,),
        workouts=("Push",),
        indicators=(HEAVIEST, BEST_SET),
        split=Split.EXERCISE,
        form=LINE,
        by=Step.WEEK,
        unit=ChartUnit.PERCENT,
        period=Period.ALL,
        goal=Decimal("62.5"),
        points=False,
        trend=True,
        zero=True,
        colors={str(BENCH.id): 3},
    )

    first = await charts.create(ALICE, settings, TWELVE_WEEKS, name="  Bench ")
    second = await charts.create(ALICE, of(SQUAT), TWELVE_WEEKS, name=" ")

    assert (first.chart.name, first.chart.settings, first.chart.position) == ("Bench", settings, 1)
    assert first.exercises == (BENCH, SQUAT)
    assert first.data == await charts.preview(ALICE, settings, TWELVE_WEEKS)
    # The front end writes a name from the settings.
    assert (second.chart.name, second.chart.position) == (None, 2)
    assert first.chart.created_at == first.chart.updated_at == clock.now()
    assert await charts.of_user(ALICE, TWELVE_WEEKS) == [first, second]
    assert await charts.of_user(BOB, TWELVE_WEEKS) == []


@pytest.mark.parametrize(
    "changes",
    [
        {"indicators": ()},
        {"indicators": (HEAVIEST, VOLUME, WORKOUTS)},
        {"indicators": (HEAVIEST, HEAVIEST)},
        {"exercise_ids": (BENCH.id, BENCH.id)},
        {"exercise_ids": tuple(uuid4() for _ in range(21))},
        # Unknown, and that of someone else: the same answer.
        {"exercise_ids": (uuid4(),)},
        {"exercise_ids": (OF_BOB.id,)},
        {"muscles": (Muscle.CHEST, Muscle.CHEST)},
        {"methods": (LiftMethod.CLASSIC, LiftMethod.CLASSIC)},
        {"workouts": ("",)},
        {"workouts": ("a" * 101,)},
        {"workouts": ("Push", " Push ")},
        {"workouts": tuple(f"{n}" for n in range(51))},
        {"goal": Decimal(0)},
        {"goal": Decimal("1.0001")},
        {"colors": {"all": 0}},
        {"colors": {"all": 7}},
        {"colors": {"a" * 121: 1}},
        {"colors": {f"{n}": 1 for n in range(101)}},
    ],
    ids=lambda changes: str(changes)[:60],
)
async def test_what_cannot_be_saved(charts: ChartService, changes: dict[str, Any]) -> None:
    chart = await charts.create(ALICE, of(BENCH), TWELVE_WEEKS)
    settings = replace(of(BENCH), **changes)

    with pytest.raises(InvalidInputError):
        await charts.create(ALICE, settings, TWELVE_WEEKS)
    with pytest.raises(InvalidInputError):
        await charts.update(ALICE, chart.chart.id, TWELVE_WEEKS, **changes)
    with pytest.raises(InvalidInputError):
        await charts.preview(ALICE, settings, TWELVE_WEEKS)
    assert await charts.of_user(ALICE, TWELVE_WEEKS) == [chart]


async def test_a_weight_needs_an_exercise_or_a_muscle(
    charts: ChartService, do: DoIt, work: InMemoryUnitOfWork, clock: FakeClock
) -> None:
    do(BENCH, weeks_ago(1), (60, 5))
    do(SQUAT, weeks_ago(1), (100, 5))
    for show in (HEAVIEST, STRENGTH, BEST_SET, TOTAL, (VOLUME, HEAVIEST)):
        with pytest.raises(NothingToDrawError):
            await charts.create(ALICE, of(show=show), TWELVE_WEEKS)
        # While its owner sets it up, there is just nothing to see.
        data = await charts.preview(ALICE, of(show=show), TWELVE_WEEKS)
        assert (data.curves, data.has_history) == ((), True)
        assert [name for name, _ in data.workouts] == ["Push"]
    for show in (VOLUME, INTENSITY, WORKOUTS, (VOLUME, WORKOUTS)):
        await charts.create(ALICE, of(show=show), TWELVE_WEEKS)

    chart = (await charts.create(ALICE, of(DIPS), TWELVE_WEEKS)).chart
    with pytest.raises(NothingToDrawError):
        await charts.update(ALICE, chart.id, TWELVE_WEEKS, exercise_ids=())
    # Its only exercise has been deleted since: it can still be renamed.
    await ExerciseService(lambda: work, clock).delete(ALICE, DIPS.id)
    renamed = await charts.update(ALICE, chart.id, TWELVE_WEEKS, name="Dips")
    assert (renamed.chart.name, renamed.exercises, renamed.data.curves) == ("Dips", (), ())
    with pytest.raises(NothingToDrawError):
        await charts.update(ALICE, chart.id, TWELVE_WEEKS, indicators=(STRENGTH,))


async def test_editing_a_chart(charts: ChartService, clock: FakeClock, do: DoIt) -> None:
    do(BENCH, weeks_ago(1), (60, 5))
    settings = replace(of(BENCH), goal=Decimal(65), period=Period.ALL)
    before = await charts.create(ALICE, settings, TWELVE_WEEKS, name="Bench")
    clock.advance(timedelta(days=1))

    after = await charts.update(
        ALICE, before.chart.id, TWELVE_WEEKS, goal=None, period=Period.FOUR_WEEKS, trend=True
    )

    assert after.chart == replace(
        before.chart,
        settings=replace(settings, goal=None, period=Period.FOUR_WEEKS, trend=True),
        updated_at=clock.now(),
    )
    assert after.data.period is Period.FOUR_WEEKS
    assert await charts.of_user(ALICE, TWELVE_WEEKS) == [after]


async def test_reordering_and_deleting(charts: ChartService, clock: FakeClock) -> None:
    a, b, c = [(await charts.create(ALICE, of(BENCH), TWELVE_WEEKS)).chart for _ in range(3)]
    clock.advance(timedelta(days=1))

    for wrong in (
        [a.id, b.id],
        [a.id, b.id, b.id],
        [a.id, b.id, uuid4()],
        [a.id, b.id, c.id, c.id],
    ):
        with pytest.raises(InvalidInputError):
            await charts.reorder(ALICE, wrong, TWELVE_WEEKS)
    drawn = await charts.reorder(ALICE, [c.id, b.id, a.id], TWELVE_WEEKS)

    assert [each.chart.id for each in drawn] == [c.id, b.id, a.id]
    # The one that did not move is as it was.
    assert drawn[1].chart == b
    assert drawn == await charts.of_user(ALICE, TWELVE_WEEKS)
    await charts.delete(ALICE, b.id)
    last = await charts.create(ALICE, of(BENCH), TWELVE_WEEKS)
    left = [each.chart for each in await charts.of_user(ALICE, TWELVE_WEEKS)]
    assert [chart.id for chart in left] == [c.id, a.id, last.chart.id]
    # Never at the place of another one.
    assert [chart.position for chart in left] == [1, 3, 4]
    assert await charts.reorder(BOB, [], TWELVE_WEEKS) == []


async def test_too_many_charts(charts: ChartService) -> None:
    for _ in range(MAX_CHARTS):
        await charts.create(ALICE, of(BENCH), TWELVE_WEEKS)

    with pytest.raises(InvalidInputError, match="50"):
        await charts.create(ALICE, of(BENCH), TWELVE_WEEKS)
    assert await charts.create(BOB, of(OF_BOB), TWELVE_WEEKS)


@pytest.mark.parametrize("stranger", [BOB, ADMIN])
async def test_nobody_else_sees_or_changes_them(charts: ChartService, stranger: User) -> None:
    chart = await charts.create(ALICE, of(BENCH), TWELVE_WEEKS)

    for chart_id in (chart.chart.id, uuid4()):
        with pytest.raises(NotFoundError):
            await charts.update(stranger, chart_id, TWELVE_WEEKS, name="Mine")
        with pytest.raises(NotFoundError):
            await charts.delete(stranger, chart_id)
    assert await charts.of_user(stranger, TWELVE_WEEKS) == []
    assert await charts.of_user(ALICE, TWELVE_WEEKS) == [chart]


async def test_only_what_the_owner_did_is_drawn(charts: ChartService, do: DoIt) -> None:
    do(BENCH, weeks_ago(1), (60, 5))
    do(OF_BOB, weeks_ago(1), (200, 5), owner=BOB)

    data = await charts.preview(ALICE, ChartSettings(indicators=(WORKOUTS,)), TWELVE_WEEKS)

    assert values(data.curves[0]) == [(weeks_ago(1), 1)]


async def test_merging_two_exercises_of_the_charts(
    charts: ChartService, work: InMemoryUnitOfWork, clock: FakeClock, do: DoIt
) -> None:
    do(BENCH, weeks_ago(2), (60, 5))
    do(FLY, weeks_ago(1), (62, 5))
    colors = {
        f"{FLY.id}:classic": 2,
        f"{FLY.id}:top_set": 4,
        f"{BENCH.id}:classic": 1,
        "muscle:chest": 5,
        "week": 6,
    }
    both = await charts.create(ALICE, replace(of(FLY, SQUAT, BENCH), colors=colors), TWELVE_WEEKS)
    # In any order.
    colors = dict(reversed(colors.items()))
    same = await charts.create(ALICE, replace(of(BENCH, FLY), colors=colors), TWELVE_WEEKS)
    other = await charts.create(ALICE, of(SQUAT), TWELVE_WEEKS)

    await ExerciseService(lambda: work, clock).merge(ALICE, FLY.id, "bench")

    merged, other_way, untouched = await charts.of_user(ALICE, TWELVE_WEEKS)
    settings = merged.chart.settings
    # At its first place, with one color for each curve.
    assert (merged.chart.id, settings.exercise_ids) == (both.chart.id, (BENCH.id, SQUAT.id))
    assert settings.colors == {
        f"{BENCH.id}:classic": 1,
        f"{BENCH.id}:top_set": 4,
        "muscle:chest": 5,
        "week": 6,
    }
    assert [values(curve) for curve in merged.data.curves] == [
        [(weeks_ago(2), 60), (weeks_ago(1), 62)]
    ]
    assert (other_way.chart.id, other_way.chart.settings.colors) == (
        same.chart.id,
        settings.colors,
    )
    assert untouched.chart == other.chart


async def test_an_exercise_that_left_the_list_stays_on_the_charts(
    charts: ChartService, work: InMemoryUnitOfWork, clock: FakeClock, do: DoIt
) -> None:
    do(BENCH, weeks_ago(1), (60, 5))
    chart = await charts.create(ALICE, of(BENCH), TWELVE_WEEKS)

    await ExerciseService(lambda: work, clock).delete(ALICE, BENCH.id)

    [after] = await charts.of_user(ALICE, TWELVE_WEEKS)
    assert (after.chart, keys(after.data)) == (chart.chart, keys(chart.data))
