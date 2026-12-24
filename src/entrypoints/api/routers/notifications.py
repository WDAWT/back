from http import HTTPStatus
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from src.entrypoints.api.deps import CurrentUser, Limit, Offset, Services
from src.entrypoints.api.errors import ErrorResponse
from src.entrypoints.api.schemas.notification import NotificationsPage

ERROR = {"model": ErrorResponse}
router = APIRouter(prefix="/notifications", tags=["notifications"], responses={401: ERROR})


@router.get("", summary="Read your notifications")
async def read_notifications(
    user: CurrentUser,
    services: Services,
    unread_only: Annotated[bool, Query(description="Leave out those already read")] = False,
    limit: Limit = 20,
    offset: Offset = 0,
) -> NotificationsPage:
    """From the newest to the oldest."""
    inbox = await services.notifications.inbox(
        user, unread_only=unread_only, limit=limit, offset=offset
    )
    return NotificationsPage.of(inbox)


@router.patch(
    "/{notification_id}/read",
    summary="Mark one of your notifications as read",
    status_code=HTTPStatus.NO_CONTENT,
    responses={403: ERROR, 404: ERROR},
)
async def mark_notification_read(
    notification_id: UUID, user: CurrentUser, services: Services
) -> None:
    await services.notifications.mark_read(user, notification_id)


@router.delete(
    "/{notification_id}",
    summary="Delete one of your notifications",
    status_code=HTTPStatus.NO_CONTENT,
    responses={403: ERROR, 404: ERROR},
)
async def delete_notification(notification_id: UUID, user: CurrentUser, services: Services) -> None:
    """A deleted reminder does not come back: there is only one per purchase."""
    await services.notifications.delete(user, notification_id)
