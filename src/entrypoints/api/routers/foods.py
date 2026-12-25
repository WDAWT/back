"""The catalogue, and the foods that each user adds to it for themselves."""

from http import HTTPStatus
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from src.entrypoints.api.deps import CurrentUser, Limit, Services
from src.entrypoints.api.errors import ErrorResponse
from src.entrypoints.api.schemas.food import CreateFoodRequest, EditFoodRequest, FoodResponse
from src.entrypoints.api.schemas.nutrition import with_nutrition

ERROR = {"model": ErrorResponse}
router = APIRouter(tags=["foods"], responses={401: ERROR})

Search = Annotated[
    str,
    # PostgreSQL refuses the null character.
    Query(max_length=100, pattern=r"^[^\x00]*$", description="The start of each word is enough"),
]


@router.get("/foods", summary="Find a food")
async def find_foods(
    search: Search, user: CurrentUser, services: Services, limit: Limit = 10
) -> list[FoodResponse]:
    """In the catalogue and among your own foods, by their French or English name.

    Accents and case do not matter, and a plural also finds its singular. Your own foods come first,
    then the names that start with the first word, then the shortest ones.
    """
    found = await services.foods.search(user, search, limit)
    return [FoodResponse.of(food) for food in found]


@router.get("/users/me/foods", summary="Read the foods you created")
async def read_my_foods(user: CurrentUser, services: Services) -> list[FoodResponse]:
    """From the first added to the last."""
    return [FoodResponse.of(food) for food in await services.foods.of_user(user)]


@router.post("/foods", summary="Create a food", status_code=HTTPStatus.CREATED)
async def create_food(
    body: CreateFoodRequest, user: CurrentUser, services: Services
) -> FoodResponse:
    """For what the catalogue does not have. Only you find it in the search."""
    return FoodResponse.of(await services.foods.create(user, **with_nutrition(body)))


@router.patch(
    "/foods/{food_id}",
    summary="Edit one of your foods",
    responses={403: ERROR, 404: ERROR, 409: ERROR},
)
async def edit_food(
    food_id: UUID, body: EditFoodRequest, user: CurrentUser, services: Services
) -> FoodResponse:
    """Send only what changes. Your meals follow.

    The unit cannot change once a meal uses this food.
    """
    return FoodResponse.of(await services.foods.update(user, food_id, **with_nutrition(body)))


@router.delete(
    "/foods/{food_id}",
    summary="Delete one of your foods",
    status_code=HTTPStatus.NO_CONTENT,
    responses={403: ERROR, 404: ERROR},
)
async def delete_food(food_id: UUID, user: CurrentUser, services: Services) -> None:
    """Also removes it from your meals."""
    await services.foods.delete(user, food_id)
