from fastapi import APIRouter

from src.entrypoints.api.deps import CurrentUser, Services
from src.entrypoints.api.errors import ErrorResponse, error
from src.entrypoints.api.schemas.restock_email import (
    EditRestockEmailsRequest,
    RestockEmailsResponse,
)

ERROR = {"model": ErrorResponse}
router = APIRouter(
    prefix="/users/me/restock-emails", tags=["restock e-mails"], responses={401: ERROR}
)


@router.get("", summary="Read the settings of your restock e-mails")
async def read_restock_emails(user: CurrentUser, services: Services) -> RestockEmailsResponse:
    """Also tells what the next e-mail and your calendar contain."""
    return RestockEmailsResponse.of(await services.restock_emails.settings(user.id))


@router.patch(
    "",
    summary="Edit the settings of your restock e-mails",
    responses={
        409: error("email_not_verified"),
        422: error("invalid_threshold", "validation_error"),
    },
)
async def edit_restock_emails(
    body: EditRestockEmailsRequest, user: CurrentUser, services: Services
) -> RestockEmailsResponse:
    """Only changes the fields you send.

    Turning the e-mails on takes a confirmed address. A single e-mail then tells, the next morning,
    everything that is already below the threshold. After that, each supplement causes one e-mail
    when it reaches the threshold. Turning them off empties the calendar, which keeps its address.
    """
    settings = await services.restock_emails.update(user.id, **body.model_dump())
    return RestockEmailsResponse.of(settings)


@router.post(
    "/calendar-token",
    summary="Change the secret address of your calendar",
    responses={404: ERROR},
)
async def change_calendar_token(user: CurrentUser, services: Services) -> RestockEmailsResponse:
    """The former address stops working at once: connect your calendars again with the new one."""
    return RestockEmailsResponse.of(await services.restock_emails.change_address(user.id))
