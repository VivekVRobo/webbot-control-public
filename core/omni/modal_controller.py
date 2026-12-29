"""
Omni Modal & Dialog Controller
Detects, inspects, fills, confirms, or dismisses modals, dialogs, drawers,
and popover forms across any web application.
"""
from __future__ import annotations

import logging
import time
from typing import Any, ClassVar

from playwright.sync_api import Locator, Page

from core.stealth import HumanMovement

log = logging.getLogger("core.omni.modal")


class ModalController:
    """Manages modal dialogs, slide-overs, and popups."""

    MODAL_SELECTORS: ClassVar[list[str]] = [
        '[role="dialog"]:not([aria-hidden="true"])',
        '[role="alertdialog"]:not([aria-hidden="true"])',
        '.modal.show',
        '.modal.is-active',
        '[aria-modal="true"]:not([style*="display: none"])',
        'div[data-state="open"][role="dialog"]',
    ]

    CONFIRM_SELECTORS: ClassVar[list[str]] = [
        'button[type="submit"]',
        'button:has-text("Save")',
        'button:has-text("Confirm")',
        'button:has-text("Submit")',
        'button:has-text("Create")',
        'button:has-text("OK")',
        'button:has-text("Apply")',
        'button.btn-primary',
        'button[data-testid*="confirm"]',
    ]

    DISMISS_SELECTORS: ClassVar[list[str]] = [
        'button[aria-label="Close"]',
        'button[aria-label="close"]',
        'button.close',
        'button:has-text("Cancel")',
        'button:has-text("Dismiss")',
        'button:has-text("Close")',
        'span:has-text("×")',
    ]

    @classmethod
    def get_active_modal(cls, page: Page) -> Locator | None:
        """Returns the locator for the currently open modal dialog, if any."""
        for sel in cls.MODAL_SELECTORS:
            try:
                loc = page.locator(sel)
                count = loc.count()
                for i in range(count):
                    el = loc.nth(i)
                    if el.is_visible():
                        return el
            except Exception as _exc:  # noqa: BLE001
                log.debug("Skipping item after error: %r", _exc)
                continue
        return None

    @classmethod
    def is_modal_active(cls, page: Page) -> bool:
        """Checks if a modal dialog is currently visible."""
        return cls.get_active_modal(page) is not None

    @classmethod
    def fill_fields(cls, page: Page, field_values: dict[str, Any]) -> bool:
        """
        Fills form inputs located within the active modal.
        field_values format: {'Name': 'Alice', 'Role': 'Admin', 'Active': True}
        """
        modal = cls.get_active_modal(page)
        scope = modal if modal else page

        success_count = 0
        for label_or_name, val in field_values.items():
            try:
                # 1. Search for matching input, textarea, or select inside modal
                input_locators = [
                    scope.locator(f'input[name="{label_or_name}"]'),
                    scope.locator(f'input[placeholder*="{label_or_name}" i]'),
                    scope.locator(f'textarea[name="{label_or_name}"]'),
                    scope.locator(f'textarea[placeholder*="{label_or_name}" i]'),
                    scope.locator(f'select[name="{label_or_name}"]'),
                    scope.locator(f'label:has-text("{label_or_name}") ~ input'),
                    scope.locator(f'label:has-text("{label_or_name}") input'),
                ]

                target: Locator | None = None
                for loc in input_locators:
                    if loc.count() > 0 and loc.first.is_visible():
                        target = loc.first
                        break

                if not target:
                    # Fallback by text matching label
                    lbl = scope.get_by_label(label_or_name, exact=False)
                    if lbl.count() > 0 and lbl.first.is_visible():
                        target = lbl.first

                if not target:
                    log.warning("MODAL_FIELD_NOT_FOUND label=%s", label_or_name)
                    continue

                # Fill or toggle
                tag = target.evaluate("el => el.tagName.toLowerCase()", timeout=1000)
                elem_type = target.get_attribute("type", timeout=1000) or ""

                if elem_type == "checkbox":
                    current_checked = target.is_checked(timeout=1000)
                    desired_checked = bool(val)
                    if current_checked != desired_checked:
                        HumanMovement.human_click(page, target, timeout=2000)
                elif tag == "select":
                    target.select_option(str(val), timeout=2500)
                else:
                    target.click(timeout=2500)
                    target.fill("", timeout=2000)
                    HumanMovement.type_text(target, str(val))

                success_count += 1
                time.sleep(0.2)
            except Exception as exc:  # noqa: BLE001
                log.error("MODAL_FIELD_FILL_ERROR label=%s error=%r", label_or_name, exc)

        return success_count > 0

    @classmethod
    def submit(cls, page: Page, confirm_label: str | None = None) -> bool:
        """Clicks the confirm / submit / save button in the active modal."""
        modal = cls.get_active_modal(page)
        scope = modal if modal else page

        if confirm_label:
            target = scope.locator(f'button:has-text("{confirm_label}")').first
            if target.count() > 0 and target.is_visible():
                HumanMovement.human_click(page, target)
                time.sleep(0.5)
                return True

        for sel in cls.CONFIRM_SELECTORS:
            btn = scope.locator(sel).first
            if btn.count() > 0 and btn.is_visible():
                HumanMovement.human_click(page, btn)
                time.sleep(0.5)
                return True

        return False

    @classmethod
    def dismiss(cls, page: Page) -> bool:
        """Closes or dismisses the active modal."""
        modal = cls.get_active_modal(page)
        if not modal:
            return False

        for sel in cls.DISMISS_SELECTORS:
            btn = modal.locator(sel).first
            if btn.count() > 0 and btn.is_visible():
                HumanMovement.human_click(page, btn)
                time.sleep(0.5)
                return True

        # Fallback to Escape key
        page.keyboard.press("Escape")
        time.sleep(0.5)
        return not cls.is_modal_active(page)
