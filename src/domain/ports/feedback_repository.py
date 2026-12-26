from abc import ABC, abstractmethod
from collections.abc import Collection, Mapping
from datetime import datetime
from uuid import UUID

from src.domain.model.feedback import (
    FeedbackCategory,
    FeedbackFilter,
    FeedbackPost,
    FeedbackSort,
    FeedbackStatus,
    FeedbackView,
)
from src.domain.model.page import Page


class FeedbackRepository(ABC):
    @abstractmethod
    async def lock(self, post_id: UUID) -> FeedbackPost:
        """Reads a post in order to change it, like `UserRepository.lock`."""

    @abstractmethod
    async def hold(self, post_ids: Collection[UUID]) -> list[FeedbackPost]:
        """Reads posts in order to vote, like `FoodRepository.hold`. Several members can hold the
        same one.
        """

    @abstractmethod
    async def view(self, post_id: UUID, viewer_id: UUID) -> FeedbackView | None: ...

    @abstractmethod
    async def page(
        self,
        viewer_id: UUID,
        chosen: FeedbackFilter,
        sort: FeedbackSort,
        limit: int,
        offset: int,
    ) -> Page[FeedbackView]:
        """The most votes or the newest first. With the same number of votes, the newest first."""

    @abstractmethod
    async def count_by_category(self) -> Mapping[FeedbackCategory, int]: ...

    @abstractmethod
    async def add(self, post: FeedbackPost) -> None: ...

    @abstractmethod
    async def update(self, post: FeedbackPost) -> None:
        """Only after `lock`."""

    @abstractmethod
    async def delete(self, post_id: UUID) -> None:
        """Also deletes its votes."""

    @abstractmethod
    async def delete_all(self, author_id: UUID, statuses: Collection[FeedbackStatus]) -> None:
        """Deletes the posts of this author that have one of these statuses.

        For an account that is about to be deleted, and already locked.
        """

    @abstractmethod
    async def add_vote(self, post_id: UUID, user_id: UUID, now: datetime) -> None:
        """Changes nothing if this member has already voted. Only after `hold`."""

    @abstractmethod
    async def remove_vote(self, post_id: UUID, user_id: UUID) -> None:
        """Changes nothing if this member has not voted."""
