"""Rules on images: where they are stored, and in which order they are replaced."""

import re
from dataclasses import replace
from decimal import Decimal
from uuid import UUID

import pytest

from src.domain.exceptions import ImageTooLargeError
from src.domain.model.image import MAX_FILE_BYTES, ImageSlot, supplement_prefix, user_prefix
from src.domain.model.meal import MealSupplement
from src.domain.services.images import ImageService
from tests.fakes.images import FakeDefaultImages, FakeImageConverter, InMemoryImageStorage
from tests.unit.helpers import ALICE, a_supplement

USER = UUID("11111111-1111-4111-8111-111111111111")
SUPPLEMENT = UUID("22222222-2222-4222-8222-222222222222")
AVATAR = ImageSlot.avatar(USER)
ANY_UUID = r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}"


class BrokenStorage(InMemoryImageStorage):
    """Accepts new images, but cannot delete any."""

    async def delete(self, key: str) -> None:
        raise ConnectionError("storage unreachable")

    async def delete_prefix(self, prefix: str) -> None:
        raise ConnectionError("storage unreachable")


class Row:
    """The column that holds the key of the image."""

    def __init__(self, key: str | None = None) -> None:
        self.key = key

    async def save(self, key: str) -> str | None:
        old_key, self.key = self.key, key
        return old_key

    async def refuse(self, key: str) -> str | None:
        raise RuntimeError("database unreachable")


@pytest.fixture
def storage() -> InMemoryImageStorage:
    return InMemoryImageStorage()


@pytest.fixture
def images(storage: InMemoryImageStorage) -> ImageService:
    return ImageService(storage, FakeImageConverter(), FakeDefaultImages())


@pytest.mark.parametrize(
    ("slot", "folder", "max_side"),
    [
        (ImageSlot.avatar(USER), f"users/{USER}/avatar/", 512),
        (ImageSlot.background(USER), f"users/{USER}/background/", 1920),
        (
            ImageSlot.supplement(USER, SUPPLEMENT),
            f"users/{USER}/supplements/{SUPPLEMENT}/",
            1200,
        ),
    ],
)
def test_each_kind_of_image_has_its_folder_and_size(
    slot: ImageSlot, folder: str, max_side: int
) -> None:
    key = slot.new_key()

    assert re.fullmatch(f"{re.escape(folder)}{ANY_UUID}\\.webp", key)
    assert slot.max_side == max_side
    assert key != slot.new_key()
    # The columns of the database hold 255 characters.
    assert len(key) <= 255


def test_a_prefix_covers_everything_of_a_user_or_of_a_supplement() -> None:
    picture = ImageSlot.supplement(USER, SUPPLEMENT).new_key()

    assert picture.startswith(supplement_prefix(USER, SUPPLEMENT))
    assert not AVATAR.new_key().startswith(supplement_prefix(USER, SUPPLEMENT))
    for key in (picture, AVATAR.new_key(), ImageSlot.background(USER).new_key()):
        assert key.startswith(user_prefix(USER))


async def test_the_first_image_is_converted_stored_and_saved(
    storage: InMemoryImageStorage, images: ImageService
) -> None:
    row = Row()

    key = await images.replace(AVATAR, b"photo", row.save)

    assert row.key == key
    assert storage.images == {key: b"photo, 512 px"}


async def test_the_old_image_is_there_until_the_new_one_is_saved(
    storage: InMemoryImageStorage, images: ImageService
) -> None:
    storage.images["old"] = b"old photo"
    during_save: set[str] = set()

    async def save(key: str) -> str:
        during_save.update(storage.images)
        return "old"

    key = await images.replace(AVATAR, b"photo", save)

    assert during_save == {"old", key}
    assert set(storage.images) == {key}


async def test_a_failed_save_keeps_the_old_image_only(
    storage: InMemoryImageStorage, images: ImageService
) -> None:
    storage.images["old"] = b"old photo"
    row = Row("old")

    with pytest.raises(RuntimeError, match="database unreachable"):
        await images.replace(AVATAR, b"photo", row.refuse)

    assert row.key == "old"
    assert storage.images == {"old": b"old photo"}


async def test_the_new_image_stays_when_the_old_one_cannot_be_deleted(
    caplog: pytest.LogCaptureFixture,
) -> None:
    storage = BrokenStorage()
    row = Row("old")

    key = await ImageService(storage, FakeImageConverter(), FakeDefaultImages()).replace(
        AVATAR, b"photo", row.save
    )

    assert row.key == key
    assert key in storage.images
    assert "Could not delete the unused image old" in caplog.text


async def test_a_failed_save_is_reported_even_if_the_storage_fails_too() -> None:
    images = ImageService(BrokenStorage(), FakeImageConverter(), FakeDefaultImages())

    with pytest.raises(RuntimeError, match="database unreachable"):
        await images.replace(AVATAR, b"photo", Row().refuse)


async def test_a_file_over_5_mb_is_refused(
    storage: InMemoryImageStorage, images: ImageService
) -> None:
    await images.replace(AVATAR, b"x" * MAX_FILE_BYTES, Row().save)

    with pytest.raises(ImageTooLargeError, match="5 MB"):
        await images.replace(AVATAR, b"x" * (MAX_FILE_BYTES + 1), Row().save)

    assert len(storage.images) == 1


async def test_deleting_everything_stops_if_the_storage_fails(
    storage: InMemoryImageStorage, images: ImageService
) -> None:
    storage.images = {f"{user_prefix(USER)}a": b"", f"{user_prefix(SUPPLEMENT)}b": b""}

    await images.delete_all(user_prefix(USER))

    assert set(storage.images) == {f"{user_prefix(SUPPLEMENT)}b"}
    with pytest.raises(ConnectionError):
        await ImageService(BrokenStorage(), FakeImageConverter(), FakeDefaultImages()).delete_all(
            user_prefix(USER)
        )


def test_the_address_of_an_image(images: ImageService) -> None:
    assert images.url("users/1/avatar/1.webp") == "https://images.test/users/1/avatar/1.webp"
    assert images.url(None) is None


@pytest.mark.parametrize(
    ("changes", "url"),
    [
        ({"image_key": "users/1/photo.webp"}, "https://images.test/users/1/photo.webp"),
        # Never both, except after going back to an older version for a while.
        (
            {"image_key": "users/1/photo.webp", "default_image": "zinc"},
            "https://images.test/users/1/photo.webp",
        ),
        ({"default_image": "zinc"}, "https://api.test/zinc.webp"),
        ({}, "https://api.test/magnesium.webp"),
        ({"default_image": "retired"}, "https://api.test/magnesium.webp"),
        ({"name": "Tribulus"}, "https://api.test/capsules.webp"),
    ],
)
def test_the_image_of_a_supplement_is_the_same_everywhere(
    images: ImageService, changes: dict[str, str], url: str
) -> None:
    supplement = replace(a_supplement(ALICE), **changes)  # type: ignore[arg-type]

    assert images.url_for(supplement) == url
    assert images.url_for(MealSupplement.of(supplement, Decimal(1))) == url
