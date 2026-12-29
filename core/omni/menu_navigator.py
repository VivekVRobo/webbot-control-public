"""
Omni Menu & Sub-Menu Deep Navigator
Drills down through multi-level navigation trees, flyouts, drop-down menubars,
and nested administrative menus of arbitrary depth across any web application.
"""
from __future__ import annotations

import logging
import time
from collections.abc import Sequence

from playwright.sync_api import Locator, Page

from core.stealth import HumanMovement

log = logging.getLogger("core.omni.menu")


class MenuNavigator:
    """Navigates multi-tiered sub-menus, accordions, and administrative panels."""

    @classmethod
    def navigate_path(cls, page: Page, path: str | Sequence[str], timeout_ms: int = 5000) -> bool:
        """
        Navigates a nested menu path such as:
          - "Settings > Security > Two-Factor Authentication"
          - ["Organization", "Users & Teams", "Permissions"]
        """
        if isinstance(path, str):
            for sep in (">", "/", "→", "->", "::"):
                if sep in path:
                    segments = [s.strip() for s in path.split(sep) if s.strip()]
                    break
            else:
                segments = [path.strip()]
        else:
            segments = [str(s).strip() for s in path if str(s).strip()]

        if not segments:
            log.warning("NAVIGATE_MENU_EMPTY_PATH")
            return False

        log.info("NAVIGATING_MENU_PATH segments=%s", segments)

        for i, segment in enumerate(segments):
            is_last = (i == len(segments) - 1)
            success = cls._click_or_hover_segment(page, segment, is_leaf=is_last, timeout_ms=timeout_ms)
            if not success:
                log.warning("MENU_SEGMENT_FAILED segment=%s index=%d/%d", segment, i + 1, len(segments))
                return False
            time.sleep(0.4)

        return True

    @classmethod
    def _click_or_hover_segment(cls, page: Page, segment: str, is_leaf: bool, timeout_ms: int) -> bool:
        """Finds and clicks or hovers a menu item by label or role."""
        candidate_selectors = [
            f'[role="menuitem"]:has-text("{segment}")',
            f'[role="tab"]:has-text("{segment}")',
            f'button:has-text("{segment}")',
            f'a:has-text("{segment}")',
            f'nav a:has-text("{segment}")',
            f'.nav-link:has-text("{segment}")',
            f'div:has-text("{segment}")[role="button"]',
            f'summary:has-text("{segment}")',
            f'span:has-text("{segment}")',
        ]

        target_el: Locator | None = None
        for sel in candidate_selectors:
            try:
                loc = page.locator(sel)
                count = loc.count()
                for idx in range(count):
                    el = loc.nth(idx)
                    if el.is_visible():
                        target_el = el
                        break
                if target_el:
                    break
            except Exception as _exc:  # noqa: BLE001
                log.debug("Skipping item after error: %r", _exc)
                continue

        if not target_el:
            # Fallback: case-insensitive text match
            try:
                text_loc = page.get_by_text(segment, exact=False)
                if text_loc.count() > 0 and text_loc.first.is_visible():
                    target_el = text_loc.first
            except Exception as _exc:  # noqa: BLE001
                log.debug("Ignored error: %r", _exc)

        if not target_el:
            log.warning("MENU_SEGMENT_NOT_FOUND segment=%s", segment)
            return False

        try:
            target_el.scroll_into_view_if_needed(timeout=1500)
            if is_leaf:
                HumanMovement.human_click(page, target_el)
            else:
                # If it's an intermediate branch, hover to trigger flyout or click if needed
                target_el.hover(timeout=1000)
                time.sleep(0.3)
                # Check if clicking is required to open dropdown (e.g. aria-expanded="false")
                is_expanded = target_el.get_attribute("aria-expanded")
                if is_expanded in ("false", None):
                    HumanMovement.human_click(page, target_el)

            return True
        except Exception as exc:  # noqa: BLE001
            log.error("MENU_INTERACTION_ERROR segment=%s error=%r", segment, exc)
            return False
