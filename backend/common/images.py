"""Safe handling of uploaded pictures.

Every picture is opened with Pillow and saved again as a new file. That:
* removes EXIF data, including the GPS location of the house or the person
* applies the camera rotation, then caps the size
* throws away anything hidden in the file that is not picture data
* gives the file a random name, never the one the user sent
"""
import io
import uuid

from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError
from rest_framework import serializers

ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
Image.MAX_IMAGE_PIXELS = 40_000_000  # refuse "decompression bomb" images (about 40 megapixels)


def validate_picture(upload, *, max_bytes: int) -> None:
    if upload.size > max_bytes:
        raise serializers.ValidationError(f"The picture must be {max_bytes // (1024 * 1024)} MB or smaller.")
    try:
        with Image.open(upload) as img:
            img.verify()
            fmt = img.format
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise serializers.ValidationError("Upload a JPEG, PNG or WebP picture.")
    finally:
        upload.seek(0)
    if fmt not in ALLOWED_FORMATS:
        raise serializers.ValidationError("Upload a JPEG, PNG or WebP picture.")


def reencode_picture(upload, *, max_side: int, quality: int = 85) -> ContentFile:
    """Return a clean WebP copy, named <random>.webp."""
    with Image.open(upload) as img:
        img = ImageOps.exif_transpose(img).convert("RGB")
        img.thumbnail((max_side, max_side))
        buffer = io.BytesIO()
        img.save(buffer, format="WEBP", quality=quality, method=4)
    return ContentFile(buffer.getvalue(), name=f"{uuid.uuid4().hex}.webp")
