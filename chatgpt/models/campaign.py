"""
Instagram Posts AI Studio — Tier 3 Campaign & Orchestration Models

Shared dataclasses and enums for campaigns, priorities, dependencies,
publishing, and storage classification. Kept in models/ so engine/tier3/
and jobs.py can import without circular dependencies.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum

# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------

class CampaignStatus(StrEnum):
    PLANNED    = "PLANNED"
    ACTIVE     = "ACTIVE"
    PAUSED     = "PAUSED"
    COMPLETED  = "COMPLETED"
    ARCHIVED   = "ARCHIVED"


class JobPriority(StrEnum):
    CRITICAL = "CRITICAL"
    HIGH     = "HIGH"
    NORMAL   = "NORMAL"
    LOW      = "LOW"

    @property
    def sort_key(self) -> int:
        """Lower = higher priority."""
        return {"CRITICAL": 0, "HIGH": 1, "NORMAL": 2, "LOW": 3}[self.value]


class DependencyState(StrEnum):
    PENDING   = "PENDING"    # Dependency not yet satisfied
    SATISFIED = "SATISFIED"  # Dependency completed
    BLOCKED   = "BLOCKED"    # Dependency failed / circular


class StorageClass(StrEnum):
    FINAL      = "FINAL"       # Published/approved — keep forever
    SOURCE     = "SOURCE"      # Raw generated source — keep forever
    DIAGNOSTIC = "DIAGNOSTIC"  # Screenshots, HTML — 30 days
    FAILED     = "FAILED"      # Quarantined artifacts — 14 days
    AUDIT      = "AUDIT"       # Event logs, fingerprints — 90 days
    TEMPORARY  = "TEMPORARY"   # In-flight temp files — 1 day


class PublishStatus(StrEnum):
    PENDING   = "PENDING"
    UPLOADING = "UPLOADING"
    PUBLISHED = "PUBLISHED"
    FAILED    = "FAILED"


# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------

@dataclass
class Campaign:
    campaign_id: str
    name: str
    deity: str
    theme: str
    formats: list[str]           # e.g. ["4:5", "9:16"]
    quality_min_score: float     # Tier 2 quality gate threshold (0.0 = off)
    destinations: list[str]      # e.g. ["local"]
    status: CampaignStatus
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row) -> Campaign:
        return cls(
            campaign_id=row["campaign_id"],
            name=row["name"],
            deity=row["deity"],
            theme=row["theme"] or "",
            formats=json.loads(row["formats_json"] or '["4:5"]'),
            quality_min_score=float(row["quality_min_score"] or 0.0),
            destinations=json.loads(row["destinations_json"] or '["local"]'),
            status=CampaignStatus(row["status"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )


@dataclass
class CampaignJob:
    """Link record between a Campaign and an ImageJob with priority metadata."""
    campaign_id: str
    job_id: str
    priority: JobPriority = JobPriority.NORMAL
    depends_on_job_id: str | None = None


@dataclass
class ScheduleEntry:
    schedule_id: str
    campaign_id: str
    schedule_type: str          # 'ONCE' | 'RECURRING'
    run_at_utc: str | None      # For ONCE
    cron_expr: str | None       # For RECURRING
    window_hours: int | None
    last_triggered: str | None
    trigger_count: int
    active: bool
    created_at: str


@dataclass
class BatchStatus:
    campaign_id: str
    is_paused: bool
    total: int
    by_status: dict[str, int]   # status → count
    by_priority: dict[str, int] # priority → count


@dataclass
class PublishRecord:
    job_id: str
    campaign_id: str | None
    artifact_path: str
    destination: str
    status: PublishStatus
    output_path: str | None = None
    error_message: str | None = None
    attempt: int = 1
    published_at: str | None = None
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())


@dataclass
class ResourceSnapshot:
    run_id: str | None
    active_workers: int
    queue_depth: int
    retry_load: int
    completed_last_min: int
    memory_mb: float | None
    snapshot_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def is_within_limits(self, max_workers: int, max_queue: int, max_retry: int) -> bool:
        if self.active_workers >= max_workers:
            return False
        if self.queue_depth >= max_queue:
            return False
        return self.retry_load < max_retry
