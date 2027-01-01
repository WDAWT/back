import asyncio

import httpx
import pytest
from sqlalchemy import make_url, text

from src.adapters.sqlalchemy import database
from src.config import Settings
from src.container import Container, build_container
from src.entrypoints.api.app import create_app
from tests.integration.helpers import api_client, with_database


async def get_ready(settings: Settings, database_url: str) -> httpx.Response:
    container = build_container(with_database(settings, database_url))
    async with api_client(container) as client:
        response = await client.get("/health/ready")
    await container.database.close()
    return response


async def test_ready_when_the_schema_is_up_to_date(client: httpx.AsyncClient) -> None:
    response = await client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_not_ready_without_a_database(
    settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    response = await get_ready(settings, "postgresql+asyncpg://user:hunter2@localhost:1/wdawt")

    assert response.status_code == 503
    assert response.json() == {
        "code": "service_unavailable",
        "message": "The database does not answer.",
    }
    assert "The database does not answer" in caplog.text
    assert "hunter2" not in caplog.text


async def test_not_ready_with_a_wrong_password(
    settings: Settings, database_url: str, caplog: pytest.LogCaptureFixture
) -> None:
    url = make_url(database_url).set(password="hunter2").render_as_string(hide_password=False)

    response = await get_ready(settings, url)

    assert response.status_code == 503
    assert "password authentication failed" in caplog.text
    assert "hunter2" not in caplog.text


async def test_not_ready_when_the_database_hangs(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(database, "CHECK_TIMEOUT", 0.1)
    # Accepts the connections, keeps them open and never answers.
    clients: list[asyncio.StreamWriter] = []
    silent = await asyncio.start_server(
        lambda _, writer: clients.append(writer), host="127.0.0.1", port=0
    )
    port = silent.sockets[0].getsockname()[1]
    clock = asyncio.get_running_loop().time

    started = clock()
    response = await get_ready(settings, f"postgresql+asyncpg://user@127.0.0.1:{port}/wdawt")

    # Far from both 0.1 and the 60 seconds of asyncpg: a slow machine changes nothing.
    assert clock() - started < 10
    assert response.status_code == 503
    assert len(clients) == 1
    clients[0].close()
    silent.close()


async def test_not_ready_before_the_migrations(settings: Settings, empty_database_url: str) -> None:
    response = await get_ready(settings, empty_database_url)

    assert response.status_code == 503
    assert response.json()["message"] == (
        "The database schema is older than this version of the API."
    )


async def test_stays_ready_when_a_newer_version_has_migrated(
    settings: Settings, empty_database_url: str
) -> None:
    container: Container = build_container(with_database(settings, empty_database_url))
    async with container.database.engine.begin() as connection:
        await connection.execute(text("CREATE TABLE alembic_version (version_num varchar(32))"))
        await connection.execute(text("INSERT INTO alembic_version VALUES ('from-the-future')"))
    await container.database.close()

    assert (await get_ready(settings, empty_database_url)).status_code == 200


async def test_stopping_the_api_closes_its_connections(container: Container) -> None:
    app = create_app(container)
    async with app.router.lifespan_context(app):
        assert await container.database.problem() is None
        assert "Connections in pool: 1" in container.database.engine.pool.status()

    assert "Connections in pool: 0" in container.database.engine.pool.status()
