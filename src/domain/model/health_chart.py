"""What a member wants to see of their health entries, and its numbers.

They are never saved: they come from the entries each time.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from statistics import fmean
from typing import TypedDict
from uuid import UUID

from src.domain.exceptions import InvalidInputError
from src.domain.model.chart import COLORS, ChartUnit, Period, check_choices, check_goal
from src.domain.model.chart_data import Point, monday_of, start_of, with_changes
from src.domain.model.health_entry import HealthEntry, HealthPeriod
from src.domain.model.text import clean_text

# One color for each: more curves than this cannot be told apart.
MAX_INDICATORS = len(COLORS)


class HealthIndicator(StrEnum):
    """In the order of the form, which is also the one of the curves."""

    WEIGHT = "weight"
    SLEEP_DURATION = "sleep_duration"
    SLEEP_QUALITY = "sleep_quality"
    DIGESTION_QUALITY = "digestion_quality"
    STRESS_LEVEL = "stress_level"
    PAIN_LEVEL = "pain_level"
    FATIGUE_LEVEL = "fatigue_level"

    def answer(self, entry: HealthEntry) -> Decimal | int | None:
        match self:
            case HealthIndicator.WEIGHT:
                return entry.weight_kg
            case HealthIndicator.SLEEP_DURATION:
                return entry.sleep_minutes
            case HealthIndicator.SLEEP_QUALITY:
                return entry.sleep_quality
            case HealthIndicator.DIGESTION_QUALITY:
                return entry.digestion_quality
            case HealthIndicator.STRESS_LEVEL:
                return entry.stress_level
            case HealthIndicator.PAIN_LEVEL:
                return entry.pain_level
            case HealthIndicator.FATIGUE_LEVEL:
                return entry.fatigue_level


class HealthChartForm(StrEnum):
    LINE = "line"
    BAR = "bar"


class HealthStep(StrEnum):
    """What each point stands for."""

    ENTRY = "entry"
    WEEK = "week"
    MONTH = "month"


# The goal can be a weight, and the numbers are health data: like the entries, all of this is kept
# out of repr(), which can end up in logs.
@dataclass(frozen=True, repr=False)
class HealthChartSettings:
    # Always in the order of `HealthIndicator`.
    indicators: tuple[HealthIndicator, ...] = (HealthIndicator.WEIGHT,)
    form: HealthChartForm = HealthChartForm.LINE
    # None lets the form decide: see `settled_by`.
    by: HealthStep | None = None
    unit: ChartUnit = ChartUnit.REAL
    # None follows the page.
    period: Period | None = None
    # For the first indicator.
    goal: Decimal | None = None
    # What only changes the drawing.
    points: bool = True
    trend: bool = False
    zero: bool = False
    # Their places in the palette. An indicator that leaves the chart finds its color again.
    colors: Mapping[HealthIndicator, int] = field(default_factory=dict)

    @property
    def settled_by(self) -> HealthStep:
        """One bar for each day of a year could not be read."""
        if self.by is not None:
            return self.by
        return HealthStep.WEEK if self.form is HealthChartForm.BAR else HealthStep.ENTRY

    def cleaned(self) -> HealthChartSettings:
        """Ready to be saved: checks the rules, and puts the indicators in order."""
        if not self.indicators:
            raise InvalidInputError("Choose at least one indicator.")
        check_choices("indicators", self.indicators, MAX_INDICATORS)
        check_goal(self.goal)
        if any(color not in COLORS for color in self.colors.values()):
            raise InvalidInputError(f"A color goes from {COLORS[0]} to {COLORS[-1]}.")
        return replace(
            self, indicators=tuple(each for each in HealthIndicator if each in self.indicators)
        )


class HealthChartChanges(TypedDict, total=False):
    """What the owner edits. A missing field stays as it is."""

    name: str | None
    indicators: tuple[HealthIndicator, ...]
    form: HealthChartForm
    by: HealthStep | None
    unit: ChartUnit
    period: Period | None
    goal: Decimal | None
    points: bool
    trend: bool
    zero: bool
    colors: Mapping[HealthIndicator, int]


@dataclass(frozen=True, repr=False)
class HealthChart:
    id: UUID
    owner_id: UUID
    # From 1, in the order chosen by the owner.
    position: int
    settings: HealthChartSettings
    created_at: datetime
    updated_at: datetime
    # None lets the front end write one from the settings, in the language of the reader.
    name: str | None = None

    def cleaned(self) -> HealthChart:
        return replace(
            self, name=clean_text("name", self.name, 100), settings=self.settings.cleaned()
        )


@dataclass(frozen=True, repr=False)
class HealthPoint(Point):
    # What the entry behind it covers. None for the average of a week or of a month.
    entry_period: HealthPeriod | None = None


@dataclass(frozen=True, repr=False)
class HealthCurve:
    indicator: HealthIndicator
    # Empty without any answer in the period.
    points: tuple[HealthPoint, ...]
    # Of the days with an answer, whatever the points stand for. None without any.
    average: float | None = None
    lowest: float | None = None
    highest: float | None = None


@dataclass(frozen=True, repr=False)
class HealthChartData:
    by: HealthStep
    period: Period
    starts_on: date
    ends_on: date
    # Whether one of the indicators was ever answered, even before the period.
    has_history: bool
    # One for each indicator, in the same order.
    curves: tuple[HealthCurve, ...]


class HealthHistory:
    """The answers of a member, read once for all their charts."""

    def __init__(self, entries: Iterable[HealthEntry]) -> None:
        # The days last, so that the answer of a day replaces the one of its week.
        self._entries = sorted(entries, key=lambda entry: entry.period is HealthPeriod.DAY)
        self._answers: dict[HealthIndicator, _Answers] = {}

    def draw(
        self, settings: HealthChartSettings, *, today: date, page_period: Period
    ) -> HealthChartData:
        by, period = settings.settled_by, settings.period or page_period
        answers = [self._answers_to(indicator) for indicator in settings.indicators]
        first_on = min((min(each.by_entry) for each in answers if each.by_entry), default=None)
        starts_on = start_of(period, today, first_on, by_month=by is HealthStep.MONTH)
        return HealthChartData(
            by=by,
            period=period,
            starts_on=starts_on,
            ends_on=today,
            has_history=first_on is not None,
            curves=tuple(
                _curve(indicator, each, by, starts_on, today)
                for indicator, each in zip(settings.indicators, answers, strict=True)
            ),
        )

    def _answers_to(self, indicator: HealthIndicator) -> _Answers:
        if indicator not in self._answers:
            self._answers[indicator] = _Answers.to(indicator, self._entries)
        return self._answers[indicator]


@dataclass(frozen=True, repr=False)
class _Answers:
    # On the day of the entry, or on the Monday of its week.
    by_entry: Mapping[date, HealthPoint]
    # A week answers for each of its seven days, except those that have their own answer.
    by_day: Mapping[date, float]

    @classmethod
    def to(cls, indicator: HealthIndicator, entries: Sequence[HealthEntry]) -> _Answers:
        """No answer is not a 0: it gives nothing. The entries of the weeks come first."""
        by_entry: dict[date, HealthPoint] = {}
        by_day: dict[date, float] = {}
        for entry in entries:
            answer = indicator.answer(entry)
            if answer is None:
                continue
            by_entry[entry.starts_on] = HealthPoint(
                entry.starts_on, float(answer), entry_period=entry.period
            )
            for n in range(7 if entry.period is HealthPeriod.WEEK else 1):
                by_day[entry.starts_on + timedelta(days=n)] = float(answer)
        return cls(by_entry, by_day)


def _curve(
    indicator: HealthIndicator, answers: _Answers, by: HealthStep, starts_on: date, today: date
) -> HealthCurve:
    days = {day: value for day, value in answers.by_day.items() if starts_on <= day <= today}
    if not days:
        return HealthCurve(indicator, points=())
    if by is HealthStep.ENTRY:
        points = [point for day, point in answers.by_entry.items() if starts_on <= day <= today]
    else:
        # The week and the month that are not over are shown too: an average that is not complete
        # does not look like a fall, as a sum would.
        together = defaultdict[date, list[float]](list)
        for day, value in days.items():
            first_day = monday_of(day) if by is HealthStep.WEEK else day.replace(day=1)
            together[first_day].append(value)
        points = [HealthPoint(day, fmean(values)) for day, values in together.items()]
    return HealthCurve(
        indicator,
        with_changes(sorted(points, key=lambda point: point.day)),
        average=fmean(days.values()),
        lowest=min(days.values()),
        highest=max(days.values()),
    )
