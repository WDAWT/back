"""What the owner of a supplement buys. The stock left is in their program."""

from http import HTTPStatus
from uuid import UUID

from fastapi import APIRouter

from src.entrypoints.api.deps import CurrentUser, Services
from src.entrypoints.api.errors import ErrorResponse
from src.entrypoints.api.schemas.restock import CreateRestockRequest, RestockResponse

router = APIRouter(
    tags=["restocks"],
    responses={status: {"model": ErrorResponse} for status in (401, 403, 404)},
)


@router.get("/supplements/{supplement_id}/restocks", summary="Read what you bought of a supplement")
async def read_restocks(
    supplement_id: UUID, user: CurrentUser, services: Services
) -> list[RestockResponse]:
    """From the latest purchase to the oldest."""
    restocks = await services.restocks.history(user, supplement_id)
    return [RestockResponse.of(restock) for restock in restocks]


@router.post(
    "/supplements/{supplement_id}/restocks",
    summary="Record that you bought a supplement",
    status_code=HTTPStatus.CREATED,
)
async def create_restock(
    supplement_id: UUID, body: CreateRestockRequest, user: CurrentUser, services: Services
) -> RestockResponse:
    """The quantity is added to what was left on that day.

    `GET /users/me/supplements` then gives the new stock and the new run-out date.
    """
    restock = await services.restocks.create(user, supplement_id, **body.model_dump())
    return RestockResponse.of(restock)


@router.delete(
    "/restocks/{restock_id}",
    summary="Delete a purchase entered by mistake",
    status_code=HTTPStatus.NO_CONTENT,
)
async def delete_restock(restock_id: UUID, user: CurrentUser, services: Services) -> None:
    await services.restocks.delete(user, restock_id)
