"""In-memory replacements for the storage and the conversion of images."""

from src.domain.ports.image_converter import ImageConverter
from src.domain.ports.image_storage import ImageStorage


class InMemoryImageStorage(ImageStorage):
    def __init__(self) -> None:
        self.images: dict[str, bytes] = {}

    async def upload(self, key: str, content: bytes) -> None:
        self.images[key] = content

    async def delete(self, key: str) -> None:
        self.images.pop(key, None)

    async def delete_prefix(self, prefix: str) -> None:
        self.images = {k: v for k, v in self.images.items() if not k.startswith(prefix)}

    def public_url(self, key: str) -> str:
        return f"https://images.test/{key}"


class FakeImageConverter(ImageConverter):
    """Keeps the content, and adds the size it was asked for."""

    async def to_webp(self, content: bytes, max_side: int) -> bytes:
        return b"%s, %d px" % (content, max_side)
