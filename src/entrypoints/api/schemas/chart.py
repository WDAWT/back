from datetime import date
from decimal import Decimal
from typing import Any, Self
from uuid import UUID

from pydantic import MISSING, BaseModel, ConfigDict, Field

from src.domain.model.chart import (
    COLORS,
    MAX_CHART_EXERCISES,
    MAX_CHART_WORKOUTS,
    MAX_CHARTS,
    MAX_COLOR_KEY,
    MAX_COLORS,
    ChartForm,
    ChartSettings,
    ChartUnit,
    Indicator,
    Period,
    Split,
    Step,
)
from src.domain.model.chart_data import MAX_CURVES, ChartData, Curve, Point, Week
from src.domain.model.exercise import Muscle
from src.domain.model.workout_log import LiftMethod
from src.domain.services.charts import DrawnChart
from src.entrypoints.api.schemas.base import RequestBody, Text
from src.entrypoints.api.schemas.exercise import ExerciseResponse

NAME = "At most 100 characters. `null` to let the application write one from the settings"
EXERCISES = "In the order to show them, each one once"
MUSCLES = "Every exercise of these muscles, besides `exercise_ids`. Empty for none"
METHODS = "Empty for all. The top set and its back-off sets are two different things"
WORKOUTS = "By their name, even if you have deleted them. Empty for all"
INDICATORS = (
    "One, or two that are read one above the other. Without any exercise nor muscle, only"
    " `volume`, `intensity` and `workouts` can be saved: they are the ones that add up"
)
SPLIT = "What each curve stands for. `null` lets the other settings decide"
FORM = "`null` lets the other settings decide"
BY = "What each point stands for. `null` lets the other settings decide"
UNIT = "The real values, or the change since the first point: the answer always has both"
PERIOD = "`null` follows the page"
GOAL = "For the first indicator, in its own unit. More than 0, with at most 3 decimals"
POINTS = "A mark at each point"
TREND = "A smoothed curve"
ZERO = "A scale that starts at 0"
COLOR = (
    f"For the `key` of a curve, its place in the palette, from {COLORS[0]} to {COLORS[-1]}. The key"
    " is `week` for the bars of a week"
)


class ChartSettingsRequest(RequestBody):
    exercise_ids: list[UUID] = Field(
        default=[], max_length=MAX_CHART_EXERCISES, description=EXERCISES
    )
    muscles: list[Muscle] = Field(default=[], max_length=len(Muscle), description=MUSCLES)
    methods: list[LiftMethod] = Field(default=[], max_length=len(LiftMethod), description=METHODS)
    workouts: list[Text] = Field(default=[], max_length=MAX_CHART_WORKOUTS, description=WORKOUTS)
    indicators: list[Indicator] = Field(
        default=[Indicator.HEAVIEST_WEIGHT], min_length=1, max_length=2, description=INDICATORS
    )
    split: Split | None = Field(default=None, description=SPLIT)
    form: ChartForm | None = Field(default=None, description=FORM)
    by: Step | None = Field(default=None, description=BY)
    unit: ChartUnit = Field(default=ChartUnit.REAL, description=UNIT)
    period: Period | None = Field(default=None, description=PERIOD)
    goal: Decimal | None = Field(default=None, description=GOAL)
    points: bool = Field(default=True, description=POINTS)
    trend: bool = Field(default=False, description=TREND)
    zero: bool = Field(default=False, description=ZERO)
    colors: dict[Text, int] = Field(default={}, max_length=MAX_COLORS, description=COLOR)

    def to_settings(self) -> ChartSettings:
        return ChartSettings(**_with_tuples(self.model_dump(exclude={"name"})))


class CreateChartRequest(ChartSettingsRequest):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "name": "Développé couché",
                "exercise_ids": ["6f1c1c0e-6f5e-4f43-9d0a-2f6f2a1f7f10"],
                "indicators": ["heaviest_weight"],
                "goal": 65,
            }
        }
    )

    name: str | None = Field(default=None, description=NAME)


class EditChartRequest(RequestBody):
    model_config = ConfigDict(json_schema_extra={"example": {"period": "6m", "trend": True}})

    name: str | MISSING | None = Field(default=MISSING, description=NAME)
    exercise_ids: list[UUID] | MISSING = Field(
        default=MISSING, max_length=MAX_CHART_EXERCISES, description=EXERCISES
    )
    muscles: list[Muscle] | MISSING = Field(
        default=MISSING, max_length=len(Muscle), description=MUSCLES
    )
    methods: list[LiftMethod] | MISSING = Field(
        default=MISSING, max_length=len(LiftMethod), description=METHODS
    )
    workouts: list[Text] | MISSING = Field(
        default=MISSING, max_length=MAX_CHART_WORKOUTS, description=WORKOUTS
    )
    indicators: list[Indicator] | MISSING = Field(
        default=MISSING, min_length=1, max_length=2, description=INDICATORS
    )
    split: Split | MISSING | None = Field(default=MISSING, description=SPLIT)
    form: ChartForm | MISSING | None = Field(default=MISSING, description=FORM)
    by: Step | MISSING | None = Field(default=MISSING, description=BY)
    unit: ChartUnit | MISSING = Field(default=MISSING, description=UNIT)
    period: Period | MISSING | None = Field(default=MISSING, description=PERIOD)
    goal: Decimal | MISSING | None = Field(default=MISSING, description=GOAL)
    points: bool | MISSING = Field(default=MISSING, description=POINTS)
    trend: bool | MISSING = Field(default=MISSING, description=TREND)
    zero: bool | MISSING = Field(default=MISSING, description=ZERO)
    colors: dict[Text, int] | MISSING = Field(
        default=MISSING, max_length=MAX_COLORS, description=f"Replaces them all. {COLOR}"
    )

    def to_changes(self) -> dict[str, Any]:
        return _with_tuples(self.model_dump())


class ReorderChartsRequest(RequestBody):
    chart_ids: list[UUID] = Field(
        max_length=MAX_CHARTS, description="All your charts, each one once, in the order you want"
    )


class PointResponse(BaseModel):
    day: date = Field(description="The first one of the week or of the month")
    value: float = Field(
        description="In kilograms, in sets, in repetitions, in workouts, or in % for `intensity`"
    )
    change: float | None = Field(
        description="In %, since the first point that is not 0. `null` before it"
    )
    weight_kg: float | None = Field(description="Of the set behind the value, if there is one")
    reps: int | None = Field(description="Of the set behind the value, if there is one")

    @classmethod
    def of(cls, point: Point) -> Self:
        best = point.best
        return cls(
            day=point.day,
            value=round(point.value, 3),
            change=None if point.change is None else round(point.change, 2),
            weight_kg=None if best is None or best.weight_kg is None else float(best.weight_kg),
            reps=None if best is None else best.reps,
        )


class SeriesResponse(BaseModel):
    indicator: Indicator
    points: list[PointResponse] = Field(
        description="From the oldest to the newest. Empty when the indicator needs a weight and"
        " there is none"
    )


class CurveResponse(BaseModel):
    key: str = Field(
        max_length=MAX_COLOR_KEY, description="Always the same for the same curve: see `colors`"
    )
    muscle: Muscle | None
    exercise: ExerciseResponse | None
    method: LiftMethod | None = Field(description="`null` when the curve brings several together")
    has_other_methods: bool = Field(
        description="Whether the exercise was also done with other methods. The curve then follows"
        " the heaviest one only, because a weight only compares with the same method"
    )
    workout: str | None = Field(description="The name of the workout")
    series: list[SeriesResponse] = Field(description="One for each indicator, in the same order")

    @classmethod
    def of(cls, curve: Curve, indicators: tuple[Indicator, ...]) -> Self:
        return cls(
            key=curve.key,
            muscle=curve.muscle,
            exercise=None if curve.exercise is None else ExerciseResponse.of(curve.exercise),
            method=curve.method,
            has_other_methods=curve.has_other_methods,
            workout=curve.workout_name,
            series=[
                SeriesResponse(indicator=each, points=[PointResponse.of(point) for point in points])
                for each, points in zip(indicators, curve.points, strict=True)
            ],
        )


class ExerciseSetsResponse(BaseModel):
    name: str
    sets: int


class MuscleWeekResponse(BaseModel):
    muscle: Muscle
    sets: int = Field(description="Every set counts as one, whatever its weight. Can be 0")
    usual_sets: float | None = Field(
        description="The average week of the period, without the one that has just started. `null`"
        " until a first week is over"
    )
    exercises: list[ExerciseSetsResponse] = Field(description="From the most sets to the least")


class WeekResponse(BaseModel):
    starts_on: date = Field(description="A Monday")
    has_earlier: bool = Field(description="Whether there is something to see in the weeks before")
    muscles: list[MuscleWeekResponse] = Field(description="In the order to show them")

    @classmethod
    def of(cls, week: Week) -> Self:
        return cls(
            starts_on=week.starts_on,
            has_earlier=week.has_earlier,
            muscles=[
                MuscleWeekResponse(
                    muscle=each.muscle,
                    sets=each.set_count,
                    usual_sets=None if each.usual is None else round(each.usual, 2),
                    exercises=[
                        ExerciseSetsResponse(name=name, sets=sets) for name, sets in each.exercises
                    ],
                )
                for each in week.muscles
            ],
        )


class ChartWorkoutResponse(BaseModel):
    name: str
    is_deleted: bool


class ChartDataResponse(BaseModel):
    """The numbers to draw, with what the settings that you left open have become."""

    period: Period
    starts_on: date
    ends_on: date = Field(description="Today")
    split: Split
    form: ChartForm
    by: Step
    splits: list[Split] = Field(description="Those that make sense here. Any other is ignored")
    forms: list[ChartForm] = Field(description="Those that make sense here. Any other is ignored")
    methods: list[LiftMethod] = Field(
        description="Those you have used for these exercises and muscles, to choose from"
    )
    workouts: list[ChartWorkoutResponse] = Field(
        description="Those you have done with these exercises and muscles, to choose from"
    )
    needs_choice: bool = Field(description="Whether an exercise or a muscle is missing")
    has_history: bool = Field(
        description="Whether anything matches the settings, even before the period"
    )
    exercises_without_muscle: list[ExerciseResponse] = Field(
        description="Their sets are not counted, until you say their muscle with `PUT"
        " /users/me/exercises/muscles`. Can contain some that have left your list"
    )
    curves: list[CurveResponse] = Field(
        description=f"At most {MAX_CURVES}, in the order to show them. Empty for a week"
    )
    hidden_curves: int = Field(description="How many there are besides these")
    week: WeekResponse | None = Field(description="Only when `form` is `week`")

    @classmethod
    def of(cls, data: ChartData, settings: ChartSettings) -> Self:
        return cls(
            period=data.period,
            starts_on=data.starts_on,
            ends_on=data.ends_on,
            split=data.settled.split,
            form=data.settled.form,
            by=data.settled.by,
            splits=list(data.settled.splits),
            forms=list(data.settled.forms),
            methods=list(data.methods),
            workouts=[
                ChartWorkoutResponse(name=name, is_deleted=is_deleted)
                for name, is_deleted in data.workouts
            ],
            needs_choice=settings.needs_choice,
            has_history=data.has_history,
            exercises_without_muscle=[ExerciseResponse.of(each) for each in data.without_muscle],
            curves=[CurveResponse.of(curve, settings.indicators) for curve in data.curves],
            hidden_curves=data.hidden_curves,
            week=None if data.week is None else WeekResponse.of(data.week),
        )


class ChartResponse(BaseModel):
    id: UUID
    name: str | None = Field(description="`null` when you gave none")
    exercises: list[ExerciseResponse] = Field(description="In the order you chose")
    muscles: list[Muscle]
    methods: list[LiftMethod] = Field(description="Empty for all")
    workouts: list[str] = Field(description="Empty for all")
    indicators: list[Indicator]
    split: Split | None
    form: ChartForm | None
    by: Step | None
    unit: ChartUnit
    period: Period | None = Field(description="`null` when it follows the page")
    goal: float | None
    points: bool
    trend: bool
    zero: bool
    colors: dict[str, int]
    data: ChartDataResponse

    @classmethod
    def of(cls, drawn: DrawnChart) -> Self:
        chart, settings = drawn.chart, drawn.chart.settings
        return cls(
            id=chart.id,
            name=chart.name,
            exercises=[ExerciseResponse.of(each) for each in drawn.exercises],
            muscles=list(settings.muscles),
            methods=list(settings.methods),
            workouts=list(settings.workouts),
            indicators=list(settings.indicators),
            split=settings.split,
            form=settings.form,
            by=settings.by,
            unit=settings.unit,
            period=settings.period,
            goal=None if settings.goal is None else float(settings.goal),
            points=settings.points,
            trend=settings.trend,
            zero=settings.zero,
            colors=dict(settings.colors),
            data=ChartDataResponse.of(drawn.data, settings),
        )


def _with_tuples(fields: dict[str, Any]) -> dict[str, Any]:
    """As the use cases expect them."""
    return {
        name: tuple(value) if isinstance(value, list) else value for name, value in fields.items()
    }
