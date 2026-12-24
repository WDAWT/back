"""Who can do what, on routes declared here: the API has none for admins yet."""

import asyncio
from collections.abc import AsyncIterator, Callable, Coroutine

import httpx
import pytest
from sqlalchemy import text

from src.container import Container
from src.entrypoints.api.app import create_app
from src.entrypoints.api.deps import Admin, CurrentUser
from src.entrypoints.cli import __main__ as cli
from tests.integration.helpers import PASSWORD, bearer, register

type CreateAdmin = Callable[..., Coroutine[None, None, None]]


@pytest.fixture
async def client(container: Container) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(container)

    @app.get("/members")
    async def members(user: CurrentUser) -> str:
        return user.username

    @app.get("/admins")
    async def admins(admin: Admin) -> str:
        return admin.username

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


@pytest.fixture
def create_admin(container: Container, monkeypatch: pytest.MonkeyPatch) -> CreateAdmin:
    """Runs the real command, and types the passwords it asks for."""

    async def run(*typed: str, email: str = "root@example.com", username: str = "Root") -> None:
        answers = iter(typed)
        monkeypatch.setattr(cli, "getpass", lambda _: next(answers))
        monkeypatch.setattr(cli, "load_settings", lambda: container.settings)
        # In a thread, because the command starts its own event loop.
        await asyncio.to_thread(
            cli.main, ["create-admin", "--email", email, "--username", username]
        )

    return run


async def log_in(client: httpx.AsyncClient, email: str) -> dict[str, str]:
    response = await client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200
    return bearer(response.json())


async def test_a_visitor_is_asked_to_log_in(client: httpx.AsyncClient) -> None:
    for path in ("/members", "/admins"):
        response = await client.get(path)
        assert response.status_code == 401
        assert response.json() == {"code": "invalid_access_token", "message": "Log in first."}


async def test_a_simple_user_is_refused_on_an_admin_route(client: httpx.AsyncClient) -> None:
    headers = bearer(await register(client))

    assert (await client.get("/members", headers=headers)).json() == "Alice"
    response = await client.get("/admins", headers=headers)
    assert response.status_code == 403
    assert response.json()["code"] == "forbidden"


async def test_the_command_creates_an_admin_who_can_log_in(
    client: httpx.AsyncClient, create_admin: CreateAdmin, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("DEBUG")

    await create_admin(PASSWORD, PASSWORD)

    headers = await log_in(client, "root@example.com")
    assert (await client.get("/members", headers=headers)).json() == "Root"
    assert (await client.get("/admins", headers=headers)).json() == "Root"
    assert "Root is an admin and can log in." in caplog.text
    assert PASSWORD not in caplog.text


async def test_a_removed_admin_loses_access_immediately(
    client: httpx.AsyncClient, container: Container, create_admin: CreateAdmin
) -> None:
    await create_admin(PASSWORD, PASSWORD)
    headers = await log_in(client, "root@example.com")

    async with container.database.engine.begin() as connection:
        await connection.execute(text("UPDATE users SET roles = '{user}'"))

    # With the token received as an admin.
    assert (await client.get("/admins", headers=headers)).status_code == 403


@pytest.mark.parametrize(
    ("typed", "email", "message"),
    [
        ((PASSWORD, "another password"), "root@example.com", "two passwords are different"),
        (("1234567", "1234567"), "root@example.com", "at least 8 characters"),
        ((PASSWORD, PASSWORD), "alice@example.com", "already used"),
    ],
)
async def test_the_command_explains_why_it_refuses(
    client: httpx.AsyncClient,
    create_admin: CreateAdmin,
    typed: tuple[str, str],
    email: str,
    message: str,
) -> None:
    await register(client)

    with pytest.raises(SystemExit, match=message):
        await create_admin(*typed, email=email)

    response = await client.post(
        "/api/v1/auth/login", json={"email": "root@example.com", "password": typed[0]}
    )
    assert response.status_code == 401
