"""The images on a real S3 server."""

import io
from uuid import uuid4

import httpx
import pytest
from PIL import ExifTags, Image

from src.adapters.pillow.image_converter import PillowImageConverter
from src.container import Container
from src.domain.model.image import ImageSlot, supplement_prefix
from src.domain.ports.image_storage import ImageStorage
from src.domain.services.images import ImageService
from tests.fakes.images import FakeDefaultImages
from tests.integration.helpers import is_gone


@pytest.fixture
def storage(container: Container) -> ImageStorage:
    return container.image_storage


async def test_anyone_can_read_an_image(
    storage: ImageStorage, anonymous: httpx.AsyncClient
) -> None:
    key = ImageSlot.avatar(uuid4()).new_key()

    await storage.upload(key, b"image")

    response = await anonymous.get(storage.public_url(key))
    assert response.status_code == 200
    assert response.content == b"image"
    assert response.headers["content-type"] == "image/webp"
    assert "immutable" in response.headers["cache-control"]


async def test_nobody_can_list_or_change_the_images_without_credentials(
    storage: ImageStorage, anonymous: httpx.AsyncClient
) -> None:
    key = ImageSlot.avatar(uuid4()).new_key()
    await storage.upload(key, b"image")
    bucket = storage.public_url("")

    refused = [
        await anonymous.get(bucket),
        await anonymous.get(bucket, params={"list-type": "2"}),
        await anonymous.put(storage.public_url("intruder"), content=b"x"),
        await anonymous.delete(storage.public_url(key)),
    ]

    assert [response.status_code for response in refused] == [403, 403, 403, 403]
    assert (await anonymous.get(storage.public_url(key))).content == b"image"


async def test_deleting_an_image_twice_is_harmless(
    storage: ImageStorage, anonymous: httpx.AsyncClient
) -> None:
    key = ImageSlot.avatar(uuid4()).new_key()
    await storage.upload(key, b"image")

    await storage.delete(key)
    await storage.delete(key)

    assert is_gone(await anonymous.get(storage.public_url(key)))


async def test_deleting_a_prefix_spares_its_neighbours(
    storage: ImageStorage, anonymous: httpx.AsyncClient
) -> None:
    user, supplement = uuid4(), uuid4()
    slot = ImageSlot.supplement(user, supplement)
    deleted = [slot.new_key(), slot.new_key()]
    kept = [
        ImageSlot.avatar(user).new_key(),
        ImageSlot.supplement(user, uuid4()).new_key(),
        ImageSlot.supplement(uuid4(), supplement).new_key(),
    ]
    for key in deleted + kept:
        await storage.upload(key, b"image")

    await storage.delete_prefix(supplement_prefix(user, supplement))

    for key in deleted:
        assert is_gone(await anonymous.get(storage.public_url(key)))
    for key in kept:
        assert (await anonymous.get(storage.public_url(key))).status_code == 200


@pytest.mark.parametrize("prefix", ["", "/", "users", "users/1111"])
async def test_a_prefix_that_would_match_too_much_is_refused(
    storage: ImageStorage, prefix: str
) -> None:
    with pytest.raises(ValueError, match="too many images"):
        await storage.delete_prefix(prefix)


async def test_a_photo_is_published_without_its_position_then_replaced(
    storage: ImageStorage, anonymous: httpx.AsyncClient
) -> None:
    exif = Image.Exif()
    exif.get_ifd(ExifTags.IFD.GPSInfo)[ExifTags.GPS.GPSLatitude] = (48.0, 51.0, 24.0)
    photo = io.BytesIO()
    Image.new("RGB", (3000, 2000), "red").save(photo, "JPEG", exif=exif)
    images = ImageService(storage, PillowImageConverter(), FakeDefaultImages())
    slot = ImageSlot.avatar(uuid4())
    saved: list[str] = []

    async def save(key: str) -> str | None:
        saved.append(key)
        return saved[-2] if len(saved) > 1 else None

    old = await images.replace(slot, photo.getvalue(), save)
    published = Image.open(io.BytesIO((await anonymous.get(storage.public_url(old))).content))
    new = await images.replace(slot, photo.getvalue(), save)

    assert published.format == "WEBP"
    assert published.size == (512, 341)
    assert not published.getexif()
    assert saved == [old, new]
    assert is_gone(await anonymous.get(storage.public_url(old)))
    assert (await anonymous.get(storage.public_url(new))).status_code == 200
