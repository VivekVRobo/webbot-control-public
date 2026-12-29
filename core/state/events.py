"""
DATR State — Event Journal
Immutable event log for audit trail, replay, and debugging.
"""
from __future__ import annotations

import logging
from typing import Any

from core.runtime.contracts import Event, now_iso

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Event Types
# ---------------------------------------------------------------------------

class EventTypes:
    """All possible event types emitted by the DATR runtime."""
    # Mission
    MISSION_CREATED = "MISSION_CREATED"
    MISSION_STARTED = "MISSION_STARTED"
    MISSION_COMPLETED = "MISSION_COMPLETED"
    MISSION_ABORTED = "MISSION_ABORTED"

    # Workflow
    WORKFLOW_STARTED = "WORKFLOW_STARTED"
    WORKFLOW_COMPLETED = "WORKFLOW_COMPLETED"
    WORKFLOW_FAILED = "WORKFLOW_FAILED"

    # Job
    JOB_CREATED = "JOB_CREATED"
    JOB_CLAIMED = "JOB_CLAIMED"
    JOB_HEARTBEAT = "JOB_HEARTBEAT"
    JOB_COMPLETED = "JOB_COMPLETED"
    JOB_FAILED = "JOB_FAILED"

    # Step
    STEP_STARTED = "STEP_STARTED"
    STEP_COMPLETED = "STEP_COMPLETED"
    STEP_FAILED = "STEP_FAILED"
    STEP_RETRYING = "STEP_RETRYING"
    STEP_SKIPPED = "STEP_SKIPPED"
    STEP_COMPENSATING = "STEP_COMPENSATING"

    # Action
    ACTION_EXECUTED = "ACTION_EXECUTED"
    WAIT_STARTED = "WAIT_STARTED"
    WAIT_COMPLETED = "WAIT_COMPLETED"
    WAIT_TIMEOUT = "WAIT_TIMEOUT"

    # Artifact
    ARTIFACT_CREATED = "ARTIFACT_CREATED"
    ARTIFACT_VERIFIED = "ARTIFACT_VERIFIED"

    # Worker
    WORKER_LEASE_ACQUIRED = "WORKER_LEASE_ACQUIRED"
    WORKER_LEASE_RENEWED = "WORKER_LEASE_RENEWED"
    WORKER_LEASE_EXPIRED = "WORKER_LEASE_EXPIRED"

    # Recovery
    RECOVERY_TRIGGERED = "RECOVERY_TRIGGERED"


def create_event(
    mission_id: str,
    workflow_id: str,
    event_type: str,
    step_id: str | None = None,
    payload: dict[str, Any] | None = None,
) -> Event:
    """Factory function to create a new immutable event."""
    return Event(
        event_id=Event.new_id(),
        mission_id=mission_id,
        workflow_id=workflow_id,
        step_id=step_id,
        event_type=event_type,
        timestamp=now_iso(),
        payload=payload or {},
    )
