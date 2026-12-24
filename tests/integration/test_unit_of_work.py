"""One transaction per use case."""

import asyncio
import traceback
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from src.adapters.sqlalchemy.user_repository import SqlAlchemyUserRepository
from src.container import Container
from src.domain.exceptions import EmailTakenError, NotFoundError
from src.domain.model.token import RefreshToken
from src.domain.model.user import Role, User
from src.domain.ports.unit_of_work import UnitOfWork

type Start = Callable[[], UnitOfWork]


def a_user(name: str) -> User:
    now = datetime.now(UTC)
    return User(
        id=uuid4(),
        email=f"{name.lower()}@example.com",
        username=name,
        password_hash="$argon2id$secret",
        roles=frozenset({Role.USER}),
        created_at=now,
        updated_at=now,
    )


ALICE, BOB = a_user("Alice"), a_user("Bob")


@pytest.fixture
def start(container: Container) -> Start:
    return container.database.unit_of_work


async def saved(start: Start, *users: User) -> list[User | None]:
    """What another transaction reads."""
    async with start() as work:
        return [await work.users.get(user.id) for user in users]


async def test_commit_saves_everything(start: Start) -> None:
    async with start() as work:
        await work.users.add(ALICE)
        await work.users.add(BOB)
        assert await saved(start, ALICE, BOB) == [None, None]
        await work.commit()

    assert await saved(start, ALICE, BOB) == [ALICE, BOB]


async def test_a_use_case_that_fails_midway_writes_nothing(start: Start) -> None:
    async def register_two_accounts() -> None:
        async with start() as work:
            await work.users.add(ALICE)
            raise RuntimeError("the second step fails")

    with pytest.raises(RuntimeError):
        await register_two_accounts()

    assert await saved(start, ALICE) == [None]


async def test_a_write_refused_by_the_database_cancels_the_others(start: Start) -> None:
    async def register_two_accounts() -> None:
        async with start() as work:
            await work.users.add(ALICE)
            await work.users.add(replace(BOB, email=ALICE.email))
            await work.commit()

    with pytest.raises(EmailTakenError):
        await register_two_accounts()

    assert await saved(start, ALICE, BOB) == [None, None]


async def test_forgetting_to_commit_writes_nothing(start: Start) -> None:
    async with start() as work:
        await work.users.add(ALICE)

    assert await saved(start, ALICE) == [None]


@pytest.mark.parametrize(
    ("changes", "broken"),
    [({"username": "Al"}, "ck_users_username_length"), ({"email": None}, "email")],
)
async def test_another_broken_rule_is_an_error_that_does_not_show_the_row(
    start: Start, changes: dict[str, str], broken: str
) -> None:
    async with start() as work:
        with pytest.raises(RuntimeError, match=broken) as error:
            await work.users.add(replace(ALICE, **changes))  # type: ignore[arg-type]

    # This is what the server writes in its logs.
    assert "argon2id" not in "".join(traceback.format_exception(error.value))


async def test_update_and_delete(start: Start) -> None:
    async with start() as work:
        await work.users.add(ALICE)
        await work.users.add(BOB)
        await work.commit()

    everything = replace(
        ALICE,
        email="new@example.com",
        username="Alicia",
        password_hash="$argon2id$other",
        roles=frozenset({Role.USER, Role.ADMIN}),
        avatar_key="users/1/avatar/1.webp",
        background_key="users/1/background/1.webp",
        restock_reminders_enabled=True,
        updated_at=datetime.now(UTC),
    )
    async with start() as work:
        assert isinstance(work.users, SqlAlchemyUserRepository)
        assert await work.users.lock(ALICE.id) == ALICE
        await work.users.update(everything)
        await work.users.delete(BOB.id)
        await work.users.delete(uuid4())
        await work.commit()

    assert await saved(start, ALICE, BOB) == [everything, None]


async def test_each_simultaneous_change_sees_the_previous_one(start: Start) -> None:
    async with start() as work:
        await work.users.add(ALICE)
        await work.commit()

    async def change_avatar(key: str) -> str | None:
        async with start() as work:
            user = await work.users.lock(ALICE.id)
            await work.users.update(replace(user, avatar_key=key))
            await work.commit()
        return user.avatar_key

    keys = [f"{number}.webp" for number in range(5)]
    replaced = await asyncio.gather(*(change_avatar(key) for key in keys))

    [alice] = await saved(start, ALICE)
    assert alice is not None
    # Otherwise, the image of a forgotten key would stay in the storage forever.
    assert {*replaced, alice.avatar_key} == {None, *keys}


async def test_a_locked_user_can_still_open_a_session(start: Start) -> None:
    async with start() as work:
        await work.users.add(ALICE)
        await work.commit()
        await work.users.lock(ALICE.id)

        async with asyncio.timeout(2), start() as other:
            now = datetime.now(UTC)
            await other.refresh_tokens.add(
                RefreshToken(
                    id=uuid4(),
                    user_id=ALICE.id,
                    token_hash="hash",
                    created_at=now,
                    expires_at=now,
                )
            )
            await other.commit()


async def test_a_missing_user_cannot_be_locked(start: Start) -> None:
    async with start() as work:
        with pytest.raises(NotFoundError, match="User not found"):
            await work.users.lock(ALICE.id)
