import io
from pathlib import PurePath

from django.core.files.base import ContentFile
from PIL import Image as PILImage, ImageOps

THUMB_SIZE = (480, 480)


def make_thumbnail(uploaded):
    """Return a JPEG thumbnail of an uploaded image as a ContentFile."""
    uploaded.seek(0)
    with PILImage.open(uploaded) as img:
        img = ImageOps.exif_transpose(img)
        img.thumbnail(THUMB_SIZE)
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        buffer = io.BytesIO()
        img.save(buffer, "JPEG", quality=85)
    uploaded.seek(0)
    return ContentFile(buffer.getvalue(), name=f"{PurePath(uploaded.name).stem}_thumb.jpg")
