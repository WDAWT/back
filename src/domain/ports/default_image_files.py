from abc import ABC, abstractmethod


class DefaultImageFiles(ABC):
    """The files of the default images. Everyone can read them."""

    @abstractmethod
    def public_url(self, image_id: str) -> str:
        """Changes with the content of the image, so that browsers can keep it."""

    @abstractmethod
    def read(self, file_name: str) -> bytes | None:
        """The WebP image at the end of its address, or None if there is none."""
