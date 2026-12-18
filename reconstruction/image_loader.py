"""Validated local image loading: format, size, corruption, EXIF orientation, duplicates."""

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass, field

from PIL import Image, ImageOps, UnidentifiedImageError

from .contracts import ACCEPTED_FORMATS, DEFAULT_MAX_PIXELS, DEFAULT_MAX_UPLOAD_BYTES


class ImageRejected(ValueError):
    """Raised when an uploaded file cannot be used. The message is safe to show to the operator."""


@dataclass
class LoadedImage:
    image: Image.Image  # RGB, EXIF orientation already applied
    sha256: str
    source_format: str
    original_size: tuple[int, int]  # (width, height) as stored in the file
    orientation_corrected: bool
    warnings: list[str] = field(default_factory=list)

    @property
    def size(self) -> tuple[int, int]:
        return self.image.size


def load_image(
    data: bytes,
    *,
    filename: str = "upload",
    max_bytes: int = DEFAULT_MAX_UPLOAD_BYTES,
    max_pixels: int = DEFAULT_MAX_PIXELS,
) -> LoadedImage:
    """Validate and decode one JPEG or PNG. Raises ImageRejected with a clear reason."""
    if not data:
        raise ImageRejected(f"{filename}: the file is empty.")
    if len(data) > max_bytes:
        raise ImageRejected(f"{filename}: {len(data) / 1e6:.1f} MB exceeds the {max_bytes / 1e6:.0f} MB limit.")

    digest = hashlib.sha256(data).hexdigest()

    try:
        probe = Image.open(io.BytesIO(data))
        fmt = probe.format
    except (UnidentifiedImageError, OSError) as exc:
        raise ImageRejected(f"{filename}: not a readable image ({exc.__class__.__name__}).") from exc

    if fmt not in ACCEPTED_FORMATS:
        raise ImageRejected(f"{filename}: format {fmt or 'unknown'} is not supported. Use JPG or PNG.")

    width, height = probe.size
    if width <= 0 or height <= 0:
        raise ImageRejected(f"{filename}: image has no pixels.")
    if width * height > max_pixels:
        raise ImageRejected(f"{filename}: {width}x{height} exceeds the {max_pixels} pixel limit.")

    try:
        # verify() detects truncated or corrupted streams; it must be followed by a fresh decode.
        probe.verify()
        image = Image.open(io.BytesIO(data))
        image.load()
    except (OSError, SyntaxError, ValueError) as exc:
        raise ImageRejected(f"{filename}: the image is corrupted or truncated.") from exc

    warnings: list[str] = []
    exif_orientation = image.getexif().get(0x0112, 1)
    oriented = ImageOps.exif_transpose(image)
    orientation_corrected = exif_orientation not in (None, 1)
    if orientation_corrected:
        warnings.append(f"EXIF orientation {exif_orientation} applied.")

    rgb = oriented.convert("RGB")
    if rgb.size != oriented.size:  # pragma: no cover - defensive
        warnings.append("Colour conversion changed the image size.")

    if min(rgb.size) < 64:
        warnings.append("Image is very small; depth detail will be limited.")

    return LoadedImage(
        image=rgb,
        sha256=digest,
        source_format=fmt,
        original_size=(width, height),
        orientation_corrected=orientation_corrected,
        warnings=warnings,
    )


class DuplicateTracker:
    """Flags an upload whose bytes match an earlier one in the same session."""

    def __init__(self) -> None:
        self._seen: dict[str, str] = {}

    def check(self, sha256: str, filename: str) -> str | None:
        """Returns the earlier filename if this content was already uploaded, else None."""
        if sha256 in self._seen:
            return self._seen[sha256]
        self._seen[sha256] = filename
        return None
