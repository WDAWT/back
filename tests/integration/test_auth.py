"""The routes of authentication, on the real database."""

import asyncio
import json
import logging
from collections import Counter

import httpx
import pytest
from sqlalchemy import text

from src.container import Container
from tests.integration.helpers import PASSWORD, bearer, register

AUTH = "/api/v1/auth"
CREDENTIALS = {"email": "alice@example.com", "password": PASSWORD}
ACCOUNT = CREDENTIALS | {"username": "Alice"}


async def refresh(client: httpx.AsyncClient, tokens: dict[str, str]) -> httpx.Response:
    return await client.post(f"{AUTH}/refresh", json={"refresh_token": tokens["refresh_token"]})


async def test_register_log_in_renew_and_log_out(client: httpx.AsyncClient) -> None:
    registered = await client.post(f"{AUTH}/register", json=ACCOUNT)
    assert registered.status_code == 201
    assert registered.json().keys() == {
        "access_token",
        "refresh_token",
        "token_type",
        "expires_in",
    }
    assert registered.json()["token_type"] == "bearer"
    assert registered.json()["expires_in"] == 15 * 60

    logged_in = await client.post(f"{AUTH}/login", json=CREDENTIALS)
    assert logged_in.status_code == 200

    renewed = await refresh(client, logged_in.json())
    assert renewed.status_code == 200

    used_again = await refresh(client, logged_in.json())
    assert used_again.status_code == 401
    assert used_again.json()["code"] == "invalid_refresh_token"

    logged_out = await client.post(
        f"{AUTH}/logout",
        json={"refresh_token": renewed.json()["refresh_token"]},
        headers=bearer(renewed.json()),
    )
    assert logged_out.status_code == 204
    assert (await refresh(client, renewed.json())).status_code == 401
    # The first session, opened by the registration, goes on.
    assert (await refresh(client, registered.json())).status_code == 200


@pytest.mark.parametrize(
    ("changes", "status", "code"),
    [
        ({"username": "Bob", "email": "ALICE@example.com"}, 409, "email_taken"),
        ({"username": "aLiCe", "email": "bob@example.com"}, 409, "username_taken"),
        ({"email": "bob"}, 422, "invalid_email"),
        ({"username": "Al"}, 422, "invalid_username"),
        ({"password": "1234567"}, 422, "invalid_password"),
        ({"password": None}, 422, "validation_error"),
    ],
)
async def test_refused_registrations(
    client: httpx.AsyncClient, changes: dict[str, str], status: int, code: str
) -> None:
    await register(client)

    response = await client.post(f"{AUTH}/register", json=ACCOUNT | changes)

    assert response.status_code == status
    assert response.json()["code"] == code


@pytest.mark.parametrize("character", ["\ud83d", "\0"], ids=["half of an emoji", "null"])
@pytest.mark.parametrize("field", ["email", "username", "password"])
async def test_characters_that_cannot_be_stored_are_refused(
    client: httpx.AsyncClient, field: str, character: str
) -> None:
    body = json.dumps(ACCOUNT | {field: f"{character}{ACCOUNT[field]}"})

    response = await client.post(
        f"{AUTH}/register", content=body, headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"


async def test_nobody_can_register_as_an_admin(
    client: httpx.AsyncClient, container: Container
) -> None:
    response = await client.post(f"{AUTH}/register", json=ACCOUNT | {"roles": ["admin"]})

    user = await container.auth.authenticate(response.json()["access_token"])
    assert user.roles == {"user"}


async def test_an_unknown_address_and_a_wrong_password_give_the_same_answer(
    client: httpx.AsyncClient,
) -> None:
    await register(client)

    wrong_password, unknown_address = [
        await client.post(f"{AUTH}/login", json={"email": email, "password": "a wrong password"})
        for email in ("alice@example.com", "nobody@example.com")
    ]

    assert wrong_password.status_code == unknown_address.status_code == 401
    assert wrong_password.json()["code"] == "wrong_credentials"
    assert wrong_password.json() == unknown_address.json()


async def test_an_expired_session_is_refused_then_deleted(
    client: httpx.AsyncClient, container: Container
) -> None:
    expired = await register(client)
    bob = await register(client, "Bob")
    async with container.database.engine.begin() as connection:
        await connection.execute(text("UPDATE refresh_tokens SET expires_at = now()"))

    assert (await refresh(client, expired)).status_code == 401
    await client.post(f"{AUTH}/login", json=CREDENTIALS)

    async with container.database.engine.connect() as connection:
        rows = await connection.execute(
            text(
                "SELECT username, expires_at > now() FROM refresh_tokens"
                " JOIN users ON users.id = user_id ORDER BY username"
            )
        )
    # The new session of Alice, and the old one of Bob, who has not come back.
    assert [tuple(row) for row in rows] == [("Alice", True), ("Bob", False)]
    assert (await refresh(client, bob)).status_code == 401


async def test_the_second_of_two_simultaneous_password_changes_is_refused(
    client: httpx.AsyncClient,
) -> None:
    headers = bearer(await register(client))

    async def change(new: str) -> int:
        body = {"current_password": PASSWORD, "new_password": new}
        response = await client.put("/api/v1/users/me/password", json=body, headers=headers)
        return response.status_code

    statuses = await asyncio.gather(change("the first one"), change("the second one"))

    assert sorted(statuses) == [200, 422]


async def test_changing_the_password(client: httpx.AsyncClient) -> None:
    phone = await register(client)
    bob = await register(client, "Bob")
    computer = (await client.post(f"{AUTH}/login", json=CREDENTIALS)).json()

    refused = await client.put(
        "/api/v1/users/me/password",
        json={"current_password": "a wrong password", "new_password": "another password"},
        headers=bearer(computer),
    )
    assert refused.status_code == 422
    assert refused.json()["code"] == "wrong_password"

    changed = await client.put(
        "/api/v1/users/me/password",
        json={"current_password": PASSWORD, "new_password": "another password"},
        headers=bearer(computer),
    )
    assert changed.status_code == 200

    assert (await refresh(client, phone)).status_code == 401
    assert (await refresh(client, computer)).status_code == 401
    assert (await refresh(client, changed.json())).status_code == 200
    assert (await refresh(client, bob)).status_code == 200
    assert (await client.post(f"{AUTH}/login", json=CREDENTIALS)).status_code == 401
    new = CREDENTIALS | {"password": "another password"}
    assert (await client.post(f"{AUTH}/login", json=new)).status_code == 200


@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": "Bearer forged"}, {"Authorization": "Basic YWxpY2U6cGFzcw=="}],
)
@pytest.mark.parametrize(
    ("method", "path"), [("POST", f"{AUTH}/logout"), ("PUT", "/api/v1/users/me/password")]
)
async def test_these_routes_require_a_valid_token(
    client: httpx.AsyncClient, method: str, path: str, headers: dict[str, str]
) -> None:
    body = {
        "refresh_token": "any",
        "current_password": PASSWORD,
        "new_password": "another password",
    }

    response = await client.request(method, path, json=body, headers=headers)

    assert response.status_code == 401
    assert response.json()["code"] == "invalid_access_token"
    assert response.headers["www-authenticate"] == "Bearer"


async def test_a_refresh_token_sent_five_times_at_once_works_once(
    client: httpx.AsyncClient,
) -> None:
    tokens = await register(client)

    responses = await asyncio.gather(*(refresh(client, tokens) for _ in range(5)))

    assert Counter(response.status_code for response in responses) == {200: 1, 401: 4}


@pytest.mark.parametrize("how", ["login", "refresh"])
async def test_no_session_opened_during_a_password_change_survives_it(
    client: httpx.AsyncClient, how: str
) -> None:
    """Someone who has the old password, or a stolen session, tries without a pause."""

    async def attack(email: str, stolen: list[dict[str, str]]) -> None:
        for _ in range(100):
            answer = (
                await client.post(f"{AUTH}/login", json=CREDENTIALS | {"email": email})
                if how == "login"
                else await refresh(client, stolen[-1])
            )
            if answer.status_code != 200:
                return
            stolen.append(answer.json())

    for number in range(8):
        owner = await register(client, f"Alice{number}")
        stolen = [owner]
        changed, _ = await asyncio.gather(
            client.put(
                "/api/v1/users/me/password",
                json={"current_password": PASSWORD, "new_password": "another password"},
                headers=bearer(owner),
            ),
            attack(f"alice{number}@example.com", stolen),
        )

        assert changed.status_code == 200
        assert {(await refresh(client, tokens)).status_code for tokens in stolen[-3:]} == {401}
        assert (await refresh(client, changed.json())).status_code == 200


async def test_five_simultaneous_registrations_with_one_address_create_one_account(
    client: httpx.AsyncClient,
) -> None:
    responses = await asyncio.gather(
        *(
            client.post(f"{AUTH}/register", json=ACCOUNT | {"username": f"Alice {number}"})
            for number in range(5)
        )
    )

    assert Counter(response.status_code for response in responses) == {201: 1, 409: 4}


async def test_the_authorize_button_of_swagger(client: httpx.AsyncClient) -> None:
    await register(client)
    api = (await client.get("/openapi.json")).json()
    [scheme] = api["components"]["securitySchemes"].values()

    # What the button does: it sends a form to the address given by the documentation.
    response = await client.post(
        f"/{scheme['flows']['password']['tokenUrl']}",
        data={"grant_type": "password", "username": "alice@example.com", "password": PASSWORD},
    )

    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"
    logged_out = await client.post(
        f"{AUTH}/logout",
        json={"refresh_token": response.json()["refresh_token"]},
        headers=bearer(response.json()),
    )
    assert logged_out.status_code == 204


async def test_no_password_or_hash_leaves_the_api(
    client: httpx.AsyncClient, container: Container, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    answers = []

    async def call(method: str, path: str, body: object, **headers: str) -> dict[str, str]:
        response = await client.request(method, f"/api/v1{path}", json=body, headers=headers)
        answers.append(response.text)
        return response.json() if response.content else {}

    tokens = await call("POST", "/auth/register", ACCOUNT)
    await call("POST", "/auth/register", ACCOUNT)
    await call("POST", "/auth/register", ACCOUNT | {"password": [PASSWORD]})
    await call("POST", "/auth/login", CREDENTIALS)
    await call("POST", "/auth/login", CREDENTIALS | {"email": "nobody@example.com"})
    await call("POST", "/auth/refresh", {"refresh_token": tokens["refresh_token"]})
    change = {"current_password": PASSWORD, "new_password": f"{PASSWORD} 2"}
    await call("PUT", "/users/me/password", change, **bearer(tokens))
    await call("POST", "/auth/logout", {"refresh_token": "any"}, **bearer(tokens))

    user = await container.auth.authenticate(tokens["access_token"])
    said = "\n".join([*answers, caplog.text])
    assert len(answers) == 8
    assert "argon2" in user.password_hash
    for secret in (PASSWORD, user.password_hash, "argon2"):
        assert secret not in said
    for token in (tokens["access_token"], tokens["refresh_token"]):
        assert token not in caplog.text


async def test_the_database_holds_neither_the_password_nor_the_tokens(
    client: httpx.AsyncClient, container: Container
) -> None:
    tokens = await register(client)

    async with container.database.engine.connect() as connection:
        users = (await connection.execute(text("SELECT * FROM users"))).all()
        sessions = (await connection.execute(text("SELECT * FROM refresh_tokens"))).all()

    assert len(users) == len(sessions) == 1
    for secret in (PASSWORD, tokens["access_token"], tokens["refresh_token"]):
        assert secret not in f"{users} {sessions}"
