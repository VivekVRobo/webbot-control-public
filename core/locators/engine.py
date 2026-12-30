"""
Multi-Tier Self-Healing Locator Engine
Evaluates candidate selectors hierarchically, tracks historical success rates,
persists structural fingerprints to disk, and uses fingerprint matching as self-healing fallback.
"""
from __future__ import annotations

import json
import logging
import time
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path

from playwright.sync_api import Locator, Page

from core.errors import DOM_PROBE_ERRORS, DOM_PROBE_SQLITE_ERRORS, SQLITE_ERRORS
from core.locators.fingerprint import ElementFingerprint, FingerprintMatcher
from core.locators.knowledge_store import KnowledgeStore

log = logging.getLogger("core.locators.engine")

CACHE_DIR = Path(__file__).resolve().parent.parent.parent / "profiles"
CACHE_FILE = CACHE_DIR / "locators_cache.json"
KNOWLEDGE_DB = CACHE_DIR / "knowledge.db"


class SelfHealingLocatorEngine:
    """Enterprise self-healing element finder across web applications."""

    def __init__(self):
        # Cache of selector success statistics: element_key -> {selector: count}
        self._selector_stats: dict[str, dict[str, int]] = {}
        # Cache of structural fingerprints: element_key -> ElementFingerprint
        self._fingerprint_vault: dict[str, ElementFingerprint] = {}
        self._knowledge_store: KnowledgeStore | None = None
        self._knowledge_db_path: Path | None = None
        self._load_cache()

    def _get_knowledge_store(self) -> KnowledgeStore | None:
        """Lazily opens the SQLite KnowledgeStore aligned with current CACHE_DIR."""
        try:
            target = CACHE_DIR / "knowledge.db"
            if self._knowledge_store is None or self._knowledge_db_path != target:
                if self._knowledge_store is not None:
                    try:
                        self._knowledge_store.close()
                    except SQLITE_ERRORS as _exc:
                        log.debug("Ignored error: %r", _exc)
                self._knowledge_store = KnowledgeStore(target)
                self._knowledge_db_path = target
            return self._knowledge_store
        except SQLITE_ERRORS as exc:
            log.debug("KNOWLEDGE_STORE_OPEN_FAILED error=%r", exc)
            return None

    def _load_cache(self) -> None:
        """Loads learned selector stats and fingerprints from persistent disk cache."""
        try:
            if CACHE_FILE.exists():
                data = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
                self._selector_stats = data.get("stats", {})
                raw_fps = data.get("fingerprints", {})
                for k, v in raw_fps.items():
                    try:
                        self._fingerprint_vault[k] = ElementFingerprint(**v)
                    except (TypeError, ValueError, KeyError) as _exc:
                        log.debug("Skipping item after error: %r", _exc)
                        continue
                log.debug("LOCATORS_CACHE_LOADED elements=%d", len(self._fingerprint_vault))
        except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            log.debug("LOCATORS_CACHE_LOAD_FAILED error=%r", exc)

    def _save_cache(self) -> None:
        """Persists learned selector statistics and fingerprints to disk."""
        try:
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            data = {
                "stats": self._selector_stats,
                "fingerprints": {k: asdict(v) for k, v in self._fingerprint_vault.items()},
            }
            CACHE_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except (OSError, TypeError, ValueError) as exc:
            log.debug("LOCATORS_CACHE_SAVE_FAILED error=%r", exc)

    def find(
        self,
        page: Page,
        selectors: Sequence[str],
        timeout_ms: int = 3000,
        element_key: str = "",
    ) -> tuple[Locator | None, str | None]:
        """Iterates through candidate selectors in order of empirical success with self-healing."""
        ordered = list(selectors)
        if element_key and element_key in self._selector_stats:
            stats = self._selector_stats[element_key]
            ordered.sort(key=lambda s: -stats.get(s, 0))
        if element_key:
            try:
                page_url = getattr(page, "url", "")
                if page_url:
                    kb = self._get_knowledge_store()
                    if kb is not None:
                        best = kb.best_binding(page_url, element_key)
                        if best and best.get("selector"):
                            bsel = best["selector"]
                            if bsel in ordered:
                                ordered.remove(bsel)
                                ordered.insert(0, bsel)
                            else:
                                ordered.insert(0, bsel)
            except DOM_PROBE_SQLITE_ERRORS as _exc:
                log.debug("Ignored error: %r", _exc)

        # Pass 1: Check fast visibility for each candidate
        for sel in ordered:
            try:
                loc = page.locator(sel).first
                if loc.is_visible(timeout=min(timeout_ms, 700)):
                    self._on_success(element_key, sel, loc)
                    return loc, sel
            except DOM_PROBE_ERRORS as _exc:
                log.debug("Skipping item after error: %r", _exc)
                continue

        # Pass 2: Check attached DOM presence
        for sel in ordered:
            try:
                loc = page.locator(sel).first
                if loc.count() > 0:
                    self._on_success(element_key, sel, loc)
                    return loc, sel
            except DOM_PROBE_ERRORS as _exc:
                log.debug("Skipping item after error: %r", _exc)
                continue

        # Pass 3: Self-healing fingerprint recovery
        if element_key and element_key in self._fingerprint_vault:
            fp = self._fingerprint_vault[element_key]
            log.info("ATTEMPTING_FINGERPRINT_HEALING element=%s", element_key)
            recovered = FingerprintMatcher.match(page, fp)
            if recovered and recovered.count() > 0:
                log.info("FINGERPRINT_HEALING_SUCCEEDED element=%s", element_key)
                return recovered, f"fingerprint:{fp.signature_hash}"

        # Pass 4: Deep frame piercing
        for sel in ordered:
            try:
                for frame in page.frames:
                    if frame == page.main_frame:
                        continue
                    loc = frame.locator(sel).first
                    if loc.count() > 0 and loc.is_visible():
                        self._on_success(element_key, sel, loc)
                        return loc, f"frame:{sel}"
            except DOM_PROBE_ERRORS as _exc:
                log.debug("Skipping item after error: %r", _exc)
                continue

        # Pass 5: Heuristic semantic intent fallback
        if element_key:
            heuristic = self._heuristic_fallback(page, element_key)
            if heuristic:
                return heuristic, f"heuristic:{element_key}"

        # Pass 6: Proactive Obstacle Remediation
        try:
            from core.durability.autonomous_remediator import AutonomousRemediator
            from core.durability.diagnostic_reasoner import DiagnosticReasoner, FailureReason

            reports = DiagnosticReasoner.diagnose_page_health(page)
            for r in reports:
                if r.reason in (FailureReason.OBSCURED_BY_COOKIE_BANNER, FailureReason.OBSCURED_BY_MODAL, FailureReason.SCROLL_LOCKED):
                    AutonomousRemediator.remediate(page, r)
                    # Re-check ordered candidates after obstacle dismissal
                    for sel in ordered:
                        loc = page.locator(sel).first
                        if loc.count() > 0 and loc.is_visible():
                            self._on_success(element_key, sel, loc)
                            return loc, sel
        except DOM_PROBE_ERRORS as _exc:
            log.debug("Ignored error: %r", _exc)

        return None, None

    def _heuristic_fallback(self, page: Page, element_key: str) -> Locator | None:
        """Fallback to semantic intent heuristics when all specific selectors fail."""
        key_lower = element_key.lower()
        try:
            if "composer" in key_lower or "input" in key_lower or "prompt" in key_lower:
                # Any visible contenteditable, textbox role, or active textarea/input
                for sel in [
                    '[role="textbox"]:visible',
                    '[aria-label*="input" i]:visible',
                    '[aria-label*="prompt" i]:visible',
                    'div[contenteditable="true"]:visible',
                    'textarea:visible',
                    'input[type="text"]:visible',
                    'input:not([type="hidden"]):visible',
                ]:
                    loc = page.locator(sel).first
                    if loc.count() > 0:
                        return loc
            elif "send" in key_lower or "submit" in key_lower:
                # Any submit button or button with send icon/label
                for sel in [
                    'button[type="submit"]:visible',
                    'button[aria-label*="Send" i]:visible',
                    'button:has-text("Send"):visible',
                ]:
                    loc = page.locator(sel).first
                    if loc.count() > 0:
                        return loc
        except DOM_PROBE_ERRORS as _exc:
            log.debug("Ignored error: %r", _exc)
        return None

    def wait(
        self,
        page: Page,
        selectors: Sequence[str],
        timeout_ms: int = 15000,
        element_key: str = "",
    ) -> tuple[Locator, str]:
        """Blocks until at least one candidate appears. Raises TimeoutError on total failure."""
        deadline = time.time() + (timeout_ms / 1000.0)
        while time.time() < deadline:
            loc, sel = self.find(page, selectors, timeout_ms=500, element_key=element_key)
            if loc is not None and sel is not None:
                return loc, sel
            time.sleep(0.25)

        raise TimeoutError(
            f"Self-healing locator failed for '{element_key}' ({len(selectors)} selectors tested) after {timeout_ms}ms"
        )

    def record_winner(self, element_key: str, selector: str, locator: Locator | None = None) -> None:
        """Public method to record an empirically successful selector for an element key."""
        if not element_key or not selector:
            return
        if element_key not in self._selector_stats:
            self._selector_stats[element_key] = {}
        self._selector_stats[element_key][selector] = self._selector_stats[element_key].get(selector, 0) + 1
        if locator and element_key not in self._fingerprint_vault:
            fp = ElementFingerprint.capture(locator)
            if fp:
                self._fingerprint_vault[element_key] = fp
        # Mirror empirical win to SQLite KnowledgeStore when a page URL is available
        try:
            page_url = getattr(getattr(locator, "page", None), "url", "") if locator is not None else ""
            if page_url:
                kb = self._get_knowledge_store()
                if kb is not None:
                    kb.record_outcome(page_url, element_key, selector, success=True, locator=locator)
        except DOM_PROBE_SQLITE_ERRORS as exc:
            log.debug("KNOWLEDGE_MIRROR_FAILED error=%r", exc)
        self._save_cache()

    def _on_success(self, element_key: str, selector: str, locator: Locator) -> None:
        self.record_winner(element_key, selector, locator)


# Global shared instance
locators = SelfHealingLocatorEngine()
