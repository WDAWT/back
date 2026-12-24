"""One transaction per use case, shown with a small entity stored in `users`."""

import traceback
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import ClassVar, Self
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from src.adapters.sqlalchemy.models import UserRow
from src.adapters.sqlalchemy.repository import SqlAlchemyRepository
from src.adapters.sqlalchemy.unit_of_work import SqlAlchemyUnitOfWork
from src.container import Container
from src.domain.exceptions import ConflictError


@dataclass(frozen=True)
class Account:
    id: UUID
    email: str
    username: str


class EmailTakenError(ConflictError):
    def __init__(self) -> None:
        super().__init__("This e-mail address is already used.")


class AccountRepository(SqlAlchemyRepository[Account, UserRow]):
    row_type = UserRow
    conflicts: ClassVar = {"uq_users_email": EmailTakenError}

    def _to_row(self, entity: Account) -> UserRow:
        now = datetime.now(UTC)
        return UserRow(
            id=entity.id,
            email=entity.email,
            username=entity.username,
            password_hash="$argon2id$secret",
            roles=["user"],
            restock_reminders_enabled=False,
            created_at=now,
            updated_at=now,
        )

    def _to_entity(self, row: UserRow) -> Account:
        return Account(id=row.id, email=row.email, username=row.username)


class AccountUnitOfWork(SqlAlchemyUnitOfWork):
    async def __aenter__(self) -> Self:
        await super().__aenter__()
        self.accounts = AccountRepository(self._session)
        return self


type Start = Callable[[], AccountUnitOfWork]

ALICE = Account(uuid4(), "alice@example.com", "Alice")
BOB = Account(uuid4(), "bob@example.com", "Bob")


@pytest.fixture
def start(container: Container) -> Start:
    sessions = async_sessionmaker(container.database.engine, expire_on_commit=False)
    return lambda: AccountUnitOfWork(sessions)


async def saved(start: Start, *accounts: Account) -> list[Account | None]:
    """What another transaction reads."""
    async with start() as work:
        return [await work.accounts.get(account.id) for account in accounts]


async def test_commit_saves_everything(start: Start) -> None:
    async with start() as work:
        await work.accounts.add(ALICE)
        await work.accounts.add(BOB)
        assert await saved(start, ALICE, BOB) == [None, None]
        await work.commit()

    assert await saved(start, ALICE, BOB) == [ALICE, BOB]


async def test_a_use_case_that_fails_midway_writes_nothing(start: Start) -> None:
    async def register_two_accounts() -> None:
        async with start() as work:
            await work.accounts.add(ALICE)
            raise RuntimeError("the second step fails")

    with pytest.raises(RuntimeError):
        await register_two_accounts()

    assert await saved(start, ALICE) == [None]


async def test_a_write_refused_by_the_database_cancels_the_others(start: Start) -> None:
    async def register_two_accounts() -> None:
        async with start() as work:
            await work.accounts.add(ALICE)
            await work.accounts.add(replace(BOB, email=ALICE.email))
            await work.commit()

    with pytest.raises(EmailTakenError):
        await register_two_accounts()

    assert await saved(start, ALICE, BOB) == [None, None]


async def test_forgetting_to_commit_writes_nothing(start: Start) -> None:
    async with start() as work:
        await work.accounts.add(ALICE)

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
            await work.accounts.add(replace(ALICE, **changes))  # type: ignore[arg-type]

    # This is what the server writes in its logs.
    assert "argon2id" not in "".join(traceback.format_exception(error.value))


async def test_update_and_delete(start: Start) -> None:
    async with start() as work:
        await work.accounts.add(ALICE)
        await work.accounts.add(BOB)
        await work.commit()

    renamed = replace(ALICE, username="Alicia")
    async with start() as work:
        await work.accounts.update(renamed)
        await work.accounts.delete(BOB.id)
        await work.accounts.delete(uuid4())
        await work.commit()

    assert await saved(start, ALICE, BOB) == [renamed, None]
