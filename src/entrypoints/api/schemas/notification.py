from datetime import datetime
from typing import Self
from uuid import UUID

from pydantic import BaseModel, Field

from src.domain.model.notification import Inbox, Notification
from src.domain.model.supplement import Supplement


class NotificationResponse(BaseModel):
    id: UUID
    title: str = Field(description="In French")
    description: str = Field(description="In French")
    created_at: datetime
    read_at: datetime | None = Field(description="`null` while it is unread")
    supplement_id: UUID | None = Field(description="The supplement it is about")
    purchase_url: str | None = Field(description="Where to buy this supplement")
    affiliate_code: str | None = Field(description="Code to give when buying it")

    @classmethod
    def of(cls, notification: Notification, supplement: Supplement | None) -> Self:
        return cls(
            id=notification.id,
            title=notification.title,
            description=notification.description,
            created_at=notification.created_at,
            read_at=notification.read_at,
            supplement_id=notification.supplement_id,
            purchase_url=supplement.purchase_url if supplement else None,
            affiliate_code=supplement.affiliate_code if supplement else None,
        )


class NotificationsPage(BaseModel):
    items: list[NotificationResponse]
    total: int = Field(description="Number of notifications that match, all pages included")
    unread: int = Field(description="Number of unread notifications, whatever the page")

    @classmethod
    def of(cls, inbox: Inbox) -> Self:
        return cls(
            items=[NotificationResponse.of(*item) for item in inbox.items],
            total=inbox.total,
            unread=inbox.unread,
        )


class RemindersResponse(BaseModel):
    created: int = Field(description="Number of notifications created, for all the users")
