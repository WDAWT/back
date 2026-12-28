"""The validated workouts: what each member really lifted. Only for them, whatever the role."""

from datetime import date
from http import HTTPStatus
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from src.entrypoints.api.deps import CurrentUser, Limit, Offset, Services
from src.entrypoints.api.errors import error
from src.entrypoints.api.schemas.workout_log import (
    EditWorkoutLogRequest,
    LastPerformancesResponse,
    ValidateWorkoutRequest,
    WorkoutLogResponse,
    WorkoutLogsPage,
    with_logged_tasks,
)

UNKNOWN, FORBIDDEN = error("not_found"), error("forbidden")
INVALID = error(
    "empty_workout_log", "future_workout", "invalid_task", "invalid_input", "validation_error"
)
router = APIRouter(tags=["validated workouts"], responses={401: error("invalid_access_token")})


@router.get("/users/me/workout-logs", summary="Read your own validated workouts")
async def read_my_workout_logs(
    user: CurrentUser,
    services: Services,
    workout_id: Annotated[
        UUID | None, Query(description="Only those of this workout, whatever its name was")
    ] = None,
    workout_name: Annotated[
        str | None,
        # PostgreSQL refuses the null character.
        Query(
            max_length=100,
            pattern=r"^[^\x00]*$",
            description="Only those that have this name, even if you have deleted the workout",
        ),
    ] = None,
    limit: Limit = 20,
    offset: Offset = 0,
) -> WorkoutLogsPage:
    """From the newest to the oldest."""
    page = await services.workout_logs.page(
        user, limit, offset, workout_id=workout_id, workout_name=workout_name
    )
    return WorkoutLogsPage.of(*page)


@router.get(
    "/workouts/{workout_id}/last-performances",
    summary="Read what to start from when validating a workout",
    responses={403: FORBIDDEN, 404: UNKNOWN},
)
async def read_last_performances(
    workout_id: UUID,
    user: CurrentUser,
    services: Services,
    until: Annotated[
        date | None, Query(description="Up to this day included. By default, up to today")
    ] = None,
) -> LastPerformancesResponse:
    """The last time you did each exercise of one of your workouts, in this workout or in another
    one.
    """
    return LastPerformancesResponse.of(
        *await services.workout_logs.last_performances(user, workout_id, until)
    )


@router.post(
    "/workouts/{workout_id}/logs",
    summary="Validate one of your workouts",
    status_code=HTTPStatus.CREATED,
    responses={403: FORBIDDEN, 404: UNKNOWN, 422: INVALID},
)
async def validate_workout(
    workout_id: UUID, body: ValidateWorkoutRequest, user: CurrentUser, services: Services
) -> WorkoutLogResponse:
    """Whatever you lifted, the workout itself does not change. `invalid_task` gives the number of
    the task to correct.
    """
    return WorkoutLogResponse.of(
        await services.workout_logs.create(user, workout_id, **with_logged_tasks(body))
    )


@router.get(
    "/workout-logs/{log_id}",
    summary="Read one of your validated workouts",
    responses={404: UNKNOWN},
)
async def read_workout_log(
    log_id: UUID, user: CurrentUser, services: Services
) -> WorkoutLogResponse:
    """The one of someone else answers as if it did not exist."""
    return WorkoutLogResponse.of(await services.workout_logs.get(user, log_id))


@router.get(
    "/workout-logs/{log_id}/last-performances",
    summary="Read what to compare with when correcting a validated workout",
    responses={404: UNKNOWN},
)
async def read_last_performances_before(
    log_id: UUID,
    user: CurrentUser,
    services: Services,
    until: Annotated[
        date | None,
        Query(description="As if you had done it on this day. By default, on the one it has"),
    ] = None,
) -> LastPerformancesResponse:
    """The last time before it that you did each of its exercises, even if you have deleted the
    workout.
    """
    return LastPerformancesResponse.of(
        *await services.workout_logs.last_performances_before(user, log_id, until)
    )


@router.patch(
    "/workout-logs/{log_id}",
    summary="Correct one of your validated workouts",
    responses={404: UNKNOWN, 422: INVALID},
)
async def edit_workout_log(
    log_id: UUID, body: EditWorkoutLogRequest, user: CurrentUser, services: Services
) -> WorkoutLogResponse:
    """Send only what changes. `tasks` is sent whole. The records of the workouts that follow are
    those of the corrected one.
    """
    return WorkoutLogResponse.of(
        await services.workout_logs.update(user, log_id, **with_logged_tasks(body))
    )


@router.delete(
    "/workout-logs/{log_id}",
    summary="Delete one of your validated workouts",
    status_code=HTTPStatus.NO_CONTENT,
    responses={404: UNKNOWN},
)
async def delete_workout_log(log_id: UUID, user: CurrentUser, services: Services) -> None:
    """Neither the workout nor its exercises change."""
    await services.workout_logs.delete(user, log_id)
