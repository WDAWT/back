"""The ideas and the bugs that members send, and what becomes of them."""

from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from typing import TypedDict
from uuid import UUID

from src.domain.exceptions import (
    FeedbackLockedError,
    ForbiddenError,
    InvalidInputError,
    VotesClosedError,
)
from src.domain.model.text import clean_required, clean_text
from src.domain.model.user import Role, User


class FeedbackCategory(StrEnum):
    IDEA = "idea"
    BUG = "bug"


class FeedbackStatus(StrEnum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    DECLINED = "declined"


class FeedbackSort(StrEnum):
    VOTES = "votes"
    DATE = "date"


# What the author may still do, by status. Once someone works on a post, or has, it must keep its
# text: it is the only trace of what was asked.
AUTHOR_EDITS = frozenset({FeedbackStatus.PENDING})
AUTHOR_DELETES = frozenset({FeedbackStatus.PENDING, FeedbackStatus.DECLINED})
# After that, a vote would change nothing.
VOTES_OPEN = frozenset({FeedbackStatus.PENDING, FeedbackStatus.IN_PROGRESS})


class FeedbackChanges(TypedDict, total=False):
    """What the author edits. A missing field stays as it is."""

    category: FeedbackCategory
    title: str
    description: str


@dataclass(frozen=True)
class FeedbackPost:
    id: UUID
    # None once the account is deleted.
    author_id: UUID | None
    category: FeedbackCategory
    title: str
    description: str
    created_at: datetime
    updated_at: datetime
    status: FeedbackStatus = FeedbackStatus.PENDING
    decline_reason: str | None = None

    def cleaned(self) -> FeedbackPost:
        """Ready to be saved: tidies the texts and checks the rules on them."""
        reason = clean_text("reason", self.decline_reason, 500)
        if reason is not None and self.status is not FeedbackStatus.DECLINED:
            raise InvalidInputError("A reason only goes with a declined post.")
        return replace(
            self,
            title=clean_required("title", self.title, 100),
            description=clean_required("description", self.description, 2000),
            decline_reason=reason,
        )

    def check_edited_by(self, user: User) -> None:
        # Not even an admin rewrites what someone else wrote.
        if self.author_id != user.id:
            raise ForbiddenError("This post belongs to someone else.")
        if self.status not in AUTHOR_EDITS:
            raise FeedbackLockedError

    def check_deleted_by(self, user: User) -> None:
        if Role.ADMIN in user.roles:
            return
        if self.author_id != user.id:
            raise ForbiddenError("This post belongs to someone else.")
        if self.status not in AUTHOR_DELETES:
            raise FeedbackLockedError

    def check_vote_of(self, user: User) -> None:
        if self.author_id == user.id:
            raise ForbiddenError("You cannot vote for your own post.")
        if self.status not in VOTES_OPEN:
            raise VotesClosedError


@dataclass(frozen=True)
class FeedbackView:
    """A post, as one member sees it."""

    post: FeedbackPost
    author: User | None
    votes: int
    # Whether this member is one of the voters.
    voted: bool


@dataclass(frozen=True)
class FeedbackFilter:
    """Each one that is given leaves posts out."""

    category: FeedbackCategory | None = None
    status: FeedbackStatus | None = None
    author_id: UUID | None = None
