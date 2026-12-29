from __future__ import annotations

from enum import StrEnum


class JobStatus(StrEnum):
    QUEUED = "QUEUED"
    VALIDATING = "VALIDATING"
    PROMPT_READY = "PROMPT_READY"
    BROWSER_READY = "BROWSER_READY"
    SESSION_VALID = "SESSION_VALID"
    COMPOSER_READY = "COMPOSER_READY"
    PROMPT_SUBMITTED = "PROMPT_SUBMITTED"
    GENERATION_WAITING = "GENERATION_WAITING"
    IMAGE_DETECTED = "IMAGE_DETECTED"
    IMAGE_DOWNLOADING = "IMAGE_DOWNLOADING"
    IMAGE_VALIDATING = "IMAGE_VALIDATING"
    COMPLETED = "COMPLETED"
    SKIPPED = "SKIPPED"
    FAILED = "FAILED"
    FAILED_NEEDS_REVIEW = "FAILED_NEEDS_REVIEW"
    PAUSED = "PAUSED"
    AUTH_REQUIRED = "AUTH_REQUIRED"
    UI_INCOMPATIBLE = "UI_INCOMPATIBLE"


ACTIVE_STATES = {
    JobStatus.VALIDATING, JobStatus.PROMPT_READY, JobStatus.BROWSER_READY,
    JobStatus.SESSION_VALID, JobStatus.COMPOSER_READY, JobStatus.PROMPT_SUBMITTED,
    JobStatus.GENERATION_WAITING, JobStatus.IMAGE_DETECTED,
    JobStatus.IMAGE_DOWNLOADING, JobStatus.IMAGE_VALIDATING,
}
TERMINAL_STATES = {JobStatus.COMPLETED, JobStatus.SKIPPED, JobStatus.FAILED,
                   JobStatus.FAILED_NEEDS_REVIEW, JobStatus.PAUSED, JobStatus.AUTH_REQUIRED, JobStatus.UI_INCOMPATIBLE}

TRANSITIONS: dict[JobStatus, set[JobStatus]] = {
    JobStatus.QUEUED: {JobStatus.VALIDATING, JobStatus.SKIPPED, JobStatus.PAUSED},
    JobStatus.VALIDATING: {JobStatus.PROMPT_READY, JobStatus.FAILED, JobStatus.FAILED_NEEDS_REVIEW, JobStatus.QUEUED},
    JobStatus.PROMPT_READY: {JobStatus.BROWSER_READY, JobStatus.FAILED, JobStatus.FAILED_NEEDS_REVIEW, JobStatus.QUEUED},
    JobStatus.BROWSER_READY: {JobStatus.SESSION_VALID, JobStatus.AUTH_REQUIRED, JobStatus.UI_INCOMPATIBLE, JobStatus.FAILED_NEEDS_REVIEW, JobStatus.QUEUED},
    JobStatus.SESSION_VALID: {JobStatus.COMPOSER_READY, JobStatus.AUTH_REQUIRED, JobStatus.UI_INCOMPATIBLE, JobStatus.FAILED_NEEDS_REVIEW, JobStatus.QUEUED},
    JobStatus.COMPOSER_READY: {JobStatus.PROMPT_SUBMITTED, JobStatus.UI_INCOMPATIBLE, JobStatus.FAILED_NEEDS_REVIEW, JobStatus.QUEUED},
    JobStatus.PROMPT_SUBMITTED: {JobStatus.GENERATION_WAITING, JobStatus.FAILED_NEEDS_REVIEW, JobStatus.QUEUED},
    JobStatus.GENERATION_WAITING: {JobStatus.IMAGE_DETECTED, JobStatus.FAILED, JobStatus.FAILED_NEEDS_REVIEW, JobStatus.QUEUED},
    JobStatus.IMAGE_DETECTED: {JobStatus.IMAGE_DOWNLOADING, JobStatus.FAILED, JobStatus.FAILED_NEEDS_REVIEW, JobStatus.QUEUED},
    JobStatus.IMAGE_DOWNLOADING: {JobStatus.IMAGE_VALIDATING, JobStatus.FAILED, JobStatus.FAILED_NEEDS_REVIEW, JobStatus.QUEUED},
    JobStatus.IMAGE_VALIDATING: {JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.FAILED_NEEDS_REVIEW, JobStatus.QUEUED},
    JobStatus.FAILED: {JobStatus.QUEUED, JobStatus.PAUSED},
    JobStatus.FAILED_NEEDS_REVIEW: {JobStatus.QUEUED, JobStatus.PAUSED},
    JobStatus.AUTH_REQUIRED: {JobStatus.QUEUED, JobStatus.PAUSED},
    JobStatus.UI_INCOMPATIBLE: {JobStatus.QUEUED, JobStatus.PAUSED},
    JobStatus.PAUSED: {JobStatus.QUEUED},
    JobStatus.COMPLETED: set(),
    JobStatus.SKIPPED: set(),
}


def can_transition(old: JobStatus, new: JobStatus) -> bool:
    # Failures and human-intervention states can occur at any active phase.
    if old in ACTIVE_STATES | {JobStatus.QUEUED} and new in {
        JobStatus.FAILED, JobStatus.FAILED_NEEDS_REVIEW, JobStatus.PAUSED, JobStatus.AUTH_REQUIRED, JobStatus.UI_INCOMPATIBLE,
    }:
        return True
    # Re-claimed / retried jobs starting from QUEUED can enter active execution phases
    if old == JobStatus.QUEUED and new in ACTIVE_STATES:
        return True
    return new in TRANSITIONS.get(old, set())
