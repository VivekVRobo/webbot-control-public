"""Universal image artifact integrity, format, aspect-ratio, and SHA-256 validation."""
from __future__ import annotations

import hashlib
import math
import mimetypes
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, UnidentifiedImageError


class MediaValidationError(ValueError):
    """Raised when a downloaded or captured media artifact fails integrity checks."""


FORMAT_MIME: dict[str, str] = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}
FORMAT_EXT: dict[str, str] = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}


@dataclass
class MediaMetadata:
    path: Path
    extension: str
    mime_type: str
    byte_size: int
    width: int
    height: int
    aspect_ratio: float
    sha256: str
    acquisition_method: str


def parse_ratio(value: str) -> float:
    try:
        width, height = value.split(":", 1)
        ratio = float(width) / float(height)
    except (ValueError, ZeroDivisionError) as exc:
        raise MediaValidationError(f"Invalid aspect ratio {value!r}") from exc
    if not math.isfinite(ratio) or ratio <= 0 or float(width) <= 0:
        raise MediaValidationError(f"Invalid aspect ratio {value!r}")
    return ratio


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_media_artifact(
    path: Path,
    *,
    min_bytes: int = 1024,
    expected_ratio: float | None = None,
    ratio_label: str = "",
    ratio_tolerance: float = 0.08,
    acquisition_method: str = "DIRECT_ASSET",
) -> MediaMetadata:
    """Validate existence, byte floor, image decode, MIME/format, and optional aspect ratio."""
    if not path.exists() or not path.is_file():
        raise MediaValidationError("Artifact does not exist")
    size = path.stat().st_size
    if size < min_bytes:
        raise MediaValidationError(f"Artifact is too small ({size} bytes)")
    try:
        with Image.open(path) as image:
            image.verify()
        with Image.open(path) as image:
            image.load()
            width, height, fmt = image.width, image.height, image.format
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise MediaValidationError(f"Image decoder rejected artifact: {exc}") from exc
    if fmt not in FORMAT_MIME:
        guessed = mimetypes.guess_type(path.name)[0]
        raise MediaValidationError(f"Unexpected image format {fmt or guessed or 'unknown'}")
    actual = width / height
    if expected_ratio is not None:
        relative_error = abs(actual - expected_ratio) / expected_ratio
        if relative_error > ratio_tolerance:
            label = ratio_label or f"{expected_ratio:.3f}"
            raise MediaValidationError(
                f"Invalid aspect ratio {width}:{height} (ratio {actual:.3f}); expected {label} "
                f"({expected_ratio:.3f}) within {ratio_tolerance * 100:.1f}% tolerance"
            )
    return MediaMetadata(
        path=path,
        extension=FORMAT_EXT[fmt],
        mime_type=FORMAT_MIME[fmt],
        byte_size=size,
        width=width,
        height=height,
        aspect_ratio=actual,
        sha256=sha256_file(path),
        acquisition_method=acquisition_method,
    )
