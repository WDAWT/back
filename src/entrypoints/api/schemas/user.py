"""What the API shows of a user.

`UserSummary` and `PublicProfile` are for everyone: never add a private field to them. `MyProfile`
is only for its owner. None inherits from another, so mypy refuses one in place of another.
"""

from datetime import datetime
from typing import Self
from uuid import UUID

from pydantic import MISSING, BaseModel, Field

from src.domain.model.user import Role, User
from src.domain.services.images import ImageService
from src.entrypoints.api.schemas.base import RequestBody


class UserSummary(BaseModel):
    id: UUID
    username: str
    avatar_url: str | None

    @classmethod
    def of(cls, user: User, images: ImageService) -> Self:
        return cls(id=user.id, username=user.username, avatar_url=images.url(user.avatar_key))


class UsersPage(BaseModel):
    items: list[UserSummary]
    total: int = Field(description="Number of users, all pages included")


class PublicProfile(BaseModel):
    id: UUID
    username: str
    avatar_url: str | None
    background_url: str | None

    @classmethod
    def of(cls, user: User, images: ImageService) -> Self:
        return cls(
            id=user.id,
            username=user.username,
            avatar_url=images.url(user.avatar_key),
            background_url=images.url(user.background_key),
        )


class MyProfile(BaseModel):
    id: UUID
    username: str
    avatar_url: str | None
    background_url: str | None
    email: str
    roles: list[Role]
    restock_reminders_enabled: bool
    created_at: datetime

    @classmethod
    def of(cls, user: User, images: ImageService) -> Self:
        return cls(
            id=user.id,
            username=user.username,
            avatar_url=images.url(user.avatar_key),
            background_url=images.url(user.background_key),
            email=user.email,
            roles=sorted(user.roles),
            restock_reminders_enabled=user.restock_reminders_enabled,
            created_at=user.created_at,
        )


class EditProfileRequest(RequestBody):
    username: str | MISSING = Field(
        default=MISSING, description="3 to 30 characters, public", examples=["Alice"]
    )
    restock_reminders_enabled: bool | MISSING = Field(
        default=MISSING,
        description="Whether to warn you one week before you run out of a supplement",
        examples=[True],
    )
