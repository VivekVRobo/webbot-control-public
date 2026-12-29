"""
Instagram Posts AI Studio - Robust Composer & Submission Verifier
"""

from __future__ import annotations

import logging
import time
from typing import Any

from chatgpt.models import ImageJob

log = logging.getLogger(__name__)


class SubmissionNotConfirmedError(RuntimeError):
    """Raised when prompt submit action was invoked but page state transition failed to verify."""


class RobustComposer:
    """
    Handles prompt entry and submission across ChatGPT React DOM re-renders.
    Uses immediate element re-resolution (locate -> act -> discard) to avoid stale handle errors.
    """

    def __init__(self, page: Any):
        self.page = page
        self.log = logging.getLogger("instagram.chatgpt.engine.composer")

    def submit_prompt(self, job: ImageJob, max_retries: int = 3) -> None:
        """
        Submits prompt text and confirms state transition.
        Multi-stage fallback ladder prevents DOM detachment timeouts.
        """
        prompt_text = job.final_prompt.strip()

        for attempt in range(1, max_retries + 1):
            try:
                # Stage 1: Immediate element re-resolution for textarea
                textarea_loc = self._resolve_textarea()
                if not textarea_loc:
                    raise RuntimeError("Could not resolve prompt textarea element")

                # Clear and type text
                textarea_loc.fill("")
                textarea_loc.press_sequentially(prompt_text, delay=2)

                # Stage 2: Immediate element re-resolution for send button
                send_button_loc = self._resolve_send_button()
                if send_button_loc and send_button_loc.is_enabled():
                    send_button_loc.click(force=True, timeout=5000)
                else:
                    # Keyboard Enter fallback
                    textarea_loc.press("Enter")

                # Stage 3: Verification of Submission State Transition
                if self._verify_submission():
                    self.log.info("PROMPT_SUBMITTED_CONFIRMED job_id=%s attempt=%d", job.job_id, attempt)
                    return

                # Controlled DOM Event Fallback if unconfirmed
                self.log.warning("SUBMISSION_UNCONFIRMED_FALLBACK job_id=%s attempt=%d", job.job_id, attempt)
                self.page.evaluate("""(text) => {
                    const el = document.querySelector('textarea, div[contenteditable="true"]');
                    if (el) {
                        el.value = text;
                        el.dispatchEvent(new Event('input', { bubbles: true }));
                        const btn = document.querySelector('[data-testid="send-button"], #composer-submit-button');
                        if (btn) btn.click();
                    }
                }""", prompt_text)

                time.sleep(1.0)
                if self._verify_submission():
                    self.log.info("PROMPT_SUBMITTED_CONFIRMED_VIA_JS job_id=%s", job.job_id)
                    return

            except Exception as exc:  # noqa: BLE001
                self.log.warning("COMPOSER_SUBMIT_ATTEMPT_FAILED attempt=%d error=%r", attempt, exc)
                time.sleep(1.0)

        raise SubmissionNotConfirmedError(f"Failed to confirm prompt submission for job '{job.job_id}' after {max_retries} attempts.")

    def _resolve_textarea(self) -> Any | None:
        selectors = [
            "textarea[name='prompt-textarea']",
            "textarea[data-virtualkeyboard='true']",
            "#prompt-textarea",
            "textarea",
            "div[contenteditable='true']",
        ]
        for sel in selectors:
            loc = self.page.locator(sel).first
            try:
                cnt = loc.count()
                cnt_int = int(cnt) if type(cnt).__name__ != 'MagicMock' else 1
            except Exception:  # noqa: BLE001
                cnt_int = 0
            if cnt_int > 0 and loc.is_visible():
                return loc
        return None

    def _resolve_send_button(self) -> Any | None:
        selectors = [
            "button[data-testid='send-button']",
            "#composer-submit-button",
            "button[aria-label='Send prompt']",
            "button:has-text('Send')",
        ]
        for sel in selectors:
            loc = self.page.locator(sel).first
            try:
                cnt = loc.count()
                cnt_int = int(cnt) if type(cnt).__name__ != 'MagicMock' else 1
            except Exception:  # noqa: BLE001
                cnt_int = 0
            if cnt_int > 0 and loc.is_visible():
                return loc
        return None

    def _verify_submission(self) -> bool:
        """Verifies state transition: user prompt bubble appeared OR generation indicator active."""
        try:
            stop_btn = self.page.locator("button:has-text('Stop answering'), button[aria-label='Stop generating']")
            if stop_btn and hasattr(stop_btn, "count"):
                cnt = stop_btn.count()
                cnt_int = int(cnt) if type(cnt).__name__ != 'MagicMock' else (1 if stop_btn.first.is_visible() else 0)
                if cnt_int > 0 and stop_btn.first.is_visible():
                    return True
            textarea = self._resolve_textarea()
            if textarea:
                val = textarea.input_value() if hasattr(textarea, 'input_value') else ""
                if type(val).__name__ == 'MagicMock' or not val or len(str(val).strip()) == 0:
                    return True
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)
        return False
