"""Links received by e-mail, with a clock that the tests move forward and a mailer that sends
nothing."""

import logging
from dataclasses import replace
from datetime import timedelta
from uuid import UUID, uuid4

import pytest

from src.adapters.security.token_provider import JwtTokenProvider
from src.domain.exceptions import (
    EmailQuotaReachedError,
    EmailTakenError,
    EmailVerifiedError,
    InvalidEmailError,
    InvalidLinkError,
    InvalidPasswordError,
    InvalidRefreshTokenError,
    NotFoundError,
    TooManyLinksError,
    WrongCredentialsError,
    WrongPasswordError,
)
from src.domain.model.email import MAX_DAILY_EMAILS, MAX_DAILY_VERIFICATIONS, EmailKind, Language
from src.domain.model.email_link import LinkPurpose
from src.domain.model.user import User
from src.domain.services.auth import AuthService
from src.domain.services.email_links import EmailLinkService
from tests.fakes.clock import FakeClock
from tests.fakes.mailer import FakeMailer
from tests.fakes.password_hasher import FakePasswordHasher
from tests.fakes.unit_of_work import InMemoryUnitOfWork, InMemoryUserRepository

PASSWORD, NEW = "a long password", "another password"
ALICE = "alice@example.com"
FRENCH = Language.FRENCH
RESET, VERIFICATION = LinkPurpose.PASSWORD_RESET, LinkPurpose.EMAIL_VERIFICATION
SECOND, HOUR, DAY = timedelta(seconds=1), timedelta(hours=1), timedelta(days=1)


@pytest.fixture
def work() -> InMemoryUnitOfWork:
    return InMemoryUnitOfWork()


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def mailer() -> FakeMailer:
    return FakeMailer()


@pytest.fixture
def auth(work: InMemoryUnitOfWork, clock: FakeClock) -> AuthService:
    return AuthService(lambda: work, FakePasswordHasher(), JwtTokenProvider("a secret" * 4), clock)


@pytest.fixture
def links(work: InMemoryUnitOfWork, clock: FakeClock, mailer: FakeMailer) -> EmailLinkService:
    return EmailLinkService(
        unit_of_work=lambda: work,
        passwords=FakePasswordHasher(),
        tokens=JwtTokenProvider("a secret" * 4),
        mailer=mailer,
        clock=clock,
        site_url="https://front.example/",
    )


@pytest.fixture
async def alice(auth: AuthService) -> User:
    return await auth.authenticate((await auth.register(ALICE, "Alice", PASSWORD)).access)


def token(mailer: FakeMailer) -> str:
    return mailer.sent[-1].url.partition("#token=")[2]


async def test_the_link_changes_the_password_and_logs_out_every_device(
    auth: AuthService, links: EmailLinkService, mailer: FakeMailer, alice: User, clock: FakeClock
) -> None:
    phone = await auth.login(ALICE, PASSWORD)
    await links.send_link(" Alice@Example.com ", RESET, Language.ENGLISH)

    [email] = mailer.sent
    assert (email.kind, email.to, email.username) == (EmailKind.PASSWORD_RESET, ALICE, None)
    assert email.language is Language.ENGLISH
    assert email.url.startswith("https://front.example/reset-password#token=")

    clock.advance(HOUR - SECOND)
    user = await links.reset_password(token(mailer), NEW)

    assert user.email_verified_at == user.updated_at == clock.now()
    with pytest.raises(InvalidRefreshTokenError):
        await auth.refresh(phone.refresh)
    with pytest.raises(WrongCredentialsError):
        await auth.login(ALICE, PASSWORD)
    assert await auth.login(ALICE, NEW)


async def test_a_link_works_once_for_one_hour_and_for_one_purpose(
    links: EmailLinkService, mailer: FakeMailer, alice: User, clock: FakeClock
) -> None:
    await links.send_link(ALICE, RESET, FRENCH)
    first = token(mailer)
    await links.send_link(ALICE, VERIFICATION, FRENCH)
    confirmation = token(mailer)

    for wrong in (confirmation, first + "x", ""):
        with pytest.raises(InvalidLinkError):
            await links.reset_password(wrong, NEW)
    with pytest.raises(InvalidLinkError):
        await links.verify_email(first)

    # Too short: the link still works.
    with pytest.raises(InvalidPasswordError):
        await links.reset_password(first, "1234567")
    await links.reset_password(first, NEW)
    # Using it cancels the other one too.
    for used in (first, confirmation):
        with pytest.raises(InvalidLinkError):
            await links.reset_password(used, NEW)
        with pytest.raises(InvalidLinkError):
            await links.verify_email(used)

    await links.send_link(ALICE, RESET, FRENCH)
    clock.advance(HOUR)
    with pytest.raises(InvalidLinkError):
        await links.reset_password(token(mailer), NEW)


async def test_a_new_request_keeps_the_links_already_received(
    links: EmailLinkService, mailer: FakeMailer, alice: User
) -> None:
    await links.send_link(ALICE, RESET, FRENCH)
    first = token(mailer)
    await links.send_link(ALICE, RESET, FRENCH)

    assert await links.reset_password(first, NEW)
    with pytest.raises(InvalidLinkError):
        await links.reset_password(token(mailer), NEW)


async def test_changing_the_password_cancels_the_links_that_would_change_it_again(
    auth: AuthService, links: EmailLinkService, mailer: FakeMailer, alice: User
) -> None:
    await links.send_link(ALICE, RESET, FRENCH)
    reset = token(mailer)
    await links.send_link(ALICE, VERIFICATION, FRENCH)

    await auth.change_password(alice.id, PASSWORD, NEW)

    with pytest.raises(InvalidLinkError):
        await links.reset_password(reset, PASSWORD)
    await links.verify_email(token(mailer))


async def test_nobody_learns_who_has_an_account(
    links: EmailLinkService, mailer: FakeMailer, alice: User, work: InMemoryUnitOfWork
) -> None:
    for email in (ALICE, "nobody@example.com"):
        await links.check_request(email)
        await links.send_link(email, RESET, FRENCH)

    assert [email.to for email in mailer.sent] == [ALICE]
    assert sum(work.saved_daily_emails.values()) == 1
    with pytest.raises(InvalidEmailError):
        await links.check_request("nobody")


async def test_an_account_receives_three_links_an_hour_and_five_a_day(
    links: EmailLinkService, mailer: FakeMailer, alice: User, clock: FakeClock
) -> None:
    async def ask(times: int, purpose: LinkPurpose = RESET) -> int:
        before = len(mailer.sent)
        for _ in range(times):
            await links.send_link(ALICE, purpose, FRENCH)
        return len(mailer.sent) - before

    # All purposes together.
    assert await ask(1, VERIFICATION) == 1
    assert await ask(5) == 2
    with pytest.raises(TooManyLinksError):
        await links.request_verification(alice.id, FRENCH)
    clock.advance(HOUR - SECOND)
    assert await ask(1) == 0

    clock.advance(SECOND)
    assert await ask(5) == 2
    clock.advance(DAY - HOUR - SECOND)
    assert await ask(1) == 0
    clock.advance(SECOND)
    # The first three are a day old.
    assert await ask(5) == 3


async def test_the_site_stops_at_its_daily_limits(
    links: EmailLinkService,
    mailer: FakeMailer,
    alice: User,
    work: InMemoryUnitOfWork,
    clock: FakeClock,
) -> None:
    today = clock.today()
    work.saved_daily_emails = {today: MAX_DAILY_VERIFICATIONS - 1}
    assert await links.request_verification(alice.id, FRENCH)
    with pytest.raises(EmailQuotaReachedError):
        await links.request_verification(alice.id, FRENCH)
    # Passwords still have the rest of the day.
    await links.check_request(ALICE)
    await links.send_link(ALICE, RESET, FRENCH)
    assert len(mailer.sent) == 1
    assert work.saved_daily_emails == {today: MAX_DAILY_VERIFICATIONS + 1}

    work.saved_daily_emails = {today: MAX_DAILY_EMAILS}
    for email in (ALICE, "nobody@example.com"):
        with pytest.raises(EmailQuotaReachedError):
            await links.check_request(email)
    await links.send_link(ALICE, RESET, FRENCH)
    changed = await links.reset_password(token(mailer), NEW)
    await links.announce_new_password(changed, FRENCH)
    assert len(mailer.sent) == 1

    # At midnight in France, which is 23:00 in UTC in winter.
    clock.advance(timedelta(hours=10, minutes=59))
    with pytest.raises(EmailQuotaReachedError):
        await links.check_request(ALICE)
    clock.advance(timedelta(minutes=1))
    await links.check_request(ALICE)


async def test_the_owner_is_told_that_the_password_changed(
    links: EmailLinkService,
    mailer: FakeMailer,
    alice: User,
    work: InMemoryUnitOfWork,
    clock: FakeClock,
) -> None:
    # It tells how to take the account back: never at an address that can belong to a stranger.
    await links.announce_new_password(alice, FRENCH)
    assert (mailer.sent, work.saved_daily_emails) == ([], {})

    await links.announce_new_password(replace(alice, email_verified_at=clock.now()), FRENCH)

    [email] = mailer.sent
    assert (email.kind, email.to, email.username) == (EmailKind.PASSWORD_CHANGED, ALICE, "Alice")
    assert email.url == "https://front.example/login"
    assert sum(work.saved_daily_emails.values()) == 1


async def test_confirming_the_address(
    links: EmailLinkService,
    mailer: FakeMailer,
    alice: User,
    work: InMemoryUnitOfWork,
    clock: FakeClock,
) -> None:
    await links.deliver(await links.request_verification(alice.id, FRENCH))
    first = token(mailer)
    assert mailer.sent[0].url.startswith("https://front.example/confirm-email#token=")
    await links.deliver(await links.request_verification(alice.id, FRENCH))
    assert work.saved_users[alice.id].email_verified_at is None

    clock.advance(DAY - SECOND)
    confirmed_at = clock.now()
    await links.verify_email(first)

    assert work.saved_users[alice.id].email_verified_at == confirmed_at
    # Neither the same link nor the other one.
    for used in (first, token(mailer)):
        with pytest.raises(InvalidLinkError):
            await links.verify_email(used)
    with pytest.raises(EmailVerifiedError):
        await links.request_verification(alice.id, FRENCH)


async def test_the_first_confirmation_date_stays(
    links: EmailLinkService,
    mailer: FakeMailer,
    alice: User,
    work: InMemoryUnitOfWork,
    clock: FakeClock,
) -> None:
    confirmed_at = clock.now()
    await links.send_link(ALICE, VERIFICATION, FRENCH)
    await links.verify_email(token(mailer))
    clock.advance(SECOND)

    await links.send_link(ALICE, RESET, FRENCH)
    await links.reset_password(token(mailer), NEW)

    assert work.saved_users[alice.id].email_verified_at == confirmed_at


async def test_correcting_the_address(
    auth: AuthService, links: EmailLinkService, mailer: FakeMailer, alice: User, clock: FakeClock
) -> None:
    await links.send_link(ALICE, VERIFICATION, FRENCH)
    confirmation = token(mailer)
    await links.send_link(ALICE, RESET, FRENCH)
    reset = token(mailer)
    clock.advance(SECOND)

    corrected, message = await links.correct_email(
        alice.id, " Alicia@Example.com", PASSWORD, FRENCH
    )
    assert message is not None
    await links.deliver(message)

    assert corrected == replace(alice, email="alicia@example.com", updated_at=clock.now())
    assert mailer.sent[-1].to == "alicia@example.com"
    assert await auth.login("alicia@example.com", PASSWORD)
    # A stranger may have received these.
    with pytest.raises(InvalidLinkError):
        await links.verify_email(confirmation)
    with pytest.raises(InvalidLinkError):
        await links.reset_password(reset, NEW)
    await links.verify_email(token(mailer))
    with pytest.raises(EmailVerifiedError):
        await links.correct_email(alice.id, ALICE, PASSWORD, FRENCH)


async def test_the_address_is_corrected_even_without_a_link(
    links: EmailLinkService, mailer: FakeMailer, alice: User, work: InMemoryUnitOfWork
) -> None:
    for _ in range(3):
        await links.send_link(ALICE, VERIFICATION, FRENCH)

    corrected, message = await links.correct_email(alice.id, "alicia@example.com", PASSWORD, FRENCH)

    assert message is None
    assert work.saved_users[alice.id] == corrected
    with pytest.raises(InvalidLinkError):
        await links.verify_email(token(mailer))


async def test_a_refused_correction_changes_nothing(
    auth: AuthService, links: EmailLinkService, mailer: FakeMailer, alice: User
) -> None:
    await auth.register("bob@example.com", "Bob", PASSWORD)
    await links.send_link(ALICE, VERIFICATION, FRENCH)

    for email, password, error in (
        ("alicia@example.com", "a wrong password", WrongPasswordError),
        ("BOB@example.com", PASSWORD, EmailTakenError),
        ("alicia", PASSWORD, InvalidEmailError),
    ):
        with pytest.raises(error):
            await links.correct_email(alice.id, email, password, FRENCH)

    assert await auth.login(ALICE, PASSWORD)
    await links.verify_email(token(mailer))


async def test_nothing_is_sent_to_an_address_that_has_just_been_corrected(
    links: EmailLinkService, mailer: FakeMailer, alice: User, work: InMemoryUnitOfWork
) -> None:
    find = InMemoryUserRepository.get_by_email

    async def find_then_correct(self: InMemoryUserRepository, email: str) -> User | None:
        found = await find(self, email)
        work.saved_users = {alice.id: replace(alice, email="alicia@example.com")}
        return found

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(InMemoryUserRepository, "get_by_email", find_then_correct)
        await links.send_link(ALICE, RESET, FRENCH)

    assert mailer.sent == []
    assert work.saved_links == {}


async def test_the_link_of_the_maintainer_does_not_confirm_the_address(
    auth: AuthService,
    links: EmailLinkService,
    mailer: FakeMailer,
    alice: User,
    work: InMemoryUnitOfWork,
) -> None:
    for _ in range(3):
        await links.send_link(ALICE, RESET, FRENCH)
    work.saved_daily_emails = {}

    # Neither the limits nor the e-mails concern it.
    url = await links.create_password_link("aLiCe")
    assert len(mailer.sent) == 3
    assert work.saved_daily_emails == {}

    given = url.partition("#token=")[2]
    assert given.startswith("manual.")
    # Whoever takes the mark away has another token, which is unknown.
    with pytest.raises(InvalidLinkError):
        await links.reset_password(given.removeprefix("manual."), NEW)
    user = await links.reset_password(given, NEW)
    assert user.email_verified_at is None
    assert await auth.login(ALICE, NEW)
    with pytest.raises(NotFoundError):
        await links.create_password_link("Nobody")


async def test_a_link_of_a_deleted_account_is_invalid(
    links: EmailLinkService, mailer: FakeMailer, alice: User, work: InMemoryUnitOfWork
) -> None:
    await links.send_link(ALICE, RESET, FRENCH)
    work.saved_users = {}

    with pytest.raises(InvalidLinkError):
        await links.reset_password(token(mailer), NEW)
    with pytest.raises(NotFoundError):
        await links.request_verification(uuid4(), FRENCH)


async def test_the_username_only_goes_to_a_confirmed_address(
    links: EmailLinkService, mailer: FakeMailer, alice: User
) -> None:
    """Anyone can register the address of someone else, with a link as their username."""
    await links.send_link(ALICE, VERIFICATION, FRENCH)
    await links.send_link(ALICE, RESET, FRENCH)
    await links.verify_email(mailer.sent[0].url.partition("#token=")[2])
    await links.send_link(ALICE, RESET, FRENCH)

    assert [email.username for email in mailer.sent] == [None, None, "Alice"]


async def test_correcting_to_the_same_address_keeps_the_links(
    links: EmailLinkService, mailer: FakeMailer, alice: User
) -> None:
    for _ in range(3):
        await links.send_link(ALICE, VERIFICATION, FRENCH)

    user, message = await links.correct_email(alice.id, " ALICE@example.com", PASSWORD, FRENCH)

    assert (user.email, message) == (ALICE, None)
    await links.verify_email(token(mailer))


async def test_an_account_deleted_before_its_link_leaves(
    links: EmailLinkService,
    mailer: FakeMailer,
    alice: User,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def gone(self: InMemoryUserRepository, user_id: UUID) -> User:
        raise NotFoundError("User not found")

    monkeypatch.setattr(InMemoryUserRepository, "lock", gone)

    await links.send_link(ALICE, RESET, FRENCH)

    assert mailer.sent == []


async def test_a_link_used_while_another_request_was_waiting_is_refused(
    links: EmailLinkService, mailer: FakeMailer, alice: User, work: InMemoryUnitOfWork
) -> None:
    await links.send_link(ALICE, RESET, FRENCH)
    lock = InMemoryUserRepository.lock

    async def wait_for_the_other_request(self: InMemoryUserRepository, user_id: UUID) -> User:
        await work.email_links.revoke_all(user_id, LinkPurpose, FakeClock().now())
        return await lock(self, user_id)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(InMemoryUserRepository, "lock", wait_for_the_other_request)
        with pytest.raises(InvalidLinkError):
            await links.reset_password(token(mailer), NEW)

    assert work.saved_users[alice.id] == alice


async def test_a_mail_server_that_is_down_breaks_nothing_and_shows_nothing(
    links: EmailLinkService, mailer: FakeMailer, alice: User, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    mailer.is_down = True

    await links.send_link(ALICE, RESET, FRENCH)

    assert "password_reset: TimeoutError: timed out" in caplog.text
    assert "alice" not in caplog.text.lower()


async def test_printing_an_e_mail_or_a_link_shows_no_token_and_no_address(
    links: EmailLinkService, mailer: FakeMailer, alice: User, work: InMemoryUnitOfWork
) -> None:
    await links.send_link(ALICE, RESET, FRENCH)

    [link] = work.saved_links.values()
    printed = f"{mailer.sent!r} {link!r}"
    assert "password_reset" in printed
    assert token(mailer) not in printed
    assert ALICE not in printed
    assert link.token_hash not in printed
    assert token(mailer) not in repr(work.saved_links)
