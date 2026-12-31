"""Storing the images of users and supplements, and giving their addresses."""

import logging
from collections.abc import Awaitable, Callable

from src.domain.model.automatic_image import automatic_image
from src.domain.model.default_image import DEFAULT_IMAGES
from src.domain.model.image import ImageSlot, check_file_size
from src.domain.model.meal import MealSupplement
from src.domain.model.supplement import Supplement
from src.domain.ports.default_image_files import DefaultImageFiles
from src.domain.ports.image_converter import ImageConverter
from src.domain.ports.image_storage import ImageStorage

logger = logging.getLogger(__name__)


class ImageService:
    def __init__(
        self,
        storage: ImageStorage,
        converter: ImageConverter,
        default_images: DefaultImageFiles,
    ) -> None:
        self._storage = storage
        self._converter = converter
        self._default_images = default_images

    async def replace(
        self, slot: ImageSlot, content: bytes, save: Callable[[str], Awaitable[str | None]]
    ) -> str:
        """Stores a new image and returns its key.

        `save` writes this key to the database, and returns the one it replaces. The old image is
        deleted last. Whatever fails before, the database never holds the key of a missing image.
        """
        check_file_size(len(content))
        image = await self._converter.to_webp(content, slot.max_side)
        key = slot.new_key()
        await self._storage.upload(key, image)
        try:
            old_key = await save(key)
        except BaseException:
            await self.discard(key)
            raise
        await self.discard(old_key)
        return key

    async def discard(self, key: str | None) -> None:
        """Deletes an image that the database does not refer to any more.

        A failure is only logged: the request has done its work, and the image left behind only
        wastes a little space.
        """
        if key is None:
            return
        try:
            await self._storage.delete(key)
        except Exception:
            logger.exception("Could not delete the unused image %s", key)

    async def delete_all(self, prefix: str) -> None:
        """Deletes every image of a user or of a supplement, before saving that they are gone.

        A failure stops the use case, so that nothing is saved and the user can try again.
        """
        await self._storage.delete_prefix(prefix)

    def url(self, key: str | None) -> str | None:
        return None if key is None else self._storage.public_url(key)

    def url_for(self, supplement: Supplement | MealSupplement) -> str:
        """The photo of its owner, else the default image they chose, else the automatic one."""
        if supplement.image_key is not None:
            return self._storage.public_url(supplement.image_key)
        image = DEFAULT_IMAGES.get(supplement.default_image or "") or automatic_image(
            supplement.name, supplement.dose_unit
        )
        return self._default_images.public_url(image.id)
