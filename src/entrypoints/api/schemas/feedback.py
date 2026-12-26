from collections.abc import Mapping
from datetime import datetime
from typing import Self
from uuid import UUID

from pydantic import MISSING, BaseModel, ConfigDict, Field

from src.domain.model.feedback import FeedbackCategory, FeedbackStatus, FeedbackView
from src.domain.model.page import Page
from src.domain.services.images import ImageService
from src.entrypoints.api.schemas.base import RequestBody

TITLE = "1 to 100 characters"
DESCRIPTION = "1 to 2000 characters"


class CreateFeedbackRequest(RequestBody):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "category": "idea",
                "title": "Exporter mes repas",
                "description": "Pour les montrer à quelqu'un qui n'a pas de compte.",
            }
        }
    )

    category: FeedbackCategory
    title: str = Field(description=TITLE)
    description: str = Field(description=DESCRIPTION)


class EditFeedbackRequest(RequestBody):
    model_config = ConfigDict(json_schema_extra={"example": {"title": "Exporter mes repas en PDF"}})

    category: FeedbackCategory | MISSING = MISSING
    title: str | MISSING = Field(default=MISSING, description=TITLE)
    description: str | MISSING = Field(default=MISSING, description=DESCRIPTION)


class FeedbackStatusRequest(RequestBody):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {"status": "declined", "decline_reason": "Une autre idée le permet déjà."}
        }
    )

    status: FeedbackStatus
    decline_reason: str | None = Field(
        default=None,
        description="Why it is declined, for everyone to read. At most 500 characters. Only with"
        " the status `declined`.",
    )


class FeedbackAuthor(BaseModel):
    """Public: never add anything private here."""

    id: UUID
    username: str
    avatar_url: str | None


class FeedbackResponse(BaseModel):
    id: UUID
    author: FeedbackAuthor | None = Field(description="`null` once the account is deleted")
    category: FeedbackCategory
    title: str
    description: str
    status: FeedbackStatus
    decline_reason: str | None
    votes_count: int
    voted: bool = Field(description="Whether you voted for it")
    created_at: datetime

    @classmethod
    def of(cls, view: FeedbackView, images: ImageService) -> Self:
        post, author = view.post, view.author
        return cls(
            id=post.id,
            author=None
            if author is None
            else FeedbackAuthor(
                id=author.id,
                username=author.username,
                avatar_url=images.url(author.avatar_key),
            ),
            category=post.category,
            title=post.title,
            description=post.description,
            status=post.status,
            decline_reason=post.decline_reason,
            votes_count=view.votes,
            voted=view.voted,
            created_at=post.created_at,
        )


class FeedbackPage(BaseModel):
    items: list[FeedbackResponse]
    total: int = Field(description="Number of posts that match the filters")
    ideas_count: int = Field(description="Number of ideas, whatever the filters")
    bugs_count: int = Field(description="Number of bugs, whatever the filters")

    @classmethod
    def of(
        cls, page: Page[FeedbackView], counts: Mapping[FeedbackCategory, int], images: ImageService
    ) -> Self:
        return cls(
            items=[FeedbackResponse.of(view, images) for view in page.items],
            total=page.total,
            ideas_count=counts[FeedbackCategory.IDEA],
            bugs_count=counts[FeedbackCategory.BUG],
        )
