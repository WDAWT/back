"""The ideas and the bugs: members send them and vote, admins say what becomes of them."""

from collections.abc import Callable, Mapping
from dataclasses import replace
from typing import Unpack
from uuid import UUID, uuid4

from src.domain.exceptions import NotFoundError
from src.domain.model.feedback import (
    FeedbackCategory,
    FeedbackChanges,
    FeedbackFilter,
    FeedbackPost,
    FeedbackSort,
    FeedbackStatus,
    FeedbackView,
)
from src.domain.model.page import Page
from src.domain.model.user import User
from src.domain.ports.clock import Clock
from src.domain.ports.unit_of_work import UnitOfWork


class FeedbackService:
    """The rights depend on the status, which an admin can change at any time. They are therefore
    checked once the post is locked, on what is really saved.
    """

    def __init__(self, unit_of_work: Callable[[], UnitOfWork], clock: Clock) -> None:
        self._unit_of_work = unit_of_work
        self._clock = clock

    async def browse(
        self, viewer: User, chosen: FeedbackFilter, sort: FeedbackSort, limit: int, offset: int
    ) -> tuple[Page[FeedbackView], Mapping[FeedbackCategory, int]]:
        """Also returns how many posts there are in each category, whatever the filter."""
        async with self._unit_of_work() as work:
            page = await work.feedback.page(viewer.id, chosen, sort, limit, offset)
            return page, await work.feedback.count_by_category()

    async def get(self, viewer: User, post_id: UUID) -> FeedbackView:
        async with self._unit_of_work() as work:
            return await _view(work, viewer, post_id)

    async def create(
        self, author: User, *, category: FeedbackCategory, title: str, description: str
    ) -> FeedbackView:
        now = self._clock.now()
        post = FeedbackPost(
            id=uuid4(),
            author_id=author.id,
            category=category,
            title=title,
            description=description,
            created_at=now,
            updated_at=now,
        ).cleaned()
        async with self._unit_of_work() as work:
            # Stops here if the account has been deleted since the request started.
            await work.users.lock(author.id)
            await work.feedback.add(post)
            view = await _view(work, author, post.id)
            await work.commit()
        return view

    async def update(
        self, user: User, post_id: UUID, **changes: Unpack[FeedbackChanges]
    ) -> FeedbackView:
        async with self._unit_of_work() as work:
            post = await work.feedback.lock(post_id)
            post.check_edited_by(user)
            updated = replace(post, **changes, updated_at=self._clock.now()).cleaned()
            await work.feedback.update(updated)
            view = await _view(work, user, post_id)
            await work.commit()
        return view

    async def set_status(
        self, admin: User, post_id: UUID, status: FeedbackStatus, decline_reason: str | None
    ) -> FeedbackView:
        """The former reason disappears, whatever the new status."""
        async with self._unit_of_work() as work:
            post = await work.feedback.lock(post_id)
            now = self._clock.now()
            updated = replace(post, status=status, decline_reason=decline_reason, updated_at=now)
            await work.feedback.update(updated.cleaned())
            view = await _view(work, admin, post_id)
            await work.commit()
        return view

    async def delete(self, user: User, post_id: UUID) -> None:
        async with self._unit_of_work() as work:
            post = await work.feedback.lock(post_id)
            post.check_deleted_by(user)
            await work.feedback.delete(post_id)
            await work.commit()

    async def vote(self, user: User, post_id: UUID) -> FeedbackView:
        async with self._unit_of_work() as work:
            await _check_vote(work, user, post_id)
            await work.feedback.add_vote(post_id, user.id, self._clock.now())
            view = await _view(work, user, post_id)
            await work.commit()
        return view

    async def take_vote_back(self, user: User, post_id: UUID) -> FeedbackView:
        async with self._unit_of_work() as work:
            await _check_vote(work, user, post_id)
            await work.feedback.remove_vote(post_id, user.id)
            view = await _view(work, user, post_id)
            await work.commit()
        return view


async def _check_vote(work: UnitOfWork, user: User, post_id: UUID) -> None:
    """Until the vote is saved, neither the account nor the post can disappear."""
    await work.users.lock(user.id)
    held = await work.feedback.hold([post_id])
    if not held:
        raise NotFoundError("Post not found")
    held[0].check_vote_of(user)


async def _view(work: UnitOfWork, viewer: User, post_id: UUID) -> FeedbackView:
    view = await work.feedback.view(post_id, viewer.id)
    if view is None:
        raise NotFoundError("Post not found")
    return view
