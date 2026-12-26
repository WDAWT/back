from collections.abc import AsyncIterator, Iterator
from uuid import uuid4

import httpx
import pytest
from alembic import command
from sqlalchemy import text

from src.config import Settings, load_settings
from src.container import Container, build_container
from src.entrypoints.cli import __main__ as cli
from tests.integration.helpers import (
    PASSWORD,
    Headers,
    Mailbox,
    alembic_config,
    api_client,
    bearer,
    delete_bucket,
    register,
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


@pytest.fixture(scope="session")
def bucket(settings: Settings) -> Iterator[str]:
    """A bucket next to the one of the developer, whose images stay untouched.

    The real command prepares it, twice because every deployment runs it.
    """
    settings = settings.model_copy(update={"s3_bucket": f"{settings.s3_bucket}-test"})
    delete_bucket(settings)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(cli, "load_settings", lambda: settings)
        cli.main(["create-bucket"])
        cli.main(["create-bucket"])
    yield settings.s3_bucket
    delete_bucket(settings)


@pytest.fixture
async def container(settings: Settings, database_url: str, bucket: str) -> AsyncIterator[Container]:
    """The real dependencies. Every row written during the test is deleted after it."""
    # An address of its own, so that each test finds its e-mails among those of the developer.
    sender = f"{uuid4().hex}@wdawt.example"
    settings = settings.model_copy(update={"s3_bucket": bucket, "email_from": sender})
    container = build_container(with_database(settings, database_url))
    yield container
    await Mailbox(container.settings).empty()
    async with container.database.engine.begin() as connection:
        # Every other table depends on the first one.
        for table in ("users", "feedback_posts", "daily_emails"):
            await connection.execute(text(f"DELETE FROM {table}"))  # noqa: S608
    await container.database.close()


@pytest.fixture
async def client(container: Container) -> AsyncIterator[httpx.AsyncClient]:
    async with api_client(container) as client:
        yield client


@pytest.fixture
def mailbox(container: Container) -> Mailbox:
    return Mailbox(container.settings)


@pytest.fixture
async def anonymous() -> AsyncIterator[httpx.AsyncClient]:
    """A browser that loads images: it has no credentials."""
    async with httpx.AsyncClient() as client:
        yield client


@pytest.fixture
async def alice(client: httpx.AsyncClient) -> Headers:
    return bearer(await register(client, "Alice"))


@pytest.fixture
async def bob(client: httpx.AsyncClient) -> Headers:
    return bearer(await register(client, "Bob"))


@pytest.fixture
async def admin(client: httpx.AsyncClient, container: Container) -> Headers:
    await container.auth.create_admin("root@example.com", "Root", PASSWORD)
    account = {"email": "root@example.com", "password": PASSWORD}
    return bearer((await client.post("/api/v1/auth/login", json=account)).json())
