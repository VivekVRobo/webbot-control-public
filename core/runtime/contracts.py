"""
DATR Runtime — Core Execution Contracts
Foundational data models for the Durable Autonomous Task Execution Runtime.
Everything else builds on these contracts.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

# ---------------------------------------------------------------------------
# Step State Machine
# ---------------------------------------------------------------------------

class StepState(StrEnum):
    PENDING = "pending"
    READY = "ready"
    RUNNING = "running"
    WAITING = "waiting"
    VERIFYING = "verifying"
    EXTRACTING = "extracting"
    SUCCEEDED = "succeeded"
    FAILED_RETRYABLE = "failed_retryable"
    RETRYING = "retrying"
    FAILED_FATAL = "failed_fatal"
    SKIPPED = "skipped"
    CANCELLED = "cancelled"
    COMPENSATING = "compensating"
    ROLLED_BACK = "rolled_back"
    WAITING_APPROVAL = "waiting_approval"
    PAUSED = "paused"
    PAUSED_AUTH = "paused_auth"
    PAUSED_2FA = "paused_2fa"
    PAUSED_CAPTCHA = "paused_captcha"
    PAUSED_PASSKEY = "paused_passkey"
    PAUSED_CONFIRM = "paused_confirm"


# ---------------------------------------------------------------------------
# Idempotency
# ---------------------------------------------------------------------------

class IdempotencyClass(StrEnum):
    SAFE = "safe"                         # Read-only, search, scrape — always safe to retry
    UNSAFE = "unsafe"                     # Send email, place order — never auto-retry
    VERIFY_BEFORE_RETRY = "verify"        # Create issue — check if it was created before retrying


# ---------------------------------------------------------------------------
# Recovery
# ---------------------------------------------------------------------------

class RecoveryAction(StrEnum):
    RETRY_STEP = "retry_step"
    RETRY_WORKFLOW = "retry_workflow"
    RESUME_CHECKPOINT = "resume_checkpoint"
    RESTART_BROWSER = "restart_browser"
    REAUTHENTICATE = "reauthenticate"
    PAUSE_FOR_2FA = "pause_for_2fa"
    PAUSE_FOR_CAPTCHA = "pause_for_captcha"
    PAUSE_FOR_PASSKEY = "pause_for_passkey"
    PAUSE_FOR_CONFIRM = "pause_for_confirm"
    SWITCH_STRATEGY = "switch_strategy"
    PAUSE_FOR_OPERATOR = "pause_for_operator"
    ROLLBACK = "rollback"
    ABORT_MISSION = "abort_mission"


# ---------------------------------------------------------------------------
# Action
# ---------------------------------------------------------------------------

@dataclass
class Action:
    """Atomic browser or API operation."""
    type: str                     # "click", "type", "navigate", "wait", "extract", "capability"
    target: str                   # Element name, selector, URL, or capability ID
    params: dict[str, Any] = field(default_factory=dict)
    idempotency: str = "safe"     # "safe" | "unsafe" | "verify_before_retry"


# ---------------------------------------------------------------------------
# Completion Policy
# ---------------------------------------------------------------------------

@dataclass
class CompletionCondition:
    """A single condition that determines when an action is considered complete."""
    strategy: str       # "navigation", "element_appear", "element_disappear",
                        # "content_stable", "streaming_done", "network_idle", "custom"
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class CompletionPolicy:
    """Defines when an action is considered complete, using combinators."""
    conditions: list[CompletionCondition] = field(default_factory=list)
    mode: str = "any"            # "any" = first condition met, "all" = all must be met
    timeout_seconds: float = 30
    verify: list[str] = field(default_factory=list)   # Postcondition check names


# ---------------------------------------------------------------------------
# Step Definition
# ---------------------------------------------------------------------------

@dataclass
class StepDefinition:
    """One unit of work with full lifecycle."""
    step_id: str
    action: Action
    preconditions: list[str] = field(default_factory=list)
    completion: CompletionPolicy | None = None
    postconditions: list[str] = field(default_factory=list)
    extract: dict[str, Any] | None = None    # What to extract after completion
    on_failure: str = "retry"                # "retry" | "skip" | "abort" | "compensate"
    max_retries: int = 3


# ---------------------------------------------------------------------------
# Workflow Definition (Step DAG)
# ---------------------------------------------------------------------------

@dataclass
class WorkflowDefinition:
    """A directed graph of steps."""
    workflow_id: str
    name: str
    app_id: str
    steps: list[StepDefinition] = field(default_factory=list)
    edges: list[tuple[str, str, str | None]] = field(default_factory=list)
    variables: dict[str, str] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Mission (Top-Level Goal)
# ---------------------------------------------------------------------------

@dataclass
class Mission:
    """Top-level goal that may contain multiple workflow executions."""
    mission_id: str
    name: str
    workflow: WorkflowDefinition
    inputs: list[dict[str, Any]] = field(default_factory=list)   # For batch: one dict per iteration
    concurrency: int = 1
    failure_budget: int = 5       # Max consecutive failures before abort
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())


# ---------------------------------------------------------------------------
# Step Result
# ---------------------------------------------------------------------------

@dataclass
class StepResult:
    """Result of executing a single step."""
    state: StepState
    error: str | None = None
    artifact: Artifact | None = None
    data: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    duration_seconds: float = 0.0


# ---------------------------------------------------------------------------
# Artifact (Immutable Result with Provenance)
# ---------------------------------------------------------------------------

@dataclass
class Artifact:
    """Immutable result with full provenance chain."""
    artifact_id: str
    mission_id: str
    workflow_id: str
    step_id: str
    attempt_id: str
    source_app: str
    source_url: str
    type: str                     # "text" | "image" | "table" | "screenshot" | "file"
    content: str = ""             # Inline text content (for text type)
    path: str = ""                # File path (for image/file types)
    sha256: str = ""
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    metadata: dict[str, Any] = field(default_factory=dict)

    @staticmethod
    def new_id() -> str:
        return f"art_{uuid.uuid4().hex[:12]}"


# ---------------------------------------------------------------------------
# Event (Immutable Journal Entry)
# ---------------------------------------------------------------------------

@dataclass
class Event:
    """Immutable journal entry for audit trail and replay."""
    event_id: str
    mission_id: str
    workflow_id: str
    step_id: str | None
    event_type: str               # MISSION_CREATED, STEP_STARTED, ARTIFACT_CREATED, etc.
    timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    payload: dict[str, Any] = field(default_factory=dict)

    @staticmethod
    def new_id() -> str:
        return f"evt_{uuid.uuid4().hex[:12]}"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def new_mission_id() -> str:
    return f"msn_{uuid.uuid4().hex[:12]}"

def new_workflow_id() -> str:
    return f"wf_{uuid.uuid4().hex[:12]}"

def new_job_id() -> str:
    return f"job_{uuid.uuid4().hex[:12]}"

def new_worker_id() -> str:
    return f"wkr_{uuid.uuid4().hex[:8]}"

def now_iso() -> str:
    return datetime.now(UTC).isoformat()
