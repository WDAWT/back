"""The workouts of each user, made of tasks. Each task has its training method."""

from http import HTTPStatus
from uuid import UUID

from fastapi import APIRouter

from src.entrypoints.api.deps import CurrentUser, Services
from src.entrypoints.api.errors import error
from src.entrypoints.api.schemas.workout import (
    CreateWorkoutRequest,
    EditWorkoutRequest,
    WorkoutResponse,
    with_tasks,
)

ANONYMOUS, FORBIDDEN = error("invalid_access_token"), error("forbidden")
UNKNOWN = error("not_found")
INVALID = error("empty_workout", "invalid_task", "invalid_input", "validation_error")
router = APIRouter(tags=["workouts"])


# Before /users/{user_id}/workouts, which would take "me" for an identifier.
@router.get("/users/me/workouts", summary="Read your own workouts", responses={401: ANONYMOUS})
async def read_my_workouts(user: CurrentUser, services: Services) -> list[WorkoutResponse]:
    """From the first created to the last."""
    return [WorkoutResponse.of(each) for each in await services.workouts.of_user(user.id)]


@router.get(
    "/users/{user_id}/workouts",
    summary="Read the workouts of a user",
    responses={404: UNKNOWN},
)
async def read_workouts(user_id: UUID, services: Services) -> list[WorkoutResponse]:
    """From the first created to the last."""
    return [WorkoutResponse.of(each) for each in await services.workouts.of_user(user_id)]


@router.get("/workouts/{workout_id}", summary="Read a workout", responses={404: UNKNOWN})
async def read_workout(workout_id: UUID, services: Services) -> WorkoutResponse:
    return WorkoutResponse.of(await services.workouts.get(workout_id))


@router.post(
    "/workouts",
    summary="Create a workout",
    status_code=HTTPStatus.CREATED,
    responses={401: ANONYMOUS, 422: INVALID},
)
async def create_workout(
    body: CreateWorkoutRequest, user: CurrentUser, services: Services
) -> WorkoutResponse:
    """The method of a task decides what it is made of:

    | `method` | Exercises | Sets of each exercise | Rest |
    |---|---|---|---|
    | `classic` | 1 | 1 or more | after each set |
    | `top_set` | 1 | the top set, then 1 or more back-off sets | after each set |
    | `drop_set` | 1 | 2 or more | after each set |
    | `bi_set`, `superset` | 2 | 1, at each round | after each round |
    | `circuit` | 2 or more | 1, at each round | after each round |

    Anything else is refused with `invalid_task`, and the message gives the number of the task. A
    list that is too long for every method gets `validation_error`. A drop set whose weight does not
    go down is accepted.
    """
    return WorkoutResponse.of(await services.workouts.create(user, **with_tasks(body)))


@router.patch(
    "/workouts/{workout_id}",
    summary="Edit one of your workouts",
    responses={401: ANONYMOUS, 403: FORBIDDEN, 404: UNKNOWN, 422: INVALID},
)
async def edit_workout(
    workout_id: UUID, body: EditWorkoutRequest, user: CurrentUser, services: Services
) -> WorkoutResponse:
    """Send only what changes. `tasks` is sent whole."""
    return WorkoutResponse.of(await services.workouts.update(user, workout_id, **with_tasks(body)))


@router.delete(
    "/workouts/{workout_id}",
    summary="Delete a workout",
    status_code=HTTPStatus.NO_CONTENT,
    responses={401: ANONYMOUS, 403: FORBIDDEN, 404: UNKNOWN},
)
async def delete_workout(workout_id: UUID, user: CurrentUser, services: Services) -> None:
    """The days that hold it stay, without a workout. An admin can delete those of others."""
    await services.workouts.delete(user, workout_id)
