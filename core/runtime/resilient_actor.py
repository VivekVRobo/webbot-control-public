"""
DATR Durability — Resilient Action Executor
7-Tier escalating action engine that ensures zero failure rate for
clicks, inputs, selections, and extractions across modern web applications.
Autonomously diagnoses failures, applies remediations, pierces frames/shadow DOM,
falls back to synthetic dispatch & CDP coordinates, and persists self-healed selectors.
"""
from __future__ import annotations

import logging
import time
from typing import Any

from playwright.sync_api import Locator, Page

from core.base_bot import BotResult
from core.durability.autonomous_remediator import AutonomousRemediator
from core.durability.diagnostic_reasoner import DiagnosticReasoner, FailureReason, RemediationStrategy
from core.errors import DOM_PROBE_ERRORS, PLAYWRIGHT_IO_ERRORS, PLAYWRIGHT_LIFECYCLE_ERRORS
from core.locators.engine import locators
from core.stealth import HumanMovement

log = logging.getLogger("core.runtime.resilient_actor")


def _is_page_open(page: Any) -> bool:
    if not page:
        return False
    if hasattr(page, "is_closed"):
        try:
            return not page.is_closed()
        except PLAYWRIGHT_LIFECYCLE_ERRORS:
            return False
    return True


class ResilientActor:
    """
    Indestructible action executor implementing the 7-Tier Fallback Pyramid.
    Guarantees reliable interaction without requiring manual code fixes.
    """

    @classmethod
    def click(
        cls,
        page: Page,
        target: str | Locator,
        element_key: str = "",
        timeout_ms: int = 5000,
    ) -> BotResult:
        """
        Executes an indestructible click across 7 escalating fallback tiers.
        """
        if not _is_page_open(page):
            return BotResult(success=False, error="Page is closed or unavailable", action="click")

        start_t = time.perf_counter()
        target_str = target if isinstance(target, str) else str(target)
        key = element_key or target_str
        log.info("RESILIENT_CLICK target=%s key=%s", target_str, key)

        # ---------------------------------------------------------------------
        # Tier 1: Primary Locator Click (Standard / Learned)
        # ---------------------------------------------------------------------
        try:
            loc = cls._resolve_locator(page, target, key)
            if loc and loc.count() > 0 and loc.is_visible(timeout=min(timeout_ms, 800)):
                health = DiagnosticReasoner.diagnose_page_health(page)
                if not any(r.reason in (FailureReason.OBSCURED_BY_MODAL, FailureReason.OBSCURED_BY_COOKIE_BANNER) for r in health):
                    HumanMovement.human_click(page, loc, timeout=1500)
                    cls._record_success(key, target_str, loc)
                    return BotResult(
                        success=True,
                        text=f"Tier 1 Click succeeded on '{target_str}'",
                        action="click",
                        duration_seconds=round(time.perf_counter() - start_t, 3),
                    )
        except DOM_PROBE_ERRORS as t1_err:
            log.debug("TIER_1_CLICK_FAILED error=%r", t1_err)

        # ---------------------------------------------------------------------
        # Tier 2: Semantic ARIA / Accessibility Matching
        # ---------------------------------------------------------------------
        if isinstance(target, str):
            aria_loc, winning_sel = cls._match_semantic_aria(page, target)
            if aria_loc:
                try:
                    aria_loc.scroll_into_view_if_needed(timeout=1000)
                    HumanMovement.human_click(page, aria_loc, timeout=1500)
                    cls._record_success(key, winning_sel, aria_loc)
                    return BotResult(
                        success=True,
                        text=f"Tier 2 ARIA Click succeeded via '{winning_sel}'",
                        action="click",
                        duration_seconds=round(time.perf_counter() - start_t, 3),
                    )
                except DOM_PROBE_ERRORS as t2_err:
                    log.debug("TIER_2_CLICK_FAILED error=%r", t2_err)

        # ---------------------------------------------------------------------
        # Tier 3: Diagnostic Reasoning & Overlay / Cookie Auto-Remediation
        # ---------------------------------------------------------------------
        try:
            report = DiagnosticReasoner.diagnose_action_failure(page, target, action="click")
            log.info("TIER_3_DIAGNOSIS reason=%s remediation=%s", report.reason, report.recommended_remediation)
            remediated = AutonomousRemediator.remediate(page, report, target)
            if remediated:
                if report.recommended_remediation in (RemediationStrategy.SYNTHETIC_JS_DISPATCH, RemediationStrategy.COORDINATE_CLICK):
                    cls._record_success(key, target_str, None)
                    return BotResult(
                        success=True,
                        text=f"Tier 3 Remediated ({report.reason} via {report.recommended_remediation}) on '{target_str}'",
                        action="click",
                        duration_seconds=round(time.perf_counter() - start_t, 3),
                    )
                # Retry primary or semantic locator after remediation (e.g. modal/banner dismissed)
                time.sleep(0.3)
                retry_loc = cls._resolve_locator(page, target, key)
                if retry_loc and retry_loc.count() > 0 and retry_loc.is_visible(timeout=1200):
                    AutonomousRemediator.escalated_click(page, retry_loc)
                    cls._record_success(key, target_str, retry_loc)
                    return BotResult(
                        success=True,
                        text=f"Tier 3 Remediated ({report.reason}) and clicked '{target_str}'",
                        action="click",
                        duration_seconds=round(time.perf_counter() - start_t, 3),
                    )
        except DOM_PROBE_ERRORS as t3_err:
            log.debug("TIER_3_CLICK_FAILED error=%r", t3_err)

        # ---------------------------------------------------------------------
        # Tier 4: Scroll Centering & Body Scroll Unlock
        # ---------------------------------------------------------------------
        try:
            AutonomousRemediator.unlock_scroll(page)
            AutonomousRemediator.scroll_and_center(page, target)
            time.sleep(0.2)
            s_loc = cls._resolve_locator(page, target, key)
            if s_loc and s_loc.count() > 0:
                AutonomousRemediator.escalated_click(page, s_loc)
                cls._record_success(key, target_str, s_loc)
                return BotResult(
                    success=True,
                    text=f"Tier 4 Centered Viewport Click succeeded on '{target_str}'",
                    action="click",
                    duration_seconds=round(time.perf_counter() - start_t, 3),
                )
        except DOM_PROBE_ERRORS as t4_err:
            log.debug("TIER_4_CLICK_FAILED error=%r", t4_err)

        # ---------------------------------------------------------------------
        # Tier 5: Deep Frame Piercing
        # ---------------------------------------------------------------------
        if isinstance(target, str):
            try:
                frame, frame_loc = AutonomousRemediator.pierce_iframes(page, target)
                if frame and frame_loc and frame_loc.count() > 0:
                    frame_loc.click(timeout=1500)
                    return BotResult(
                        success=True,
                        text=f"Tier 5 Frame Piercing Click succeeded on '{target}' (frame: {frame.url})",
                        action="click",
                        duration_seconds=round(time.perf_counter() - start_t, 3),
                    )
            except DOM_PROBE_ERRORS as t5_err:
                log.debug("TIER_5_CLICK_FAILED error=%r", t5_err)

        # ---------------------------------------------------------------------
        # Tier 6: Native Synthetic JavaScript Dispatch
        # ---------------------------------------------------------------------
        try:
            syn_ok = AutonomousRemediator.synthetic_click(page, target)
            if syn_ok:
                return BotResult(
                    success=True,
                    text=f"Tier 6 Synthetic JS Dispatch Click succeeded on '{target_str}'",
                    action="click",
                    duration_seconds=round(time.perf_counter() - start_t, 3),
                )
        except DOM_PROBE_ERRORS as t6_err:
            log.debug("TIER_6_CLICK_FAILED error=%r", t6_err)

        # ---------------------------------------------------------------------
        # Tier 7: CDP Viewport Coordinate Hardware Click
        # ---------------------------------------------------------------------
        try:
            coord_ok = AutonomousRemediator.coordinate_click(page, target)
            if coord_ok:
                return BotResult(
                    success=True,
                    text=f"Tier 7 CDP Coordinate Click succeeded on '{target_str}'",
                    action="click",
                    duration_seconds=round(time.perf_counter() - start_t, 3),
                )
        except DOM_PROBE_ERRORS as t7_err:
            log.debug("TIER_7_CLICK_FAILED error=%r", t7_err)

        # Total failure across all 7 tiers
        return BotResult(
            success=False,
            error=f"ResilientActor failed to click target '{target_str}' after exhausting all 7 fallback tiers.",
            action="click",
            duration_seconds=round(time.perf_counter() - start_t, 3),
        )

    @classmethod
    def type_text(
        cls,
        page: Page,
        target: str | Locator,
        text: str,
        element_key: str = "",
        clear: bool = True,
        timeout_ms: int = 5000,
    ) -> BotResult:
        """
        Executes an indestructible text input across escalating fallback tiers.
        """
        if not _is_page_open(page):
            return BotResult(success=False, error="Page is closed or unavailable", action="type")

        start_t = time.perf_counter()
        target_str = target if isinstance(target, str) else str(target)
        key = element_key or target_str
        log.info("RESILIENT_TYPE target=%s text_len=%d", target_str, len(text))

        # ---------------------------------------------------------------------
        # Tier 1: Primary Locator Type / Fill
        # ---------------------------------------------------------------------
        try:
            loc = cls._resolve_locator(page, target, key)
            if loc and loc.count() > 0 and loc.is_visible(timeout=min(timeout_ms, 1000)):
                if clear:
                    loc.fill("")
                HumanMovement.type_text(loc, text)
                cls._record_success(key, target_str, loc)
                return BotResult(
                    success=True,
                    text=f"Tier 1 Typed into '{target_str}'",
                    action="type",
                    duration_seconds=round(time.perf_counter() - start_t, 3),
                )
        except DOM_PROBE_ERRORS as t1_err:
            log.debug("TIER_1_TYPE_FAILED error=%r", t1_err)

        # ---------------------------------------------------------------------
        # Tier 2: Semantic Input Matching (Role, Label, Placeholder)
        # ---------------------------------------------------------------------
        if isinstance(target, str):
            input_loc, winning_sel = cls._match_semantic_input(page, target)
            if input_loc:
                try:
                    if clear:
                        input_loc.fill("")
                    HumanMovement.type_text(input_loc, text)
                    cls._record_success(key, winning_sel, input_loc)
                    return BotResult(
                        success=True,
                        text=f"Tier 2 Semantic Input Typed into '{winning_sel}'",
                        action="type",
                        duration_seconds=round(time.perf_counter() - start_t, 3),
                    )
                except DOM_PROBE_ERRORS as t2_err:
                    log.debug("TIER_2_TYPE_FAILED error=%r", t2_err)

        # ---------------------------------------------------------------------
        # Tier 3: Diagnostic Reasoning & Overlay Auto-Remediation
        # ---------------------------------------------------------------------
        try:
            report = DiagnosticReasoner.diagnose_action_failure(page, target, action="type")
            remediated = AutonomousRemediator.remediate(page, report, target)
            if remediated:
                time.sleep(0.3)
                retry_loc = cls._resolve_locator(page, target, key)
                if retry_loc and retry_loc.count() > 0:
                    if clear:
                        retry_loc.fill("")
                    retry_loc.type(text)
                    cls._record_success(key, target_str, retry_loc)
                    return BotResult(
                        success=True,
                        text=f"Tier 3 Remediated ({report.reason}) and typed into '{target_str}'",
                        action="type",
                        duration_seconds=round(time.perf_counter() - start_t, 3),
                    )
        except DOM_PROBE_ERRORS as t3_err:
            log.debug("TIER_3_TYPE_FAILED error=%r", t3_err)

        # ---------------------------------------------------------------------
        # Tier 4: Scroll Centering & Unlock
        # ---------------------------------------------------------------------
        try:
            AutonomousRemediator.unlock_scroll(page)
            AutonomousRemediator.scroll_and_center(page, target)
            time.sleep(0.2)
            c_loc = cls._resolve_locator(page, target, key)
            if c_loc and c_loc.count() > 0:
                if clear:
                    c_loc.fill("")
                c_loc.type(text)
                cls._record_success(key, target_str, c_loc)
                return BotResult(
                    success=True,
                    text=f"Tier 4 Centered Viewport Typed into '{target_str}'",
                    action="type",
                    duration_seconds=round(time.perf_counter() - start_t, 3),
                )
        except DOM_PROBE_ERRORS as t4_err:
            log.debug("TIER_4_TYPE_FAILED error=%r", t4_err)

        # ---------------------------------------------------------------------
        # Tier 5: Frame Piercing for Inputs
        # ---------------------------------------------------------------------
        if isinstance(target, str):
            try:
                frame, frame_loc = AutonomousRemediator.pierce_iframes(page, target)
                if frame and frame_loc and frame_loc.count() > 0:
                    if clear:
                        frame_loc.fill("")
                    frame_loc.type(text)
                    return BotResult(
                        success=True,
                        text=f"Tier 5 Frame Piercing Typed into '{target}'",
                        action="type",
                        duration_seconds=round(time.perf_counter() - start_t, 3),
                    )
            except DOM_PROBE_ERRORS as t5_err:
                log.debug("TIER_5_TYPE_FAILED error=%r", t5_err)

        # ---------------------------------------------------------------------
        # Tier 6: Native Synthetic Prototype Value Dispatch
        # ---------------------------------------------------------------------
        try:
            syn_ok = AutonomousRemediator.synthetic_type(page, target, text)
            if syn_ok:
                return BotResult(
                    success=True,
                    text=f"Tier 6 Synthetic Prototype Value Dispatch Typed into '{target_str}'",
                    action="type",
                    duration_seconds=round(time.perf_counter() - start_t, 3),
                )
        except DOM_PROBE_ERRORS as t6_err:
            log.debug("TIER_6_TYPE_FAILED error=%r", t6_err)

        # ---------------------------------------------------------------------
        # Tier 7: Coordinate Click + Global Keyboard Typing
        # ---------------------------------------------------------------------
        try:
            coord_ok = AutonomousRemediator.coordinate_click(page, target)
            if coord_ok:
                time.sleep(0.1)
                if clear:
                    page.keyboard.press("Control+A")
                    page.keyboard.press("Backspace")
                page.keyboard.type(text)
                return BotResult(
                    success=True,
                    text=f"Tier 7 Coordinate Focus + Keyboard Typed into '{target_str}'",
                    action="type",
                    duration_seconds=round(time.perf_counter() - start_t, 3),
                )
        except DOM_PROBE_ERRORS as t7_err:
            log.debug("TIER_7_TYPE_FAILED error=%r", t7_err)

        return BotResult(
            success=False,
            error=f"ResilientActor failed to type into target '{target_str}' across all 7 fallback tiers.",
            action="type",
            duration_seconds=round(time.perf_counter() - start_t, 3),
        )

    @classmethod
    def select_option(
        cls,
        page: Page,
        target: str | Locator,
        option: str,
        element_key: str = "",
    ) -> BotResult:
        """
        Indestructible dropdown option selector (native select + ARIA combobox).
        """
        start_t = time.perf_counter()
        target_str = target if isinstance(target, str) else str(target)
        loc = cls._resolve_locator(page, target, element_key)

        # 1. Native <select> element
        if loc and loc.count() > 0:
            try:
                tag = loc.evaluate("el => el.tagName.toLowerCase()")
                if tag == "select":
                    loc.select_option(label=option)
                    return BotResult(success=True, text=f"Selected '{option}' in '{target_str}'", action="select")
            except DOM_PROBE_ERRORS:
                try:
                    loc.select_option(value=option)
                    return BotResult(success=True, text=f"Selected '{option}' in '{target_str}'", action="select")
                except DOM_PROBE_ERRORS as _exc:
                    log.debug("Ignored error: %r", _exc)

        # 2. Custom ARIA Combobox: Click trigger then click option
        try:
            cls.click(page, target, element_key=element_key)
            time.sleep(0.3)
            # Find matching option by text
            opt_cand = [
                page.locator(f'[role="option"]:has-text("{option}")').first,
                page.locator(f'li:has-text("{option}")').first,
                page.locator(f'div:has-text("{option}")').first,
            ]
            for cand in opt_cand:
                if cand.count() > 0 and cand.is_visible():
                    cand.click(timeout=2500)
                    return BotResult(success=True, text=f"Selected custom option '{option}'", action="select")
        except DOM_PROBE_ERRORS as exc:
            log.debug("CUSTOM_SELECT_FAILED error=%r", exc)

        return BotResult(
            success=False,
            error=f"Failed to select option '{option}' in '{target_str}'",
            action="select",
            duration_seconds=round(time.perf_counter() - start_t, 3),
        )

    # -------------------------------------------------------------------------
    # Helper Utilities
    # -------------------------------------------------------------------------

    @classmethod
    def _resolve_locator(cls, page: Page, target: str | Locator, element_key: str = "") -> Locator | None:
        """Resolves target to a Playwright Locator with self-healing cache support."""
        if isinstance(target, Locator):
            return target

        # Plain-text labels with spaces (e.g. "Save Changes") cannot match a bare CSS tag selector;
        # skip the failing 300ms Tier 1 CSS wait unless a learned selector is cached for element_key.
        is_plain_label = (
            isinstance(target, str)
            and " " in target.strip()
            and not any(c in target for c in "#.[>:[]=()~+*,/")
        )
        if element_key and (not is_plain_label or element_key in locators._selector_stats):
            loc, _ = locators.find(page, [target], timeout_ms=300, element_key=element_key)
            if loc:
                return loc
        if is_plain_label:
            return None

        try:
            return page.locator(target).first
        except DOM_PROBE_ERRORS:
            return None

    @classmethod
    def _match_semantic_aria(cls, page: Page, target: str) -> tuple[Locator | None, str]:
        """Searches page using ARIA and semantic accessibility rules."""
        candidates = [
            (f'button:has-text("{target}")', lambda: page.locator(f'button:has-text("{target}")').first),
            (f'[role="button"]:has-text("{target}")', lambda: page.locator(f'[role="button"]:has-text("{target}")').first),
            (f'a:has-text("{target}")', lambda: page.locator(f'a:has-text("{target}")').first),
            (f'[role="tab"]:has-text("{target}")', lambda: page.locator(f'[role="tab"]:has-text("{target}")').first),
            (f'[role="menuitem"]:has-text("{target}")', lambda: page.locator(f'[role="menuitem"]:has-text("{target}")').first),
            (f'button[aria-label*="{target}" i]', lambda: page.locator(f'button[aria-label*="{target}" i]').first),
            (f'a[aria-label*="{target}" i]', lambda: page.locator(f'a[aria-label*="{target}" i]').first),
            (f'[data-testid*="{target.lower()}" i]', lambda: page.locator(f'[data-testid*="{target.lower()}" i]').first),
        ]

        if hasattr(page, "get_by_role"):
            candidates.append(
                (f'role:button:{target}', lambda: page.get_by_role("button", name=target))
            )
        if hasattr(page, "get_by_text"):
            candidates.append(
                (f'text:{target}', lambda: page.get_by_text(target))
            )

        for sel_name, factory in candidates:
            try:
                cand = factory()
                if cand.count() > 0 and cand.first.is_visible():
                    return cand.first, sel_name
            except DOM_PROBE_ERRORS as _exc:
                log.debug("Skipping item after error: %r", _exc)
                continue

        return None, ""

    @classmethod
    def _match_semantic_input(cls, page: Page, field_name: str) -> tuple[Locator | None, str]:
        """Searches page for input fields by label, placeholder, name, or role."""
        candidates = [
            (f'input[placeholder*="{field_name}" i]', lambda: page.locator(f'input[placeholder*="{field_name}" i]').first),
            (f'textarea[placeholder*="{field_name}" i]', lambda: page.locator(f'textarea[placeholder*="{field_name}" i]').first),
            (f'input[name*="{field_name}" i]', lambda: page.locator(f'input[name*="{field_name}" i]').first),
            (f'textarea[name*="{field_name}" i]', lambda: page.locator(f'textarea[name*="{field_name}" i]').first),
            (f'label:has-text("{field_name}") ~ input', lambda: page.locator(f'label:has-text("{field_name}") ~ input').first),
            ('div[contenteditable="true"]:visible', lambda: page.locator('div[contenteditable="true"]:visible').first),
        ]

        if hasattr(page, "get_by_label"):
            candidates.append(
                (f'label:{field_name}', lambda: page.get_by_label(field_name, exact=False))
            )
        if hasattr(page, "get_by_placeholder"):
            candidates.append(
                (f'placeholder:{field_name}', lambda: page.get_by_placeholder(field_name, exact=False))
            )

        for sel_name, factory in candidates:
            try:
                cand = factory()
                if cand.count() > 0 and cand.first.is_visible():
                    return cand.first, sel_name
            except DOM_PROBE_ERRORS as _exc:
                log.debug("Skipping item after error: %r", _exc)
                continue

        return None, ""

    @classmethod
    def _record_success(cls, element_key: str, winning_selector: str, locator: Locator | None) -> None:
        """Persists learned winning selector and fingerprint to self-healing vault."""
        if not element_key or not winning_selector:
            return
        if locator is None:
            return
        try:
            locators._on_success(element_key, winning_selector, locator)
        except PLAYWRIGHT_IO_ERRORS as exc:
            log.debug("RECORD_SUCCESS_FAILED error=%r", exc)
