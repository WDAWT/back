"""The helper of the upload routes, tried on a route declared here."""

from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import FastAPI

from src.domain.model.image import MAX_FILE_BYTES
from src.entrypoints.api.errors import register_error_handlers
from src.entrypoints.api.uploads import IMAGE_BODY, UploadedImage


@pytest.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    app = FastAPI()
    register_error_handlers(app)

    @app.put("/image", openapi_extra=IMAGE_BODY)
    async def put_image(image: UploadedImage) -> int:
        return len(image)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


async def test_the_body_is_the_image(client: httpx.AsyncClient) -> None:
    response = await client.put("/image", content=b"x" * MAX_FILE_BYTES)

    assert response.status_code == 200
    assert response.json() == MAX_FILE_BYTES


async def test_a_body_over_5_mb_stops_the_reading(client: httpx.AsyncClient) -> None:
    sent = 0

    async def endless() -> AsyncIterator[bytes]:
        nonlocal sent
        while True:
            sent += 1024 * 1024
            yield b"x" * (1024 * 1024)

    response = await client.put("/image", content=endless())

    assert response.status_code == 422
    assert response.json() == {
        "code": "image_too_large",
        "message": "The image must be at most 5 MB.",
    }
    assert sent <= MAX_FILE_BYTES + 2 * 1024 * 1024


async def test_the_documentation_offers_to_choose_a_file(client: httpx.AsyncClient) -> None:
    operation = (await client.get("/openapi.json")).json()["paths"]["/image"]["put"]

    assert set(operation["requestBody"]["content"]) == {"image/jpeg", "image/png", "image/webp"}
    assert "parameters" not in operation
