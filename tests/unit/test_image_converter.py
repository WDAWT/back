"""The real conversion, on images made for each test."""

import io
import struct
import zlib
from typing import Any

import pytest
from PIL import ExifTags, Image, ImageCms

from src.adapters.pillow.image_converter import PillowImageConverter
from src.domain.exceptions import ImageTooLargeError, InvalidImageError

RED, BLUE = (220, 20, 20), (20, 20, 220)


def encode(image: Image.Image, file_format: str, **options: Any) -> bytes:
    file = io.BytesIO()
    image.save(file, file_format, **options)
    return file.getvalue()


async def convert(content: bytes, max_side: int = 512) -> Image.Image:
    result = Image.open(io.BytesIO(await PillowImageConverter().to_webp(content, max_side)))
    assert result.format == "WEBP"
    result.load()
    return result


def is_close(pixel: Any, expected: tuple[int, ...], tolerance: int = 12) -> bool:
    return all(abs(a - b) <= tolerance for a, b in zip(pixel, expected, strict=True))


def chunk(name: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))


@pytest.mark.parametrize("file_format", ["JPEG", "PNG", "WEBP"])
async def test_accepted_formats_become_webp(file_format: str) -> None:
    result = await convert(encode(Image.new("RGB", (60, 40), RED), file_format))

    assert result.size == (60, 40)
    assert is_close(result.getpixel((30, 20)), RED)


async def test_the_jpeg_variant_with_two_pictures_is_accepted() -> None:
    # Phones save portraits this way. Pillow names the format MPO instead of JPEG.
    image = Image.new("RGB", (60, 40), RED)

    result = await convert(encode(image, "MPO", save_all=True, append_images=[image]))

    assert result.size == (60, 40)


@pytest.mark.parametrize(
    "content",
    [
        pytest.param(b"", id="empty"),
        pytest.param(b"This is a text file renamed to photo.png", id="text"),
        pytest.param(b"\x89PNG\r\n\x1a\n and then nothing useful", id="png signature only"),
        pytest.param(b"<svg xmlns='http://www.w3.org/2000/svg'><script/></svg>", id="svg"),
        pytest.param(encode(Image.new("RGB", (9, 9)), "GIF"), id="gif"),
        pytest.param(encode(Image.new("RGB", (9, 9)), "TIFF"), id="tiff"),
    ],
)
async def test_anything_else_is_refused(content: bytes) -> None:
    with pytest.raises(InvalidImageError, match="JPEG, PNG or WebP"):
        await convert(content)


@pytest.mark.parametrize("file_format", ["JPEG", "PNG", "WEBP"])
async def test_a_truncated_file_is_refused(file_format: str) -> None:
    noise = Image.effect_noise((200, 200), 80).convert("RGB")
    content = encode(noise, file_format)

    with pytest.raises(InvalidImageError):
        await convert(content[: len(content) // 2])


async def test_the_position_and_all_other_metadata_are_removed() -> None:
    exif = Image.Exif()
    exif[ExifTags.Base.Make] = "Phone maker"
    exif.get_ifd(ExifTags.IFD.GPSInfo)[ExifTags.GPS.GPSLatitude] = (48.0, 51.0, 24.0)
    photo = Image.new("RGB", (60, 40), RED)
    content = encode(photo, "JPEG", exif=exif, xmp=b"<x:xmpmeta>48.8566</x:xmpmeta>")
    before = Image.open(io.BytesIO(content))
    assert before.getexif().get_ifd(ExifTags.IFD.GPSInfo)
    assert "xmp" in before.info

    result = await convert(content)

    assert not result.getexif()
    assert not result.info.keys() & {"exif", "xmp", "icc_profile", "comment"}


async def test_a_photo_taken_upright_stays_upright() -> None:
    # The phone stores the pixels lying on their side: red on the left, blue on the right.
    pixels = Image.new("RGB", (80, 40), RED)
    pixels.paste(BLUE, (40, 0, 80, 40))
    exif = Image.Exif()
    exif[ExifTags.Base.Orientation] = 6  # turn a quarter to the right to see it upright

    result = await convert(encode(pixels, "JPEG", exif=exif, quality=95))

    assert result.size == (40, 80)
    assert is_close(result.getpixel((20, 10)), RED)
    assert is_close(result.getpixel((20, 70)), BLUE)


async def test_a_damaged_orientation_does_not_refuse_the_photo() -> None:
    content = encode(Image.new("RGB", (60, 40), RED), "JPEG", exif=b"Exif\0\0not metadata")

    assert (await convert(content)).size == (60, 40)


@pytest.mark.parametrize(
    ("size", "expected"),
    [((2000, 1000), (512, 256)), ((1000, 2000), (256, 512)), ((300, 200), (300, 200))],
)
async def test_large_images_shrink_and_small_ones_keep_their_size(
    size: tuple[int, int], expected: tuple[int, int]
) -> None:
    assert (await convert(encode(Image.new("RGB", size, RED), "JPEG"))).size == expected


@pytest.mark.parametrize("mode", ["RGBA", "LA", "P"])
async def test_transparency_is_kept(mode: str) -> None:
    logo = Image.new("RGBA", (900, 900), (0, 0, 0, 0))
    logo.paste((*RED, 255), (300, 300, 600, 600))

    result = await convert(encode(logo.convert(mode), "PNG"))

    assert result.size == (512, 512)
    assert result.convert("RGBA").getchannel("A").getpixel((10, 10)) == 0
    assert result.convert("RGBA").getchannel("A").getpixel((256, 256)) == 255


async def test_a_grey_image_with_16_bits_per_pixel_keeps_its_shades() -> None:
    # Pillow reads this kind of PNG in a mode of its own, unlike all the others.
    middle_grey = Image.new("I;16", (60, 40), 0x8000)

    result = await convert(encode(middle_grey, "PNG"))

    assert is_close(result.convert("RGB").getpixel((30, 20)), (128, 128, 128))


async def test_only_the_first_frame_of_an_animation_is_kept() -> None:
    frames = [Image.new("RGB", (50, 50), color) for color in (RED, BLUE)]
    content = encode(frames[0], "WEBP", save_all=True, append_images=frames[1:], duration=100)

    result = await convert(content)

    assert getattr(result, "n_frames", 1) == 1
    assert is_close(result.getpixel((25, 25)), RED)


@pytest.mark.parametrize("mode", ["RGB", "L", "CMYK"])
async def test_a_colour_profile_that_cannot_be_used_is_ignored(mode: str) -> None:
    image = Image.new(mode, (60, 40))

    assert (await convert(encode(image, "JPEG", icc_profile=b"not a profile"))).size == (60, 40)


async def test_colours_are_converted_and_not_just_relabelled() -> None:
    # A profile with red and blue swapped, which makes the conversion visible.
    srgb = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    swapped = srgb.replace(b"rXYZ", b"tmpX").replace(b"bXYZ", b"rXYZ").replace(b"tmpX", b"bXYZ")
    content = encode(Image.new("RGB", (60, 40), RED), "PNG", icc_profile=swapped)

    result = await convert(content)

    red, _, blue = result.convert("RGB").getpixel((30, 20))  # type: ignore[misc]
    assert blue > red


@pytest.mark.parametrize(
    ("width", "height"), [(5001, 5000), (14_000, 14_000), (2_000_000, 2_000_000)]
)
async def test_too_many_pixels_are_refused_before_decoding(width: int, height: int) -> None:
    # Only the header is valid, so decoding would fail with another error.
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    content = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", b"")

    with pytest.raises(ImageTooLargeError, match="megapixels"):
        await convert(content)


async def test_the_limit_is_lower_for_webp_which_takes_more_memory() -> None:
    content = encode(Image.new("RGB", (4000, 3501)), "WEBP", lossless=True, method=0)

    with pytest.raises(ImageTooLargeError, match="megapixels"):
        await convert(content)
