"""The default images travel with the code: a version of the API always has its own."""

from hashlib import sha256
from pathlib import Path

from src.domain.model.default_image import DEFAULT_IMAGES
from src.domain.ports.default_image_files import DefaultImageFiles

FILES = Path(__file__).parent / "files"


class PackagedDefaultImages(DefaultImageFiles):
    """Reads them all at once: together, they take about 0.5 MB."""

    def __init__(self, base_url: str) -> None:
        self._base_url = base_url
        self._names: dict[str, str] = {}
        self._contents: dict[str, bytes] = {}
        for image_id in DEFAULT_IMAGES:
            content = (FILES / f"{image_id}.webp").read_bytes()
            name = f"{image_id}-{sha256(content).hexdigest()[:10]}.webp"
            self._names[image_id] = name
            self._contents[name] = content

    def public_url(self, image_id: str) -> str:
        return f"{self._base_url}/{self._names[image_id]}"

    def read(self, file_name: str) -> bytes | None:
        return self._contents.get(file_name)
