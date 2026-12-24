"""Storing the images of users and supplements."""

import logging
from collections.abc import Awaitable, Callable

from src.domain.model.image import ImageSlot, check_file_size
from src.domain.ports.image_converter import ImageConverter
from src.domain.ports.image_storage import ImageStorage

logger = logging.getLogger(__name__)


class ImageService:
    def __init__(self, storage: ImageStorage, converter: ImageConverter) -> None:
        self._storage = storage
        self._converter = converter

    async def replace(
        self,
        slot: ImageSlot,
        content: bytes,
        *,
        old_key: str | None,
        save: Callable[[str], Awaitable[None]],
    ) -> str:
        """Stores a new image and returns its key, which `save` writes to the database.

        The old image is deleted last. Whatever fails before, the database never holds the key of
        a missing image.
        """
        check_file_size(len(content))
        image = await self._converter.to_webp(content, slot.max_side)
        key = slot.new_key()
        await self._storage.upload(key, image)
        try:
            await save(key)
        except BaseException:
            await self.discard(key)
            raise
        if old_key is not None:
            await self.discard(old_key)
        return key

    async def discard(self, key: str) -> None:
        """Deletes an image that the database does not refer to.

        A failure is only logged: the request has done its work, and the image left behind only
        wastes a little space.
        """
        try:
            await self._storage.delete(key)
        except Exception:
            logger.exception("Could not delete the unused image %s", key)
