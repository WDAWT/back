from datetime import date
from decimal import Decimal
from typing import Any, Self
from uuid import UUID

from pydantic import MISSING, BaseModel, ConfigDict, Field

from src.domain.model.chart import COLORS, ChartUnit, Period
from src.domain.model.health_chart import (
    MAX_INDICATORS,
    HealthChartData,
    HealthChartForm,
    HealthChartSettings,
    HealthCurve,
    HealthIndicator,
    HealthPoint,
    HealthStep,
)
from src.domain.model.health_entry import HealthPeriod
from src.domain.services.health_charts import DrawnHealthChart
from src.entrypoints.api.schemas.base import RequestBody
from src.entrypoints.api.schemas.chart import (
    GOAL,
    NAME,
    PERIOD,
    POINTS,
    TREND,
    UNIT,
    ZERO,
    with_tuples,
)

INDICATORS = "Each one once. Always kept in the order of this list of values"
BY = (
    "What each point stands for: an entry, or the average of the days of a week or of a month."
    " `null` for the weeks with bars, and for the entries with a line"
)
COLOR = f"For an indicator, its place in the palette, from {COLORS[0]} to {COLORS[-1]}"
OF_THE_PERIOD = (
    "Of the days of the period that have an answer, in the unit of `value`. An entry of a week"
    " answers for its seven days. `null` without any point"
)


class HealthChartSettingsRequest(RequestBody):
    indicators: list[HealthIndicator] = Field(
        default=[HealthIndicator.WEIGHT],
        min_length=1,
        max_length=MAX_INDICATORS,
        description=INDICATORS,
    )
    form: HealthChartForm = Field(default=HealthChartForm.LINE)
    by: HealthStep | None = Field(default=None, description=BY)
    unit: ChartUnit = Field(default=ChartUnit.REAL, description=UNIT)
    period: Period | None = Field(default=None, description=PERIOD)
    goal: Decimal | None = Field(default=None, description=GOAL)
    points: bool = Field(default=True, description=POINTS)
    trend: bool = Field(default=False, description=TREND)
    zero: bool = Field(default=False, description=ZERO)
    colors: dict[HealthIndicator, int] = Field(default={}, description=COLOR)

    def to_settings(self) -> HealthChartSettings:
        return HealthChartSettings(**with_tuples(self.model_dump(exclude={"name"})))


class CreateHealthChartRequest(HealthChartSettingsRequest):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "name": "Poids et sommeil",
                "indicators": ["weight", "sleep_duration"],
                "by": "week",
                "goal": 70,
            }
        }
    )

    name: str | None = Field(default=None, description=NAME)


class EditHealthChartRequest(RequestBody):
    model_config = ConfigDict(json_schema_extra={"example": {"period": "6m", "trend": True}})

    name: str | MISSING | None = Field(default=MISSING, description=NAME)
    indicators: list[HealthIndicator] | MISSING = Field(
        default=MISSING, min_length=1, max_length=MAX_INDICATORS, description=INDICATORS
    )
    form: HealthChartForm | MISSING = Field(default=MISSING)
    by: HealthStep | MISSING | None = Field(default=MISSING, description=BY)
    unit: ChartUnit | MISSING = Field(default=MISSING, description=UNIT)
    period: Period | MISSING | None = Field(default=MISSING, description=PERIOD)
    goal: Decimal | MISSING | None = Field(default=MISSING, description=GOAL)
    points: bool | MISSING = Field(default=MISSING, description=POINTS)
    trend: bool | MISSING = Field(default=MISSING, description=TREND)
    zero: bool | MISSING = Field(default=MISSING, description=ZERO)
    colors: dict[HealthIndicator, int] | MISSING = Field(
        default=MISSING, description=f"Replaces them all. {COLOR}"
    )

    def to_changes(self) -> dict[str, Any]:
        return with_tuples(self.model_dump())


class HealthPointResponse(BaseModel):
    day: date = Field(
        description="That of the entry, the Monday of its week, or the first one of the week or of"
        " the month"
    )
    value: float = Field(
        description="In kilograms for `weight`, in minutes for `sleep_duration`, out of 10 for the"
        " others"
    )
    change: float | None = Field(
        description="In %, since the first point that is not 0. `null` before it"
    )
    entry_period: HealthPeriod | None = Field(
        description="What the entry behind the point covers, when `by` is `entry`. `null` for the"
        " average of a week or of a month"
    )

    @classmethod
    def of(cls, point: HealthPoint) -> Self:
        return cls(
            day=point.day,
            value=round(point.value, 3),
            change=None if point.change is None else round(point.change, 2),
            entry_period=point.entry_period,
        )


class HealthCurveResponse(BaseModel):
    indicator: HealthIndicator
    points: list[HealthPointResponse] = Field(
        description="From the oldest to the newest. A day without an answer has none"
    )
    average: float | None = Field(description=OF_THE_PERIOD)
    lowest: float | None = Field(description=OF_THE_PERIOD)
    highest: float | None = Field(description=OF_THE_PERIOD)

    @classmethod
    def of(cls, curve: HealthCurve) -> Self:
        return cls(
            indicator=curve.indicator,
            points=[HealthPointResponse.of(point) for point in curve.points],
            average=None if curve.average is None else round(curve.average, 3),
            lowest=curve.lowest,
            highest=curve.highest,
        )


class HealthChartDataResponse(BaseModel):
    """The numbers to draw, with what the settings that you left open have become."""

    period: Period
    starts_on: date
    ends_on: date = Field(description="Today")
    by: HealthStep
    has_history: bool = Field(
        description="Whether one of the indicators was ever answered, even before the period"
    )
    curves: list[HealthCurveResponse] = Field(
        description="One for each indicator, in the same order, even without any point"
    )

    @classmethod
    def of(cls, data: HealthChartData) -> Self:
        return cls(
            period=data.period,
            starts_on=data.starts_on,
            ends_on=data.ends_on,
            by=data.by,
            has_history=data.has_history,
            curves=[HealthCurveResponse.of(curve) for curve in data.curves],
        )


class HealthChartResponse(BaseModel):
    id: UUID
    name: str | None = Field(description="`null` when you gave none")
    indicators: list[HealthIndicator]
    form: HealthChartForm
    by: HealthStep | None = Field(description="`null` when the form decides: see that of `data`")
    unit: ChartUnit
    period: Period | None = Field(description="`null` when it follows the page")
    goal: float | None
    points: bool
    trend: bool
    zero: bool
    colors: dict[HealthIndicator, int]
    data: HealthChartDataResponse

    @classmethod
    def of(cls, drawn: DrawnHealthChart) -> Self:
        chart, settings = drawn.chart, drawn.chart.settings
        return cls(
            id=chart.id,
            name=chart.name,
            indicators=list(settings.indicators),
            form=settings.form,
            by=settings.by,
            unit=settings.unit,
            period=settings.period,
            goal=None if settings.goal is None else float(settings.goal),
            points=settings.points,
            trend=settings.trend,
            zero=settings.zero,
            colors=dict(settings.colors),
            data=HealthChartDataResponse.of(drawn.data),
        )
