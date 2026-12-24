"""Where images live in the storage, and how large they may be."""

from dataclasses import dataclass
from uuid import UUID, uuid4

from src.domain.exceptions import ImageTooLargeError

# Size of the file sent by the user. The stored image is much smaller.
MAX_FILE_BYTES = 5 * 1024 * 1024


def check_file_size(size: int) -> None:
    if size > MAX_FILE_BYTES:
        raise ImageTooLargeError("The image must be at most 5 MB.")


def user_prefix(user_id: UUID) -> str:
    """Start of the keys of everything a user stores."""
    return f"users/{user_id}/"


def supplement_prefix(user_id: UUID, supplement_id: UUID) -> str:
    """Start of the keys of everything stored for a supplement."""
    return f"{user_prefix(user_id)}supplements/{supplement_id}/"


@dataclass(frozen=True)
class ImageSlot:
    """A place that holds one image at a time."""

    prefix: str
    # Longest side of the stored image, in pixels.
    max_side: int

    @classmethod
    def avatar(cls, user_id: UUID) -> ImageSlot:
        return cls(f"{user_prefix(user_id)}avatar/", max_side=512)

    @classmethod
    def background(cls, user_id: UUID) -> ImageSlot:
        return cls(f"{user_prefix(user_id)}background/", max_side=1920)

    @classmethod
    def supplement(cls, user_id: UUID, supplement_id: UUID) -> ImageSlot:
        return cls(supplement_prefix(user_id, supplement_id), max_side=1200)

    def new_key(self) -> str:
        """Different for each image, so that browsers can cache what they have already loaded."""
        return f"{self.prefix}{uuid4()}.webp"
