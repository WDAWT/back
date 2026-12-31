"""What a member wants to see of their training. The numbers are never saved: `chart_data` reads
them from the validated workouts.
"""

from collections.abc import Collection, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import TypedDict
from uuid import UUID

from src.domain.exceptions import InvalidInputError, NothingToDrawError
from src.domain.model.exercise import Muscle
from src.domain.model.quantity import MAX_QUANTITY, is_storable
from src.domain.model.text import clean_required, clean_text
from src.domain.model.workout_log import LiftMethod

MAX_CHARTS = 50
MAX_CHART_EXERCISES = 20
MAX_CHART_WORKOUTS = 50
# Those of the palette of the front end.
COLORS = range(1, 7)
# One for each curve that this chart ever had.
MAX_COLORS = 100
# A prefix, then the name of a workout.
MAX_COLOR_KEY = 120


class Indicator(StrEnum):
    HEAVIEST_WEIGHT = "heaviest_weight"
    # What could be lifted once, from the weight and the repetitions of a set.
    ESTIMATED_STRENGTH = "estimated_strength"
    # The weight of the sets, compared with the estimated strength of that day.
    INTENSITY = "intensity"
    # In sets. Adding up kilos says nothing: a leg press always beats a curl.
    VOLUME = "volume"
    BEST_SET_REPS = "best_set_reps"
    TOTAL_REPS = "total_reps"
    WORKOUTS = "workouts"

    @property
    def mixes(self) -> bool:
        """Whether several exercises and methods add up in it.

        A weight or repetitions do not: 100 kg at the squat and 8 kg at the curl make nothing.
        """
        return self in {Indicator.INTENSITY, Indicator.VOLUME, Indicator.WORKOUTS}


class Split(StrEnum):
    """What each curve stands for."""

    METHOD = "method"
    EXERCISE = "exercise"
    MUSCLE = "muscle"
    WORKOUT = "workout"
    ALL = "all"


class ChartForm(StrEnum):
    LINE = "line"
    BAR = "bar"
    # The sets of one week, muscle by muscle.
    WEEK = "week"


class Step(StrEnum):
    """What each point stands for."""

    SESSION = "session"
    WEEK = "week"
    MONTH = "month"


class ChartUnit(StrEnum):
    REAL = "real"
    # Since the first point.
    PERCENT = "percent"


class Period(StrEnum):
    FOUR_WEEKS = "4w"
    TWELVE_WEEKS = "12w"
    SIX_MONTHS = "6m"
    ONE_YEAR = "1y"
    ALL = "all"

    @property
    def weeks(self) -> int | None:
        """This one included. None for everything."""
        weeks = {
            Period.FOUR_WEEKS: 4,
            Period.TWELVE_WEEKS: 12,
            Period.SIX_MONTHS: 26,
            Period.ONE_YEAR: 52,
        }
        return weeks.get(self)


@dataclass(frozen=True)
class ChartSettings:
    # In the order chosen by the owner.
    exercise_ids: tuple[UUID, ...] = ()
    # Every exercise of these muscles, besides those above.
    muscles: tuple[Muscle, ...] = ()
    # Empty for all of them. The workouts go by their name, which outlives them.
    methods: tuple[LiftMethod, ...] = ()
    workouts: tuple[str, ...] = ()
    # One, or two that are read one above the other.
    indicators: tuple[Indicator, ...] = (Indicator.HEAVIEST_WEIGHT,)
    # None lets the other settings decide: see `settled`.
    split: Split | None = None
    form: ChartForm | None = None
    by: Step | None = None
    unit: ChartUnit = ChartUnit.REAL
    # None follows the page.
    period: Period | None = None
    goal: Decimal | None = None
    # What only changes the drawing.
    points: bool = True
    trend: bool = False
    zero: bool = False
    # For the key of each curve, its place in the palette.
    colors: Mapping[str, int] = field(default_factory=dict)

    @property
    def mixes(self) -> bool:
        return all(indicator.mixes for indicator in self.indicators)

    @property
    def needs_choice(self) -> bool:
        """Of an exercise or a muscle, because there is no single number for all of them."""
        return not (self.exercise_ids or self.muscles or self.mixes)

    def cleaned(self) -> ChartSettings:
        """Ready to be saved: tidies the names and checks the rules."""
        check_choices("exercises", self.exercise_ids, MAX_CHART_EXERCISES)
        check_choices("muscles", self.muscles, len(Muscle))
        check_choices("methods", self.methods, len(LiftMethod))
        workouts = tuple(clean_required("name of a workout", name, 100) for name in self.workouts)
        check_choices("workouts", workouts, MAX_CHART_WORKOUTS)
        check_choices("indicators", self.indicators, 2)
        if not self.indicators:
            raise InvalidInputError("Choose one or two indicators.")
        check_goal(self.goal)
        check_choices("colors", self.colors, MAX_COLORS)
        for key, color in self.colors.items():
            if len(key) > MAX_COLOR_KEY or color not in COLORS:
                raise InvalidInputError(
                    f"A color goes from {COLORS[0]} to {COLORS[-1]}, for the key of a curve."
                )
        return replace(self, workouts=workouts)

    def check_choice(self) -> None:
        if self.needs_choice:
            raise NothingToDrawError

    def merging(self, exercise_id: UUID, into: UUID) -> ChartSettings:
        """The same chart once two exercises are one. The colors of the one that stays win."""

        def renamed(key: str) -> str:
            first, separator, method = key.partition(":")
            return f"{into}{separator}{method}" if first == str(exercise_id) else key

        exercise_ids = (into if each == exercise_id else each for each in self.exercise_ids)
        return replace(
            self,
            exercise_ids=tuple(dict.fromkeys(exercise_ids)),
            colors={renamed(key): color for key, color in self.colors.items()}
            | {key: color for key, color in self.colors.items() if renamed(key) == key},
        )


class ChartChanges(TypedDict, total=False):
    """What the owner edits. A missing field stays as it is."""

    name: str | None
    exercise_ids: tuple[UUID, ...]
    muscles: tuple[Muscle, ...]
    methods: tuple[LiftMethod, ...]
    workouts: tuple[str, ...]
    indicators: tuple[Indicator, ...]
    split: Split | None
    form: ChartForm | None
    by: Step | None
    unit: ChartUnit
    period: Period | None
    goal: Decimal | None
    points: bool
    trend: bool
    zero: bool
    colors: Mapping[str, int]


@dataclass(frozen=True)
class Chart:
    id: UUID
    owner_id: UUID
    # From 1, in the order chosen by the owner.
    position: int
    settings: ChartSettings
    created_at: datetime
    updated_at: datetime
    # None lets the front end write one from the settings, in the language of the reader.
    name: str | None = None

    def cleaned(self) -> Chart:
        return replace(
            self, name=clean_text("name", self.name, 100), settings=self.settings.cleaned()
        )


@dataclass(frozen=True)
class Settled:
    """What a chart shows once the other settings have decided what the owner left open."""

    split: Split
    form: ChartForm
    by: Step
    # What makes sense for this chart, to choose from.
    splits: tuple[Split, ...]
    forms: tuple[ChartForm, ...]


def settled(settings: ChartSettings) -> Settled:
    """A choice that the rest of the chart does not allow any more is the same as no choice."""
    volume_only = settings.indicators == (Indicator.VOLUME,)
    splits = _splits(settings)
    split = settings.split if settings.split in splits else _usual_split(settings, volume_only)

    forms = tuple(ChartForm)
    if not volume_only or settings.exercise_ids:
        forms = ChartForm.LINE, ChartForm.BAR
    if settings.form in forms:
        form = settings.form
    elif ChartForm.WEEK in forms and len(settings.muscles) != 1:
        form = ChartForm.WEEK
    elif set(settings.indicators) <= {Indicator.VOLUME, Indicator.WORKOUTS}:
        form = ChartForm.BAR
    else:
        form = ChartForm.LINE

    adds_up = form is ChartForm.BAR or settings.mixes or split is Split.WORKOUT
    by = settings.by or (Step.WEEK if adds_up else Step.SESSION)
    return Settled(split, form, by, splits, forms)


def _splits(settings: ChartSettings) -> tuple[Split, ...]:
    if settings.mixes:
        return tuple(Split)
    if len(settings.exercise_ids) == 1 and not settings.muscles:
        return Split.METHOD, Split.EXERCISE, Split.WORKOUT
    # The curve of a workout would jump from one exercise to another.
    return Split.METHOD, Split.EXERCISE


def _usual_split(settings: ChartSettings, volume_only: bool) -> Split:
    if not settings.mixes:
        return Split.EXERCISE if settings.muscles else Split.METHOD
    if settings.muscles:
        return Split.MUSCLE
    if settings.exercise_ids:
        return Split.EXERCISE
    return Split.MUSCLE if volume_only else Split.ALL


def check_goal(goal: Decimal | None) -> None:
    if goal is not None and not is_storable(goal):
        raise InvalidInputError(
            f"The goal must be more than 0 and at most {MAX_QUANTITY}, with 3 decimals at most."
        )


def check_choices(name: str, chosen: Collection[object], most: int) -> None:
    if len(chosen) > most:
        raise InvalidInputError(f"A chart has at most {most} {name}.")
    if len(set(chosen)) != len(chosen):
        raise InvalidInputError(f"The same {name} cannot be chosen twice.")
