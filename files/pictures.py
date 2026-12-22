"""Uploaded pictures. They are always saved anew, never kept as they were uploaded."""

import hashlib
import io
from contextlib import contextmanager

from django.core.exceptions import ValidationError
from django.http import HttpResponse
from PIL import Image, ImageOps, UnidentifiedImageError

LARGEST_UPLOAD = 10 * 1024 * 1024
LARGEST_PICTURE = 50_000_000  # pixels, so a small file cannot fill the memory
FORMATS = ("JPEG", "PNG", "WEBP")
ACCEPT = "image/jpeg,image/png,image/webp"


@contextmanager
def opened(upload, wanted):
    """The upright picture. Large JPEGs are read smaller, but not below the wanted side."""
    if upload.size > LARGEST_UPLOAD:
        raise ValidationError("This picture is larger than 10 MB.")
    try:
        with Image.open(upload, formats=FORMATS) as image:
            if image.width * image.height > LARGEST_PICTURE:
                raise ValidationError("This picture has more than 50 megapixels.")
            image.draft("RGB", (int(wanted), int(wanted)))
            yield ImageOps.exif_transpose(image).convert("RGBA")
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError) as error:
        raise ValidationError("Choose a JPEG, PNG or WebP picture.") from error


def as_webp(image):
    """On white, and without location, camera or other hidden data."""
    clean = Image.new("RGB", image.size, "white")
    clean.paste(image, mask=image)
    result = io.BytesIO()
    clean.save(result, "WEBP", quality=85)
    return result.getvalue()


def key_of(content):
    """Part of the picture's address. It changes with the picture, so browsers can keep it."""
    return hashlib.sha256(content).hexdigest()[:16]


def respond(content):
    response = HttpResponse(bytes(content), content_type="image/webp")
    response["Cache-Control"] = "private, max-age=31536000, immutable"
    return response
