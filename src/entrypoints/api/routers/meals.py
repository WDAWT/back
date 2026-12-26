"""The meals of each user, with what they bring."""

from http import HTTPStatus
from uuid import UUID

from fastapi import APIRouter

from src.entrypoints.api.deps import CurrentUser, Services
from src.entrypoints.api.errors import ErrorResponse
from src.entrypoints.api.schemas.meal import CreateMealRequest, EditMealRequest, MealResponse

ERROR = {"model": ErrorResponse}
router = APIRouter(tags=["meals"])


# Before /users/{user_id}/meals, which would take "me" for an identifier.
@router.get("/users/me/meals", summary="Read your own meals", responses={401: ERROR})
async def read_my_meals(user: CurrentUser, services: Services) -> list[MealResponse]:
    """From the first created to the last."""
    meals = await services.meals.of_user(user.id)
    return [MealResponse.of(meal, services.images) for meal in meals]


@router.get("/users/{user_id}/meals", summary="Read the meals of a user", responses={404: ERROR})
async def read_meals(user_id: UUID, services: Services) -> list[MealResponse]:
    """From the first created to the last."""
    meals = await services.meals.of_user(user_id)
    return [MealResponse.of(meal, services.images) for meal in meals]


@router.get("/meals/{meal_id}", summary="Read a meal", responses={404: ERROR})
async def read_meal(meal_id: UUID, services: Services) -> MealResponse:
    return MealResponse.of(await services.meals.get(meal_id), services.images)


@router.post(
    "/meals",
    summary="Create a meal",
    status_code=HTTPStatus.CREATED,
    responses={401: ERROR},
)
async def create_meal(
    body: CreateMealRequest, user: CurrentUser, services: Services
) -> MealResponse:
    """With at least one food or one supplement. The stock of the supplements does not change."""
    meal = await services.meals.create(user, **body.model_dump())
    return MealResponse.of(meal, services.images)


@router.patch(
    "/meals/{meal_id}",
    summary="Edit one of your meals",
    responses={401: ERROR, 403: ERROR, 404: ERROR},
)
async def edit_meal(
    meal_id: UUID, body: EditMealRequest, user: CurrentUser, services: Services
) -> MealResponse:
    """Send only what changes. `foods` and `supplements` are each sent whole."""
    meal = await services.meals.update(user, meal_id, **body.model_dump())
    return MealResponse.of(meal, services.images)


@router.delete(
    "/meals/{meal_id}",
    summary="Delete a meal",
    status_code=HTTPStatus.NO_CONTENT,
    responses={401: ERROR, 403: ERROR, 404: ERROR},
)
async def delete_meal(meal_id: UUID, user: CurrentUser, services: Services) -> None:
    """Also removes it from the diet days. An admin can delete those of others."""
    await services.meals.delete(user, meal_id)
