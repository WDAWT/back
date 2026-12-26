"""Accounts and sessions, with a clock that the tests move forward."""

from dataclasses import replace
from datetime import timedelta
from uuid import UUID

import pytest

from src.adapters.security.token_provider import JwtTokenProvider
from src.domain.exceptions import (
    EmailTakenError,
    InvalidAccessTokenError,
    InvalidEmailError,
    InvalidPasswordError,
    InvalidRefreshTokenError,
    InvalidUsernameError,
    NotFoundError,
    UsernameTakenError,
    WrongCredentialsError,
    WrongPasswordError,
)
from src.domain.model.token import Tokens
from src.domain.model.user import HealthFrequency, Role, User
from src.domain.services.auth import AuthService
from tests.fakes.clock import FakeClock
from tests.fakes.password_hasher import FakePasswordHasher
from tests.fakes.unit_of_work import InMemoryUnitOfWork, InMemoryUserRepository

PASSWORD = "a long password"
SECOND = timedelta(seconds=1)


@pytest.fixture
def work() -> InMemoryUnitOfWork:
    return InMemoryUnitOfWork()


@pytest.fixture
def passwords() -> FakePasswordHasher:
    return FakePasswordHasher()


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def auth(work: InMemoryUnitOfWork, passwords: FakePasswordHasher, clock: FakeClock) -> AuthService:
    return AuthService(lambda: work, passwords, JwtTokenProvider("a secret" * 4), clock)


async def register(auth: AuthService, name: str = "Alice") -> Tokens:
    return await auth.register(f"{name}@example.com", name, PASSWORD)


async def test_registering_creates_a_simple_user_who_is_logged_in(
    auth: AuthService, clock: FakeClock
) -> None:
    tokens = await auth.register(" Alice@Example.com ", " Alice ", PASSWORD)

    user = await auth.authenticate(tokens.access)
    assert (user.email, user.username) == ("alice@example.com", "Alice")
    assert user.roles == {Role.USER}
    assert user.password_hash == f"hash of {PASSWORD}"
    assert user.created_at == user.updated_at == clock.now()
    assert not user.restock_reminders_enabled
    assert (user.health_frequency, user.health_shared) == (HealthFrequency.DAILY, True)


async def test_the_command_line_creates_an_admin(auth: AuthService) -> None:
    await auth.create_admin("root@example.com", "Root", PASSWORD)

    tokens = await auth.login("root@example.com", PASSWORD)
    assert (await auth.authenticate(tokens.access)).roles == {Role.USER, Role.ADMIN}


@pytest.mark.parametrize(
    ("email", "username", "error"),
    [
        ("ALICE@example.com", "Bob", EmailTakenError),
        ("bob@example.com", "aLiCe", UsernameTakenError),
        ("bob", "Bob", InvalidEmailError),
        ("bob@example.com", "B", InvalidUsernameError),
    ],
)
async def test_a_refused_registration_creates_nothing(
    auth: AuthService,
    work: InMemoryUnitOfWork,
    email: str,
    username: str,
    error: type[Exception],
) -> None:
    await register(auth)
    before = work.saved_users, work.saved_tokens

    with pytest.raises(error):
        await auth.register(email, username, PASSWORD)

    assert (work.saved_users, work.saved_tokens) == before


async def test_a_new_password_that_is_too_short_is_refused(auth: AuthService) -> None:
    with pytest.raises(InvalidPasswordError):
        await auth.register("alice@example.com", "Alice", "1234567")

    user = await auth.authenticate((await register(auth)).access)
    with pytest.raises(InvalidPasswordError):
        await auth.change_password(user.id, PASSWORD, "1234567")


async def test_login_ignores_the_case_of_the_address(auth: AuthService) -> None:
    await register(auth)

    tokens = await auth.login("ALICE@example.com", PASSWORD)

    assert (await auth.authenticate(tokens.access)).username == "Alice"


async def test_a_failed_login_does_not_reveal_who_has_an_account(
    auth: AuthService, passwords: FakePasswordHasher
) -> None:
    await register(auth)
    errors, computations = [], []

    for email in ("alice@example.com", "nobody@example.com"):
        passwords.computations = 0
        with pytest.raises(WrongCredentialsError) as error:
            await auth.login(email, "a wrong password")
        errors.append((error.value.code, error.value.message))
        computations.append(passwords.computations)

    assert errors[0] == errors[1]
    # Hashing is what takes time: the same work means the same delay.
    assert computations == [1, 1]


async def test_the_access_token_lasts_15_minutes(auth: AuthService, clock: FakeClock) -> None:
    tokens = await register(auth)

    clock.advance(timedelta(minutes=15) - SECOND)
    assert await auth.authenticate(tokens.access)

    clock.advance(SECOND)
    with pytest.raises(InvalidAccessTokenError):
        await auth.authenticate(tokens.access)


async def test_the_refresh_token_works_only_once(auth: AuthService) -> None:
    first = await register(auth)

    second = await auth.refresh(first.refresh)

    assert (await auth.authenticate(second.access)).username == "Alice"
    with pytest.raises(InvalidRefreshTokenError):
        await auth.refresh(first.refresh)
    assert await auth.refresh(second.refresh)


async def test_a_session_ends_after_30_days_without_a_visit(
    auth: AuthService, clock: FakeClock
) -> None:
    tokens = await register(auth)

    # Each visit starts the 30 days again.
    for _ in range(3):
        clock.advance(timedelta(days=30) - SECOND)
        tokens = await auth.refresh(tokens.refresh)

    clock.advance(timedelta(days=30))
    with pytest.raises(InvalidRefreshTokenError):
        await auth.refresh(tokens.refresh)


async def test_logging_out_ends_this_session_only(auth: AuthService) -> None:
    phone = await register(auth)
    computer = await auth.login("alice@example.com", PASSWORD)

    await auth.logout(phone.refresh)
    await auth.logout(phone.refresh)

    with pytest.raises(InvalidRefreshTokenError):
        await auth.refresh(phone.refresh)
    assert await auth.refresh(computer.refresh)


async def test_changing_the_password_logs_out_the_other_devices(
    auth: AuthService, clock: FakeClock
) -> None:
    phone = await register(auth)
    computer = await auth.login("alice@example.com", PASSWORD)
    bob = await register(auth, "Bob")
    clock.advance(SECOND)

    user = await auth.authenticate(computer.access)
    renewed = await auth.change_password(user.id, PASSWORD, "another password")

    for tokens in (phone, computer):
        with pytest.raises(InvalidRefreshTokenError):
            await auth.refresh(tokens.refresh)
    assert await auth.refresh(renewed.refresh)
    assert await auth.refresh(bob.refresh)
    with pytest.raises(WrongCredentialsError):
        await auth.login("alice@example.com", PASSWORD)
    assert await auth.login("alice@example.com", "another password")
    changed = await auth.authenticate(renewed.access)
    assert changed.updated_at == user.updated_at + SECOND


async def test_changing_the_password_requires_the_current_one(
    auth: AuthService, work: InMemoryUnitOfWork
) -> None:
    tokens = await register(auth)
    user = await auth.authenticate(tokens.access)

    with pytest.raises(WrongPasswordError):
        await auth.change_password(user.id, "a wrong password", "another password")

    assert work.saved_users == {user.id: user}
    assert await auth.refresh(tokens.refresh)


async def test_the_account_is_read_again_for_each_request(
    auth: AuthService, work: InMemoryUnitOfWork
) -> None:
    admin = await auth.create_admin("root@example.com", "Root", PASSWORD)
    tokens = await auth.login("root@example.com", PASSWORD)

    work.saved_users = {admin.id: replace(admin, roles=frozenset({Role.USER}))}
    assert (await auth.authenticate(tokens.access)).roles == {Role.USER}

    work.saved_users = {}
    with pytest.raises(InvalidAccessTokenError):
        await auth.authenticate(tokens.access)


async def test_expired_refresh_tokens_are_deleted(
    auth: AuthService, work: InMemoryUnitOfWork, clock: FakeClock
) -> None:
    await register(auth)
    await register(auth, "Bob")

    clock.advance(timedelta(days=30))
    await auth.login("alice@example.com", PASSWORD)

    names = [work.saved_users[token.user_id].username for token in work.saved_tokens.values()]
    # Those of Bob wait for his next login.
    assert sorted(names) == ["Alice", "Bob"]


async def test_printing_an_account_or_its_tokens_shows_no_secret(auth: AuthService) -> None:
    tokens = await register(auth)
    user: User = await auth.authenticate(tokens.access)

    printed = f"{user!r} {tokens!r}"

    assert "Alice" in printed
    for secret in (user.password_hash, tokens.access, tokens.refresh):
        assert secret not in printed


@pytest.mark.parametrize("change", ["password", "deletion"])
async def test_an_account_that_changes_while_logging_in(
    auth: AuthService, work: InMemoryUnitOfWork, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    tokens = await register(auth)
    sessions = dict(work.saved_tokens)
    lock = InMemoryUserRepository.lock

    async def wait_for_the_change(self: InMemoryUserRepository, user_id: UUID) -> User:
        if change == "deletion":
            raise NotFoundError("User not found")
        return replace(await lock(self, user_id), password_hash="another hash")

    monkeypatch.setattr(InMemoryUserRepository, "lock", wait_for_the_change)

    with pytest.raises(WrongCredentialsError):
        await auth.login("alice@example.com", PASSWORD)
    assert work.saved_tokens == sessions
    if change == "deletion":
        with pytest.raises(InvalidRefreshTokenError):
            await auth.refresh(tokens.refresh)


async def test_a_session_revoked_while_it_was_renewed(
    auth: AuthService, work: InMemoryUnitOfWork, monkeypatch: pytest.MonkeyPatch
) -> None:
    tokens = await register(auth)
    lock = InMemoryUserRepository.lock

    async def wait_for_the_logout(self: InMemoryUserRepository, user_id: UUID) -> User:
        await work.refresh_tokens.revoke_all(user_id, FakeClock().now())
        return await lock(self, user_id)

    monkeypatch.setattr(InMemoryUserRepository, "lock", wait_for_the_logout)

    with pytest.raises(InvalidRefreshTokenError):
        await auth.refresh(tokens.refresh)
