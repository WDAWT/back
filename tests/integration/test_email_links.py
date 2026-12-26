"""The routes that need a link, from the request to the mailbox and back."""

import asyncio
import logging
from collections import Counter
from typing import Any

import httpx
import pytest
from sqlalchemy import text

from src.container import Container
from src.domain.model.email import MAX_DAILY_EMAILS, MAX_DAILY_VERIFICATIONS
from src.entrypoints.api.app import create_app
from src.entrypoints.cli import __main__ as cli
from tests.integration.helpers import (
    PASSWORD,
    Headers,
    Mailbox,
    api_client,
    bearer,
    register,
    token_in,
)

AUTH = "/api/v1/auth"
ME = "/api/v1/users/me"
EMAIL, NEW = "alice@example.com", "another password"


async def log_in(client: httpx.AsyncClient, password: str, email: str = EMAIL) -> httpx.Response:
    return await client.post(f"{AUTH}/login", json={"email": email, "password": password})


async def forget(client: httpx.AsyncClient, email: str = EMAIL, **more: str) -> httpx.Response:
    return await client.post(f"{AUTH}/forgotten-password", json={"email": email} | more)


async def reset(client: httpx.AsyncClient, token: str, new: str = NEW) -> httpx.Response:
    return await client.post(f"{AUTH}/reset-password", json={"token": token, "new_password": new})


async def verify(client: httpx.AsyncClient, token: str) -> httpx.Response:
    return await client.post(f"{AUTH}/verify-email", json={"token": token})


async def correct(
    client: httpx.AsyncClient, user: Headers, email: str, password: str = PASSWORD
) -> httpx.Response:
    body = {"email": email, "current_password": password}
    return await client.put(f"{ME}/email", json=body, headers=user)


async def me(client: httpx.AsyncClient, user: Headers) -> dict[str, Any]:
    mine: dict[str, Any] = (await client.get(ME, headers=user)).json()
    return mine


async def execute(container: Container, statement: str, **values: int) -> None:
    async with container.database.engine.begin() as connection:
        await connection.execute(text(statement), values)


async def test_from_the_forgotten_password_to_the_new_one(
    client: httpx.AsyncClient, mailbox: Mailbox
) -> None:
    phone = await register(client)

    asked = await forget(client, " ALICE@example.com ", language="en")
    assert (asked.status_code, asked.content) == (204, b"")
    received = await mailbox.last()
    assert received["Subject"] == "Choose a new password"
    assert received["To"][0]["Address"] == EMAIL
    assert "http://localhost:3000/reset-password#token=" in received["Text"]

    token = token_in(received["Text"])
    changed = await client.post(
        f"{AUTH}/reset-password", json={"token": token, "new_password": NEW, "language": "en"}
    )
    assert (changed.status_code, changed.content) == (204, b"")

    assert (await log_in(client, PASSWORD)).status_code == 401
    logged_in = await log_in(client, NEW)
    assert logged_in.status_code == 200
    body = {"refresh_token": phone["refresh_token"]}
    assert (await client.post(f"{AUTH}/refresh", json=body)).status_code == 401
    # The link proved that the address is right.
    assert (await me(client, bearer(logged_in.json())))["email_verified"] is True
    assert [email["Subject"] for email in await mailbox.read()] == [
        "Confirme ton adresse e-mail",
        "Choose a new password",
        "Your password has changed",
    ]


async def test_the_answer_does_not_say_who_has_an_account(
    client: httpx.AsyncClient, mailbox: Mailbox
) -> None:
    await register(client)

    known, unknown = await forget(client), await forget(client, "nobody@example.com")

    assert known.status_code == unknown.status_code == 204
    assert known.content == unknown.content == b""
    assert known.headers == unknown.headers
    assert [email["To"][0]["Address"] for email in await mailbox.read()] == [EMAIL, EMAIL]
    invalid = await forget(client, "nobody")
    assert (invalid.status_code, invalid.json()["code"]) == (422, "invalid_email")


@pytest.mark.parametrize("email", [EMAIL, "nobody@example.com"])
async def test_the_answer_leaves_before_looking_for_the_account(
    client: httpx.AsyncClient, container: Container, monkeypatch: pytest.MonkeyPatch, email: str
) -> None:
    """Otherwise, its delay would say who has an account."""
    await register(client)
    events = []
    app, send_link = create_app(container), container.email_links.send_link

    async def noted_send_link(*arguments: Any) -> None:
        events.append("looks for the account")
        await send_link(*arguments)

    async def noted_app(scope: Any, receive: Any, send: Any) -> None:
        async def noted_send(message: Any) -> None:
            if message["type"] == "http.response.body" and not message.get("more_body"):
                events.append("answers")
            await send(message)

        await app(scope, receive, noted_send)

    monkeypatch.setattr(container.email_links, "send_link", noted_send_link)
    transport = httpx.ASGITransport(app=noted_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as noted:
        assert (await forget(noted, email)).status_code == 204

    assert events == ["answers", "looks for the account"]


@pytest.mark.parametrize("case", ["used", "canceled", "expired", "forged", "for another purpose"])
async def test_every_wrong_link_gets_the_same_answer(
    client: httpx.AsyncClient, container: Container, mailbox: Mailbox, case: str
) -> None:
    alice = bearer(await register(client))
    confirmation = await mailbox.last_token()
    await forget(client)
    token = await mailbox.last_token()
    match case:
        case "used":
            assert (await reset(client, token, PASSWORD)).status_code == 204
        case "canceled":
            body = {"current_password": PASSWORD, "new_password": PASSWORD}
            assert (await client.put(f"{ME}/password", json=body, headers=alice)).status_code == 200
        case "expired":
            await execute(
                container,
                "UPDATE email_links SET created_at = now() - interval '1 hour', expires_at = now()",
            )
        case "forged":
            token = token[:-1] + ("a" if token[-1] != "a" else "b")
        case _:
            token = confirmation

    refused = await reset(client, token)

    assert refused.status_code == 422
    assert refused.json() == {
        "code": "invalid_link",
        "message": "This link was already used, or is too old.",
    }
    assert (await log_in(client, PASSWORD)).status_code == 200


async def test_a_short_password_does_not_waste_the_link(
    client: httpx.AsyncClient, mailbox: Mailbox
) -> None:
    await register(client)
    await forget(client)
    token = await mailbox.last_token()

    refused = await reset(client, token, "1234567")

    assert (refused.status_code, refused.json()["code"]) == (422, "invalid_password")
    assert (await reset(client, token)).status_code == 204


async def test_of_ten_simultaneous_uses_only_one_succeeds(
    client: httpx.AsyncClient, mailbox: Mailbox
) -> None:
    await register(client)
    await forget(client)
    first = await mailbox.last_token()
    await forget(client)
    second = await mailbox.last_token()

    # Two links of the same account: using one cancels the other.
    answers = await asyncio.gather(
        *(reset(client, token, f"password {n}") for n in range(5) for token in (first, second))
    )

    assert Counter(answer.status_code for answer in answers) == {204: 1, 422: 9}
    winner = [answer.status_code for answer in answers].index(204) // 2
    assert (await log_in(client, f"password {winner}")).status_code == 200


async def test_three_links_an_hour_even_all_at_once(
    client: httpx.AsyncClient, container: Container, mailbox: Mailbox
) -> None:
    alice = bearer(await register(client))

    answers = await asyncio.gather(*(forget(client) for _ in range(10)))

    # The refusal is silent, otherwise it would say that the account exists.
    assert {answer.status_code for answer in answers} == {204}
    assert len(await mailbox.read()) == 3
    # A logged-in member can know.
    refused = await client.post(f"{ME}/email-verification", json={}, headers=alice)
    assert (refused.status_code, refused.json()["code"]) == (429, "too_many_links")

    await execute(container, "UPDATE email_links SET created_at = created_at - interval '1 hour'")
    await asyncio.gather(*(forget(client) for _ in range(10)))
    assert len(await mailbox.read()) == 5


async def test_the_links_of_each_member_are_their_own(
    client: httpx.AsyncClient, container: Container, mailbox: Mailbox
) -> None:
    alice = bearer(await register(client))
    of_alice = await mailbox.last_token()
    await register(client, "Bob")
    of_bob = await mailbox.last_token()
    # One is a day old: it neither works nor counts any more.
    await execute(
        container,
        "UPDATE email_links SET created_at = created_at - interval '1 day',"
        " expires_at = expires_at - interval '1 day'"
        " WHERE user_id = (SELECT id FROM users WHERE username = 'Bob')",
    )

    for _ in range(5):
        await forget(client)
    assert len(await mailbox.read()) == 4
    async with container.database.engine.connect() as connection:
        assert await connection.scalar(text("SELECT count(*) FROM email_links")) == 4

    # Alice has had hers: Bob can still receive some, and his old one leaves.
    await forget(client, "bob@example.com")
    assert (await mailbox.last())["To"][0]["Address"] == "bob@example.com"
    async with container.database.engine.connect() as connection:
        assert await connection.scalar(text("SELECT count(*) FROM email_links")) == 4
    assert (await verify(client, of_bob)).status_code == 422

    # A new password only cancels the links that could change it again.
    body = {"current_password": PASSWORD, "new_password": NEW}
    assert (await client.put(f"{ME}/password", json=body, headers=alice)).status_code == 200
    assert (await verify(client, of_alice)).status_code == 204


async def test_three_links_an_hour_for_a_member_who_asks_ten_times_at_once(
    client: httpx.AsyncClient, mailbox: Mailbox
) -> None:
    alice = bearer(await register(client))

    answers = await asyncio.gather(
        *(client.post(f"{ME}/email-verification", json={}, headers=alice) for _ in range(10))
    )

    assert Counter(answer.status_code for answer in answers) == {204: 2, 429: 8}
    assert len(await mailbox.read()) == 3


async def test_an_old_link_never_confirms_the_new_address(
    client: httpx.AsyncClient, mailbox: Mailbox
) -> None:
    for number in range(8):
        alice = bearer(await register(client, f"Alice{number}"))
        old = await mailbox.last_token()

        confirmed, corrected = await asyncio.gather(
            verify(client, old), correct(client, alice, f"alicia{number}@example.com")
        )

        assert (confirmed.status_code, corrected.status_code) in {(204, 409), (422, 200)}
        mine = await me(client, alice)
        assert mine["email_verified"] is (confirmed.status_code == 204)
        assert mine["email"].startswith("alice" if mine["email_verified"] else "alicia")


async def test_the_address_is_corrected_once_the_site_sends_no_more_confirmations(
    client: httpx.AsyncClient, container: Container, mailbox: Mailbox
) -> None:
    alice = bearer(await register(client))
    await execute(container, "UPDATE daily_emails SET sent = :sent", sent=MAX_DAILY_VERIFICATIONS)

    corrected = await correct(client, alice, "alicia@example.com")

    assert corrected.json() == {"email": "alicia@example.com", "link_sent": False}
    assert (await me(client, alice))["email"] == "alicia@example.com"
    assert len(await mailbox.read()) == 1


async def test_the_site_never_sends_more_than_its_daily_limits(
    client: httpx.AsyncClient, container: Container, mailbox: Mailbox
) -> None:
    alice = bearer(await register(client))
    await execute(container, "UPDATE daily_emails SET sent = :sent", sent=MAX_DAILY_VERIFICATIONS)

    refused = await client.post(f"{ME}/email-verification", json={}, headers=alice)
    assert (refused.status_code, refused.json()["code"]) == (429, "email_quota_reached")
    await register(client, "Bob")
    assert len(await mailbox.read()) == 1
    assert (await forget(client)).status_code == 204
    assert len(await mailbox.read()) == 2

    await execute(container, "UPDATE daily_emails SET sent = :sent", sent=MAX_DAILY_EMAILS)
    for email in (EMAIL, "nobody@example.com"):
        refused = await forget(client, email)
        assert (refused.status_code, refused.json()["code"]) == (429, "email_quota_reached")
    # The link already received works, only the warning is not sent.
    assert (await reset(client, await mailbox.last_token())).status_code == 204
    assert len(await mailbox.read()) == 2


async def test_confirming_the_address_from_another_device(
    client: httpx.AsyncClient, container: Container, mailbox: Mailbox
) -> None:
    account = {"email": EMAIL, "username": "Alice", "password": PASSWORD, "language": "en"}
    alice = bearer((await client.post(f"{AUTH}/register", json=account)).json())
    received = await mailbox.last()
    assert received["Subject"] == "Confirm your e-mail"
    assert "http://localhost:3000/confirm-email#token=" in received["Text"]
    before = await me(client, alice)
    assert before["email_verified"] is False
    public = (await client.get(f"/api/v1/users/{before['id']}")).json()
    assert not [field for field in public if "email" in field]

    again = await client.post(f"{ME}/email-verification", json={"language": "en"}, headers=alice)
    assert (again.status_code, again.content) == (204, b"")
    assert (await mailbox.last())["Subject"] == "Confirm your e-mail"

    async with api_client(container) as other_device:
        token = token_in(received["Text"])
        assert (await verify(other_device, token)).status_code == 204
        for used in (token, await mailbox.last_token(), "forged"):
            refused = await verify(other_device, used)
            assert (refused.status_code, refused.json()["code"]) == (422, "invalid_link")

    assert await me(client, alice) == before | {"email_verified": True}
    refused = await client.post(f"{ME}/email-verification", json={}, headers=alice)
    assert (refused.status_code, refused.json()["code"]) == (409, "email_verified")


async def test_correcting_the_address(client: httpx.AsyncClient, mailbox: Mailbox) -> None:
    alice = bearer(await register(client))
    old = await mailbox.last_token()

    body = {"email": " Alicia@Example.com", "current_password": PASSWORD, "language": "en"}
    corrected = await client.put(f"{ME}/email", json=body, headers=alice)

    assert corrected.status_code == 200
    assert corrected.json() == {"email": "alicia@example.com", "link_sent": True}
    received = await mailbox.last()
    assert received["To"][0]["Address"] == "alicia@example.com"
    assert received["Subject"] == "Confirm your e-mail"
    assert (await log_in(client, PASSWORD)).status_code == 401
    assert (await log_in(client, PASSWORD, "alicia@example.com")).status_code == 200
    # The previous address may belong to a stranger.
    assert (await verify(client, old)).status_code == 422
    assert (await verify(client, await mailbox.last_token())).status_code == 204

    refused = await correct(client, alice, EMAIL)
    assert (refused.status_code, refused.json()["code"]) == (409, "email_verified")
    assert (await me(client, alice))["email"] == "alicia@example.com"


async def test_the_address_is_corrected_even_when_no_link_can_leave(
    client: httpx.AsyncClient, mailbox: Mailbox
) -> None:
    alice = bearer(await register(client))
    for _ in range(2):
        await forget(client)
    stolen = await mailbox.last_token()

    corrected = await correct(client, alice, "alicia@example.com")

    assert corrected.json() == {"email": "alicia@example.com", "link_sent": False}
    assert (await reset(client, stolen)).status_code == 422
    assert len(await mailbox.read()) == 3


@pytest.mark.parametrize(
    ("email", "password", "status", "code"),
    [
        ("alicia@example.com", "a wrong password", 422, "wrong_password"),
        ("BOB@example.com", PASSWORD, 409, "email_taken"),
        ("alicia", PASSWORD, 422, "invalid_email"),
    ],
)
async def test_refused_corrections_change_nothing(
    client: httpx.AsyncClient, mailbox: Mailbox, email: str, password: str, status: int, code: str
) -> None:
    await register(client, "Bob")
    alice = bearer(await register(client))
    before = await me(client, alice)

    refused = await correct(client, alice, email, password)

    assert (refused.status_code, refused.json()["code"]) == (status, code)
    assert await me(client, alice) == before
    assert len(await mailbox.read()) == 2
    assert (await verify(client, await mailbox.last_token())).status_code == 204


async def test_the_command_of_the_maintainer(
    client: httpx.AsyncClient,
    container: Container,
    mailbox: Mailbox,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    await register(client)
    monkeypatch.setattr(cli, "load_settings", lambda: container.settings)

    async def run(username: str) -> None:
        # In a thread, because the command starts its own event loop.
        await asyncio.to_thread(cli.main, ["create-password-link", "--username", username])

    await run("alice")

    printed = capsys.readouterr().out
    token = token_in(printed)
    assert printed == f"http://localhost:3000/reset-password#token={token}\n"
    assert token not in caplog.text
    assert len(await mailbox.read()) == 1
    assert (await reset(client, token)).status_code == 204
    alice = bearer((await log_in(client, NEW)).json())
    # Nobody proved that this address is the right one, so it is not told how to take the account.
    assert (await me(client, alice))["email_verified"] is False
    assert len(await mailbox.read()) == 1
    with pytest.raises(SystemExit, match="User not found"):
        await run("Nobody")


async def test_the_token_is_only_in_the_e_mail(
    client: httpx.AsyncClient,
    container: Container,
    mailbox: Mailbox,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    await register(client)
    await forget(client)
    async with container.database.engine.connect() as connection:
        stored = (await connection.execute(text("SELECT * FROM email_links"))).all()
    tokens = [token_in(email["Text"]) for email in await mailbox.read()]
    await verify(client, tokens[0])
    await reset(client, tokens[1])
    await reset(client, tokens[1])

    assert len(stored) == len(set(tokens)) == 2
    for token in tokens:
        assert len(token) >= 43
        assert token not in f"{stored}"
        assert token not in caplog.text
    assert NEW not in caplog.text


@pytest.mark.parametrize(
    ("method", "path"), [("POST", f"{ME}/email-verification"), ("PUT", f"{ME}/email")]
)
async def test_these_routes_require_an_account(
    client: httpx.AsyncClient, method: str, path: str
) -> None:
    body = {"email": EMAIL, "current_password": PASSWORD}

    response = await client.request(method, path, json=body)

    assert (response.status_code, response.json()["code"]) == (401, "invalid_access_token")


async def test_an_unknown_language_is_refused(client: httpx.AsyncClient) -> None:
    response = await forget(client, language="de")

    assert (response.status_code, response.json()["code"]) == (422, "validation_error")
