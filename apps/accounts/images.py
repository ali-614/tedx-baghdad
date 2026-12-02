"""
Safe handling of uploaded profile photos.

Every upload is opened with Pillow and *re-encoded* to a fresh JPEG:
  * only real JPEG / PNG / WebP images are accepted (the extension and the
    browser-sent content type are ignored, the actual bytes are checked);
  * size and pixel dimensions are limited (protects against "image bombs");
  * re-encoding drops EXIF metadata (e.g. GPS location) and anything hidden
    after the image data, so we never store or serve the original bytes.
"""

from io import BytesIO

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.utils.translation import gettext as _
from PIL import Image, ImageOps, UnidentifiedImageError

ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
MAX_SOURCE_PIXELS = 40_000_000  # ~ 8000 x 5000, far above any phone photo


def process_avatar(uploaded_file) -> ContentFile:
    """Validate an uploaded image and return a cleaned JPEG ready to save."""
    max_bytes = settings.AVATAR_MAX_BYTES
    if uploaded_file.size > max_bytes:
        raise ValidationError(
            _("The photo must be smaller than %(size)s MB.") % {"size": max_bytes // (1024 * 1024)}
        )

    try:
        uploaded_file.seek(0)
        with Image.open(uploaded_file) as probe:
            image_format = probe.format
            width, height = probe.size
            probe.verify()  # detects truncated / corrupted files
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
        raise ValidationError(_("Upload a valid JPEG, PNG or WebP image.")) from exc

    if image_format not in ALLOWED_FORMATS:
        raise ValidationError(_("Upload a valid JPEG, PNG or WebP image."))
    if width * height > MAX_SOURCE_PIXELS:
        raise ValidationError(_("This image is too large. Please upload a smaller photo."))

    try:
        uploaded_file.seek(0)
        with Image.open(uploaded_file) as image:
            image = ImageOps.exif_transpose(image)  # respect phone rotation
            image = image.convert("RGB")  # drops alpha / palettes
            image.thumbnail((settings.AVATAR_MAX_PIXELS, settings.AVATAR_MAX_PIXELS))
            output = BytesIO()
            image.save(output, format="JPEG", quality=85, optimize=True)
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ValidationError(_("This image could not be processed. Please try another photo.")) from exc

    return ContentFile(output.getvalue(), name="avatar.jpg")
