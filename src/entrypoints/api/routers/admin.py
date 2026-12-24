from fastapi import APIRouter

from src.entrypoints.api.deps import Admin, Services
from src.entrypoints.api.errors import ErrorResponse
from src.entrypoints.api.schemas.notification import RemindersResponse

router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    responses={status: {"model": ErrorResponse} for status in (401, 403)},
)


@router.post("/jobs/restock-reminders", summary="Create the restock reminders now")
async def create_restock_reminders(_: Admin, services: Services) -> RemindersResponse:
    """Does what the daily job does, without waiting for its hour.

    Creates a notification for each supplement that runs out within a week, if its owner has turned
    the reminders on. There is one per purchase, so nothing happens the second time.
    """
    return RemindersResponse(created=await services.reminders.run())
