from abc import ABC, abstractmethod


class ImageStorage(ABC):
    """Keeps the images. Anyone who has the URL of an image can read it."""

    @abstractmethod
    async def upload(self, key: str, content: bytes) -> None:
        """Stores a WebP image."""

    @abstractmethod
    async def delete(self, key: str) -> None:
        """Does nothing if the image does not exist."""

    @abstractmethod
    async def delete_prefix(self, prefix: str) -> None:
        """Deletes every image whose key starts with the prefix, which must end with "/"."""

    @abstractmethod
    def public_url(self, key: str) -> str: ...
