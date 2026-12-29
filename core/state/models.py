"""
DATR State — Job & Lease Models
Persistent data models for job tracking, worker leases, and checkpoints.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from core.runtime.contracts import now_iso


@dataclass
class Job:
    """A single unit of work within a mission (one iteration of a batch)."""
    job_id: str
    mission_id: str
    input_data: dict
    index: int                    # Position in batch (0-based)
    status: str = "pending"       # "pending" | "claimed" | "running" | "completed" | "failed"
    claimed_by: str | None = None         # Worker ID
    lease_until: str | None = None        # ISO timestamp
    heartbeat_at: str | None = None
    attempt_count: int = 0
    last_checkpoint_step: str | None = None
    idempotency_key: str | None = None
    created_at: str = field(default_factory=now_iso)
    completed_at: str | None = None
    error: str | None = None


@dataclass
class WorkerLease:
    """Tracks a worker's claim on a job with heartbeat-based expiry."""
    worker_id: str
    job_id: str
    profile_path: str
    lease_until: str
    heartbeat_at: str
    pid: int = 0


@dataclass
class Checkpoint:
    """Step-level checkpoint for crash recovery."""
    job_id: str
    step_id: str
    state: str
    data: dict = field(default_factory=dict)
    timestamp: str = field(default_factory=now_iso)
