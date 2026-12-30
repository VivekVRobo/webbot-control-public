"""Universal 4-tier media acquisition, validation, and perceptual deduplication engine."""
from core.media.acquisition import MediaAcquisitionError, MediaAcquisitionManager, safe_stem
from core.media.dedup import ArtifactDeduplicator, compute_ahash, hamming_distance
from core.media.validator import (
    FORMAT_EXT,
    FORMAT_MIME,
    MediaMetadata,
    MediaValidationError,
    parse_ratio,
    sha256_file,
    validate_media_artifact,
)

__all__ = [
    "FORMAT_EXT",
    "FORMAT_MIME",
    "ArtifactDeduplicator",
    "MediaAcquisitionError",
    "MediaAcquisitionManager",
    "MediaMetadata",
    "MediaValidationError",
    "compute_ahash",
    "hamming_distance",
    "parse_ratio",
    "safe_stem",
    "sha256_file",
    "validate_media_artifact",
]
