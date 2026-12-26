from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import FastAPI
from pydantic import BaseModel

from src.config import load_settings
from src.container import build_container
from src.domain.exceptions import (
    AuthenticationError,
    ConflictError,
    DomainError,
    ForbiddenError,
    InvalidInputError,
    NotFoundError,
    TooManyRequestsError,
)
from src.entrypoints.api.app import create_app


class SupplementNotFoundError(NotFoundError):
    code = "supplement_not_found"


class Credentials(BaseModel):
    password: int


@pytest.fixture
def app(env: pytest.MonkeyPatch) -> FastAPI:
    return create_app(build_container(load_settings(env_file=None)))


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


async def test_live_returns_the_version(client: httpx.AsyncClient) -> None:
    response = await client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": "1.2.3"}


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (InvalidInputError("m"), 422, "invalid_input"),
        (AuthenticationError("m"), 401, "authentication_failed"),
        (ForbiddenError("m"), 403, "forbidden"),
        (NotFoundError("m"), 404, "not_found"),
        (ConflictError("m"), 409, "conflict"),
        (TooManyRequestsError("m"), 429, "too_many_requests"),
        (DomainError("m"), 400, "domain_error"),
        (SupplementNotFoundError("m"), 404, "supplement_not_found"),
    ],
)
async def test_domain_errors(
    app: FastAPI, client: httpx.AsyncClient, error: DomainError, status: int, code: str
) -> None:
    @app.get("/boom")
    async def boom() -> None:
        raise error

    response = await client.get("/boom")

    assert response.status_code == status
    assert response.json() == {"code": code, "message": "m"}
    assert ("WWW-Authenticate" in response.headers) == (status == 401)


async def test_unexpected_error_hides_its_message(app: FastAPI, client: httpx.AsyncClient) -> None:
    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("password=hunter2")

    response = await client.get("/boom")

    assert response.status_code == 500
    assert response.json()["code"] == "internal_error"
    assert "hunter2" not in response.text


async def test_validation_error_names_the_field_only(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    @app.post("/login")
    async def login(body: Credentials) -> None: ...

    response = await client.post("/login", json={"password": "hunter2"})

    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"
    assert "body.password" in response.json()["message"]
    assert "hunter2" not in response.text


async def test_unknown_route_uses_the_same_format(client: httpx.AsyncClient) -> None:
    response = await client.get("/nope")

    assert response.status_code == 404
    assert response.json() == {"code": "not_found", "message": "Not Found"}


@pytest.mark.parametrize(
    ("origin", "allowed"), [("https://front.example", True), ("https://evil.example", False)]
)
async def test_cors(client: httpx.AsyncClient, origin: str, allowed: bool) -> None:
    response = await client.get("/health/live", headers={"Origin": origin})

    assert (response.headers.get("access-control-allow-origin") == origin) is allowed


async def test_the_documentation_names_the_errors_of_each_route(client: httpx.AsyncClient) -> None:
    paths = (await client.get("/openapi.json")).json()["paths"]

    def described(method: str, path: str, status: int) -> str:
        description: str = paths[f"/api/v1{path}"][method]["responses"][str(status)]["description"]
        return description

    assert described("patch", "/feedback/{post_id}", 409) == "`feedback_locked`"
    assert described("delete", "/feedback/{post_id}", 409) == "`feedback_locked`"
    assert described("put", "/feedback/{post_id}/vote", 409) == "`votes_closed`"
    assert described("delete", "/feedback/{post_id}/vote", 409) == "`votes_closed`"
    assert "`invalid_link`" in described("post", "/auth/reset-password", 422)
    assert "`invalid_link`" in described("post", "/auth/verify-email", 422)
    assert "`too_many_links`" in described("post", "/users/me/email-verification", 429)
    assert "`email_quota_reached`" in described("post", "/auth/forgotten-password", 429)
