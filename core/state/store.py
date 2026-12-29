"""
DATR State — Abstract StateStore Interface
Defines the persistence contract. SQLite first, Postgres later.
"""
from __future__ import annotations

from abc import ABC, abstractmethod

from core.runtime.contracts import Artifact, Event, Mission, StepState
from core.state.models import Job


class StateStore(ABC):
    """Abstract persistence layer for DATR state."""

    # ── Mission ────────────────────────────────────────────────────────

    @abstractmethod
    def create_mission(self, mission: Mission) -> str:
        """Persist a new mission and return its ID."""
        ...

    @abstractmethod
    def get_mission(self, mission_id: str) -> dict | None:
        """Retrieve mission metadata."""
        ...

    @abstractmethod
    def update_mission_status(self, mission_id: str, status: str) -> None:
        """Update the top-level mission status."""
        ...

    # ── Jobs ───────────────────────────────────────────────────────────

    @abstractmethod
    def create_job(self, mission_id: str, input_data: dict, index: int) -> str:
        """Create a job within a mission and return its ID."""
        ...

    @abstractmethod
    def claim_job(self, worker_id: str, lease_seconds: int = 300, mission_id: str | None = None) -> Job | None:
        """Atomically claim the next pending job with an expiring lease."""
        ...

    @abstractmethod
    def heartbeat(self, job_id: str, worker_id: str) -> bool:
        """Extend the lease on a claimed job. Returns False if lease expired."""
        ...

    @abstractmethod
    def complete_job(self, job_id: str, artifacts: list[Artifact]) -> None:
        """Mark a job as completed with its artifacts."""
        ...

    @abstractmethod
    def fail_job(self, job_id: str, error: str, retryable: bool) -> None:
        """Mark a job as failed."""
        ...

    @abstractmethod
    def get_job(self, job_id: str) -> Job | None:
        """Retrieve a job by ID."""
        ...

    @abstractmethod
    def get_mission_jobs(self, mission_id: str) -> list[Job]:
        """Get all jobs for a mission."""
        ...

    # ── Checkpoints ────────────────────────────────────────────────────

    @abstractmethod
    def checkpoint(self, job_id: str, step_id: str, state: StepState, data: dict) -> None:
        """Save a step-level checkpoint for crash recovery."""
        ...

    @abstractmethod
    def get_checkpoint(self, job_id: str) -> dict | None:
        """Get the latest checkpoint for a job."""
        ...

    # ── Events ─────────────────────────────────────────────────────────

    @abstractmethod
    def emit_event(self, event: Event) -> None:
        """Persist an immutable event to the journal."""
        ...

    @abstractmethod
    def get_events(self, mission_id: str, since: str | None = None) -> list[Event]:
        """Retrieve events for a mission, optionally since a timestamp."""
        ...

    # ── Recovery ───────────────────────────────────────────────────────

    @abstractmethod
    def recover_expired_leases(self, max_age_seconds: int = 600) -> list[Job]:
        """Find jobs whose lease expired (worker died) and make them reclaimable."""
        ...
