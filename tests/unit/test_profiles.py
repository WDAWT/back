"""Rules on profiles: what a change touches, and what happens to the images."""

from dataclasses import replace
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest

from src.domain.exceptions import InvalidUsernameError, NotFoundError, UsernameTakenError
from src.domain.model.feedback import FeedbackCategory, FeedbackStatus
from src.domain.model.image import ImageSlot
from src.domain.model.user import HealthFrequency, Profile, ProfileChanges, Role, User
from src.domain.services.feedback import FeedbackService
from src.domain.services.images import ImageService
from src.domain.services.users import UserService
from tests.fakes.clock import FakeClock
from tests.fakes.images import FakeDefaultImages, FakeImageConverter, InMemoryImageStorage
from tests.fakes.unit_of_work import InMemoryUnitOfWork
from tests.unit.helpers import a_meal, a_supplement


@pytest.fixture
def work() -> InMemoryUnitOfWork:
    return InMemoryUnitOfWork()


@pytest.fixture
def storage() -> InMemoryImageStorage:
    return InMemoryImageStorage()


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def users(work: InMemoryUnitOfWork, storage: InMemoryImageStorage, clock: FakeClock) -> UserService:
    return UserService(
        lambda: work, ImageService(storage, FakeImageConverter(), FakeDefaultImages()), clock
    )


@pytest.fixture
def alice(work: InMemoryUnitOfWork, clock: FakeClock) -> User:
    return saved(work, clock, "Alice")


def saved(work: InMemoryUnitOfWork, clock: FakeClock, name: str) -> User:
    """An account that already exists, and that has not changed for a day."""
    user = User(
        id=uuid4(),
        email=f"{name.lower()}@example.com",
        username=name,
        password_hash="hash",
        roles=frozenset({Role.USER}),
        created_at=clock.now() - timedelta(days=1),
        updated_at=clock.now() - timedelta(days=1),
    )
    work.saved_users[user.id] = user
    return user


@pytest.mark.parametrize(
    ("changes", "saved"),
    [
        ({}, {}),
        ({"username": " Alicia "}, {"username": "Alicia"}),
        ({"restock_reminders_enabled": True}, {"restock_reminders_enabled": True}),
        ({"health_frequency": HealthFrequency.WEEKLY}, {"health_frequency": "weekly"}),
        ({"health_shared": False}, {"health_shared": False}),
        (
            {"username": "ALICE", "restock_reminders_enabled": True},
            {"username": "ALICE", "restock_reminders_enabled": True},
        ),
    ],
    ids=["nothing", "username", "reminders", "frequency", "sharing", "case of the username"],
)
async def test_only_the_given_fields_change(
    users: UserService,
    clock: FakeClock,
    alice: User,
    changes: ProfileChanges,
    saved: dict[str, Any],
) -> None:
    changed = await users.update(alice.id, **changes)

    assert await users.get(alice.id) == changed
    assert changed == replace(alice, **saved, updated_at=clock.now())


@pytest.mark.parametrize(
    ("username", "error"), [("Al", InvalidUsernameError), ("bOB", UsernameTakenError)]
)
async def test_a_refused_username_changes_nothing(
    users: UserService,
    work: InMemoryUnitOfWork,
    clock: FakeClock,
    alice: User,
    username: str,
    error: type[Exception],
) -> None:
    saved(work, clock, "Bob")

    with pytest.raises(error):
        await users.update(alice.id, username=username, restock_reminders_enabled=True)

    assert await users.get(alice.id) == alice


async def test_an_image_replaces_the_previous_one_and_spares_the_other(
    users: UserService, storage: InMemoryImageStorage, alice: User
) -> None:
    background = await users.replace_background(alice.id, b"landscape")
    first = await users.replace_avatar(alice.id, b"photo")
    second = await users.replace_avatar(alice.id, b"better photo")

    changed = await users.get(alice.id)
    assert (changed.avatar_key, changed.background_key) == (second, background)
    assert first != second
    # Each one was shrunk to the size of its slot.
    assert storage.images == {second: b"better photo, 512 px", background: b"landscape, 1920 px"}


async def test_removing_an_image(
    users: UserService, storage: InMemoryImageStorage, alice: User
) -> None:
    avatar = await users.replace_avatar(alice.id, b"photo")
    await users.replace_background(alice.id, b"landscape")

    await users.delete_background(alice.id)

    assert set(storage.images) == {avatar}
    changed = await users.get(alice.id)
    assert (changed.avatar_key, changed.background_key) == (avatar, None)

    await users.delete_avatar(alice.id)
    await users.delete_avatar(alice.id)

    assert storage.images == {}
    assert (await users.get(alice.id)).avatar_key is None


async def test_deleting_an_account_deletes_all_its_images(
    users: UserService,
    work: InMemoryUnitOfWork,
    storage: InMemoryImageStorage,
    clock: FakeClock,
    alice: User,
) -> None:
    bob = saved(work, clock, "Bob")
    await users.replace_avatar(alice.id, b"photo")
    await users.replace_background(alice.id, b"landscape")
    await storage.upload(ImageSlot.supplement(alice.id, uuid4()).new_key(), b"bottle")
    kept = await users.replace_avatar(bob.id, b"photo of Bob")

    await users.delete(alice.id)

    assert set(work.saved_users) == {bob.id}
    assert set(storage.images) == {kept}


async def test_a_deleted_account_leaves_the_posts_that_were_taken_up(
    users: UserService, work: InMemoryUnitOfWork, clock: FakeClock, alice: User
) -> None:
    bob = saved(work, clock, "Bob")
    feedback = FeedbackService(lambda: work, clock)
    posts = {}
    for author in (alice, bob):
        for status in FeedbackStatus:
            view = await feedback.create(
                author, category=FeedbackCategory.IDEA, title=status, description="d"
            )
            await feedback.set_status(bob, view.post.id, status, None)
            posts[author.username, status] = view.post.id

    await users.delete(alice.id)

    left = {posts["Alice", status] for status in (FeedbackStatus.IN_PROGRESS, FeedbackStatus.DONE)}
    assert {post.id for post in work.saved_posts.values() if post.author_id is None} == left
    of_bob = {posts["Bob", status] for status in FeedbackStatus}
    assert work.saved_posts.keys() == left | of_bob


async def test_an_account_stays_whole_if_its_images_cannot_be_deleted(
    work: InMemoryUnitOfWork, clock: FakeClock, alice: User
) -> None:
    class BrokenStorage(InMemoryImageStorage):
        async def delete_prefix(self, prefix: str) -> None:
            raise ConnectionError("storage unreachable")

    service = UserService(
        lambda: work,
        ImageService(BrokenStorage(), FakeImageConverter(), FakeDefaultImages()),
        clock,
    )

    with pytest.raises(ConnectionError):
        await service.delete(alice.id)

    assert await service.get(alice.id) == alice


async def test_an_account_deleted_during_an_upload_leaves_no_image(
    work: InMemoryUnitOfWork, clock: FakeClock, alice: User
) -> None:
    class SlowStorage(InMemoryImageStorage):
        async def upload(self, key: str, content: bytes) -> None:
            # The worst moment: the images are already deleted when this one arrives.
            await service.delete(alice.id)
            await super().upload(key, content)

    storage = SlowStorage()
    service = UserService(
        lambda: work, ImageService(storage, FakeImageConverter(), FakeDefaultImages()), clock
    )

    with pytest.raises(NotFoundError):
        await service.replace_avatar(alice.id, b"photo")

    assert storage.images == {}
    assert work.saved_users == {}


async def test_an_unknown_user(users: UserService, alice: User) -> None:
    unknown = UUID(int=0)

    for action in (
        users.get(unknown),
        users.profile(unknown),
        users.update(unknown, username="Nobody"),
        users.delete_avatar(unknown),
        users.delete(unknown),
    ):
        with pytest.raises(NotFoundError, match="User not found"):
            await action


async def test_a_profile_says_how_much_its_user_shares(
    users: UserService, work: InMemoryUnitOfWork, clock: FakeClock, alice: User
) -> None:
    bob = saved(work, clock, "Bob")
    magnesium, zinc = a_supplement(alice), a_supplement(alice)
    work.saved_supplements = {each.id: each for each in (magnesium, zinc, a_supplement(bob))}
    lunch = a_meal(alice)
    work.saved_meals = {lunch.id: lunch}

    assert await users.profile(alice.id) == Profile(
        alice, supplements_count=2, meals_count=1, diet_days_count=0
    )
    assert (await users.browse(limit=10, offset=0)).items == [
        await users.profile(alice.id),
        Profile(bob, supplements_count=1, meals_count=0, diet_days_count=0),
    ]


async def test_browsing_goes_through_everyone_in_order(
    users: UserService, work: InMemoryUnitOfWork, clock: FakeClock
) -> None:
    for name in ("bob", "Alice", "Dave", "carol", "Eve"):
        saved(work, clock, name)

    pages = [await users.browse(limit=2, offset=offset) for offset in (0, 2, 4, 6)]

    assert [[profile.user.username for profile in page.items] for page in pages] == [
        ["Alice", "bob"],
        ["carol", "Dave"],
        ["Eve"],
        [],
    ]
    assert {page.total for page in pages} == {5}
