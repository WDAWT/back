"""The storage of docker-compose.yml answers where the configuration says. Lot 6 tests its use."""

import httpx

from src.config import Settings


async def test_the_storage_is_healthy(settings: Settings) -> None:
    async with httpx.AsyncClient(base_url=str(settings.s3_endpoint_url)) as client:
        response = await client.get("/health")

    assert response.status_code == 200
