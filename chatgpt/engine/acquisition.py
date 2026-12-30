"""Backwards-compatible wrapper delegating 4-tier image capture to core.media.acquisition."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from chatgpt.config import EngineConfig
from core.media.acquisition import MediaAcquisitionError, MediaAcquisitionManager, safe_stem

from .recovery import DownloadFailure


class AcquisitionManager(MediaAcquisitionManager):
    def __init__(self, config: EngineConfig):
        self.config = config
        super().__init__(
            output_dir=config.output_dir,
            quarantine_dir=config.quarantine_dir,
            min_bytes=config.min_artifact_bytes,
        )

    def acquire(self, page: Any, image_locator: Any, job_id: str, prompt_hash: str) -> tuple[Path, str]:
        try:
            return super().acquire(page, image_locator, job_id, prompt_hash)
        except MediaAcquisitionError as exc:
            raise DownloadFailure(str(exc)) from exc


__all__ = ["AcquisitionManager", "safe_stem"]
