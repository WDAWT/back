from abc import ABC, abstractmethod


class ImageConverter(ABC):
    """Checks the files sent by users and prepares them for the storage."""

    @abstractmethod
    async def to_webp(self, content: bytes, max_side: int) -> bytes:
        """Returns the image in WebP, without metadata and at most `max_side` pixels long.

        Raises `InvalidImageError` if the content is not a readable JPEG, PNG or WebP image, and
        `ImageTooLargeError` if it has too many pixels.
        """
