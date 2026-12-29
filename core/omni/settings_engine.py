"""
Omni Settings & Administrative Panel Engine
Discovers, reads, toggles, selects, and updates any configuration setting,
checkbox, switch, radio group, or form control across any web application.
"""
from __future__ import annotations

import logging
import time
from typing import Any

from playwright.sync_api import Locator, Page

from core.stealth import HumanMovement

log = logging.getLogger("core.omni.settings")


class SettingsEngine:
    """Universal controller for web application settings and configuration panels."""

    @classmethod
    def toggle_setting(cls, page: Page, setting_name: str, enable: bool = True) -> bool:
        """
        Finds a setting toggle, switch, or checkbox by label or name and ensures
        its state matches `enable`.
        """
        log.info("TOGGLING_SETTING name=%s enable=%s", setting_name, enable)

        candidate_locators = [
            page.locator(f'label:has-text("{setting_name}") input[type="checkbox"]'),
            page.locator(f'label:has-text("{setting_name}") [role="switch"]'),
            page.locator(f'div:has-text("{setting_name}") [role="switch"]'),
            page.locator(f'[role="switch"][aria-label*="{setting_name}" i]'),
            page.locator(f'input[type="checkbox"][aria-label*="{setting_name}" i]'),
            page.locator(f'label:has-text("{setting_name}") ~ div [role="switch"]'),
            page.locator(f'label:has-text("{setting_name}")'),
        ]

        target: Locator | None = None
        for loc in candidate_locators:
            try:
                count = loc.count()
                for i in range(count):
                    el = loc.nth(i)
                    if el.is_visible():
                        target = el
                        break
                if target:
                    break
            except Exception as _exc:  # noqa: BLE001
                log.debug("Skipping item after error: %r", _exc)
                continue

        if not target:
            log.warning("SETTING_TOGGLE_NOT_FOUND name=%s", setting_name)
            return False

        try:
            # Check current state
            is_checked = target.is_checked() if hasattr(target, "is_checked") and target.evaluate("el => el.tagName === 'INPUT'") else False
            aria_checked = target.get_attribute("aria-checked")
            if aria_checked is not None:
                is_checked = (aria_checked == "true")

            classes = target.get_attribute("class") or ""
            if "checked" in classes or "active" in classes or "is-checked" in classes:
                is_checked = True

            if is_checked != enable:
                HumanMovement.human_click(page, target)
                time.sleep(0.3)
                log.info("SETTING_TOGGLED name=%s new_state=%s", setting_name, enable)
                return True
            else:
                log.info("SETTING_ALREADY_IN_DESIRED_STATE name=%s state=%s", setting_name, enable)
                return True
        except Exception as exc:  # noqa: BLE001
            log.error("SETTING_TOGGLE_ERROR name=%s error=%r", setting_name, exc)
            return False

    @classmethod
    def set_text_field(cls, page: Page, field_name: str, value: str) -> bool:
        """Finds a text or numeric setting field and types the value."""
        candidate_locators = [
            page.locator(f'#{field_name}'),
            page.locator(f'input#{field_name}'),
            page.locator(f'input[name="{field_name}"]'),
            page.locator(f'label:has-text("{field_name}") ~ input'),
            page.locator(f'label:has-text("{field_name}") input'),
            page.locator(f'input[placeholder*="{field_name}" i]'),
            page.locator(f'input[aria-label*="{field_name}" i]'),
        ]
        if hasattr(page, "get_by_label"):
            try:
                candidate_locators.append(page.get_by_label(field_name, exact=False))
            except Exception as _exc:  # noqa: BLE001
                log.debug("Ignored error: %r", _exc)

        target: Locator | None = None
        for loc in candidate_locators:
            try:
                if loc.count() > 0 and loc.first.is_visible():
                    target = loc.first
                    break
            except Exception as _exc:  # noqa: BLE001
                log.debug("Skipping item after error: %r", _exc)
                continue

        if not target:
            log.warning("SETTING_TEXT_FIELD_NOT_FOUND name=%s", field_name)
            return False

        try:
            target.scroll_into_view_if_needed(timeout=1500)
            target.click(timeout=2500)
            target.fill("", timeout=2000)
            HumanMovement.type_text(target, value)
            time.sleep(0.3)
            return True
        except Exception as exc:  # noqa: BLE001
            log.error("SETTING_TEXT_FIELD_ERROR name=%s error=%r", field_name, exc)
            return False

    @classmethod
    def select_option(cls, page: Page, field_name: str, option_value: str) -> bool:
        """Selects an option in a native select or custom combobox dropdown."""
        candidate_locators = [
            page.locator(f'select[name="{field_name}"]'),
            page.locator(f'label:has-text("{field_name}") select'),
            page.locator(f'label:has-text("{field_name}") ~ select'),
            page.locator(f'[role="combobox"][aria-label*="{field_name}" i]'),
            page.locator(f'label:has-text("{field_name}") [role="combobox"]'),
        ]

        target: Locator | None = None
        for loc in candidate_locators:
            try:
                if loc.count() > 0 and loc.first.is_visible():
                    target = loc.first
                    break
            except Exception as _exc:  # noqa: BLE001
                log.debug("Skipping item after error: %r", _exc)
                continue

        if not target:
            log.warning("SETTING_SELECT_NOT_FOUND name=%s", field_name)
            return False

        try:
            tag = target.evaluate("el => el.tagName.toLowerCase()", timeout=1000)
            if tag == "select":
                target.select_option(label=option_value, timeout=2500)
                return True
            else:
                # Custom combobox (e.g., React Select / Radix / MUI)
                target.click(timeout=2500)
                time.sleep(0.3)
                option_item = page.locator(f'[role="option"]:has-text("{option_value}")').first
                if option_item.count() > 0 and option_item.is_visible():
                    HumanMovement.human_click(page, option_item)
                    return True
                else:
                    page.keyboard.type(option_value)
                    time.sleep(0.2)
                    page.keyboard.press("Enter")
                    return True
        except Exception as exc:  # noqa: BLE001
            log.error("SETTING_SELECT_ERROR name=%s error=%r", field_name, exc)
            return False

    @classmethod
    def dump_visible_settings(cls, page: Page) -> dict[str, Any]:
        """Scans the current page and extracts all visible settings and current states."""
        DUMP_SCRIPT = """() => {
            const settings = {};
            const controls = document.querySelectorAll(
                'input, select, textarea, [role="switch"], [role="checkbox"]'
            );

            for (const el of controls) {
                const style = window.getComputedStyle(el);
                if (style.display === 'none' || style.visibility === 'hidden') continue;

                let label = '';
                if (el.id) {
                    const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
                    if (l) label = l.innerText.trim();
                }
                if (!label) {
                    const parentLabel = el.closest('label');
                    if (parentLabel) label = parentLabel.innerText.trim();
                }
                if (!label) {
                    label = el.getAttribute('aria-label') || el.getAttribute('name') || el.getAttribute('placeholder') || '';
                }
                if (!label) continue;

                const tag = el.tagName.toLowerCase();
                const type = (el.getAttribute('type') || '').toLowerCase();
                const role = el.getAttribute('role') || '';

                if (role === 'switch' || type === 'checkbox' || role === 'checkbox') {
                    settings[label] = el.checked || el.getAttribute('aria-checked') === 'true' || el.classList.contains('active');
                } else if (tag === 'select') {
                    settings[label] = el.options && el.selectedIndex >= 0 ? el.options[el.selectedIndex].text : el.value;
                } else {
                    settings[label] = el.value || '';
                }
            }
            return settings;
        }"""
        try:
            return page.evaluate(DUMP_SCRIPT)
        except Exception as exc:  # noqa: BLE001
            log.error("DUMP_SETTINGS_ERROR error=%r", exc)
            return {}
