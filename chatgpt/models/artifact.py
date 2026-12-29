from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ArtifactMetadata:
    path: Path
    extension: str
    mime_type: str
    byte_size: int
    width: int
    height: int
    aspect_ratio: float
    sha256: str
    acquisition_method: str

