"""Uploaded pictures. They are always saved anew, never kept as they were uploaded."""

import io
import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import IO, Any

from PIL import ExifTags, Image, ImageOps

from partstudio.core.errors import Invalid
from partstudio.platform.files.models import Picture, StoredFile
from partstudio.platform.files.store import limit_size, store

LARGEST_PICTURE = 50_000_000  # pixels, so a small file cannot fill the memory
FORMATS = ("JPEG", "PNG", "WEBP")

# Pictures are small: of a person, a product or a board.
SIDE, THUMBNAIL_SIDE = 1200, 160  # pixels
AVATAR_SIDE = 256

# Images show details: the photo of a phone, or a whole screen with small print.
IMAGE_PIXELS = 16_000_000
LONGEST_SIDE = 16_383  # WebP allows no more
PREVIEW_SIDE = 640

SMALL = {"quality": 85}
PHOTO = {"quality": 90}
# Every pixel stays as it is. More effort would save little, and take seconds for a photo.
EXACT = {"lossless": True, "method": 1, "quality": 25}


def read_picture(upload: IO[bytes]) -> Picture:
    """The whole picture and a small one for lists. Not saved yet."""
    image = _read(upload, SIDE)
    image.thumbnail((SIDE, SIDE))
    content = _as_webp(image, SMALL)
    image.thumbnail((THUMBNAIL_SIDE, THUMBNAIL_SIDE))
    return Picture(content=content, thumbnail=_as_webp(image, SMALL))


def read_avatar(
    upload: IO[bytes], *, center: tuple[float, float] = (0.5, 0.5), zoom: float = 1
) -> Picture:
    """A square part of the picture.

    The center is a share of the upright picture's width and height. A zoom of 1 takes the
    largest square that fits.
    """
    image = _read(upload, int(AVATAR_SIDE * 2 * zoom))
    side = min(image.size) / zoom
    # The square stays inside the picture, whatever was asked for.
    left, top = (
        min(max(middle * length - side / 2, 0), length - side)
        for middle, length in zip(center, image.size, strict=True)
    )
    box = (left, top, left + side, top + side)
    square = image.resize((AVATAR_SIDE, AVATAR_SIDE), Image.Resampling.LANCZOS, box=box)
    content = _as_webp(square, SMALL)
    square.thumbnail((THUMBNAIL_SIDE // 2, THUMBNAIL_SIDE // 2))
    return Picture(content=content, thumbnail=_as_webp(square, SMALL))


@dataclass(frozen=True)
class StoredImage:
    """An image in the object storage, and a small version of it to show on a page."""

    file: StoredFile
    preview: StoredFile
    width: int
    height: int


def store_image(upload: IO[bytes]) -> StoredImage:
    """Keep an image in which every detail can matter, such as a screenshot of a layout.

    It is a file and not a `Picture`, so it is never deleted. Like `store`, call it before the
    transaction that uses it.
    """
    image = _read(upload, LONGEST_SIDE, megabytes=30)
    # Screenshots are PNG. Kept exactly they are sharper and even smaller. Photos are not.
    quality = EXACT if image.format == "PNG" else PHOTO
    width, height = image.size
    share = min(1, math.sqrt(IMAGE_PIXELS / (width * height)), LONGEST_SIDE / max(width, height))
    image.thumbnail((max(1, width * share), max(1, height * share)))
    width, height = image.size
    file = store(io.BytesIO(_as_webp(image, quality)))
    if max(width, height) <= PREVIEW_SIDE:
        return StoredImage(file, file, width, height)
    image.thumbnail((PREVIEW_SIDE, PREVIEW_SIDE))
    return StoredImage(file, store(io.BytesIO(_as_webp(image, SMALL))), width, height)


def _read(upload: IO[bytes], wanted: int, *, megabytes: int = 10) -> Image.Image:
    """The picture upright, on white, and without location, camera or other hidden data.

    A large JPEG is read smaller, but not below the wanted side.
    """
    limit_size(upload, megabytes, "A picture")
    try:
        with Image.open(upload, formats=FORMATS) as image:
            if image.width * image.height > LARGEST_PICTURE:
                raise Invalid("This picture has more than 50 megapixels.")
            image.draft("RGB", (wanted, wanted))
            return _redrawn(image)
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as error:
        raise Invalid("Choose a JPEG, PNG or WebP picture.") from error


def _redrawn(image: Image.Image) -> Image.Image:
    """Only the pixels, in a new image that knows nothing else but the format it came from."""
    clean = Image.new("RGB", image.size, "white")
    if image.has_transparency_data:
        visible = image.convert("RGBA")
        clean.paste(visible, mask=visible)
    elif image.mode.startswith("I"):
        # 16 bits of grey, as from an X-ray machine. Pillow alone would turn nearly all white.
        clean.paste(image.point(lambda value: value * (1 / 256)).convert("L"))
    else:
        clean.paste(image)
    clean.format = image.format
    # Of what the camera wrote only the rotation is used. The rest is often damaged.
    rotation = ExifTags.Base.Orientation
    clean.getexif()[rotation] = image.getexif().get(rotation, 1)
    ImageOps.exif_transpose(clean, in_place=True)
    return clean


def _as_webp(image: Image.Image, quality: Mapping[str, Any]) -> bytes:
    result = io.BytesIO()
    image.save(result, "WEBP", **quality)
    return result.getvalue()
