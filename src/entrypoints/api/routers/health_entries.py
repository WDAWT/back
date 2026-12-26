"""How members felt, on a day or during a week. Only for those who have an account.

Not to be confused with `health.py`, which tells whether the API works.
"""

from http import HTTPStatus
from uuid import UUID

from fastapi import APIRouter

from src.entrypoints.api.deps import CurrentUser, Limit, Offset, Services
from src.entrypoints.api.errors import error
from src.entrypoints.api.schemas.health_entry import (
    CreateHealthEntryRequest,
    EditHealthEntryRequest,
    HealthEntriesPage,
    HealthEntryResponse,
    HealthPeriodsResponse,
)

UNKNOWN, FORBIDDEN = error("not_found"), error("forbidden")
INVALID = "empty_health_entry", "invalid_input", "validation_error"
router = APIRouter(tags=["health entries"], responses={401: error("invalid_access_token")})


# The routes under /users/me come before /users/{user_id}, which would take "me" for an identifier.


@router.get("/users/me/health-entries", summary="Read your own health entries")
async def read_my_health_entries(
    user: CurrentUser, services: Services, limit: Limit = 20, offset: Offset = 0
) -> HealthEntriesPage:
    """From the newest to the oldest, shared or not."""
    return HealthEntriesPage.of(await services.health_entries.of_user(user, user.id, limit, offset))


@router.get("/users/me/health-periods", summary="See which health entries you can fill in")
async def read_my_health_periods(user: CurrentUser, services: Services) -> HealthPeriodsResponse:
    """Today and the 6 days before, or this week and the previous one, depending on your
    `health_frequency`. Each comes with its entry, once you have filled it in.
    """
    return HealthPeriodsResponse.of(*await services.health_entries.to_fill_in(user))


@router.get(
    "/users/{user_id}/health-entries",
    summary="Read the health entries of a member",
    responses={403: error("health_private"), 404: UNKNOWN},
)
async def read_health_entries(
    user_id: UUID, user: CurrentUser, services: Services, limit: Limit = 20, offset: Offset = 0
) -> HealthEntriesPage:
    """From the newest to the oldest, unless this member keeps them private."""
    return HealthEntriesPage.of(await services.health_entries.of_user(user, user_id, limit, offset))


@router.get("/health-entries/{entry_id}", summary="Read a health entry", responses={404: UNKNOWN})
async def read_health_entry(
    entry_id: UUID, user: CurrentUser, services: Services
) -> HealthEntryResponse:
    """A private entry answers as if it did not exist."""
    return HealthEntryResponse.of(await services.health_entries.get(user, entry_id))


@router.post(
    "/health-entries",
    summary="Fill in a health entry",
    status_code=HTTPStatus.CREATED,
    responses={
        409: error("health_entry_exists"),
        422: error("health_period_closed", *INVALID),
    },
)
async def create_health_entry(
    body: CreateHealthEntryRequest, user: CurrentUser, services: Services
) -> HealthEntryResponse:
    """With at least one answer, for a day or a week given by `GET /users/me/health-periods`."""
    return HealthEntryResponse.of(await services.health_entries.create(user, **body.model_dump()))


@router.patch(
    "/health-entries/{entry_id}",
    summary="Edit one of your health entries",
    responses={403: FORBIDDEN, 404: UNKNOWN, 422: error(*INVALID)},
)
async def edit_health_entry(
    entry_id: UUID, body: EditHealthEntryRequest, user: CurrentUser, services: Services
) -> HealthEntryResponse:
    """Whatever its age. Send only what changes. At least one answer must remain."""
    return HealthEntryResponse.of(
        await services.health_entries.update(user, entry_id, **body.model_dump())
    )


@router.delete(
    "/health-entries/{entry_id}",
    summary="Delete one of your health entries",
    status_code=HTTPStatus.NO_CONTENT,
    responses={403: FORBIDDEN, 404: UNKNOWN},
)
async def delete_health_entry(entry_id: UUID, user: CurrentUser, services: Services) -> None:
    """Only yours, even for an admin."""
    await services.health_entries.delete(user, entry_id)
