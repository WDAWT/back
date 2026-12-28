"""The exercises of each member, which their workouts are made of. The list is private."""

from http import HTTPStatus
from uuid import UUID

from fastapi import APIRouter

from src.entrypoints.api.deps import CurrentUser, Services
from src.entrypoints.api.errors import error
from src.entrypoints.api.schemas.exercise import (
    CreateExerciseRequest,
    EditExerciseRequest,
    ExerciseResponse,
    ExerciseSummaryResponse,
    MergeExerciseRequest,
    SetMusclesRequest,
)

UNKNOWN, INVALID = error("not_found"), error("invalid_input", "validation_error")
SAME_NAME = error("exercise_exists")
router = APIRouter(tags=["exercises"], responses={401: error("invalid_access_token")})


@router.get("/users/me/exercises", summary="Read your own exercises")
async def read_my_exercises(user: CurrentUser, services: Services) -> list[ExerciseSummaryResponse]:
    """In alphabetical order, with what you did of each."""
    return [ExerciseSummaryResponse.of_summary(e) for e in await services.exercises.of_user(user)]


@router.put(
    "/users/me/exercises/muscles",
    summary="Set the muscles of several exercises",
    responses={422: INVALID},
)
async def set_muscles(
    body: SetMusclesRequest, user: CurrentUser, services: Services
) -> list[ExerciseSummaryResponse]:
    """All at once, or none if one of them is refused. Returns all your exercises."""
    await services.exercises.set_muscles(user, [(e.exercise_id, e.muscle) for e in body.muscles])
    return [ExerciseSummaryResponse.of_summary(e) for e in await services.exercises.of_user(user)]


@router.post(
    "/exercises",
    summary="Add an exercise",
    status_code=HTTPStatus.CREATED,
    responses={409: SAME_NAME, 422: INVALID},
)
async def create_exercise(
    body: CreateExerciseRequest, user: CurrentUser, services: Services
) -> ExerciseResponse:
    """A workout also adds the exercises that it names and that you do not have.

    An exercise that you had deleted comes back with its history if you give the same muscle, or
    none. With another muscle, you get a new exercise: what you already did stays with the former
    one and its muscle.
    """
    return ExerciseResponse.of(await services.exercises.create(user, **body.model_dump()))


@router.patch(
    "/exercises/{exercise_id}",
    summary="Edit one of your exercises",
    responses={404: UNKNOWN, 409: SAME_NAME, 422: INVALID},
)
async def edit_exercise(
    exercise_id: UUID, body: EditExerciseRequest, user: CurrentUser, services: Services
) -> ExerciseResponse:
    """Send only what changes. It shows everywhere, in the workouts already validated too.

    `exercise_exists` means that another one has this name, in your list or among those that you
    deleted: merge them if they are the same. One that you deleted only counts with the same muscle:
    when you send both, change the muscle first, then merge.
    """
    return ExerciseResponse.of(
        await services.exercises.update(user, exercise_id, **body.model_dump())
    )


@router.post(
    "/exercises/{exercise_id}/merge",
    summary="Merge an exercise into another one",
    responses={404: UNKNOWN, 422: INVALID},
)
async def merge_exercise(
    exercise_id: UUID, body: MergeExerciseRequest, user: CurrentUser, services: Services
) -> ExerciseResponse:
    """For two names of the same exercise. The one in the path disappears: the other one takes its
    place in your workouts, in those already validated and in your charts. It cannot be undone.

    `name` can be the one of an exercise that you deleted, when it works the same muscle. Both can
    have this name: the one in the path then gives its place back to the one that you deleted.

    Returns the one that stays. It keeps its name, and its muscle if it has one.
    """
    return ExerciseResponse.of(await services.exercises.merge(user, exercise_id, body.name))


@router.delete(
    "/exercises/{exercise_id}",
    summary="Delete one of your exercises",
    status_code=HTTPStatus.NO_CONTENT,
    responses={404: UNKNOWN, 409: error("exercise_in_use")},
)
async def delete_exercise(exercise_id: UUID, user: CurrentUser, services: Services) -> None:
    """Refused while a workout contains it. If you already did it, it only leaves the list: the
    workouts already validated do not change.
    """
    await services.exercises.delete(user, exercise_id)
