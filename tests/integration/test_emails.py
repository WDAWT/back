"""Sending e-mails: to Mailpit, which stands for the mail server, or to servers that fail."""

import asyncio
import logging
import re
import smtplib
import socket
import ssl
import time
from collections.abc import Iterator
from datetime import date

import httpx
import pytest

from src.adapters.smtp import mailer as smtp
from src.adapters.smtp.mailer import SmtpMailer
from src.config import Settings
from src.container import Container
from src.domain.model.email import (
    MAX_DAILY_EMAILS,
    MAX_DAILY_VERIFICATIONS,
    Email,
    EmailKind,
    Language,
)
from src.domain.ports.mailer import EmailNotSentError
from tests.integration.helpers import Mailbox, register

LINK = "https://front.example/reset-password#token=a-token"
E_MAIL = Email(EmailKind.PASSWORD_RESET, "camille@example.com", "Camille 🍀", Language.FRENCH, LINK)
TODAY = date(2026, 1, 1)


def a_mailer(settings: Settings, **changes: object) -> SmtpMailer:
    values = {
        "host": settings.smtp_host,
        "port": settings.smtp_port,
        "security": settings.smtp_security,
        "username": settings.smtp_username.get_secret_value(),
        "password": settings.smtp_password.get_secret_value(),
        "sender": settings.email_from,
    }
    return SmtpMailer(**(values | changes))  # type: ignore[arg-type]


@pytest.mark.parametrize("language", list(Language))
@pytest.mark.parametrize("kind", list(EmailKind))
async def test_each_e_mail_arrives(
    container: Container, mailbox: Mailbox, kind: EmailKind, language: Language
) -> None:
    await a_mailer(container.settings).send(
        Email(kind, "camille@example.com", "Camille 🍀", language, LINK)
    )

    [received] = await mailbox.read()
    assert received["From"] == {"Name": "WDAWT", "Address": container.settings.email_from}
    assert received["To"] == [{"Name": "", "Address": "camille@example.com"}]
    for version in (received["Text"], received["HTML"]):
        assert "Camille 🍀" in version
        assert LINK in version


@pytest.fixture
def silent_server() -> Iterator[int]:
    """Accepts the connections and never says a word. Gives its port."""
    with socket.create_server(("127.0.0.1", 0)) as server:
        yield server.getsockname()[1]


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        # Only the code: the answer of a server can name someone.
        ({"password": "a wrong one"}, "SMTPAuthenticationError 535$"),
        # The local mailbox offers no encryption: nothing is sent, not even the password.
        ({"security": "starttls"}, "SMTPNotSupportedError: STARTTLS"),
        ({"security": "tls"}, "SSLError: "),
        ({"port": 1}, "ConnectionRefusedError: "),
        ({"host": "nowhere.invalid"}, "gaierror: "),
        ({"sender": "nobody"}, "SMTP"),
    ],
)
async def test_a_failure_says_why_and_names_nobody(
    settings: Settings, changes: dict[str, object], reason: str
) -> None:
    with pytest.raises(EmailNotSentError) as error:
        await a_mailer(settings, **changes).send(E_MAIL)

    assert re.match(reason, str(error.value))
    assert "camille" not in str(error.value)


async def test_a_refused_recipient_is_not_named(settings: Settings) -> None:
    refused = Email(
        EmailKind.PASSWORD_RESET, "camille..b@example.com", "Camille", Language.FRENCH, LINK
    )

    with pytest.raises(EmailNotSentError, match=r"^SMTPRecipientsRefused 55\d$"):
        await a_mailer(settings).send(refused)


async def test_a_silent_server_does_not_hold_the_api(
    settings: Settings, silent_server: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(smtp, "TIMEOUT", 0.5)
    ticks = 0

    async def tick() -> None:
        nonlocal ticks
        while True:
            await asyncio.sleep(0.01)
            ticks += 1

    clock = asyncio.create_task(tick())
    started = time.monotonic()
    with pytest.raises(EmailNotSentError, match="timed out"):
        await a_mailer(settings, host="127.0.0.1", port=silent_server).send(E_MAIL)
    clock.cancel()

    assert time.monotonic() - started < 3
    # Meanwhile, the other requests went on.
    assert ticks > 10


async def test_many_silent_servers_do_not_hold_the_passwords(settings: Settings) -> None:
    """Checking a password also needs a thread, and must not wait for the e-mails to give up."""
    with socket.create_server(("127.0.0.1", 0)) as silent:
        mailer = a_mailer(settings, host="127.0.0.1", port=silent.getsockname()[1])
        e_mails = [asyncio.create_task(mailer.send(E_MAIL)) for _ in range(40)]
        await asyncio.sleep(0)

        password = asyncio.create_task(asyncio.to_thread(int))
        finished, _ = await asyncio.wait([*e_mails, password], return_when=asyncio.FIRST_COMPLETED)

    # Without the server, the e-mails fail at once, long before their time limit.
    assert finished == {password}
    failures = await asyncio.gather(*e_mails, return_exceptions=True)
    assert {type(failure) for failure in failures} == {EmailNotSentError}


@pytest.mark.parametrize("security", ["starttls", "tls"])
async def test_the_certificate_of_the_server_is_checked(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, security: str
) -> None:
    """Otherwise, someone in between could read the password and the links."""
    contexts: list[ssl.SSLContext] = []

    class Server:
        def __init__(self, *_: object, context: ssl.SSLContext | None = None, **__: object) -> None:
            if context is not None:
                self.starttls(context)

        def starttls(self, context: ssl.SSLContext) -> None:
            contexts.append(context)
            raise smtplib.SMTPServerDisconnected

        def close(self) -> None: ...

    monkeypatch.setattr(smtplib, "SMTP", Server)
    monkeypatch.setattr(smtplib, "SMTP_SSL", Server)

    with pytest.raises(EmailNotSentError):
        await a_mailer(settings, security=security).send(E_MAIL)

    [context] = contexts
    assert context.verify_mode is ssl.CERT_REQUIRED
    assert context.check_hostname


@pytest.fixture
async def client_without_mail(
    container: Container, monkeypatch: pytest.MonkeyPatch, client: httpx.AsyncClient
) -> httpx.AsyncClient:
    monkeypatch.setattr(container.email_links, "_mailer", a_mailer(container.settings, port=1))
    return client


async def test_the_api_works_without_a_mail_server(
    client_without_mail: httpx.AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)

    assert await register(client_without_mail)
    forgotten = await client_without_mail.post(
        "/api/v1/auth/forgotten-password", json={"email": "alice@example.com"}
    )

    assert forgotten.status_code == 204
    errors = [record.getMessage() for record in caplog.records if record.levelname == "ERROR"]
    assert [error[: error.index("Error:")] for error in errors] == [
        "Could not send an e-mail email_verification: ConnectionRefused",
        "Could not send an e-mail password_reset: ConnectionRefused",
    ]
    assert "alice" not in "".join(errors).lower()


async def test_the_daily_limits_hold_when_everything_happens_at_once(container: Container) -> None:
    async def count_one_more(kind: EmailKind) -> bool:
        async with container.database.unit_of_work() as work:
            accepted = await work.daily_emails.add_one(TODAY, kind.daily_limit)
            await work.commit()
        return accepted

    async def many(kind: EmailKind, times: int) -> int:
        return sum(await asyncio.gather(*(count_one_more(kind) for _ in range(times))))

    assert await many(EmailKind.EMAIL_VERIFICATION, 150) == MAX_DAILY_VERIFICATIONS == 60
    assert await many(EmailKind.PASSWORD_RESET, 150) == MAX_DAILY_EMAILS - 60 == 40
    async with container.database.unit_of_work() as work:
        assert await work.daily_emails.count(TODAY) == 100
        assert await work.daily_emails.count(date(2026, 1, 2)) == 0


async def test_an_e_mail_that_is_not_confirmed_is_not_counted(container: Container) -> None:
    async with container.database.unit_of_work() as work:
        assert await work.daily_emails.add_one(TODAY, 1)

    async with container.database.unit_of_work() as work:
        assert await work.daily_emails.count(TODAY) == 0
