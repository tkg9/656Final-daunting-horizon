"""Turn an uploaded production poster into a JPEG that fits within 1200x1800.

Input: an uploaded file (JPEG, PNG, WebP or GIF up to settings.POSTER_MAX_BYTES).
Output: JPEG bytes with no metadata, aspect ratio kept, never enlarged; raises PhotoError with a user-facing message.
Example: process_poster(request.FILES["poster"])
"""
import io

from django.conf import settings
from PIL import Image

from .program_photo import JPEG_QUALITY, flatten, open_upload

MAX_WIDTH = 1200
MAX_HEIGHT = 1800


def process_poster(upload):
    image, _ = open_upload(upload, settings.POSTER_MAX_BYTES, noun="poster")
    image = flatten(image)
    scale = min(MAX_WIDTH / image.width, MAX_HEIGHT / image.height, 1)
    if scale < 1:
        size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
        image = image.resize(size, Image.Resampling.LANCZOS)
    image.info = {}
    out = io.BytesIO()
    image.save(out, "JPEG", quality=JPEG_QUALITY)
    return out.getvalue()
