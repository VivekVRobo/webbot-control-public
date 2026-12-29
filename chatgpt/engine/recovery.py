"""
Instagram Posts AI Studio - Centralized Recovery Manager & Failure Policy Engine
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from enum import StrEnum

from .circuit_breaker import CircuitBreaker


class EngineFailure(RuntimeError):
    code = "UNKNOWN_ERROR"
    retryable = True


class AuthenticationRequired(EngineFailure):
    code = "AUTH_REQUIRED"
    retryable = False


class UiIncompatible(EngineFailure):
    code = "UI_INCOMPATIBLE"
    retryable = False


class InvalidInput(EngineFailure):
    code = "INVALID_INPUT"
    retryable = False


class RateLimitExceeded(EngineFailure):
    code = "RATE_LIMITED"
    retryable = True


class GenerationTimeout(EngineFailure):
    code = "GENERATION_TIMEOUT"


class DownloadFailure(EngineFailure):
    code = "DOWNLOAD_FAILED"


class RecoveryAction(StrEnum):
    RECOVER_EXISTING_RESULT = "RECOVER_EXISTING_RESULT"
    RETRY_CURRENT_ACTION = "RETRY_CURRENT_ACTION"
    RELOAD_PAGE = "RELOAD_PAGE"
    NEW_PAGE = "NEW_PAGE"
    NEW_CONTEXT = "NEW_CONTEXT"
    NEW_BROWSER = "NEW_BROWSER"
    RESTART_WORKER = "RESTART_WORKER"
    REQUEUE_JOB = "REQUEUE_JOB"
    FAILED_NEEDS_REVIEW = "FAILED_NEEDS_REVIEW"


@dataclass
class FailureBudget:
    consecutive_auth: int = 0
    consecutive_ui: int = 0
    consecutive_generation: int = 0

    def success(self) -> None:
        self.consecutive_auth = self.consecutive_ui = self.consecutive_generation = 0

    def record(self, code: str) -> bool:
        if code == "AUTH_REQUIRED": self.consecutive_auth += 1
        else: self.consecutive_auth = 0
        if code in {"UI_INCOMPATIBLE", "SELECTOR_NOT_FOUND"}: self.consecutive_ui += 1
        else: self.consecutive_ui = 0
        if code in {"GENERATION_TIMEOUT", "DOWNLOAD_FAILED", "TIMEOUT"}: self.consecutive_generation += 1
        else: self.consecutive_generation = 0
        return self.consecutive_auth >= 3 or self.consecutive_ui >= 5 or self.consecutive_generation >= 10


@dataclass
class RetryBudgets:
    generation_attempts: int = 3
    submission_attempts: int = 3
    dom_recovery_attempts: int = 3
    image_acquisition_attempts: int = 3
    browser_recovery_attempts: int = 1
    healing_attempts: int = 2
    canvas_adaptation_attempts: int = 2


from .classifier import GenerationOutcome, ResultClassifier


def classify(exc: Exception) -> tuple[str, bool]:
    if isinstance(exc, EngineFailure):
        return exc.code, exc.retryable
    outcome = ResultClassifier.classify_exception(exc)
    if outcome == GenerationOutcome.TIMEOUT:
        return "TIMEOUT", True
    if outcome == GenerationOutcome.BROWSER_ERROR:
        return "BROWSER_ERROR", True
    if outcome == GenerationOutcome.NETWORK_ERROR:
        return "NETWORK_ERROR", True
    if outcome == GenerationOutcome.INVALID_IMAGE:
        return "INVALID_IMAGE", True
    return "UNKNOWN_ERROR", True


def retry_delay(attempt_count: int, base_seconds: float = 5.0, max_seconds: float = 60.0) -> float:
    """Calculates exponential backoff with random jitter."""
    delay = min(base_seconds * (2 ** max(attempt_count - 1, 0)), max_seconds)
    return delay * random.uniform(0.8, 1.2)


class RecoveryManager:
    """
    Centralized Recovery Manager. Enforces strict recovery order and per-job budgets.
    """

    def __init__(self, budgets: RetryBudgets | None = None):
        self.budgets = budgets or RetryBudgets()
        self.circuit_breaker = CircuitBreaker()

    def determine_action(self, failure_code: str, current_attempts: dict[str, int]) -> RecoveryAction:
        """Determines next recovery action based on failure type and remaining budgets."""
        if not self.circuit_breaker.allow_execution():
            return RecoveryAction.FAILED_NEEDS_REVIEW

        # Authentication / Non-retryable
        if failure_code in {"AUTH_REQUIRED", "INVALID_INPUT"}:
            return RecoveryAction.FAILED_NEEDS_REVIEW

        # Rate limits
        if failure_code == "RATE_LIMITED":
            return RecoveryAction.REQUEUE_JOB

        # DOM / Selector failures
        if failure_code in {"DOM_DETACHMENT", "COMPOSER_TIMEOUT", "SUBMISSION_NOT_CONFIRMED"}:
            if current_attempts.get("submission", 0) < self.budgets.submission_attempts:
                return RecoveryAction.RETRY_CURRENT_ACTION
            if current_attempts.get("dom", 0) < self.budgets.dom_recovery_attempts:
                return RecoveryAction.RELOAD_PAGE
            return RecoveryAction.NEW_PAGE

        # Image generation timeouts
        if failure_code in {"GENERATION_TIMEOUT", "SHIMMER_ACTIVE"}:
            if current_attempts.get("generation", 0) < self.budgets.generation_attempts:
                return RecoveryAction.RECOVER_EXISTING_RESULT
            return RecoveryAction.REQUEUE_JOB

        # Browser crashes
        if failure_code in {"BROWSER_CONTEXT_CLOSED", "BROWSER_ERROR"}:
            if current_attempts.get("browser", 0) < self.budgets.browser_recovery_attempts:
                return RecoveryAction.NEW_CONTEXT
            return RecoveryAction.RESTART_WORKER

        # Requeue fallback
        if current_attempts.get("total", 0) < self.budgets.generation_attempts:
            return RecoveryAction.REQUEUE_JOB

        return RecoveryAction.FAILED_NEEDS_REVIEW
