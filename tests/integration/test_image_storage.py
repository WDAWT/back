"""The images on a real S3 server, in a bucket of their own."""

import io
from collections.abc import AsyncIterator, Iterator
from uuid import uuid4

import boto3
import httpx
import pytest
from PIL import ExifTags, Image

from src.adapters.pillow.image_converter import PillowImageConverter
from src.adapters.s3.image_storage import S3ImageStorage
from src.config import Settings
from src.container import build_image_storage
from src.domain.model.image import ImageSlot, supplement_prefix
from src.domain.services.images import ImageService
from src.entrypoints.cli import __main__ as cli

BUCKET = "wdawt-test"


def delete_bucket(settings: Settings) -> None:
    server = boto3.session.Session().resource(
        "s3",
        endpoint_url=str(settings.s3_endpoint_url),
        region_name=settings.s3_region,
        aws_access_key_id=settings.s3_access_key_id.get_secret_value(),
        aws_secret_access_key=settings.s3_secret_access_key.get_secret_value(),
    )
    if BUCKET in [bucket.name for bucket in server.buckets.all()]:
        for image in server.Bucket(BUCKET).objects.all():
            image.delete()
        server.Bucket(BUCKET).delete()


@pytest.fixture(scope="module")
def storage(settings: Settings) -> Iterator[S3ImageStorage]:
    """The bucket is prepared by the real command, run twice because every deployment runs it."""
    settings = settings.model_copy(update={"s3_bucket": BUCKET})
    delete_bucket(settings)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(cli, "load_settings", lambda: settings)
        cli.main(["create-bucket"])
        cli.main(["create-bucket"])
    yield build_image_storage(settings)
    delete_bucket(settings)


@pytest.fixture
async def anonymous() -> AsyncIterator[httpx.AsyncClient]:
    """A browser: it has no credentials."""
    async with httpx.AsyncClient() as client:
        yield client


def is_gone(response: httpx.Response) -> bool:
    # Without the right to list the bucket, S3 may answer 403 instead of admitting a key is missing.
    return response.status_code in (403, 404)


async def test_anyone_can_read_an_image(
    storage: S3ImageStorage, anonymous: httpx.AsyncClient
) -> None:
    key = ImageSlot.avatar(uuid4()).new_key()

    await storage.upload(key, b"image")

    response = await anonymous.get(storage.public_url(key))
    assert response.status_code == 200
    assert response.content == b"image"
    assert response.headers["content-type"] == "image/webp"
    assert "immutable" in response.headers["cache-control"]


async def test_nobody_can_list_or_change_the_images_without_credentials(
    storage: S3ImageStorage, anonymous: httpx.AsyncClient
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
    storage: S3ImageStorage, anonymous: httpx.AsyncClient
) -> None:
    key = ImageSlot.avatar(uuid4()).new_key()
    await storage.upload(key, b"image")

    await storage.delete(key)
    await storage.delete(key)

    assert is_gone(await anonymous.get(storage.public_url(key)))


async def test_deleting_a_prefix_spares_its_neighbours(
    storage: S3ImageStorage, anonymous: httpx.AsyncClient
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
    storage: S3ImageStorage, prefix: str
) -> None:
    with pytest.raises(ValueError, match="too many images"):
        await storage.delete_prefix(prefix)


async def test_a_photo_is_published_without_its_position_then_replaced(
    storage: S3ImageStorage, anonymous: httpx.AsyncClient
) -> None:
    exif = Image.Exif()
    exif.get_ifd(ExifTags.IFD.GPSInfo)[ExifTags.GPS.GPSLatitude] = (48.0, 51.0, 24.0)
    photo = io.BytesIO()
    Image.new("RGB", (3000, 2000), "red").save(photo, "JPEG", exif=exif)
    images = ImageService(storage, PillowImageConverter())
    slot = ImageSlot.avatar(uuid4())
    saved: list[str] = []

    async def save(key: str) -> None:
        saved.append(key)

    old = await images.replace(slot, photo.getvalue(), old_key=None, save=save)
    published = Image.open(io.BytesIO((await anonymous.get(storage.public_url(old))).content))
    new = await images.replace(slot, photo.getvalue(), old_key=old, save=save)

    assert published.format == "WEBP"
    assert published.size == (512, 341)
    assert not published.getexif()
    assert saved == [old, new]
    assert is_gone(await anonymous.get(storage.public_url(old)))
    assert (await anonymous.get(storage.public_url(new))).status_code == 200
