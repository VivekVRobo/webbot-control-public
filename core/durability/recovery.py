"""
DATR Durability — Recovery Engine
Classifies failures and decides recovery actions.
"""
from __future__ import annotations

import logging
import re
from collections.abc import Callable
from typing import Any

from core.runtime.context import ExecutionContext
from core.runtime.contracts import (
    IdempotencyClass,
    RecoveryAction,
    StepDefinition,
)

logger = logging.getLogger(__name__)

_AUTH_RE = re.compile(
    r"\b(?:401|403|unauthorized|forbidden|login\s+required|sign[\s-]?in\s+required|session\s+expired|not\s+authenticated|reauthenticate)\b",
    re.IGNORECASE,
)
_TWO_FA_RE = re.compile(r"\b(?:2fa|two[\s-]?factor|mfa|verification\s+code|enter\s+otp|passkey)\b", re.IGNORECASE)
_CAPTCHA_RE = re.compile(r"\b(?:captcha|recaptcha|hcaptcha|turnstile|cloudflare\s+challenge|verify\s+you\s+are\s+human)\b", re.IGNORECASE)
_TIMEOUT_RE = re.compile(r"\b(?:timeout|timed\s+out|target\s+closed|browser\s+closed|context\s+destroyed)\b", re.IGNORECASE)
_NETWORK_RE = re.compile(r"\b(?:network|connection\s+reset|dns|ssl|eof|econnrefused|err_connection)\b", re.IGNORECASE)


# ---------------------------------------------------------------------------
# Idempotency Classification Map
# ---------------------------------------------------------------------------

IDEMPOTENCY_MAP: dict[str, IdempotencyClass] = {
    # Always safe to retry
    "click": IdempotencyClass.SAFE,
    "type": IdempotencyClass.SAFE,
    "navigate": IdempotencyClass.SAFE,
    "wait": IdempotencyClass.SAFE,
    "scrape": IdempotencyClass.SAFE,
    "screenshot": IdempotencyClass.SAFE,
    "evaluate": IdempotencyClass.SAFE,
    "select": IdempotencyClass.SAFE,

    # Capabilities — varies by app
    "chatgpt.send": IdempotencyClass.SAFE,           # Duplicate prompt is harmless
    "claude.send": IdempotencyClass.SAFE,
    "gemini.send": IdempotencyClass.SAFE,
    "wikipedia.search": IdempotencyClass.SAFE,
    "google.search": IdempotencyClass.SAFE,

    # Never auto-retry — side effects
    "gmail.send": IdempotencyClass.UNSAFE,
    "slack.send": IdempotencyClass.UNSAFE,
    "discord.send": IdempotencyClass.UNSAFE,
    "stripe.charge": IdempotencyClass.UNSAFE,
    "paypal.send": IdempotencyClass.UNSAFE,
    "twitter.post": IdempotencyClass.UNSAFE,

    # Check before retry
    "github.create_issue": IdempotencyClass.VERIFY_BEFORE_RETRY,
    "jira.create_issue": IdempotencyClass.VERIFY_BEFORE_RETRY,
    "notion.create_page": IdempotencyClass.VERIFY_BEFORE_RETRY,
    "trello.create_card": IdempotencyClass.VERIFY_BEFORE_RETRY,
    "asana.create_task": IdempotencyClass.VERIFY_BEFORE_RETRY,
}


class RecoveryEngine:
    """
    Classifies failures and decides recovery actions based on:
    - Error type (auth, timeout, DOM, network)
    - Action idempotency class
    - Attempt count vs. max retries
    """

    def decide(
        self,
        error: Exception | str,
        step: StepDefinition,
        ctx: ExecutionContext,
        *,
        verify_predicate: Callable[[], bool] | None = None,
    ) -> RecoveryAction:
        """Classify the failure using word-boundary/structured rules and decide the recovery path."""
        error_str = str(error)

        # CAPTCHA / bot challenge -> clean human handoff (never bypass)
        if _CAPTCHA_RE.search(error_str):
            logger.info("Recovery: pause for CAPTCHA (human handoff)")
            return RecoveryAction.PAUSE_FOR_CAPTCHA

        # 2FA / MFA / passkey -> clean human handoff
        if _TWO_FA_RE.search(error_str):
            logger.info("Recovery: pause for 2FA (human handoff)")
            return RecoveryAction.PAUSE_FOR_2FA

        # Auth failures -> reauthenticate (strict word-boundary matching avoids 'author' / '1403')
        if _AUTH_RE.search(error_str):
            logger.info("Recovery: reauthenticate (auth failure matched)")
            return RecoveryAction.REAUTHENTICATE

        # Timeout / browser crash -> restart browser
        if _TIMEOUT_RE.search(error_str):
            logger.info("Recovery: restart browser (timeout/crash detected)")
            return RecoveryAction.RESTART_BROWSER

        # Network errors -> retry step
        if _NETWORK_RE.search(error_str):
            if ctx.attempt_count < step.max_retries:
                return RecoveryAction.RETRY_STEP
            return RecoveryAction.ABORT_MISSION

        # Check idempotency
        action_key = step.action.target if step.action.type == "capability" else step.action.type
        idempotency = IDEMPOTENCY_MAP.get(action_key, IdempotencyClass.SAFE)

        if idempotency == IdempotencyClass.UNSAFE:
            logger.warning(f"Recovery: pause for operator (unsafe action: {action_key})")
            return RecoveryAction.PAUSE_FOR_CONFIRM

        if idempotency == IdempotencyClass.VERIFY_BEFORE_RETRY:
            logger.info(f"Recovery: verify before retry ({action_key})")
            if verify_predicate is not None:
                try:
                    if verify_predicate():
                        logger.info(f"Recovery: side-effect verified present for {action_key}; skipping duplicate retry")
                        return RecoveryAction.RESUME_CHECKPOINT
                except Exception as exc:  # noqa: BLE001
                    logger.debug("VERIFY_PREDICATE_FAILED error=%r", exc)
            return RecoveryAction.PAUSE_FOR_OPERATOR

        # Safe actions — retry if budget allows
        if ctx.attempt_count < step.max_retries:
            return RecoveryAction.RETRY_STEP

        # Exhausted retries
        return RecoveryAction.ABORT_MISSION

    @staticmethod
    def remediate_page_obstacles(page: Any, error: Exception | str | None = None, target: str = "") -> bool:
        """Autonomously diagnoses why a step failed on page and executes healing remediation."""
        if not page:
            return False
        try:
            from core.durability.autonomous_remediator import AutonomousRemediator
            from core.durability.diagnostic_reasoner import DiagnosticReasoner

            report = DiagnosticReasoner.diagnose_action_failure(page, target, error=error)
            return AutonomousRemediator.remediate(page, report, target)
        except Exception as exc:  # noqa: BLE001
            logger.debug("PAGE_OBSTACLE_REMEDIATION_FAILED error=%r", exc)
            return False

    @staticmethod
    def get_idempotency(action_key: str) -> IdempotencyClass:
        """Get the idempotency class for an action."""
        return IDEMPOTENCY_MAP.get(action_key, IdempotencyClass.SAFE)
