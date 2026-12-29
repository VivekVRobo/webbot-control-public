"""
ChatGPT Full-Capability Engine — Captcha & Error Handler

Production-grade handler for Cloudflare challenges, CAPTCHAs,
network errors, rate limits, session expiry, and all error states
that can interrupt automation. Provides automatic recovery where
possible and clear escalation signals where human intervention
is required.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from .selectors import ChatGPTSelectors

log = logging.getLogger(__name__)


class ErrorSeverity(StrEnum):
    """Severity levels for detected errors."""
    INFO = "INFO"               # Non-blocking warning
    RECOVERABLE = "RECOVERABLE" # Automated recovery possible
    DEGRADED = "DEGRADED"       # Partial functionality lost
    BLOCKING = "BLOCKING"       # Cannot proceed without intervention
    FATAL = "FATAL"             # Session completely broken


class ErrorType(StrEnum):
    """Classified error types."""
    NONE = "NONE"
    CLOUDFLARE_CHALLENGE = "CLOUDFLARE_CHALLENGE"
    CAPTCHA_REQUIRED = "CAPTCHA_REQUIRED"
    RATE_LIMITED = "RATE_LIMITED"
    SESSION_EXPIRED = "SESSION_EXPIRED"
    NETWORK_ERROR = "NETWORK_ERROR"
    SERVER_ERROR = "SERVER_ERROR"
    CONTENT_POLICY = "CONTENT_POLICY"
    ACCOUNT_SUSPENDED = "ACCOUNT_SUSPENDED"
    QUOTA_EXCEEDED = "QUOTA_EXCEEDED"
    PAGE_CRASH = "PAGE_CRASH"
    DOM_CORRUPTION = "DOM_CORRUPTION"
    MAINTENANCE = "MAINTENANCE"
    UNKNOWN = "UNKNOWN"


@dataclass
class ErrorReport:
    """Comprehensive error report."""
    error_type: ErrorType
    severity: ErrorSeverity
    message: str
    recoverable: bool
    recovery_action: str           # What the system will do / suggests
    raw_text: str = ""             # Raw error text from the page
    screenshot_path: str = ""      # Path to diagnostic screenshot
    timestamp: float = 0.0
    consecutive_count: int = 1     # How many times this error has occurred in a row


@dataclass
class RecoveryResult:
    """Result of an automatic recovery attempt."""
    success: bool
    action_taken: str
    attempts: int
    error: str = ""
    next_action: str = ""  # What to do if recovery failed


class ErrorHandler:
    """
    Production-grade error and captcha handler for ChatGPT automation.

    Detection:
    - Cloudflare Turnstile challenges
    - reCAPTCHA / hCaptcha
    - Rate limit banners ("You've reached your limit")
    - Session expiry ("Please log in")
    - Network errors ("Something went wrong")
    - Server errors (5xx pages)
    - Content policy violations
    - Account suspension notices
    - Quota exceeded warnings
    - Page crashes / blank screens
    - DOM corruption (missing essential elements)
    - Maintenance mode pages

    Recovery:
    - Auto-refresh for transient network errors
    - Auto-wait for rate limits (with cooldown)
    - Session re-navigation for expired sessions
    - Page restart for DOM corruption
    - Escalation to human for CAPTCHAs and account issues

    Monitoring:
    - Consecutive error counting
    - Error frequency tracking
    - Cooldown period enforcement
    - Health score calculation
    """

    def __init__(self, page: Any, selectors: ChatGPTSelectors):
        self.page = page
        self.selectors = selectors
        self.log = logging.getLogger("chatgpt.engine.error_handler")

        # Error tracking state
        self._consecutive_errors: dict[ErrorType, int] = {}
        self._last_error_time: dict[ErrorType, float] = {}
        self._total_errors: dict[ErrorType, int] = {}
        self._cooldown_until: float = 0.0

    # ═══════════════════════════════════════════════════════════════════════
    # Error Detection
    # ═══════════════════════════════════════════════════════════════════════

    def scan(self) -> ErrorReport:
        """
        Scans the current page state for any error conditions.

        Returns an ErrorReport with type, severity, and recovery guidance.
        This is the primary detection method — call it before any action
        and after any unexpected behavior.
        """
        try:
            # Check for page crash first (most severe)
            if self._is_page_crashed():
                return self._report(ErrorType.PAGE_CRASH, ErrorSeverity.FATAL,
                                    "Page has crashed or been disconnected",
                                    recoverable=True, action="restart_browser")

            page_text = self._safe_page_text()

            # Priority order: most blocking → least blocking

            # 1. Cloudflare challenge
            captcha = self.selectors.captcha_challenge(self.page)
            has_cf_iframe = False
            try:
                has_cf_iframe = bool(self.page.evaluate(
                    "() => Boolean(document.querySelector('iframe[src*=\"challenges.cloudflare.com\"], #challenge-container, .cf-turnstile'))"
                ))
            except Exception as _exc:  # noqa: BLE001
                log.debug("Ignored error: %r", _exc)
            if captcha or has_cf_iframe or "challenges.cloudflare.com" in page_text:
                return self._report(ErrorType.CLOUDFLARE_CHALLENGE, ErrorSeverity.BLOCKING,
                                    "Cloudflare challenge detected — human verification required",
                                    recoverable=False, action="wait_for_human_solve",
                                    raw=page_text[:500])

            # 2. Account suspended / banned
            if any(t in page_text for t in [
                "account has been suspended", "account is suspended",
                "your account has been", "banned", "access denied",
            ]):
                return self._report(ErrorType.ACCOUNT_SUSPENDED, ErrorSeverity.FATAL,
                                    "Account appears to be suspended or banned",
                                    recoverable=False, action="use_different_account")

            # 3. Maintenance mode
            if any(t in page_text for t in [
                "we're currently undergoing maintenance",
                "chatgpt is at capacity", "we're experiencing high demand",
                "temporarily unavailable",
            ]):
                return self._report(ErrorType.MAINTENANCE, ErrorSeverity.BLOCKING,
                                    "ChatGPT is in maintenance mode or at capacity",
                                    recoverable=True, action="wait_and_retry",
                                    raw="Maintenance detected")

            # 4. Session expired / login required
            has_composer = False
            try:
                has_composer = bool(self.page.evaluate(
                    "() => Boolean(document.querySelector('#prompt-textarea, [data-testid=\"prompt-textarea\"], div[contenteditable=\"true\"]'))"
                ))
            except Exception as _exc:  # noqa: BLE001
                log.debug("Ignored error: %r", _exc)
            if any(t in page_text for t in [
                "log in", "sign in", "create an account",
                "welcome to chatgpt", "get started",
            ]) and not has_composer:
                return self._report(ErrorType.SESSION_EXPIRED, ErrorSeverity.BLOCKING,
                                    "ChatGPT session has expired — re-authentication required",
                                    recoverable=True, action="re_authenticate")

            # 5. Rate limit / quota exceeded
            rate_triggers = [
                "you've reached", "rate limit", "too many requests",
                "limit resets in", "usage cap", "you're out of",
                "upgrade your plan", "message cap",
            ]
            if any(t in page_text for t in rate_triggers):
                return self._report(ErrorType.RATE_LIMITED, ErrorSeverity.DEGRADED,
                                    "Rate limit or usage quota reached",
                                    recoverable=True, action="wait_for_cooldown",
                                    raw=self._extract_rate_limit_info(page_text))

            # 6. Content policy
            if any(t in page_text for t in [
                "content policy", "safety policy", "cannot create",
                "unable to generate", "i can't help with that",
            ]):
                return self._report(ErrorType.CONTENT_POLICY, ErrorSeverity.RECOVERABLE,
                                    "Content policy violation detected",
                                    recoverable=True, action="modify_prompt")

            # 7. Network / server errors
            error_banner = self.selectors.error_banner(self.page)
            if error_banner:
                error_text = error_banner.locator.inner_text().strip()[:400]
                if error_text and "new chat\nimages\n" not in error_text.lower():
                    if "network" in error_text.lower() or "connect" in error_text.lower():
                        return self._report(ErrorType.NETWORK_ERROR, ErrorSeverity.RECOVERABLE,
                                            f"Network error: {error_text}",
                                            recoverable=True, action="refresh_page",
                                            raw=error_text)
                    return self._report(ErrorType.SERVER_ERROR, ErrorSeverity.RECOVERABLE,
                                        f"Server error: {error_text}",
                                        recoverable=True, action="refresh_page",
                                        raw=error_text)

            # 8. "Something went wrong" generic error
            if "something went wrong" in page_text:
                return self._report(ErrorType.SERVER_ERROR, ErrorSeverity.RECOVERABLE,
                                    "ChatGPT reported: Something went wrong",
                                    recoverable=True, action="refresh_page")

            # 9. DOM corruption (composer missing when it should be there)
            if "/c/" in self.page.url:  # We're in a conversation
                try:
                    self.selectors.composer(self.page)
                except Exception:  # noqa: BLE001
                    return self._report(ErrorType.DOM_CORRUPTION, ErrorSeverity.RECOVERABLE,
                                        "Prompt composer not found — DOM may be corrupted",
                                        recoverable=True, action="refresh_page")

            # No errors detected
            self._reset_consecutive(None)
            return self._report(ErrorType.NONE, ErrorSeverity.INFO,
                                "No errors detected", recoverable=True, action="none")

        except Exception as exc:  # noqa: BLE001
            self.log.debug("ERROR_SCAN_EXCEPTION error=%r", exc)
            return self._report(ErrorType.UNKNOWN, ErrorSeverity.RECOVERABLE,
                                f"Error scan failed: {exc}",
                                recoverable=True, action="refresh_page")

    # ═══════════════════════════════════════════════════════════════════════
    # Automatic Recovery
    # ═══════════════════════════════════════════════════════════════════════

    def auto_recover(
        self,
        error: ErrorReport,
        max_retries: int = 3,
        on_captcha: Callable[[], None] | None = None,
    ) -> RecoveryResult:
        """
        Attempts automatic recovery from a detected error.

        Args:
            error: The ErrorReport from scan()
            max_retries: Maximum recovery attempts
            on_captcha: Optional callback when CAPTCHA requires human intervention.
                        If None, waits and polls until solved.
        """
        if error.error_type == ErrorType.NONE:
            return RecoveryResult(success=True, action_taken="none", attempts=0)

        self.log.info("AUTO_RECOVER type=%s severity=%s action=%s",
                       error.error_type, error.severity, error.recovery_action)

        for attempt in range(1, max_retries + 1):
            try:
                if error.recovery_action == "refresh_page":
                    result = self._recover_refresh(attempt)
                elif error.recovery_action == "restart_browser":
                    result = self._recover_restart()
                elif error.recovery_action == "wait_for_cooldown":
                    result = self._recover_rate_limit()
                elif error.recovery_action == "re_authenticate":
                    result = self._recover_session()
                elif error.recovery_action == "wait_for_human_solve":
                    result = self._recover_captcha(on_captcha)
                elif error.recovery_action == "modify_prompt":
                    return RecoveryResult(
                        success=False, action_taken="escalate_prompt_modification",
                        attempts=attempt,
                        next_action="Caller should modify the prompt and retry",
                    )
                else:
                    result = self._recover_refresh(attempt)

                if result.success:
                    return result

            except Exception as exc:  # noqa: BLE001
                self.log.warning("RECOVERY_ATTEMPT_FAILED attempt=%d error=%r", attempt, exc)
                time.sleep(2.0 * attempt)

        return RecoveryResult(
            success=False, action_taken=error.recovery_action,
            attempts=max_retries,
            error=f"Recovery exhausted after {max_retries} attempts",
            next_action="Escalate to human operator",
        )

    # ═══════════════════════════════════════════════════════════════════════
    # Health Score
    # ═══════════════════════════════════════════════════════════════════════

    def health_score(self) -> float:
        """
        Returns a health score from 0.0 (broken) to 1.0 (perfect).

        Based on recent error frequency and types.
        """
        error = self.scan()
        if error.error_type == ErrorType.NONE:
            base = 1.0
        elif error.severity == ErrorSeverity.INFO:
            base = 0.95
        elif error.severity == ErrorSeverity.RECOVERABLE:
            base = 0.7
        elif error.severity == ErrorSeverity.DEGRADED:
            base = 0.4
        elif error.severity == ErrorSeverity.BLOCKING:
            base = 0.1
        else:  # FATAL
            base = 0.0

        # Penalize for consecutive errors
        total_consecutive = sum(self._consecutive_errors.values())
        penalty = min(total_consecutive * 0.05, 0.3)

        return max(0.0, base - penalty)

    def is_in_cooldown(self) -> bool:
        """Checks if the handler is in a rate-limit cooldown period."""
        return time.monotonic() < self._cooldown_until

    # ═══════════════════════════════════════════════════════════════════════
    # Internal Recovery Strategies
    # ═══════════════════════════════════════════════════════════════════════

    def _recover_refresh(self, attempt: int) -> RecoveryResult:
        """Refreshes the page to recover from transient errors."""
        try:
            self.page.reload(wait_until="domcontentloaded", timeout=30000)
            time.sleep(3.0)

            # Verify recovery
            error = self.scan()
            if error.error_type == ErrorType.NONE:
                return RecoveryResult(success=True, action_taken="page_refresh", attempts=attempt)

            return RecoveryResult(success=False, action_taken="page_refresh", attempts=attempt,
                                  error=f"Still has error after refresh: {error.error_type}")
        except Exception as exc:  # noqa: BLE001
            return RecoveryResult(success=False, action_taken="page_refresh", attempts=attempt,
                                  error=str(exc))

    def _recover_restart(self) -> RecoveryResult:
        """Full browser restart for crashed pages."""
        try:
            # Navigate to a fresh page
            self.page.goto("https://chatgpt.com/", wait_until="domcontentloaded", timeout=45000)
            time.sleep(5.0)

            error = self.scan()
            success = error.error_type in {ErrorType.NONE, ErrorType.SESSION_EXPIRED}
            return RecoveryResult(
                success=success, action_taken="browser_restart", attempts=1,
                next_action="re_authenticate" if error.error_type == ErrorType.SESSION_EXPIRED else "",
            )
        except Exception as exc:  # noqa: BLE001
            return RecoveryResult(success=False, action_taken="browser_restart", attempts=1,
                                  error=str(exc))

    def _recover_rate_limit(self) -> RecoveryResult:
        """Waits out a rate limit with progressive cooldown."""
        # Extract wait time from the page if possible
        wait_seconds = self._parse_rate_limit_wait()
        if wait_seconds <= 0:
            wait_seconds = 60.0  # Default 1 minute cooldown

        self._cooldown_until = time.monotonic() + wait_seconds
        self.log.info("RATE_LIMIT_COOLDOWN seconds=%.0f", wait_seconds)
        time.sleep(wait_seconds)

        # Refresh after cooldown
        return self._recover_refresh(1)

    def _recover_session(self) -> RecoveryResult:
        """Attempts to recover an expired session."""
        try:
            self.page.goto("https://chatgpt.com/", wait_until="domcontentloaded", timeout=45000)
            time.sleep(5.0)

            error = self.scan()
            if error.error_type == ErrorType.NONE:
                return RecoveryResult(success=True, action_taken="session_refresh", attempts=1)

            return RecoveryResult(
                success=False, action_taken="session_refresh", attempts=1,
                error="Session still expired after navigation",
                next_action="Manual re-login required",
            )
        except Exception as exc:  # noqa: BLE001
            return RecoveryResult(success=False, action_taken="session_refresh", attempts=1,
                                  error=str(exc))

    def _recover_captcha(self, callback: Callable[[], None] | None) -> RecoveryResult:
        """Handles CAPTCHA — waits for human or invokes callback."""
        self.log.warning("CAPTCHA_DETECTED — waiting for resolution")

        if callback:
            callback()

        # Poll until captcha is gone (max 5 minutes)
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline:
            captcha = self.selectors.captcha_challenge(self.page)
            if not captcha:
                time.sleep(2.0)
                error = self.scan()
                if error.error_type != ErrorType.CLOUDFLARE_CHALLENGE:
                    return RecoveryResult(success=True, action_taken="captcha_resolved", attempts=1)

            time.sleep(3.0)

        return RecoveryResult(
            success=False, action_taken="captcha_timeout", attempts=1,
            error="CAPTCHA not resolved within 5 minutes",
            next_action="Human must solve the CAPTCHA in the browser window",
        )

    # ═══════════════════════════════════════════════════════════════════════
    # Internal Helpers
    # ═══════════════════════════════════════════════════════════════════════

    def _is_page_crashed(self) -> bool:
        """Checks if the page has crashed or been disconnected."""
        try:
            return self.page.is_closed()
        except Exception:  # noqa: BLE001
            return True

    def _safe_page_text(self) -> str:
        """Lightweight in-browser V8 text snapshot (avoids page.content() IPC bloat)."""
        try:
            res = self.page.evaluate(
                "() => (document.body ? document.body.innerText : '').slice(0, 12000).toLowerCase()"
            )
            return res if isinstance(res, str) else ""
        except Exception:  # noqa: BLE001
            return ""

    def _safe_page_content(self) -> str:
        """Backwards-compatible alias returning lightweight in-browser text."""
        return self._safe_page_text()

    def _report(self, error_type: ErrorType, severity: ErrorSeverity,
                message: str, recoverable: bool, action: str,
                raw: str = "") -> ErrorReport:
        """Creates an ErrorReport and updates tracking counters."""
        if error_type != ErrorType.NONE:
            self._consecutive_errors[error_type] = self._consecutive_errors.get(error_type, 0) + 1
            self._total_errors[error_type] = self._total_errors.get(error_type, 0) + 1
            self._last_error_time[error_type] = time.monotonic()

        count = self._consecutive_errors.get(error_type, 0)
        return ErrorReport(
            error_type=error_type,
            severity=severity,
            message=message,
            recoverable=recoverable,
            recovery_action=action,
            raw_text=raw,
            timestamp=time.time(),
            consecutive_count=count,
        )

    def _reset_consecutive(self, error_type: ErrorType | None) -> None:
        """Resets consecutive error count."""
        if error_type is None:
            self._consecutive_errors.clear()
        elif error_type in self._consecutive_errors:
            self._consecutive_errors[error_type] = 0

    def _extract_rate_limit_info(self, html: str) -> str:
        """Extracts rate limit details from page HTML."""
        import re
        match = re.search(r"limit resets?\s+in\s+(\d+)\s*(minute|hour|second)", html, re.IGNORECASE)
        if match:
            return f"Limit resets in {match.group(1)} {match.group(2)}(s)"
        return "Rate limit detected"

    def _parse_rate_limit_wait(self) -> float:
        """Parses the rate limit cooldown duration from the page."""
        import re
        try:
            text = self._safe_page_text()
            match = re.search(r"limit resets?\s+in\s+(\d+)\s*(minute|hour|second)", text, re.IGNORECASE)
            if match:
                value = int(match.group(1))
                unit = match.group(2).lower()
                if "hour" in unit:
                    return value * 3600
                if "minute" in unit:
                    return value * 60
                return value
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)
        return -1.0
