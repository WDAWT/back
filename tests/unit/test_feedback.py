"""Rules on the ideas and the bugs: who does what, depending on the status."""

from dataclasses import replace
from datetime import timedelta
from uuid import uuid4

import pytest

from src.domain.exceptions import (
    DomainError,
    FeedbackLockedError,
    ForbiddenError,
    InvalidInputError,
    NotFoundError,
    VotesClosedError,
)
from src.domain.model.feedback import (
    FeedbackCategory,
    FeedbackFilter,
    FeedbackPost,
    FeedbackSort,
    FeedbackStatus,
    FeedbackView,
)
from src.domain.model.user import User
from src.domain.services.feedback import FeedbackService
from tests.fakes.clock import FakeClock
from tests.fakes.unit_of_work import InMemoryUnitOfWork
from tests.unit.helpers import ADMIN, ALICE, BOB, CREATED

IDEA, BUG = FeedbackCategory.IDEA, FeedbackCategory.BUG
PENDING, IN_PROGRESS = FeedbackStatus.PENDING, FeedbackStatus.IN_PROGRESS
DONE, DECLINED = FeedbackStatus.DONE, FeedbackStatus.DECLINED
EVERYTHING = FeedbackFilter()


@pytest.fixture
def work() -> InMemoryUnitOfWork:
    work = InMemoryUnitOfWork()
    work.saved_users = {user.id: user for user in (ALICE, BOB, ADMIN)}
    return work


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def feedback(work: InMemoryUnitOfWork, clock: FakeClock) -> FeedbackService:
    return FeedbackService(lambda: work, clock)


def a_post(
    work: InMemoryUnitOfWork, status: FeedbackStatus = PENDING, author: User = ALICE
) -> FeedbackPost:
    """Already saved."""
    post = FeedbackPost(
        id=uuid4(),
        author_id=author.id,
        category=IDEA,
        title="Export",
        description="To show my meals",
        status=status,
        decline_reason="Not now" if status is DECLINED else None,
        created_at=CREATED,
        updated_at=CREATED,
    )
    work.saved_posts[post.id] = post
    return post


# The table that the maintainer approved. Anything else is allowed.
FORBIDDEN, LOCKED = ForbiddenError, FeedbackLockedError
type Refusal = type[DomainError] | None
EDITS: dict[tuple[str, FeedbackStatus], Refusal] = {
    ("Alice", PENDING): None,
    **{("Alice", status): LOCKED for status in (IN_PROGRESS, DONE, DECLINED)},
    **{("Bob", status): FORBIDDEN for status in FeedbackStatus},
    **{("Root", status): FORBIDDEN for status in FeedbackStatus},
}
DELETIONS: dict[tuple[str, FeedbackStatus], Refusal] = {
    ("Alice", PENDING): None,
    ("Alice", IN_PROGRESS): LOCKED,
    ("Alice", DONE): LOCKED,
    ("Alice", DECLINED): None,
    **{("Bob", status): FORBIDDEN for status in FeedbackStatus},
    **{("Root", status): None for status in FeedbackStatus},
}
VOTES: dict[tuple[str, FeedbackStatus], Refusal] = {
    **{("Alice", status): FORBIDDEN for status in FeedbackStatus},
    **{
        (name, status): refusal
        for name in ("Bob", "Root")
        for status, refusal in (
            (PENDING, None),
            (IN_PROGRESS, None),
            (DONE, VotesClosedError),
            (DECLINED, VotesClosedError),
        )
    },
}
# An admin who wrote the post: the rights of its author and those of an admin.
OWN_EDITS: dict[FeedbackStatus, Refusal] = {
    PENDING: None,
    **dict.fromkeys((IN_PROGRESS, DONE, DECLINED), LOCKED),
}
PEOPLE = {user.username: user for user in (ALICE, BOB, ADMIN)}


@pytest.mark.parametrize(("who", "status", "refusal"), [(*k, v) for k, v in EDITS.items()])
async def test_who_edits_a_post_of_alice(
    feedback: FeedbackService,
    work: InMemoryUnitOfWork,
    clock: FakeClock,
    who: str,
    status: FeedbackStatus,
    refusal: Refusal,
) -> None:
    post = a_post(work, status)
    if refusal is not None:
        with pytest.raises(refusal):
            await feedback.update(PEOPLE[who], post.id, title="Something else")
        assert work.saved_posts == {post.id: post}
        return

    view = await feedback.update(PEOPLE[who], post.id, title=" PDF ", category=BUG)

    expected = replace(post, title="PDF", category=BUG, updated_at=clock.now())
    assert view == FeedbackView(expected, author=ALICE, votes=0, voted=False)
    assert work.saved_posts == {post.id: expected}


@pytest.mark.parametrize(("who", "status", "refusal"), [(*k, v) for k, v in DELETIONS.items()])
async def test_who_deletes_a_post_of_alice(
    feedback: FeedbackService,
    work: InMemoryUnitOfWork,
    who: str,
    status: FeedbackStatus,
    refusal: Refusal,
) -> None:
    post, other = a_post(work, status), a_post(work)
    work.saved_votes = {(post.id, BOB.id), (other.id, BOB.id)}
    if refusal is not None:
        with pytest.raises(refusal):
            await feedback.delete(PEOPLE[who], post.id)
        assert len(work.saved_posts) == len(work.saved_votes) == 2
        return

    await feedback.delete(PEOPLE[who], post.id)

    assert work.saved_posts == {other.id: other}
    assert work.saved_votes == {(other.id, BOB.id)}


@pytest.mark.parametrize(("who", "status", "refusal"), [(*k, v) for k, v in VOTES.items()])
async def test_who_votes_for_a_post_of_alice(
    feedback: FeedbackService,
    work: InMemoryUnitOfWork,
    who: str,
    status: FeedbackStatus,
    refusal: Refusal,
) -> None:
    post = a_post(work, status)
    before = {(post.id, uuid4())}
    work.saved_votes = set(before)
    if refusal is not None:
        for action in (feedback.vote, feedback.take_vote_back):
            with pytest.raises(refusal):
                await action(PEOPLE[who], post.id)
        assert work.saved_votes == before
        return

    # Twice each: the second time changes nothing.
    for _ in range(2):
        view = await feedback.vote(PEOPLE[who], post.id)
        assert (view.votes, view.voted) == (2, True)
    for _ in range(2):
        view = await feedback.take_vote_back(PEOPLE[who], post.id)
        assert (view.votes, view.voted) == (1, False)


@pytest.mark.parametrize("status", FeedbackStatus)
async def test_an_admin_and_their_own_post(
    feedback: FeedbackService, work: InMemoryUnitOfWork, status: FeedbackStatus
) -> None:
    post = a_post(work, status, author=ADMIN)

    if (refusal := OWN_EDITS[status]) is None:
        assert (await feedback.update(ADMIN, post.id, title="PDF")).post.title == "PDF"
    else:
        with pytest.raises(refusal):
            await feedback.update(ADMIN, post.id, title="PDF")
    for action in (feedback.vote, feedback.take_vote_back):
        with pytest.raises(FORBIDDEN):
            await action(ADMIN, post.id)
    await feedback.delete(ADMIN, post.id)
    assert work.saved_posts == {}


async def test_taking_one_vote_back_keeps_the_others(
    feedback: FeedbackService, work: InMemoryUnitOfWork
) -> None:
    first, second = a_post(work), a_post(work)
    for post in (first, second):
        await feedback.vote(BOB, post.id)

    await feedback.take_vote_back(BOB, first.id)

    assert work.saved_votes == {(second.id, BOB.id)}


@pytest.mark.parametrize("before", FeedbackStatus)
@pytest.mark.parametrize("after", FeedbackStatus)
async def test_an_admin_moves_a_post_from_any_status_to_any_other(
    feedback: FeedbackService,
    work: InMemoryUnitOfWork,
    clock: FakeClock,
    before: FeedbackStatus,
    after: FeedbackStatus,
) -> None:
    post = a_post(work, before)

    view = await feedback.set_status(ADMIN, post.id, after, None)

    # The former reason has gone.
    assert view.post == replace(post, status=after, decline_reason=None, updated_at=clock.now())
    assert work.saved_posts == {post.id: view.post}


async def test_only_a_declined_post_has_a_reason(
    feedback: FeedbackService, work: InMemoryUnitOfWork
) -> None:
    post = a_post(work)

    declined = await feedback.set_status(ADMIN, post.id, DECLINED, " Too expensive ")
    assert declined.post.decline_reason == "Too expensive"
    assert (await feedback.set_status(ADMIN, post.id, DECLINED, "  ")).post.decline_reason is None
    for status in (PENDING, IN_PROGRESS, DONE):
        with pytest.raises(InvalidInputError):
            await feedback.set_status(ADMIN, post.id, status, "Too expensive")
    with pytest.raises(InvalidInputError):
        await feedback.set_status(ADMIN, post.id, DECLINED, "x" * 501)

    assert work.saved_posts[post.id].status is DECLINED


async def test_a_new_post(
    feedback: FeedbackService, work: InMemoryUnitOfWork, clock: FakeClock
) -> None:
    view = await feedback.create(ALICE, category=BUG, title=" Export ", description=" It fails ")

    assert view.post == FeedbackPost(
        id=view.post.id,
        author_id=ALICE.id,
        category=BUG,
        title="Export",
        description="It fails",
        created_at=clock.now(),
        updated_at=clock.now(),
    )
    assert view.post.status is PENDING
    assert (view.author, view.votes, view.voted) == (ALICE, 0, False)
    assert work.saved_posts == {view.post.id: view.post}


@pytest.mark.parametrize(
    ("title", "description"), [(" ", "d"), ("t", " "), ("x" * 101, "d"), ("t", "x" * 2001)]
)
async def test_invalid_texts_are_refused(
    feedback: FeedbackService, work: InMemoryUnitOfWork, title: str, description: str
) -> None:
    with pytest.raises(InvalidInputError):
        await feedback.create(ALICE, category=IDEA, title=title, description=description)
    assert work.saved_posts == {}

    post = a_post(work)
    with pytest.raises(InvalidInputError):
        await feedback.update(ALICE, post.id, title=title, description=description)
    assert work.saved_posts == {post.id: post}


async def test_browsing(
    feedback: FeedbackService, work: InMemoryUnitOfWork, clock: FakeClock
) -> None:
    async def add(title: str, author: User, category: FeedbackCategory, *voters: User) -> None:
        clock.advance(timedelta(minutes=1))
        view = await feedback.create(author, category=category, title=title, description="d")
        for voter in voters:
            await feedback.vote(voter, view.post.id)

    await add("A", ALICE, IDEA, BOB)
    await add("B", BOB, IDEA)
    await add("C", ALICE, BUG, BOB, ADMIN)
    await add("D", BOB, IDEA, ALICE)

    async def titles(
        chosen: FeedbackFilter = EVERYTHING,
        sort: FeedbackSort = FeedbackSort.VOTES,
        limit: int = 10,
        offset: int = 0,
    ) -> str:
        page, counts = await feedback.browse(BOB, chosen, sort, limit, offset)
        assert counts == {IDEA: 3, BUG: 1}
        return f"{''.join(view.post.title for view in page.items)} of {page.total}"

    assert await titles() == "CDAB of 4"
    assert await titles(sort=FeedbackSort.DATE) == "DCBA of 4"
    assert await titles(limit=2, offset=1) == "DA of 4"
    assert await titles(FeedbackFilter(IDEA)) == "DAB of 3"
    assert await titles(FeedbackFilter(author_id=BOB.id)) == "DB of 2"
    assert await titles(FeedbackFilter(status=DONE)) == " of 0"
    page, _ = await feedback.browse(BOB, EVERYTHING, FeedbackSort.VOTES, 10, 0)
    assert [(view.votes, view.voted) for view in page.items] == [
        (2, True),
        (1, False),
        (1, True),
        (0, False),
    ]


async def test_a_post_that_does_not_exist(feedback: FeedbackService) -> None:
    nothing = uuid4()
    for action in (
        feedback.get(ALICE, nothing),
        feedback.update(ALICE, nothing, title="t"),
        feedback.set_status(ADMIN, nothing, DONE, None),
        feedback.delete(ADMIN, nothing),
        feedback.vote(ALICE, nothing),
        feedback.take_vote_back(ALICE, nothing),
    ):
        with pytest.raises(NotFoundError):
            await action


async def test_a_deleted_account_can_no_longer_write(
    feedback: FeedbackService, work: InMemoryUnitOfWork
) -> None:
    post = a_post(work, author=BOB)
    del work.saved_users[ALICE.id]

    with pytest.raises(NotFoundError):
        await feedback.create(ALICE, category=IDEA, title="t", description="d")
    with pytest.raises(NotFoundError):
        await feedback.vote(ALICE, post.id)


async def test_a_post_without_an_author_stays_readable(
    feedback: FeedbackService, work: InMemoryUnitOfWork
) -> None:
    post = replace(a_post(work, DONE), author_id=None)
    work.saved_posts = {post.id: post}

    assert (await feedback.get(BOB, post.id)).author is None
    with pytest.raises(ForbiddenError):
        await feedback.delete(BOB, post.id)
