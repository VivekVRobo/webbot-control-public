"""
Instagram Posts AI Studio - Rolling Window Circuit Breaker
"""

from __future__ import annotations

import time
from enum import StrEnum


class CircuitState(StrEnum):
    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"


class CircuitBreaker:
    """
    Prevents retry storms when ChatGPT UI or external service is down.
    Transitions: CLOSED -> OPEN (on threshold breaches) -> HALF_OPEN (after cooldown) -> CLOSED (on probe success).
    """

    def __init__(self, failure_threshold: int = 5, cooldown_seconds: float = 60.0):
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self.state = CircuitState.CLOSED
        self.consecutive_failures = 0
        self.last_failure_time = 0.0

    def record_success(self) -> None:
        """Resets consecutive failure count and closes circuit."""
        self.consecutive_failures = 0
        self.state = CircuitState.CLOSED

    def record_failure(self) -> None:
        """Increments failure count and trips circuit if threshold exceeded."""
        self.consecutive_failures += 1
        self.last_failure_time = time.monotonic()

        if self.consecutive_failures >= self.failure_threshold:
            self.state = CircuitState.OPEN

    def allow_execution(self) -> bool:
        """Checks if calls are allowed through the circuit breaker."""
        if self.state == CircuitState.CLOSED:
            return True

        if self.state == CircuitState.OPEN:
            if time.monotonic() - self.last_failure_time >= self.cooldown_seconds:
                self.state = CircuitState.HALF_OPEN
                return True
            return False

        # HALF_OPEN: allow a probe call
        return True
