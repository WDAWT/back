"""The ideas and the bugs. Only for those who have an account."""

from http import HTTPStatus
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from src.domain.model.feedback import (
    FeedbackCategory,
    FeedbackFilter,
    FeedbackSort,
    FeedbackStatus,
)
from src.entrypoints.api.deps import Admin, CurrentUser, Limit, Offset, Services
from src.entrypoints.api.errors import error
from src.entrypoints.api.schemas.feedback import (
    CreateFeedbackRequest,
    EditFeedbackRequest,
    FeedbackPage,
    FeedbackResponse,
    FeedbackStatusRequest,
)

UNKNOWN, FORBIDDEN = error("not_found"), error("forbidden")
LOCKED, CLOSED = error("feedback_locked"), error("votes_closed")
router = APIRouter(
    prefix="/feedback", tags=["feedback"], responses={401: error("invalid_access_token")}
)


@router.get("", summary="Browse the ideas and the bugs")
async def browse_feedback(
    user: CurrentUser,
    services: Services,
    category: Annotated[
        FeedbackCategory | None, Query(description="Only the ideas or the bugs")
    ] = None,
    status: Annotated[FeedbackStatus | None, Query(description="Only this status")] = None,
    mine: Annotated[bool, Query(description="Only your own posts")] = False,
    sort: Annotated[
        FeedbackSort, Query(description="The most votes first, or the newest first")
    ] = FeedbackSort.VOTES,
    limit: Limit = 20,
    offset: Offset = 0,
) -> FeedbackPage:
    """With the same number of votes, the newest comes first."""
    chosen = FeedbackFilter(category, status, author_id=user.id if mine else None)
    page, counts = await services.feedback.browse(user, chosen, sort, limit, offset)
    return FeedbackPage.of(page, counts, services.images)


@router.get("/{post_id}", summary="Read an idea or a bug", responses={404: UNKNOWN})
async def read_feedback(post_id: UUID, user: CurrentUser, services: Services) -> FeedbackResponse:
    return FeedbackResponse.of(await services.feedback.get(user, post_id), services.images)


@router.post("", summary="Suggest an idea or report a bug", status_code=HTTPStatus.CREATED)
async def create_feedback(
    body: CreateFeedbackRequest, user: CurrentUser, services: Services
) -> FeedbackResponse:
    view = await services.feedback.create(user, **body.model_dump())
    return FeedbackResponse.of(view, services.images)


@router.patch(
    "/{post_id}",
    summary="Edit one of your posts",
    responses={403: FORBIDDEN, 404: UNKNOWN, 409: LOCKED},
)
async def edit_feedback(
    post_id: UUID, body: EditFeedbackRequest, user: CurrentUser, services: Services
) -> FeedbackResponse:
    """Only while it is `pending`. Send only what changes."""
    view = await services.feedback.update(user, post_id, **body.model_dump())
    return FeedbackResponse.of(view, services.images)


@router.put(
    "/{post_id}/status",
    summary="Change the status of a post, as an admin",
    responses={403: FORBIDDEN, 404: UNKNOWN},
)
async def change_feedback_status(
    post_id: UUID, body: FeedbackStatusRequest, admin: Admin, services: Services
) -> FeedbackResponse:
    """Replaces the status and the reason: without a new one, the former reason disappears."""
    view = await services.feedback.set_status(admin, post_id, body.status, body.decline_reason)
    return FeedbackResponse.of(view, services.images)


@router.delete(
    "/{post_id}",
    summary="Delete a post",
    status_code=HTTPStatus.NO_CONTENT,
    responses={403: FORBIDDEN, 404: UNKNOWN, 409: LOCKED},
)
async def delete_feedback(post_id: UUID, user: CurrentUser, services: Services) -> None:
    """Yours while it is `pending` or `declined`. An admin can delete any post."""
    await services.feedback.delete(user, post_id)


@router.put(
    "/{post_id}/vote",
    summary="Vote for a post",
    responses={403: FORBIDDEN, 404: UNKNOWN, 409: CLOSED},
)
async def vote_for_feedback(
    post_id: UUID, user: CurrentUser, services: Services
) -> FeedbackResponse:
    """Only while it is `pending` or `in_progress`, and never for your own. Twice counts once."""
    return FeedbackResponse.of(await services.feedback.vote(user, post_id), services.images)


@router.delete(
    "/{post_id}/vote",
    summary="Take your vote back",
    responses={403: FORBIDDEN, 404: UNKNOWN, 409: CLOSED},
)
async def take_feedback_vote_back(
    post_id: UUID, user: CurrentUser, services: Services
) -> FeedbackResponse:
    """Only while the votes are open. Changes nothing if you have not voted."""
    view = await services.feedback.take_vote_back(user, post_id)
    return FeedbackResponse.of(view, services.images)
