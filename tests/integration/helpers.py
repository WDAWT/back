import asyncio
from collections.abc import Iterator
from contextlib import contextmanager

import httpx
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import NullPool, make_url, text
from sqlalchemy.ext.asyncio import create_async_engine

from src.config import Settings
from src.container import Container
from src.entrypoints.api.app import create_app

PASSWORD = "a long password"


def api_client(container: Container) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=create_app(container))
    return httpx.AsyncClient(transport=transport, base_url="http://test")


async def register(client: httpx.AsyncClient, username: str = "Alice") -> dict[str, str]:
    """Creates an account and returns its tokens."""
    account = {"email": f"{username}@example.com", "username": username, "password": PASSWORD}
    response = await client.post("/api/v1/auth/register", json=account)
    assert response.status_code == 201, response.text
    tokens: dict[str, str] = response.json()
    return tokens


def bearer(tokens: dict[str, str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def with_database(settings: Settings, url: str) -> Settings:
    return settings.model_copy(update={"database_url": SecretStr(url)})


def alembic_config(url: str) -> Config:
    return Config("alembic.ini", attributes={"database_url": url})


@contextmanager
def temporary_database(settings: Settings, suffix: str) -> Iterator[str]:
    """Creates a database next to the one of the developer, whose data stays untouched."""
    url = make_url(settings.database_url.get_secret_value())
    name = f"{url.database}_{suffix}"

    async def run(*statements: str) -> None:
        engine = create_async_engine(url, isolation_level="AUTOCOMMIT", poolclass=NullPool)
        async with engine.connect() as connection:
            for statement in statements:
                await connection.execute(text(statement))

    drop = f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'
    asyncio.run(run(drop, f'CREATE DATABASE "{name}"'))
    yield url.set(database=name).render_as_string(hide_password=False)
    asyncio.run(run(drop))
