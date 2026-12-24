"""The services of docker-compose.yml answer where the configuration says.

The tests of the database and of the storage, through the API, come with lots 4 and 6.
"""

import asyncio
from urllib.parse import urlsplit

import httpx

from src.config import Settings


async def test_the_database_listens(settings: Settings) -> None:
    url = urlsplit(settings.database_url.get_secret_value())

    _, writer = await asyncio.open_connection(url.hostname, url.port)

    writer.close()
    await writer.wait_closed()


async def test_the_storage_is_healthy(settings: Settings) -> None:
    async with httpx.AsyncClient(base_url=str(settings.s3_endpoint_url)) as client:
        response = await client.get("/health")

    assert response.status_code == 200
