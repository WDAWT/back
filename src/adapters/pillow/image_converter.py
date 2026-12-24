"""Checks and converts images with Pillow."""

import asyncio
import io
import logging

from PIL import Image, ImageCms, ImageOps, UnidentifiedImageError

from src.domain.exceptions import ImageTooLargeError, InvalidImageError
from src.domain.ports.image_converter import ImageConverter

logger = logging.getLogger(__name__)

# Decoding an image at the limit takes about 250 MB of memory. Pillow needs almost twice as much per
# pixel for WebP. Photos taken with a phone usually have 12 or 24 megapixels.
MAX_MEGAPIXELS = 25
MAX_MEGAPIXELS_WEBP = 14
TOO_MANY_PIXELS = (
    f"The image must be at most {MAX_MEGAPIXELS} megapixels, or {MAX_MEGAPIXELS_WEBP} in WebP."
)


class PillowImageConverter(ImageConverter):
    def __init__(self) -> None:
        # One image at a time, so that several uploads together do not add up their memory.
        self._lock = asyncio.Lock()

    async def to_webp(self, content: bytes, max_side: int) -> bytes:
        async with self._lock:
            # In a thread, because a large image takes seconds and would block every other request.
            return await asyncio.to_thread(_convert, content, max_side)


def _convert(content: bytes, max_side: int) -> bytes:
    image = _to_srgb(_decode(content, max_side))
    output = io.BytesIO()
    # Pillow only writes the metadata it is given, so the position of a photo stays out.
    image.save(output, "WEBP")
    return output.getvalue()


def _decode(content: bytes, max_side: int) -> Image.Image:
    try:
        # Only reads the header. The format comes from the content, not from the name of the file.
        image: Image.Image = Image.open(io.BytesIO(content), formats=("JPEG", "PNG", "WEBP"))
        _check_dimensions(image)
        if image.mode in ("1", "P"):
            # Pillow only shrinks these modes by dropping pixels.
            image = image.convert("RGBA" if image.has_transparency_data else "RGB")
        if image.mode == "I;16":
            # Pillow would cut these greys at 255 instead of scaling them: the image would be white.
            image = image.point(lambda grey: grey / 256).convert("L")
        image.thumbnail((max_side, max_side))
        # Phones store the pixels lying down, and the way up in the metadata removed afterwards.
        return ImageOps.exif_transpose(image)
    except ImageTooLargeError:
        raise
    except Image.DecompressionBombError:
        raise ImageTooLargeError(TOO_MANY_PIXELS) from None
    except UnidentifiedImageError:
        raise InvalidImageError("The image must be a JPEG, PNG or WebP file.") from None
    except Exception as error:
        # Pillow does not list the errors that a damaged file can cause.
        logger.info("Refused an unreadable image: %r", error)
        raise InvalidImageError("The image is damaged and cannot be read.") from error


def _check_dimensions(image: Image.Image) -> None:
    """Before decoding, because a file of a few kilobytes can expand to gigabytes."""
    limit = MAX_MEGAPIXELS_WEBP if image.format == "WEBP" else MAX_MEGAPIXELS
    if image.width * image.height > limit * 1_000_000:
        raise ImageTooLargeError(TOO_MANY_PIXELS)


def _to_srgb(image: Image.Image) -> Image.Image:
    """Browsers read a WebP without a colour profile as sRGB. iPhones take photos in Display P3."""
    mode = "RGBA" if image.has_transparency_data else "RGB"
    profile = image.info.get("icc_profile")
    if profile:
        try:
            source = ImageCms.ImageCmsProfile(io.BytesIO(profile))
            converted = ImageCms.profileToProfile(
                image, source, ImageCms.createProfile("sRGB"), outputMode=mode
            )
            if converted is not None:
                return converted
        except (ImageCms.PyCMSError, OSError) as error:
            logger.info("Ignored an unusable colour profile: %r", error)
    return image.convert(mode)
