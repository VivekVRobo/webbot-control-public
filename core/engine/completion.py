"""
DATR Engine — CompletionPolicy Wait Engine
Implements the combinator-based wait system: any/all conditions with verify postconditions.
"""
from __future__ import annotations

import logging
import time
from typing import Any

from playwright.sync_api import Page
from playwright.sync_api import TimeoutError as PWTimeout

from core.errors import DOM_PROBE_ERRORS
from core.runtime.contracts import CompletionCondition, CompletionPolicy

logger = logging.getLogger(__name__)


class CompletionEngine:
    """
    Evaluates CompletionPolicy conditions against a live browser page.
    Supports 'any' (first match wins) and 'all' (every condition must pass) modes.
    """

    def __init__(self, page: Page, *, observe_downloads: bool = True):
        self.page = page
        self._dl_listener_attached = False
        self._download_triggered = False
        self._last_download: Any = None
        if observe_downloads and hasattr(page, "on"):
            try:
                self.attach_download_listener()
            except DOM_PROBE_ERRORS as _exc:
                logger.debug("Ignored error: %r", _exc)

    def attach_download_listener(self) -> None:
        """Attach a Playwright download listener so download_started verifies real downloads."""
        if self._dl_listener_attached or not hasattr(self.page, "on"):
            return
        self._download_triggered = False
        self._last_download = None

        def _on_download(dl: Any) -> None:
            self._download_triggered = True
            self._last_download = dl

        self.page.on("download", _on_download)
        self._dl_listener_attached = True

    def await_completion(self, policy: CompletionPolicy) -> bool:
        """
        Block until the policy is satisfied or timeout.
        Returns True if completed, False if timed out.
        """
        if not policy.conditions:
            return True

        deadline = time.monotonic() + policy.timeout_seconds
        logger.info(
            f"Awaiting completion: mode={policy.mode}, "
            f"conditions={len(policy.conditions)}, timeout={policy.timeout_seconds}s"
        )

        if policy.mode == "any":
            return self._wait_any(policy.conditions, deadline)
        elif policy.mode == "all":
            return self._wait_all(policy.conditions, deadline)
        else:
            logger.warning(f"Unknown mode '{policy.mode}', defaulting to 'any'")
            return self._wait_any(policy.conditions, deadline)

    # ── Mode Implementations ──────────────────────────────────────────

    def _wait_any(self, conditions: list[CompletionCondition], deadline: float) -> bool:
        """Return True as soon as ANY condition is met."""
        while time.monotonic() < deadline:
            for cond in conditions:
                try:
                    if self._check_condition(cond):
                        logger.info(f"Condition met (any): {cond.strategy}")
                        return True
                except DOM_PROBE_ERRORS as e:
                    logger.debug(f"Condition check error ({cond.strategy}): {e}")
            time.sleep(0.5)
        logger.warning("Completion timeout (any mode)")
        return False

    def _wait_all(self, conditions: list[CompletionCondition], deadline: float) -> bool:
        """Return True only when ALL conditions are met."""
        met = set()
        while time.monotonic() < deadline:
            for i, cond in enumerate(conditions):
                if i in met:
                    continue
                try:
                    if self._check_condition(cond):
                        met.add(i)
                        logger.info(f"Condition met ({len(met)}/{len(conditions)}): {cond.strategy}")
                except DOM_PROBE_ERRORS as e:
                    logger.debug(f"Condition check error ({cond.strategy}): {e}")

            if len(met) == len(conditions):
                logger.info("All conditions met")
                return True
            time.sleep(0.5)
        logger.warning(f"Completion timeout (all mode): {len(met)}/{len(conditions)} met")
        return False

    # ── Condition Strategies ──────────────────────────────────────────

    def _check_condition(self, cond: CompletionCondition) -> bool:
        """Dispatch to the appropriate strategy checker."""
        strategy = cond.strategy
        params = cond.params

        if strategy == "navigation":
            return self._check_navigation(params)
        elif strategy == "element_appear":
            return self._check_element_appear(params)
        elif strategy == "element_disappear":
            return self._check_element_disappear(params)
        elif strategy == "content_stable":
            return self._check_content_stable(params)
        elif strategy in ("streaming_done", "streaming_idle"):
            return self._check_streaming_done(params)
        elif strategy == "api_json_received":
            from core.autonomous.network_sniffer import NetworkSniffer
            observer = NetworkSniffer.current(self.page)
            if observer is None or params.get("path", observer.path) != observer.path:
                return False
            # Pump the sync Playwright event loop while the response is in flight.
            self.page.wait_for_timeout(10)
            return bool(observer.records(after=int(params.get("after", 0))))
        elif strategy == "network_idle":
            return self._check_network_idle(params)
        elif strategy == "url_contains":
            return self._check_url_contains(params)
        elif strategy == "url_changed":
            return self._check_url_changed(params)
        elif strategy == "title_contains":
            return self._check_title_contains(params)
        elif strategy == "text_appears":
            return self._check_text_appears(params)
        elif strategy == "download_started":
            return self._check_download_started(params)
        elif strategy == "delay":
            return self._check_delay(params)
        elif strategy == "custom":
            return self._check_custom(params)
        else:
            logger.warning(f"Unknown completion strategy: {strategy}")
            return False

    def _check_navigation(self, params: dict) -> bool:
        """Check if a navigation event occurred (URL changed from before)."""
        expected = params.get("url_before", "")
        if expected and self.page.url != expected:
            return True
        # Also check via load state
        try:
            self.page.wait_for_load_state("domcontentloaded", timeout=500)
            return True
        except PWTimeout:
            return False

    def _check_element_appear(self, params: dict) -> bool:
        """Check if a specific element has appeared on the page."""
        selector = params.get("selector", "")
        if not selector:
            return False
        try:
            return self.page.locator(selector).first.is_visible()
        except DOM_PROBE_ERRORS:
            return False

    def _check_element_disappear(self, params: dict) -> bool:
        """Check if a specific element has disappeared (e.g., loading spinner)."""
        selector = params.get("selector", "")
        if not selector:
            return True
        try:
            count = self.page.locator(selector).count()
            if count == 0:
                return True
            return not self.page.locator(selector).first.is_visible()
        except DOM_PROBE_ERRORS:
            return True  # Element gone = condition met

    def _check_content_stable(self, params: dict) -> bool:
        """
        Check if content has stabilized (no changes for N seconds).
        Used for streaming AI responses.
        """
        selector = params.get("selector", "body")
        stable_seconds = params.get("stable_seconds", 3)

        if not hasattr(self, "_content_stable_state"):
            self._content_stable_state: dict[str, Any] = {}

        try:
            current = self.page.locator(selector).first.inner_text(timeout=2000)
        except DOM_PROBE_ERRORS:
            return False

        key = f"stable_{selector}"
        prev = self._content_stable_state.get(key)
        now = time.monotonic()

        if prev is None or prev["text"] != current:
            self._content_stable_state[key] = {"text": current, "since": now}
            return False

        elapsed = now - prev["since"]
        return elapsed >= stable_seconds

    def _check_streaming_done(self, params: dict) -> bool:
        """
        Combined check for AI streaming: stop button gone AND content stable.
        """
        stop_selector = params.get("stop_selector", "[data-testid='stop-button']")
        content_selector = params.get("content_selector", ".message:last-child")
        stable_seconds = params.get("stable_seconds", 4)

        # Stop button must be gone
        try:
            stops = self.page.locator(stop_selector)
            if stops.count() > 0 and stops.first.is_visible():
                self.reset()
                return False
        except DOM_PROBE_ERRORS as _exc:
            logger.debug("Ignored error: %r", _exc)
            return False

        # Content must be stable
        return self._check_content_stable({
            "selector": content_selector,
            "stable_seconds": stable_seconds,
        })

    def _check_network_idle(self, params: dict) -> bool:
        """Check if network is idle (no pending requests)."""
        try:
            self.page.wait_for_load_state("networkidle", timeout=1000)
            return True
        except PWTimeout:
            try:
                self.page.wait_for_load_state("domcontentloaded", timeout=500)
                return True
            except DOM_PROBE_ERRORS:
                return False
        except DOM_PROBE_ERRORS:
            return False

    def _check_url_contains(self, params: dict) -> bool:
        """Check if the current URL contains a specific substring."""
        substring = params.get("substring", "")
        return substring in self.page.url

    def _check_url_changed(self, params: dict) -> bool:
        """Check if URL changed from a known 'before' value."""
        url_before = params.get("url_before", "")
        return bool(url_before) and self.page.url != url_before

    def _check_title_contains(self, params: dict) -> bool:
        """Check if page title contains a substring."""
        substring = params.get("substring", "")
        return substring.lower() in self.page.title().lower()

    def _check_text_appears(self, params: dict) -> bool:
        """Check if specific text appears anywhere on the page."""
        text = params.get("text", "")
        if not text:
            return False
        try:
            return self.page.locator(f"text={text}").count() > 0
        except DOM_PROBE_ERRORS:
            return False

    def _check_download_started(self, params: dict) -> bool:
        """Check if a real Playwright download event (or explicit test flag) has fired."""
        if not self._dl_listener_attached and hasattr(self.page, "on"):
            try:
                self.attach_download_listener()
            except DOM_PROBE_ERRORS as _exc:
                logger.debug("Ignored error: %r", _exc)
        return bool(self._download_triggered or params.get("_download_triggered", False))

    def _check_delay(self, params: dict) -> bool:
        """Simple time-based delay (always succeeds after N seconds)."""
        seconds = params.get("seconds", 1)
        key = "_delay_start"
        if key not in params:
            params[key] = time.monotonic()
        return (time.monotonic() - params[key]) >= seconds

    def _check_custom(self, params: dict) -> bool:
        """
        Evaluate a custom JavaScript expression on the page.
        The expression must return a truthy/falsy value.
        """
        expression = params.get("expression", "false")
        try:
            result = self.page.evaluate(expression)
            return bool(result)
        except DOM_PROBE_ERRORS as e:
            logger.debug(f"Custom condition error: {e}")
            return False

    def reset(self) -> None:
        """Clear any internal tracking state."""
        if hasattr(self, "_content_stable_state"):
            self._content_stable_state.clear()
