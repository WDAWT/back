"""Rules on the charts of the health entries: what can be saved, who sees them, and the numbers."""

from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest

from src.domain.exceptions import InvalidInputError, NotFoundError
from src.domain.model.chart import MAX_CHARTS, ChartUnit, Period
from src.domain.model.health_chart import (
    HealthChartForm,
    HealthChartSettings,
    HealthCurve,
    HealthIndicator,
    HealthStep,
)
from src.domain.model.health_entry import HealthEntry, HealthPeriod
from src.domain.model.user import User
from src.domain.services.health_charts import HealthChartService
from tests.fakes.clock import FakeClock
from tests.fakes.unit_of_work import InMemoryUnitOfWork
from tests.unit.helpers import ADMIN, ALICE, BOB, CREATED

WEIGHT, SLEEP, SLEEP_QUALITY, DIGESTION, STRESS, PAIN, FATIGUE = HealthIndicator
LINE, BAR = HealthChartForm
ENTRY, WEEK, MONTH = HealthStep
# A Friday. The week started on the 11th.
TODAY = date(2027, 1, 15)
MONDAY = date(2027, 1, 11)
DAY = timedelta(days=1)
TWELVE_WEEKS = Period.TWELVE_WEEKS


def weeks_ago(number: int, day: int = 0) -> date:
    """0 is this Monday, and `day` is counted from the Monday."""
    return MONDAY - timedelta(weeks=number) + timedelta(days=day)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def work() -> InMemoryUnitOfWork:
    work = InMemoryUnitOfWork()
    work.saved_users = {user.id: user for user in (ALICE, BOB, ADMIN)}
    return work


@pytest.fixture
def charts(work: InMemoryUnitOfWork, clock: FakeClock) -> HealthChartService:
    return HealthChartService(lambda: work, clock)


def fill_in(
    work: InMemoryUnitOfWork,
    starts_on: date,
    period: HealthPeriod = HealthPeriod.DAY,
    owner: User = ALICE,
    **answers: Any,
) -> None:
    """The weight is given as a text."""
    if "weight_kg" in answers:
        answers["weight_kg"] = Decimal(answers["weight_kg"])
    entry = HealthEntry(uuid4(), owner.id, period, starts_on, CREATED, CREATED, **answers)
    work.saved_health_entries[entry.id] = entry.cleaned()


def of(*indicators: HealthIndicator, **settings: Any) -> HealthChartSettings:
    return HealthChartSettings(indicators or (WEIGHT,), **settings)


def values(curve: HealthCurve) -> list[tuple[date, float]]:
    return [(point.day, round(point.value, 2)) for point in curve.points]


def summary(curve: HealthCurve) -> tuple[float, float | None, float | None]:
    return round(curve.average or -1, 2), curve.lowest, curve.highest


# What is behind each number


async def test_each_indicator(charts: HealthChartService, work: InMemoryUnitOfWork) -> None:
    answers: dict[HealthIndicator, tuple[str, Any]] = {
        WEIGHT: ("weight_kg", "72.45"),
        SLEEP: ("sleep_minutes", 440),
        SLEEP_QUALITY: ("sleep_quality", 7),
        DIGESTION: ("digestion_quality", 8),
        STRESS: ("stress_level", 3),
        PAIN: ("pain_level", 1),
        FATIGUE: ("fatigue_level", 4),
    }
    fill_in(work, TODAY, **dict(answers.values()))

    for indicator, (_, answer) in answers.items():
        [curve] = (await charts.preview(ALICE, of(indicator), TWELVE_WEEKS)).curves
        assert (curve.indicator, values(curve)) == (indicator, [(TODAY, float(answer))])


async def test_no_answer_is_not_a_zero(
    charts: HealthChartService, work: InMemoryUnitOfWork
) -> None:
    fill_in(work, weeks_ago(1), pain_level=0, stress_level=4)
    fill_in(work, weeks_ago(1, 1), stress_level=6)
    fill_in(work, weeks_ago(1, 2), pain_level=4, notes="Tired")

    for by in HealthStep:
        data = await charts.preview(ALICE, of(WEIGHT, STRESS, PAIN, by=by), TWELVE_WEEKS)
        weight, stress, pain = data.curves
        assert (weight.points, weight.average, weight.lowest, weight.highest) == (
            *((), None),
            *(None, None),
        )
        assert summary(stress) == (5, 4, 6)
        assert summary(pain) == (2, 0, 4)
        assert (
            values(pain)
            == {
                ENTRY: [(weeks_ago(1), 0), (weeks_ago(1, 2), 4)],
                WEEK: [(weeks_ago(1), 2)],
                MONTH: [(date(2027, 1, 1), 2)],
            }[by]
        )


async def test_a_week_answers_for_its_seven_days(
    charts: HealthChartService, work: InMemoryUnitOfWork
) -> None:
    # From Monday, December 28 to Sunday, January 3, then the next one.
    fill_in(work, date(2026, 12, 28), HealthPeriod.WEEK, sleep_minutes=420)
    fill_in(work, date(2027, 1, 4), HealthPeriod.WEEK, sleep_minutes=480)

    async def drawn(by: HealthStep) -> HealthCurve:
        [curve] = (await charts.preview(ALICE, of(SLEEP, by=by), TWELVE_WEEKS)).curves
        return curve

    weeks = [(date(2026, 12, 28), 420), (date(2027, 1, 4), 480)]
    assert values(await drawn(ENTRY)) == values(await drawn(WEEK)) == weeks
    # Three days of 420 and seven of 480 in January.
    assert values(await drawn(MONTH)) == [(date(2026, 12, 1), 420), (date(2027, 1, 1), 462)]
    # The same numbers for the period, whatever the points stand for.
    assert {summary(await drawn(by)) for by in HealthStep} == {(450, 420, 480)}


async def test_a_day_wins_over_its_week(
    charts: HealthChartService, work: InMemoryUnitOfWork
) -> None:
    # Written before and after the one of the week.
    fill_in(work, weeks_ago(1), weight_kg="79")
    fill_in(work, weeks_ago(1), HealthPeriod.WEEK, weight_kg="80", stress_level=5)
    fill_in(work, weeks_ago(1, 2), weight_kg="78")
    fill_in(work, weeks_ago(2), HealthPeriod.WEEK, weight_kg="81")

    settings = of(WEIGHT, STRESS)
    weight, stress = (await charts.preview(ALICE, settings, TWELVE_WEEKS)).curves
    by_week, _ = (await charts.preview(ALICE, replace(settings, by=WEEK), TWELVE_WEEKS)).curves

    assert values(weight) == [(weeks_ago(2), 81), (weeks_ago(1), 79), (weeks_ago(1, 2), 78)]
    # Which kind of entry gave each point. The average of a week comes from none in particular.
    assert [point.entry_period for point in weight.points] == [
        HealthPeriod.WEEK,
        HealthPeriod.DAY,
        HealthPeriod.DAY,
    ]
    assert [point.entry_period for point in stress.points] == [HealthPeriod.WEEK]
    assert {point.entry_period for point in by_week.points} == {None}
    # Five days at 80 kg, one at 79 and one at 78.
    assert values(by_week) == [(weeks_ago(2), 81), (weeks_ago(1), 79.57)]
    # That Monday says nothing of the stress, and its week does.
    assert values(stress) == [(weeks_ago(1), 5)]


async def test_nothing_after_today_nor_before_the_period(
    charts: HealthChartService, work: InMemoryUnitOfWork
) -> None:
    fill_in(work, weeks_ago(4, 6), weight_kg="100")
    fill_in(work, weeks_ago(1), HealthPeriod.WEEK, weight_kg="70")
    fill_in(work, MONDAY, HealthPeriod.WEEK, weight_kg="80")
    fill_in(work, TODAY + DAY, weight_kg="100")

    for by in (ENTRY, WEEK):
        [curve] = (await charts.preview(ALICE, of(by=by), Period.FOUR_WEEKS)).curves
        # This week is shown before its end.
        assert values(curve) == [(weeks_ago(1), 70), (MONDAY, 80)]
        # Only five days of this week are over or started.
        assert summary(curve) == (round((7 * 70 + 5 * 80) / 12, 2), 70, 80)


async def test_the_change_since_the_first_point_that_is_not_0(
    charts: HealthChartService, work: InMemoryUnitOfWork
) -> None:
    for day, (pain, weight) in enumerate([(0, "80"), (4, "78"), (6, "82"), (0, "80")]):
        fill_in(work, weeks_ago(1, day), pain_level=pain, weight_kg=weight)

    weight_curve, pain_curve = (await charts.preview(ALICE, of(WEIGHT, PAIN), TWELVE_WEEKS)).curves

    assert [point.change for point in pain_curve.points] == [None, 0, 50, -100]
    assert [round(point.change or 0, 2) for point in weight_curve.points] == [0, -2.5, 2.5, 0]


# When it starts, and what each point stands for


@pytest.mark.parametrize(
    ("period", "by", "starts_on"),
    [
        (Period.FOUR_WEEKS, None, weeks_ago(3)),
        (Period.TWELVE_WEEKS, None, weeks_ago(11)),
        (Period.SIX_MONTHS, WEEK, weeks_ago(25)),
        (Period.ONE_YEAR, None, weeks_ago(51)),
        # The Monday of the first entry with an answer.
        (Period.ALL, None, weeks_ago(100)),
        # The first month is whole.
        (Period.FOUR_WEEKS, MONTH, date(2026, 12, 1)),
        (Period.ALL, MONTH, date(2025, 2, 1)),
    ],
)
async def test_the_period(
    charts: HealthChartService,
    work: InMemoryUnitOfWork,
    period: Period,
    by: HealthStep | None,
    starts_on: date,
) -> None:
    # Says nothing of the weight.
    fill_in(work, weeks_ago(150), pain_level=5)
    if period is not Period.ALL:
        fill_in(work, starts_on - DAY, weight_kg="50")
    fill_in(work, max(starts_on, weeks_ago(100, 3)), weight_kg="60")

    data = await charts.preview(ALICE, of(by=by), period)
    # That of the chart comes before that of the page.
    own = await charts.preview(ALICE, of(by=by, period=period), Period.FOUR_WEEKS)

    assert (data.period, data.starts_on, data.ends_on) == (period, starts_on, TODAY)
    assert own == data
    assert [value for _, value in values(data.curves[0])] == [60]


async def test_nothing_in_the_period(charts: HealthChartService, work: InMemoryUnitOfWork) -> None:
    fill_in(work, weeks_ago(20), pain_level=5)
    never = await charts.preview(ALICE, of(), Period.ALL)
    fill_in(work, weeks_ago(20, 1), weight_kg="70")
    before = await charts.preview(ALICE, of(WEIGHT, SLEEP), TWELVE_WEEKS)

    assert (never.has_history, never.starts_on) == (False, weeks_ago(3))
    assert never.curves == (HealthCurve(WEIGHT, ()),)
    # One curve for each indicator all the same.
    assert before.has_history
    assert before.curves == (HealthCurve(WEIGHT, ()), HealthCurve(SLEEP, ()))


async def test_the_form_decides_what_is_left_open(
    charts: HealthChartService, work: InMemoryUnitOfWork
) -> None:
    fill_in(work, TODAY, weight_kg="70")

    async def settled(**settings: Any) -> HealthStep:
        return (await charts.preview(ALICE, of(**settings), TWELVE_WEEKS)).by

    assert await settled() is ENTRY
    assert await settled(form=BAR) is WEEK
    assert await settled(form=BAR, by=ENTRY) is ENTRY
    assert await settled(form=LINE, by=MONTH) is MONTH


async def test_the_day_changes_at_midnight_in_france(
    charts: HealthChartService, clock: FakeClock
) -> None:
    clock.advance(timedelta(hours=11, minutes=30))

    assert (await charts.preview(ALICE, of(), TWELVE_WEEKS)).ends_on == TODAY + DAY


# What can be saved


async def test_creating_a_chart(
    charts: HealthChartService, clock: FakeClock, work: InMemoryUnitOfWork
) -> None:
    fill_in(work, weeks_ago(1), weight_kg="70", sleep_minutes=440)
    settings = HealthChartSettings(
        indicators=(FATIGUE, WEIGHT, SLEEP),
        form=BAR,
        by=MONTH,
        unit=ChartUnit.PERCENT,
        period=Period.ALL,
        goal=Decimal("68.5"),
        points=False,
        trend=True,
        zero=True,
        # That of an indicator that is not on the chart waits for it.
        colors={WEIGHT: 3, PAIN: 6},
    )

    first = await charts.create(ALICE, settings, TWELVE_WEEKS, name="  Weight ")
    second = await charts.create(ALICE, of(), TWELVE_WEEKS, name=" ")

    # Always in the order of the form.
    ordered = replace(settings, indicators=(WEIGHT, SLEEP, FATIGUE))
    assert (first.chart.name, first.chart.settings, first.chart.position) == ("Weight", ordered, 1)
    assert [curve.indicator for curve in first.data.curves] == [WEIGHT, SLEEP, FATIGUE]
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
        {"indicators": tuple(HealthIndicator)},
        {"indicators": (WEIGHT, SLEEP, WEIGHT)},
        {"goal": Decimal(0)},
        {"goal": Decimal("1.0001")},
        {"colors": {WEIGHT: 0}},
        {"colors": {WEIGHT: 1, SLEEP: 7}},
    ],
    ids=lambda changes: str(changes)[:60],
)
async def test_what_cannot_be_saved(charts: HealthChartService, changes: dict[str, Any]) -> None:
    chart = await charts.create(ALICE, of(), TWELVE_WEEKS)
    settings = replace(of(), **changes)

    with pytest.raises(InvalidInputError):
        await charts.create(ALICE, settings, TWELVE_WEEKS)
    with pytest.raises(InvalidInputError):
        await charts.update(ALICE, chart.chart.id, TWELVE_WEEKS, **changes)
    with pytest.raises(InvalidInputError):
        await charts.preview(ALICE, settings, TWELVE_WEEKS)
    assert await charts.of_user(ALICE, TWELVE_WEEKS) == [chart]


async def test_a_name_that_is_too_long(charts: HealthChartService) -> None:
    chart = await charts.create(ALICE, of(), TWELVE_WEEKS, name="n" * 100)

    with pytest.raises(InvalidInputError):
        await charts.create(ALICE, of(), TWELVE_WEEKS, name="n" * 101)
    with pytest.raises(InvalidInputError):
        await charts.update(ALICE, chart.chart.id, TWELVE_WEEKS, name="n" * 101)
    assert await charts.of_user(ALICE, TWELVE_WEEKS) == [chart]


async def test_editing_a_chart(
    charts: HealthChartService, clock: FakeClock, work: InMemoryUnitOfWork
) -> None:
    fill_in(work, weeks_ago(1), weight_kg="70")
    settings = of(goal=Decimal(65), period=Period.ALL)
    before = await charts.create(ALICE, settings, TWELVE_WEEKS, name="Weight")
    clock.advance(DAY)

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


async def test_reordering_and_deleting(charts: HealthChartService, clock: FakeClock) -> None:
    a, b, c = [(await charts.create(ALICE, of(), TWELVE_WEEKS)).chart for _ in range(3)]
    clock.advance(DAY)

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
    last = await charts.create(ALICE, of(), TWELVE_WEEKS)
    left = [each.chart for each in await charts.of_user(ALICE, TWELVE_WEEKS)]
    assert [chart.id for chart in left] == [c.id, a.id, last.chart.id]
    # Never at the place of another one.
    assert [chart.position for chart in left] == [1, 3, 4]
    assert await charts.reorder(BOB, [], TWELVE_WEEKS) == []


async def test_too_many_charts(charts: HealthChartService) -> None:
    for _ in range(MAX_CHARTS):
        await charts.create(ALICE, of(), TWELVE_WEEKS)

    with pytest.raises(InvalidInputError, match="50"):
        await charts.create(ALICE, of(), TWELVE_WEEKS)
    assert await charts.create(BOB, of(), TWELVE_WEEKS)


@pytest.mark.parametrize("stranger", [BOB, ADMIN])
async def test_nobody_else_sees_or_changes_them(
    charts: HealthChartService, work: InMemoryUnitOfWork, stranger: User
) -> None:
    """Even while the entries themselves are shared."""
    assert ALICE.health_shared
    fill_in(work, weeks_ago(1), weight_kg="70")
    fill_in(work, weeks_ago(1, 1), owner=stranger, weight_kg="90")
    chart = await charts.create(ALICE, of(), TWELVE_WEEKS)

    for chart_id in (chart.chart.id, uuid4()):
        with pytest.raises(NotFoundError):
            await charts.update(stranger, chart_id, TWELVE_WEEKS, name="Mine")
        with pytest.raises(NotFoundError):
            await charts.delete(stranger, chart_id)
    assert await charts.of_user(stranger, TWELVE_WEEKS) == []
    assert await charts.of_user(ALICE, TWELVE_WEEKS) == [chart]
    # Each one draws their own entries.
    assert values(chart.data.curves[0]) == [(weeks_ago(1), 70)]
    [theirs] = (await charts.preview(stranger, of(), TWELVE_WEEKS)).curves
    assert values(theirs) == [(weeks_ago(1, 1), 90)]


async def test_the_numbers_stay_out_of_the_logs(
    charts: HealthChartService, work: InMemoryUnitOfWork
) -> None:
    fill_in(work, TODAY, weight_kg="72.4")

    drawn = await charts.create(ALICE, of(goal=Decimal("68.5")), TWELVE_WEEKS, name="Secret")

    shown = repr(drawn) + repr(drawn.chart) + repr(drawn.data) + repr(drawn.data.curves)
    assert not any(secret in shown for secret in ("72.4", "68.5", "Secret"))
