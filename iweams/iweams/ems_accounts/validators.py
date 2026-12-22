import io
import uuid
import warnings
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.validators import RegexValidator
from PIL import Image, ImageOps

MAX_PIXELS = 40_000_000

phone_validator = RegexValidator(r"^\+?[0-9]{10,15}$", "Enter a phone number with 10 to 15 digits.")
roll_no_validator = RegexValidator(r"^[A-Z0-9]{5,20}$", "Use 5 to 20 letters and numbers, for example ABC20CS001.")


def _check_size(upload):
    root = Path(settings.MEDIA_ROOT)
    used = sum(path.stat().st_size for path in root.rglob("*") if path.is_file()) if root.exists() else 0
    if used + upload.size > settings.UPLOAD_QUOTA_BYTES:
        raise ValidationError("The site's file storage is full. Tell the college office.")
    if upload.size > settings.MAX_UPLOAD_BYTES:
        raise ValidationError("Choose a file smaller than 5 MB.")


def _open_image(upload):
    try:
        upload.seek(0)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            image = Image.open(upload, formats=["JPEG", "PNG", "WEBP"])
            if image.width * image.height > MAX_PIXELS:
                raise ValidationError("Choose a smaller image, up to 40 megapixels.")
            image.load()
        return image
    except ValidationError:
        raise
    except Exception:
        raise ValidationError("This file isn't a readable JPG, PNG or WebP image.") from None


def clean_photo(upload, longest_side):
    """Re-saves an uploaded picture, which drops location data and anything hidden in the file."""
    _check_size(upload)
    image = ImageOps.exif_transpose(_open_image(upload)).convert("RGB")
    image.thumbnail((longest_side, longest_side))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=85)
    return ContentFile(out.getvalue(), name=f"{uuid.uuid4().hex}.jpg")


def clean_certificate(upload):
    """Accepts real PDF, JPG and PNG files only, judged by their contents."""
    _check_size(upload)
    upload.seek(0)
    head = upload.read(5)
    if head == b"%PDF-":
        extension = ".pdf"
    else:
        image = _open_image(upload)
        extension = {"JPEG": ".jpg", "PNG": ".png"}.get(image.format)
        if extension is None:
            raise ValidationError("Upload a PDF, JPG or PNG file.")
    given = Path(upload.name).suffix.lower().replace(".jpeg", ".jpg")
    if given != extension:
        raise ValidationError("The file's name doesn't match its contents. Upload a PDF, JPG or PNG file.")
    upload.seek(0)
    upload.name = f"{uuid.uuid4().hex}{extension}"
    return upload
