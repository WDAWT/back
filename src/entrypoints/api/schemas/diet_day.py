import re
from datetime import datetime, time
from typing import Annotated, Self
from uuid import UUID

from pydantic import (
    MISSING,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PlainSerializer,
    WithJsonSchema,
)

from src.domain.model.diet_day import MAX_MEALS, DayKind, DayWorkout, DietDay
from src.domain.model.user import User
from src.domain.services.images import ImageService
from src.entrypoints.api.schemas.base import RequestBody
from src.entrypoints.api.schemas.meal import EXAMPLE_ID, MealResponse
from src.entrypoints.api.schemas.nutrition import TotalsResponse
from src.entrypoints.api.schemas.workout import WorkoutResponse

NAME = "1 to 100 characters"
DESCRIPTION = "At most 2000 characters, such as when you follow it"
MEALS = (
    "Meals of your own, in any order. The same one can come back at another time."
    f" From 1 to {MAX_MEALS}, or none in a `training` day."
)
KIND = "Meals only (OFF), meals and a workout (ON), or a workout only"
WORKOUT = "One of your own workouts. Required unless the day is a `diet` one, which has none."
HOURS_AND_MINUTES = "([01][0-9]|2[0-3]):[0-5][0-9]"


def _read_time(value: object) -> object:
    if isinstance(value, time):
        return value
    # Pydantic would also accept seconds, a time zone or a number.
    if not isinstance(value, str) or not re.fullmatch(HOURS_AND_MINUTES, value):
        raise ValueError("must be a time such as 08:00")
    return time.fromisoformat(value)


TimeOfDay = Annotated[
    time,
    BeforeValidator(_read_time),
    PlainSerializer(lambda value: value.strftime("%H:%M"), return_type=str, when_used="json"),
    WithJsonSchema(
        {
            "type": "string",
            "pattern": f"^{HOURS_AND_MINUTES}$",
            "examples": ["08:00"],
            "description": "Hours and minutes, without a date or a time zone",
        }
    ),
]


class MealTimeRequest(RequestBody):
    time: TimeOfDay
    meal_id: UUID


class WorkoutTimeRequest(RequestBody):
    time: TimeOfDay
    workout_id: UUID


class CreateDietDayRequest(RequestBody):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "name": "Journée ON",
                "kind": "diet_and_training",
                "meals": [{"time": "08:00", "meal_id": EXAMPLE_ID}],
                "workout": {"time": "18:00", "workout_id": EXAMPLE_ID},
            }
        }
    )

    name: str = Field(description=NAME)
    description: str | None = Field(default=None, description=DESCRIPTION)
    kind: DayKind = Field(default=DayKind.DIET, description=KIND)
    meals: list[MealTimeRequest] = Field(default=[], max_length=MAX_MEALS, description=MEALS)
    workout: WorkoutTimeRequest | None = Field(default=None, description=WORKOUT)


class EditDietDayRequest(RequestBody):
    model_config = ConfigDict(json_schema_extra={"example": {"name": "Journée OFF"}})

    name: str | MISSING = Field(default=MISSING, description=NAME)
    description: str | MISSING | None = Field(default=MISSING, description=DESCRIPTION)
    kind: DayKind | MISSING = Field(default=MISSING, description=KIND)
    meals: list[MealTimeRequest] | MISSING = Field(
        default=MISSING, max_length=MAX_MEALS, description=f"Replaces the whole list. {MEALS}"
    )
    workout: WorkoutTimeRequest | MISSING | None = Field(default=MISSING, description=WORKOUT)


class ReorderDietDaysRequest(RequestBody):
    diet_day_ids: list[UUID] = Field(description="All your days, each one once")


class DayMealResponse(BaseModel):
    time: TimeOfDay
    meal: MealResponse


class DayWorkoutResponse(BaseModel):
    time: TimeOfDay
    workout: WorkoutResponse | None = Field(
        description="`null` once it is deleted: its owner has to choose another one"
    )

    @classmethod
    def of(cls, planned: DayWorkout) -> Self:
        workout = planned.workout
        return cls(
            time=planned.time, workout=None if workout is None else WorkoutResponse.of(workout)
        )


class DietDayResponse(BaseModel):
    id: UUID
    owner_id: UUID
    name: str
    description: str | None
    created_at: datetime
    kind: DayKind = Field(description=KIND)
    meals: list[DayMealResponse] = Field(description="In the order of their times")
    workout: DayWorkoutResponse | None = Field(description="`null` for a `diet` day")
    totals: TotalsResponse

    @classmethod
    def of(cls, diet_day: DietDay, images: ImageService) -> Self:
        return cls(
            id=diet_day.id,
            owner_id=diet_day.owner_id,
            name=diet_day.name,
            description=diet_day.description,
            created_at=diet_day.created_at,
            kind=diet_day.kind,
            meals=[
                DayMealResponse(time=each.time, meal=MealResponse.of(each.meal, images))
                for each in diet_day.meals
            ],
            workout=None if diet_day.workout is None else DayWorkoutResponse.of(diet_day.workout),
            totals=TotalsResponse.of(diet_day.totals),
        )


class DietDayOwner(BaseModel):
    """Public, like `PublicProfile`: never add a private field."""

    id: UUID
    username: str
    avatar_url: str | None


class LatestDietDay(DietDayResponse):
    owner: DietDayOwner

    @classmethod
    def with_owner(cls, diet_day: DietDay, owner: User, images: ImageService) -> Self:
        return cls(
            **dict(DietDayResponse.of(diet_day, images)),
            owner=DietDayOwner(
                id=owner.id, username=owner.username, avatar_url=images.url(owner.avatar_key)
            ),
        )
