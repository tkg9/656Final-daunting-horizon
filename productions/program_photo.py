"""Turn an uploaded program photo into a 600x600 JPEG.

Input: an uploaded file plus optional crop_x, crop_y, crop_size (source pixels, as displayed).
Output: JPEG bytes with no metadata; raises PhotoError with a user-facing message.
Example: process_photo(request.FILES["photo"], {"crop_x": "10", "crop_y": "0", "crop_size": "300"})
"""
import io

from django.conf import settings
from PIL import Image, ImageOps, UnidentifiedImageError

OUTPUT_SIZE = 600
JPEG_QUALITY = 85
# JPEGs decode at reduced scale, so they may be larger than formats decoded in full.
MAX_PIXELS = 100_000_000
MAX_FULL_DECODE_PIXELS = 25_000_000
DRAFT_MIN_SIDE = 1600
ROTATED_ORIENTATIONS = {5, 6, 7, 8}
# Pillow names a JPEG with a second embedded picture "MPO"; many phone cameras write those.
JPEG_FORMATS = {"JPEG", "MPO"}
ACCEPTED_FORMATS = JPEG_FORMATS | {"PNG", "WEBP", "GIF"}
EXPORT_HINT = "Export it as a JPEG or PNG and try again."

Image.MAX_IMAGE_PIXELS = MAX_PIXELS


class PhotoError(Exception):
    pass


def _crop_box(width, height, crop, scale=1.0):
    fields = [(crop.get(name) or "").strip() for name in ("crop_x", "crop_y", "crop_size")]
    if not any(fields):
        size = min(width, height)
        return ((width - size) // 2, (height - size) // 2, size)
    try:
        x, y, size = (round(float(value) * scale) for value in fields)
    except (ValueError, OverflowError):
        raise PhotoError("The crop area was not valid. Choose the photo again.")
    if size < 1:
        raise PhotoError("The crop area was not valid. Choose the photo again.")
    size = min(size, width, height)
    return (max(0, min(x, width - size)), max(0, min(y, height - size)), size)


def flatten(image):
    if image.mode in ("RGBA", "LA") or "transparency" in image.info:
        image = image.convert("RGBA")
        background = Image.new("RGB", image.size, (255, 255, 255))
        background.paste(image, mask=image.getchannel("A"))
        return background
    return image.convert("RGB")


def open_upload(upload, max_bytes, noun="photo"):
    """Validate and decode an uploaded image. Returns (EXIF-oriented image, source width as displayed)."""
    if upload.size > max_bytes:
        raise PhotoError(f"That {noun} is larger than {max_bytes // (1024 * 1024)} MB. Choose a smaller file.")
    try:
        image = Image.open(upload)
        if image.format not in ACCEPTED_FORMATS:
            raise PhotoError(f"That {noun} is not a JPEG, PNG, WebP or GIF. {EXPORT_HINT}")
        is_jpeg = image.format in JPEG_FORMATS
        limit = MAX_PIXELS if is_jpeg else MAX_FULL_DECODE_PIXELS
        if image.width * image.height > limit:
            raise PhotoError(f"That {noun} has too many pixels. Choose a smaller one.")
        displayed_width = image.height if image.getexif().get(0x0112) in ROTATED_ORIENTATIONS else image.width
        if is_jpeg and min(image.size) > DRAFT_MIN_SIDE:
            factor = min(image.size) // DRAFT_MIN_SIDE
            image.draft("RGB", (image.width // factor, image.height // factor))
        image.load()
        image = ImageOps.exif_transpose(image)
    except Image.DecompressionBombError:
        raise PhotoError(f"That {noun} has too many pixels. Choose a smaller one.")
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
        raise PhotoError(f"That file could not be read as an image. {EXPORT_HINT}")
    return image, displayed_width


def process_photo(upload, crop):
    image, displayed_width = open_upload(upload, settings.PROGRAM_PHOTO_MAX_BYTES)

    x, y, size = _crop_box(image.width, image.height, crop, image.width / displayed_width)
    square = flatten(image.crop((x, y, x + size, y + size)))
    square = square.resize((OUTPUT_SIZE, OUTPUT_SIZE), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    square.save(out, "JPEG", quality=JPEG_QUALITY)
    return out.getvalue()
