"""The days of each user: their meals and their workout, each at its time."""

from http import HTTPStatus
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from src.entrypoints.api.deps import CurrentUser, Limit, Services
from src.entrypoints.api.errors import ErrorResponse, error
from src.entrypoints.api.schemas.diet_day import (
    CreateDietDayRequest,
    DietDayResponse,
    EditDietDayRequest,
    LatestDietDay,
    ReorderDietDaysRequest,
)

ERROR = {"model": ErrorResponse}
INVALID = error(
    "empty_day", "repeated_meal", "missing_workout", "invalid_input", "validation_error"
)
router = APIRouter(tags=["diet days"])


# The routes under /users/me come before /users/{user_id}, which would take "me" for an identifier.


@router.get("/users/me/diet-days", summary="Read your own diet days", responses={401: ERROR})
async def read_my_diet_days(user: CurrentUser, services: Services) -> list[DietDayResponse]:
    """In the order you chose."""
    days = await services.diet_days.of_user(user.id)
    return [DietDayResponse.of(day, services.images) for day in days]


@router.put("/users/me/diet-days/order", summary="Reorder your diet days", responses={401: ERROR})
async def reorder_diet_days(
    body: ReorderDietDaysRequest, user: CurrentUser, services: Services
) -> list[DietDayResponse]:
    """The first one is the one that the home page opens."""
    days = await services.diet_days.reorder(user, body.diet_day_ids)
    return [DietDayResponse.of(day, services.images) for day in days]


@router.get(
    "/users/{user_id}/diet-days",
    summary="Read the diet days of a user",
    responses={404: ERROR},
)
async def read_diet_days(user_id: UUID, services: Services) -> list[DietDayResponse]:
    """In the order this user chose."""
    days = await services.diet_days.of_user(user_id)
    return [DietDayResponse.of(day, services.images) for day in days]


@router.get("/diet-days", summary="Read the latest diet days")
async def read_latest_diet_days(
    services: Services,
    limit: Limit = 3,
    exclude_owner_id: Annotated[
        UUID | None, Query(description="Leaves out the days of this user, such as yourself")
    ] = None,
) -> list[LatestDietDay]:
    """Of everyone, each with its owner, from the newest to the oldest."""
    latest = await services.diet_days.latest(limit, exclude_owner_id)
    return [LatestDietDay.with_owner(day, owner, services.images) for day, owner in latest]


@router.get("/diet-days/{diet_day_id}", summary="Read a diet day", responses={404: ERROR})
async def read_diet_day(diet_day_id: UUID, services: Services) -> DietDayResponse:
    return DietDayResponse.of(await services.diet_days.get(diet_day_id), services.images)


@router.post(
    "/diet-days",
    summary="Create a diet day",
    status_code=HTTPStatus.CREATED,
    responses={401: ERROR, 422: INVALID},
)
async def create_diet_day(
    body: CreateDietDayRequest, user: CurrentUser, services: Services
) -> DietDayResponse:
    """It comes after your other days. Its `kind` decides what it contains:

    | `kind` | Meals | Workout |
    |---|---|---|
    | `diet` (OFF) | at least one | none |
    | `diet_and_training` (ON) | at least one | one |
    | `training` | none | one |
    """
    diet_day = await services.diet_days.create(user, **body.model_dump())
    return DietDayResponse.of(diet_day, services.images)


@router.patch(
    "/diet-days/{diet_day_id}",
    summary="Edit one of your diet days",
    responses={401: ERROR, 403: ERROR, 404: ERROR, 422: INVALID},
)
async def edit_diet_day(
    diet_day_id: UUID, body: EditDietDayRequest, user: CurrentUser, services: Services
) -> DietDayResponse:
    """Send only what changes. `meals` is sent whole.

    With another `kind`, also send what it needs and empty what it cannot have: `"meals": []` for a
    `training` day, `"workout": null` for a `diet` one. Nothing disappears without a word.
    """
    diet_day = await services.diet_days.update(user, diet_day_id, **body.model_dump())
    return DietDayResponse.of(diet_day, services.images)


@router.delete(
    "/diet-days/{diet_day_id}",
    summary="Delete a diet day",
    status_code=HTTPStatus.NO_CONTENT,
    responses={401: ERROR, 403: ERROR, 404: ERROR},
)
async def delete_diet_day(diet_day_id: UUID, user: CurrentUser, services: Services) -> None:
    """Its meals and its workout stay. An admin can delete the days of others."""
    await services.diet_days.delete(user, diet_day_id)
