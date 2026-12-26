from collections.abc import Collection, Mapping
from datetime import datetime
from uuid import UUID

from sqlalchemy import ColumnElement, Select, delete, exists, func, or_, select
from sqlalchemy.dialects.postgresql import insert

from src.adapters.sqlalchemy.models import FeedbackPostRow, FeedbackVoteRow, UserRow
from src.adapters.sqlalchemy.repository import SqlAlchemyRepository
from src.adapters.sqlalchemy.user_repository import to_user
from src.domain.model.feedback import (
    FeedbackCategory,
    FeedbackFilter,
    FeedbackPost,
    FeedbackSort,
    FeedbackStatus,
    FeedbackView,
)
from src.domain.model.page import Page
from src.domain.ports.feedback_repository import FeedbackRepository

# All counted at once: one count for each post would take longer as soon as they are sorted.
_COUNTED = (
    select(FeedbackVoteRow.post_id, func.count().label("votes"))
    .group_by(FeedbackVoteRow.post_id)
    .subquery()
)
_VOTES = func.coalesce(_COUNTED.c.votes, 0)


def _views(viewer_id: UUID) -> Select[FeedbackPostRow, UserRow, int, bool]:
    """The author and the votes come with the posts, so a page is one query."""
    voted = (
        exists()
        .where(FeedbackVoteRow.post_id == FeedbackPostRow.id, FeedbackVoteRow.user_id == viewer_id)
        .correlate(FeedbackPostRow)
    )
    return (
        select(FeedbackPostRow, UserRow, _VOTES, voted)
        .outerjoin(UserRow, UserRow.id == FeedbackPostRow.author_id)
        .outerjoin(_COUNTED, _COUNTED.c.post_id == FeedbackPostRow.id)
    )


class SqlAlchemyFeedbackRepository(
    SqlAlchemyRepository[FeedbackPost, FeedbackPostRow], FeedbackRepository
):
    row_type = FeedbackPostRow
    not_found = "Post not found"

    async def view(self, post_id: UUID, viewer_id: UUID) -> FeedbackView | None:
        found = await self._read(_views(viewer_id).where(FeedbackPostRow.id == post_id))
        return found[0] if found else None

    async def page(
        self,
        viewer_id: UUID,
        chosen: FeedbackFilter,
        sort: FeedbackSort,
        limit: int,
        offset: int,
    ) -> Page[FeedbackView]:
        conditions: list[ColumnElement[bool]] = []
        if chosen.category is not None:
            conditions.append(FeedbackPostRow.category == chosen.category)
        if chosen.status is not None:
            conditions.append(FeedbackPostRow.status == chosen.status)
        if chosen.author_id is not None:
            conditions.append(FeedbackPostRow.author_id == chosen.author_id)
        # The identifier comes last, so that the order never changes between pages.
        votes_first = [_VOTES.desc()] if sort is FeedbackSort.VOTES else []
        views = await self._read(
            _views(viewer_id)
            .where(*conditions)
            .order_by(*votes_first, FeedbackPostRow.created_at.desc(), FeedbackPostRow.id)
            .limit(limit)
            .offset(offset)
        )
        total = await self._session.execute(
            select(func.count()).select_from(FeedbackPostRow).where(*conditions)
        )
        return Page(views, total.scalar_one())

    async def count_by_category(self) -> Mapping[FeedbackCategory, int]:
        rows = await self._session.execute(
            select(FeedbackPostRow.category, func.count()).group_by(FeedbackPostRow.category)
        )
        return dict.fromkeys(FeedbackCategory, 0) | {
            FeedbackCategory(category): count for category, count in rows
        }

    async def delete_all(self, author_id: UUID, statuses: Collection[FeedbackStatus]) -> None:
        # Nobody can vote for them or change their status from now on.
        await self._session.execute(
            select(FeedbackPostRow.id)
            .where(FeedbackPostRow.author_id == author_id)
            .order_by(FeedbackPostRow.id)
            .with_for_update()
        )
        # Never a list of identifiers: a query takes 32,767 values at most, and one account can
        # have more posts.
        doomed = FeedbackPostRow.author_id == author_id, FeedbackPostRow.status.in_(statuses)
        doomed_ids = select(FeedbackPostRow.id).where(*doomed)
        # Then every vote that is about to go, always in the same order. Two members who voted for
        # each other and leave at the same time would otherwise wait for each other.
        await self._session.execute(
            select(FeedbackVoteRow.post_id)
            .where(
                or_(FeedbackVoteRow.user_id == author_id, FeedbackVoteRow.post_id.in_(doomed_ids))
            )
            .order_by(FeedbackVoteRow.post_id, FeedbackVoteRow.user_id)
            .with_for_update()
        )
        await self._session.execute(delete(FeedbackPostRow).where(*doomed))

    async def add_vote(self, post_id: UUID, user_id: UUID, now: datetime) -> None:
        await self._session.execute(
            insert(FeedbackVoteRow)
            .values(post_id=post_id, user_id=user_id, created_at=now)
            .on_conflict_do_nothing()
        )

    async def remove_vote(self, post_id: UUID, user_id: UUID) -> None:
        await self._session.execute(
            delete(FeedbackVoteRow).where(
                FeedbackVoteRow.post_id == post_id, FeedbackVoteRow.user_id == user_id
            )
        )

    async def _read(
        self, statement: Select[FeedbackPostRow, UserRow, int, bool]
    ) -> list[FeedbackView]:
        return [
            FeedbackView(
                post=self._to_entity(post),
                author=None if author is None else to_user(author),
                votes=votes,
                voted=voted,
            )
            for post, author, votes, voted in await self._session.execute(statement)
        ]

    def _to_row(self, entity: FeedbackPost) -> FeedbackPostRow:
        return FeedbackPostRow(
            id=entity.id,
            author_id=entity.author_id,
            category=entity.category,
            title=entity.title,
            description=entity.description,
            status=entity.status,
            decline_reason=entity.decline_reason,
            created_at=entity.created_at,
            updated_at=entity.updated_at,
        )

    def _to_entity(self, row: FeedbackPostRow) -> FeedbackPost:
        return FeedbackPost(
            id=row.id,
            author_id=row.author_id,
            category=FeedbackCategory(row.category),
            title=row.title,
            description=row.description,
            status=FeedbackStatus(row.status),
            decline_reason=row.decline_reason,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
