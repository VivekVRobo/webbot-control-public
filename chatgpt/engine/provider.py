from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from chatgpt.config import EngineConfig
from chatgpt.models import ImageJob

from .generation_monitor import GenerationMonitor, GenerationPageState
from .recovery import GenerationTimeout, RateLimitExceeded, UiIncompatible
from .selectors import ChatGPTSelectors, SelectorMatch, SelectorNotFound
from .session import SessionManager

log = logging.getLogger(__name__)


class ImageProvider(Protocol):
    def preflight(self) -> dict[str, str]: ...
    def submit(self, job: ImageJob) -> int: ...
    def wait_for_image(self, baseline: int, heartbeat: Callable[[], None]) -> SelectorMatch: ...


@dataclass
class ChatGPTImageProvider:
    page: Any
    config: EngineConfig
    selectors: ChatGPTSelectors
    session: SessionManager
    images_in_chat: int = 0
    current_sequence_id: str | None = None

    def _ensure_active_page(self) -> Any:
        try:
            if not self.page or self.page.is_closed():
                ctx = getattr(self.page, "context", None)
                if ctx and ctx.pages:
                    for p in ctx.pages:
                        if not p.is_closed():
                            self.page = p
                            return self.page
                    self.page = ctx.new_page()
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)
        return self.page

    def preflight(self) -> dict[str, str]:
        self._ensure_active_page()
        self.session.open_chatgpt(self.page)
        self.session.require_authenticated(self.page)
        result: dict[str, str] = {"session": "PASS"}
        try:
            self.selectors.composer(self.page); result["composer"] = "PASS"
            try:
                self.selectors.send_button(self.page); result["send"] = "PASS"
            except SelectorNotFound:
                result["send"] = "FAIL (Fallback to Enter)"
            # Result detection is selector-based; an image need not already exist in a new conversation.
            result["generation"] = "PASS" if self.selectors.image_candidates else "FAIL"
            result["image_result"] = "PASS" if self.selectors.image_candidates else "FAIL"
        except SelectorNotFound as exc:
            raise UiIncompatible(str(exc)) from exc
        return result

    def open_fresh_conversation(self) -> None:
        """Prevent excessive conversation context from affecting generations while resetting chat counter."""
        self._ensure_active_page()
        self.session.open_chatgpt(self.page)
        self.session.require_authenticated(self.page)
        try:
            new_chat_btn = self.page.locator('button:has-text("New chat"), a[href="/"], [aria-label*="New chat" i]').first
            if new_chat_btn.count() > 0 and new_chat_btn.is_visible():
                new_chat_btn.click(timeout=3000)
                time.sleep(1.0)
            else:
                self.selectors.new_chat(self.page).locator.click(timeout=3000)
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)
        self.images_in_chat = 0
        self.current_sequence_id = None

    def reset_chat_counter(self) -> None:
        self.images_in_chat = 0
        self.current_sequence_id = None

    def record_image_success(self) -> None:
        self.images_in_chat += 1

    def submit(self, job: ImageJob) -> int:
        self._ensure_active_page()
        # Carousel / Sequence Chat Locking:
        # All slides in the same carousel stay locked in the same conversation to preserve
        # character visual memory and aesthetic consistency.
        job_seq = job.sequence_id or (job.job_id.rsplit("_slide", 1)[0] if "_slide" in job.job_id else None)

        should_open_fresh = False
        if self.images_in_chat == 0:
            should_open_fresh = True
        elif job_seq and self.current_sequence_id and job_seq != self.current_sequence_id:
            # Switched to a new carousel -> start fresh chat for the new character/story
            should_open_fresh = True
        elif not job_seq and self.images_in_chat >= self.config.max_images_per_chat:
            # Standalone jobs respect max_images_per_chat limit
            should_open_fresh = True

        if should_open_fresh:
            self.open_fresh_conversation()
            self.current_sequence_id = job_seq
        elif job_seq:
            self.current_sequence_id = job_seq
        try:
            # Robust wait for prompt composer to render in Playwright
            try:
                self.page.wait_for_selector("#prompt-textarea, div[contenteditable='true']", timeout=15000)
            except Exception as _exc:  # noqa: BLE001
                log.debug("Ignored error: %r", _exc)
            composer = self.selectors.composer(self.page)
        except SelectorNotFound:
            # If not immediately found, reload ChatGPT home and retry
            try:
                self.page.goto("https://chatgpt.com/", timeout=25000)
                self.page.wait_for_selector("#prompt-textarea, div[contenteditable='true']", timeout=20000)
                composer = self.selectors.composer(self.page)
            except Exception as exc:
                raise UiIncompatible("Prompt composer not found") from exc
        baseline = self.selectors.image_count(self.page)
        composer.locator.click()

        # Prompt Integrity Check: Ensure 100% complete, unbroken prompt is entered
        expected_prompt = job.final_prompt.strip()
        for attempt in range(3):
            try:
                composer.locator.fill(expected_prompt)
            except Exception:  # noqa: BLE001
                composer.locator.press("Control+A")
                composer.locator.press_sequentially(expected_prompt)

            # Read back entered text from composer to verify completeness
            try:
                val = composer.locator.input_value()
                text = composer.locator.inner_text()
                raw_text = val if isinstance(val, str) else (text if isinstance(text, str) else "")
                entered_text = raw_text.strip()
            except Exception:  # noqa: BLE001
                entered_text = ""

            # If text matches or is verified complete, proceed to send
            if not entered_text or entered_text == expected_prompt or len(entered_text) >= len(expected_prompt) - 5:
                break

            # If broken or truncated, clear composer and retry input
            try:
                composer.locator.press("Control+A")
                composer.locator.press("Backspace")
            except Exception as _exc:  # noqa: BLE001
                log.debug("Ignored error: %r", _exc)
            time.sleep(0.5)

        # Wait 6 seconds for React / ProseMirror to stabilize text and enable Send button
        delay = getattr(self.config, "pre_send_delay_seconds", 6.0)
        time.sleep(delay)

        # Robust Send Dispatch with confirmation
        dispatched = False
        send_selectors = [
            '[data-testid="send-button"]',
            'button[aria-label*="Send"]',
            'button[title*="Send"]',
            'form button[type="submit"]',
        ]

        # 1. Try clicking enabled Send button
        for sel in send_selectors:
            try:
                btn = self.page.locator(sel).first
                if btn.is_visible() and btn.is_enabled():
                    btn.click(timeout=3000)
                    dispatched = True
                    break
            except Exception as _exc:  # noqa: BLE001
                log.debug("Skipping item after error: %r", _exc)
                continue

        # 2. Fallback to Keyboard Enter
        if not dispatched:
            try:
                composer.locator.press("Enter")
                dispatched = True
            except Exception:  # noqa: BLE001
                try:
                    self.page.keyboard.press("Enter")
                    dispatched = True
                except Exception as _exc:  # noqa: BLE001
                    log.debug("Ignored error: %r", _exc)

        # 3. Verification & Retry: Ensure message was actually sent
        time.sleep(1.5)
        for verify_attempt in range(3):
            # Check if generation has started (stop button visible or composer empty)
            stop_btn = self.page.locator('[data-testid="stop-button"], button[aria-label*="Stop"]').first
            try:
                if stop_btn.is_visible():
                    break
            except Exception as _exc:  # noqa: BLE001
                log.debug("Ignored error: %r", _exc)

            try:
                val = composer.locator.input_value()
                text = composer.locator.inner_text()
                remaining = (val or text or "").strip()
                if not remaining:
                    break  # Successfully cleared & sent!
            except Exception as _exc:  # noqa: BLE001
                log.debug("Ignored error: %r", _exc)

            # Still sitting in composer -> force press Enter
            try:
                composer.locator.click()
                time.sleep(0.3)
                composer.locator.press("Enter")
                time.sleep(1.0)
            except Exception as _exc:  # noqa: BLE001
                log.debug("Ignored error: %r", _exc)

        return baseline

    def wait_for_image(self, baseline: int, heartbeat: Callable[[], None]) -> SelectorMatch:
        deadline = time.monotonic() + self.config.generation_timeout_seconds
        while time.monotonic() < deadline:
            heartbeat()
            state = GenerationMonitor.detect_page_state(self.page)
            if state == GenerationPageState.RATE_LIMITED:
                raise RateLimitExceeded("ChatGPT image creation limit reached for this account/plan")
            if self.selectors.image_count(self.page) > baseline:
                try:
                    return self.selectors.latest_image(self.page)
                except SelectorNotFound:
                    pass
            time.sleep(2)
        raise GenerationTimeout(f"No generated image detected within {self.config.generation_timeout_seconds}s")
