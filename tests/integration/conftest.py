from collections.abc import AsyncIterator, Iterator

import httpx
import pytest
from alembic import command
from sqlalchemy import text

from src.config import Settings, load_settings
from src.container import Container, build_container
from tests.integration.helpers import (
    alembic_config,
    api_client,
    temporary_database,
    with_database,
)


@pytest.fixture(scope="session")
def settings() -> Settings:
    """The values docker-compose.yml uses: .env.example, overridden by .env."""
    return load_settings(env_file=(".env.example", ".env"))


@pytest.fixture(scope="session")
def database_url(settings: Settings) -> Iterator[str]:
    """A database with every table, for all the tests."""
    with temporary_database(settings, "test") as url:
        command.upgrade(alembic_config(url), "head")
        yield url


@pytest.fixture
def empty_database_url(settings: Settings) -> Iterator[str]:
    """A database without any table, for one test."""
    with temporary_database(settings, "test_empty") as url:
        yield url


@pytest.fixture
async def container(settings: Settings, database_url: str) -> AsyncIterator[Container]:
    """The real dependencies. Every row written during the test is deleted after it."""
    container = build_container(with_database(settings, database_url))
    yield container
    async with container.database.engine.begin() as connection:
        # Every other table depends on this one.
        await connection.execute(text("DELETE FROM users"))
    await container.database.close()


@pytest.fixture
async def client(container: Container) -> AsyncIterator[httpx.AsyncClient]:
    async with api_client(container) as client:
        yield client
