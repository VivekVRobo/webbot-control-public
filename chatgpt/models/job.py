from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .events import JobStatus


@dataclass(frozen=True)
class SourceSnapshot:
    source_type: str
    source_path: Path
    sha256: str
    size_bytes: int
    modified_time: float
    schema_version: str
    discovered_count: int
    normalized_count: int


@dataclass(frozen=True)
class ImageJob:
    job_id: str
    source_type: str
    source_file: str
    source_index: int
    source_record_id: str
    project_id: str | None
    sequence_id: str | None
    sequence_index: int | None
    visual_prompt: str
    negative_prompt: str
    requested_format: str
    requested_aspect_ratio: str
    final_prompt: str
    prompt_hash: str
    status: JobStatus = JobStatus.QUEUED

