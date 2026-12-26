"""What the API shows of a user.

`UserSummary` and `PublicProfile` are for everyone: never add a private field to them. `MyProfile`
is only for its owner. None inherits from another, so mypy refuses one in place of another.
"""

from datetime import datetime
from typing import Self
from uuid import UUID

from pydantic import MISSING, BaseModel, Field

from src.domain.model.user import HealthFrequency, Profile, Role
from src.domain.services.images import ImageService
from src.entrypoints.api.schemas.base import RequestBody

HEALTH_FREQUENCY = "Whether you fill in a health entry for each day or for each week"
HEALTH_SHARED = "Whether the other members can read your health entries, all of them"


class UserSummary(BaseModel):
    id: UUID
    username: str
    avatar_url: str | None
    supplements_count: int
    meals_count: int
    diet_days_count: int

    @classmethod
    def of(cls, profile: Profile, images: ImageService) -> Self:
        return cls(
            id=profile.user.id,
            username=profile.user.username,
            avatar_url=images.url(profile.user.avatar_key),
            supplements_count=profile.supplements_count,
            meals_count=profile.meals_count,
            diet_days_count=profile.diet_days_count,
        )


class UsersPage(BaseModel):
    items: list[UserSummary]
    total: int = Field(description="Number of users, all pages included")


class PublicProfile(BaseModel):
    id: UUID
    username: str
    avatar_url: str | None
    background_url: str | None
    supplements_count: int
    meals_count: int
    diet_days_count: int

    @classmethod
    def of(cls, profile: Profile, images: ImageService) -> Self:
        user = profile.user
        return cls(
            id=user.id,
            username=user.username,
            avatar_url=images.url(user.avatar_key),
            background_url=images.url(user.background_key),
            supplements_count=profile.supplements_count,
            meals_count=profile.meals_count,
            diet_days_count=profile.diet_days_count,
        )


class MyProfile(BaseModel):
    id: UUID
    username: str
    avatar_url: str | None
    background_url: str | None
    email: str
    email_verified: bool = Field(description="Whether you used a link received at this address")
    roles: list[Role]
    restock_reminders_enabled: bool
    health_frequency: HealthFrequency = Field(description=HEALTH_FREQUENCY)
    health_shared: bool = Field(description=HEALTH_SHARED)
    created_at: datetime
    supplements_count: int
    meals_count: int
    diet_days_count: int

    @classmethod
    def of(cls, profile: Profile, images: ImageService) -> Self:
        user = profile.user
        return cls(
            id=user.id,
            username=user.username,
            avatar_url=images.url(user.avatar_key),
            background_url=images.url(user.background_key),
            email=user.email,
            email_verified=user.email_verified_at is not None,
            roles=sorted(user.roles),
            restock_reminders_enabled=user.restock_reminders_enabled,
            health_frequency=user.health_frequency,
            health_shared=user.health_shared,
            created_at=user.created_at,
            supplements_count=profile.supplements_count,
            meals_count=profile.meals_count,
            diet_days_count=profile.diet_days_count,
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
    health_frequency: HealthFrequency | MISSING = Field(
        default=MISSING, description=HEALTH_FREQUENCY
    )
    health_shared: bool | MISSING = Field(
        default=MISSING, description=HEALTH_SHARED, examples=[False]
    )
