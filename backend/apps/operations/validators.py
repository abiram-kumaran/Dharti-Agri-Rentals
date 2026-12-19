"""Operations validators: proof photo verification (Pillow, JPEG/PNG, ≤ 5 MB)."""

from __future__ import annotations

import uuid
from io import BytesIO

from apps.common.errors import ValidationFailed
from PIL import Image, UnidentifiedImageError

MAX_PHOTO_BYTES = 5 * 1024 * 1024
ALLOWED_FORMATS = {"JPEG": ".jpg", "PNG": ".png"}


def validate_photo(uploaded, field: str = "finish_photo") -> tuple[bytes, str]:
    """Verify an uploaded proof photo and return ``(bytes, random_filename)``.

    Rejects missing/oversized/non-image files; Pillow's ``verify()`` + a full decode check
    catches renamed text files and truncated images (docs/05 validation rules).
    """
    if uploaded is None:
        raise ValidationFailed(fields={field: ["A photo is required."]})
    size = getattr(uploaded, "size", None)
    if size is not None and size > MAX_PHOTO_BYTES:
        raise ValidationFailed(fields={field: ["Photo must be 5 MB or smaller."]})
    try:
        uploaded.seek(0)
        data = uploaded.read()
    except Exception as exc:  # noqa: BLE001 - turn any upload read failure into field error
        raise ValidationFailed(fields={field: ["Could not read the uploaded photo."]}) from exc
    if not data:
        raise ValidationFailed(fields={field: ["A photo is required."]})
    if len(data) > MAX_PHOTO_BYTES:
        raise ValidationFailed(fields={field: ["Photo must be 5 MB or smaller."]})
    fmt = None
    try:
        with Image.open(BytesIO(data)) as image:
            fmt = image.format
            image.verify()
        with Image.open(BytesIO(data)) as image:
            image.load()
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError):
        raise ValidationFailed(fields={field: ["Upload a valid JPEG or PNG image."]}) from None
    if fmt not in ALLOWED_FORMATS:
        raise ValidationFailed(fields={field: ["Photo must be JPEG or PNG."]})
    ext = ALLOWED_FORMATS[fmt]
    return data, f"{uuid.uuid4().hex}{ext}"


def validate_reason_min10(value: str | None, field: str = "reason") -> str:
    cleaned = (value or "").strip()
    if len(cleaned) < 10:
        raise ValidationFailed(fields={field: ["Reason must be at least 10 characters."]})
    return cleaned
