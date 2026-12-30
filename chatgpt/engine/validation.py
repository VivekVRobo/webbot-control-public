"""Backwards-compatible wrapper delegating image validation to core.media.validator."""
from __future__ import annotations

from pathlib import Path

from chatgpt.config import EngineConfig
from chatgpt.models import ArtifactMetadata
from core.media.validator import (
    FORMAT_EXT,
    FORMAT_MIME,
    MediaValidationError,
    parse_ratio,
    sha256_file,
    validate_media_artifact,
)

from .formats import FormatResolver


class ArtifactValidationError(MediaValidationError):
    pass


def validate_prompt(prompt: str) -> None:
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("Prompt is empty")


def validate_artifact(
    path: Path,
    requested_aspect_ratio: str,
    config: EngineConfig,
    acquisition_method: str,
) -> ArtifactMetadata:
    spec = FormatResolver.resolve(aspect_ratio=requested_aspect_ratio)
    effective_tolerance = max(spec.tolerance, config.aspect_ratio_tolerance)
    try:
        meta = validate_media_artifact(
            path,
            min_bytes=config.min_artifact_bytes,
            expected_ratio=spec.ratio_value,
            ratio_label=spec.ratio_str,
            ratio_tolerance=effective_tolerance,
            acquisition_method=acquisition_method,
        )
    except MediaValidationError as exc:
        raise ArtifactValidationError(str(exc)) from exc
    return ArtifactMetadata(
        path=meta.path,
        extension=meta.extension,
        mime_type=meta.mime_type,
        byte_size=meta.byte_size,
        width=meta.width,
        height=meta.height,
        aspect_ratio=meta.aspect_ratio,
        sha256=meta.sha256,
        acquisition_method=meta.acquisition_method,
    )


__all__ = [
    "FORMAT_EXT",
    "FORMAT_MIME",
    "ArtifactValidationError",
    "parse_ratio",
    "sha256_file",
    "validate_artifact",
    "validate_prompt",
]
