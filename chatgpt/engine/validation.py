from __future__ import annotations

import hashlib
import mimetypes
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from chatgpt.config import EngineConfig
from chatgpt.models import ArtifactMetadata


class ArtifactValidationError(ValueError):
    pass


FORMAT_MIME = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}
FORMAT_EXT = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}


def parse_ratio(value: str) -> float:
    try:
        width, height = value.split(":", 1)
        ratio = float(width) / float(height)
    except (ValueError, ZeroDivisionError) as exc:
        raise ArtifactValidationError(f"Invalid aspect ratio {value!r}") from exc
    if ratio <= 0:
        raise ArtifactValidationError(f"Invalid aspect ratio {value!r}")
    return ratio


def validate_prompt(prompt: str) -> None:
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("Prompt is empty")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


from .formats import FormatResolver


def validate_artifact(path: Path, requested_aspect_ratio: str, config: EngineConfig,
                      acquisition_method: str) -> ArtifactMetadata:
    if not path.exists() or not path.is_file():
        raise ArtifactValidationError("Artifact does not exist")
    size = path.stat().st_size
    if size < config.min_artifact_bytes:
        raise ArtifactValidationError(f"Artifact is too small ({size} bytes)")
    try:
        with Image.open(path) as image:
            image.verify()
        with Image.open(path) as image:
            image.load()
            width, height, fmt = image.width, image.height, image.format
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ArtifactValidationError(f"Image decoder rejected artifact: {exc}") from exc
    if fmt not in FORMAT_MIME:
        guessed = mimetypes.guess_type(path.name)[0]
        raise ArtifactValidationError(f"Unexpected image format {fmt or guessed or 'unknown'}")
    actual = width / height
    spec = FormatResolver.resolve(aspect_ratio=requested_aspect_ratio)
    # Use the max of spec tolerance and config tolerance to respect custom overrides
    effective_tolerance = max(spec.tolerance, config.aspect_ratio_tolerance)
    relative_error = abs(actual - spec.ratio_value) / spec.ratio_value
    if relative_error > effective_tolerance:
        raise ArtifactValidationError(
            f"Invalid aspect ratio {width}:{height} (ratio {actual:.3f}); expected {spec.ratio_str} "
            f"({spec.ratio_value:.3f}) within {effective_tolerance * 100:.1f}% tolerance"
        )
    return ArtifactMetadata(path=path, extension=FORMAT_EXT[fmt], mime_type=FORMAT_MIME[fmt], byte_size=size,
                            width=width, height=height, aspect_ratio=actual, sha256=sha256_file(path),
                            acquisition_method=acquisition_method)

