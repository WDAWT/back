"""Rules on notifications: what their owner finds, and who can change them."""

from datetime import timedelta
from uuid import uuid4

import pytest

from src.domain.exceptions import ForbiddenError, NotFoundError
from src.domain.model.notification import Inbox, Notification
from src.domain.model.supplement import Supplement
from src.domain.model.user import User
from src.domain.services.notifications import NotificationService
from tests.fakes.clock import FakeClock
from tests.fakes.unit_of_work import InMemoryUnitOfWork
from tests.unit.helpers import ADMIN, ALICE, BOB, a_supplement


@pytest.fixture
def work() -> InMemoryUnitOfWork:
    return InMemoryUnitOfWork()


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def notifications(work: InMemoryUnitOfWork, clock: FakeClock) -> NotificationService:
    return NotificationService(lambda: work, clock)


def notify(
    work: InMemoryUnitOfWork,
    clock: FakeClock,
    user: User = ALICE,
    supplement: Supplement | None = None,
) -> Notification:
    """One minute after the previous one."""
    clock.advance(timedelta(minutes=1))
    notification = Notification(
        id=uuid4(),
        user_id=user.id,
        supplement_id=supplement.id if supplement else None,
        title="Title",
        description="Description",
        created_at=clock.now(),
    )
    work.saved_notifications[notification.id] = notification
    return notification


async def read(
    notifications: NotificationService,
    user: User = ALICE,
    *,
    unread_only: bool = False,
    limit: int = 20,
    offset: int = 0,
) -> Inbox:
    return await notifications.inbox(user, unread_only=unread_only, limit=limit, offset=offset)


async def test_the_inbox_goes_from_the_newest_to_the_oldest(
    work: InMemoryUnitOfWork, clock: FakeClock, notifications: NotificationService
) -> None:
    assert await read(notifications) == Inbox(items=[], total=0, unread=0)

    magnesium = a_supplement(ALICE)
    work.saved_supplements[magnesium.id] = magnesium
    first = notify(work, clock, supplement=magnesium)
    second = notify(work, clock)
    notify(work, clock, BOB)
    third = notify(work, clock)

    everything = [(third, None), (second, None), (first, magnesium)]
    assert await read(notifications) == Inbox(everything, total=3, unread=3)
    assert await read(notifications, limit=2) == Inbox(everything[:2], total=3, unread=3)
    assert await read(notifications, limit=2, offset=2) == Inbox(everything[2:], total=3, unread=3)


async def test_a_notification_is_unread_until_it_is_marked(
    work: InMemoryUnitOfWork, clock: FakeClock, notifications: NotificationService
) -> None:
    first, second = notify(work, clock), notify(work, clock)
    read_at = clock.now()

    await notifications.mark_read(ALICE, first.id)

    inbox = await read(notifications)
    assert [each.read_at for each, _ in inbox.items] == [None, read_at]
    assert (inbox.total, inbox.unread) == (2, 1)
    assert await read(notifications, unread_only=True) == Inbox([(second, None)], total=1, unread=1)

    # The first time is the one that counts.
    clock.advance(timedelta(hours=1))
    await notifications.mark_read(ALICE, first.id)
    assert work.saved_notifications[first.id].read_at == read_at


async def test_a_deleted_notification_is_gone(
    work: InMemoryUnitOfWork, clock: FakeClock, notifications: NotificationService
) -> None:
    first, second = notify(work, clock), notify(work, clock)

    await notifications.delete(ALICE, first.id)

    assert await read(notifications) == Inbox([(second, None)], total=1, unread=1)
    for missing in (first.id, uuid4()):
        for attempt in (notifications.mark_read, notifications.delete):
            with pytest.raises(NotFoundError, match="Notification not found"):
                await attempt(ALICE, missing)


@pytest.mark.parametrize("stranger", [BOB, ADMIN], ids=["user", "admin"])
async def test_only_its_owner_reads_and_changes_a_notification(
    work: InMemoryUnitOfWork, clock: FakeClock, notifications: NotificationService, stranger: User
) -> None:
    notification = notify(work, clock)

    assert await read(notifications, stranger) == Inbox([], total=0, unread=0)
    for attempt in (notifications.mark_read, notifications.delete):
        with pytest.raises(ForbiddenError):
            await attempt(stranger, notification.id)

    assert work.saved_notifications == {notification.id: notification}
