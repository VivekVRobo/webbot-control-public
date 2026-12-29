"""
ChatGPT Automation Engine - Atomic Artifact Lifecycle & Staging Manager
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from chatgpt.config import EngineConfig


def safe_stem(job_id: str, prompt_hash: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_.-]+", "_", job_id) + "__" + prompt_hash[:8]


def resolve_account_folder(job_id: str) -> str:
    """Maps job ID to its output subdirectory."""
    if "/" in job_id:
        return re.sub(r"[^a-zA-Z0-9_-]", "_", job_id.split("/")[0])
    if ":" in job_id:
        return re.sub(r"[^a-zA-Z0-9_-]", "_", job_id.split(":")[0])
    return "general"


@dataclass(frozen=True)
class ArtifactRecord:
    job_id: str
    prompt_hash: str
    source_path: Path
    source_width: int
    source_height: int
    source_ratio: float
    derived_path: Path | None = None
    derived_width: int | None = None
    derived_height: int | None = None
    derived_ratio: float | None = None
    transformation: str = "NATIVE"  # e.g., NATIVE, PAD_BLURRED, SMART_CROP, PAD_GRADIENT
    acquisition_method: str = "DIRECT_ASSET"
    byte_size: int = 0
    sha256: str = ""


class ArtifactStore:
    """
    Manages atomic staging, source vs derived artifact separation, and sidecar metadata.
    Organizes output artifacts into account-specific folders:
      - generated_images/built_for_discipline/
      - generated_images/soft_after_storms/
    Guarantees no partially written artifact is marked successful.
    """

    def __init__(self, config: EngineConfig):
        self.config = config
        self.config.ensure_runtime_dirs()

    def get_job_output_dir(self, job_id: str) -> Path:
        """Returns and creates the account-specific output directory for a job."""
        folder = resolve_account_folder(job_id)
        target = self.config.output_dir / folder
        target.mkdir(parents=True, exist_ok=True)
        return target

    def stage_source_artifact(self, temp_path: Path, job_id: str, prompt_hash: str, extension: str = ".png") -> Path:
        """
        Atomically promotes a temporary acquired image to the immutable source artifact file.
        Format: output_dir / {account} / {stem}__source{ext}
        """
        stem = safe_stem(job_id, prompt_hash)
        target_dir = self.get_job_output_dir(job_id)
        source_target = target_dir / f"{stem}__source{extension}"
        if source_target.exists():
            source_target.unlink()
        temp_path.replace(source_target)
        return source_target

    def quarantine(self, path: Path, reason: str) -> Path:
        """Quarantines invalid or corrupt artifacts to quarantine_dir."""
        safe_reason = re.sub(r"[^a-zA-Z0-9_.-]+", "_", reason.lower())[:40]
        destination = self.config.quarantine_dir / f"{path.stem}__{safe_reason}{path.suffix or '.bin'}"
        index = 1
        while destination.exists():
            destination = self.config.quarantine_dir / f"{path.stem}__{safe_reason}_{index}{path.suffix or '.bin'}"
            index += 1
        path.replace(destination)
        return destination

    def stage_derived_artifact(self, temp_path: Path, job_id: str, prompt_hash: str, extension: str = ".png") -> Path:
        """
        Atomically promotes a transformed/canvas-adapted image to the final derived output file.
        Format: output_dir / {account} / {stem}{ext}
        """
        stem = safe_stem(job_id, prompt_hash)
        target_dir = self.get_job_output_dir(job_id)
        derived_target = target_dir / f"{stem}{extension}"
        if derived_target.exists():
            derived_target.unlink()
        temp_path.replace(derived_target)
        return derived_target

    def write_sidecar_metadata(self, record: ArtifactRecord, extra_meta: dict[str, Any] | None = None) -> Path:
        """Writes companion JSON metadata for 100% forensic traceability."""
        target = record.derived_path if record.derived_path else record.source_path
        sidecar_path = target.with_suffix(".json")

        payload = {
            "job_id": record.job_id,
            "prompt_hash": record.prompt_hash,
            "source_path": str(record.source_path),
            "source_width": record.source_width,
            "source_height": record.source_height,
            "source_ratio": round(record.source_ratio, 4),
            "derived_path": str(record.derived_path) if record.derived_path else str(record.source_path),
            "derived_width": record.derived_width or record.source_width,
            "derived_height": record.derived_height or record.source_height,
            "derived_ratio": round(record.derived_ratio or record.source_ratio, 4),
            "transformation": record.transformation,
            "acquisition_method": record.acquisition_method,
            "byte_size": record.byte_size,
            "sha256": record.sha256,
        }
        if extra_meta:
            payload.update(extra_meta)

        sidecar_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        return sidecar_path

    @staticmethod
    def compute_sha256(path: Path) -> str:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            while chunk := f.read(65536):
                h.update(chunk)
        return h.hexdigest()
