"""
Omni Controller: Unified Deep UI Orchestrator
Empowers any web bot adapter with 100% deep control over every button,
sub-menu, modal, and setting on any page across all 131 web apps.
"""
from __future__ import annotations

import logging
import re
import time
from collections.abc import Sequence
from typing import Any

from playwright.sync_api import Page

from core.base_bot import BotResult
from core.errors import DOM_PROBE_ERRORS, DOM_PROBE_RUNTIME_ERRORS
from core.omni.deep_scanner import DeepUIScanner
from core.omni.menu_navigator import MenuNavigator
from core.omni.modal_controller import ModalController
from core.omni.settings_engine import SettingsEngine
from core.stealth import HumanMovement

log = logging.getLogger("core.omni.controller")


class OmniController:
    """Universal controller attached to every web bot adapter."""

    def __init__(self, page_or_bot: Any):
        if hasattr(page_or_bot, "page") and hasattr(page_or_bot, "start"):
            self._bot = page_or_bot
            self._page = getattr(page_or_bot, "page", None)
        else:
            self._bot = None
            self._page = page_or_bot

    @property
    def page(self) -> Page:
        if self._bot is not None and getattr(self._bot, "page", None) is not None:
            return self._bot.page
        if self._page is None and self._bot is not None:
            self._page = self._bot.start()
        assert self._page is not None
        return self._page

    def click(self, target: str, exact: bool = False) -> BotResult:
        """
        Clicks ANY button, link, icon, tab, or clickable element on the page matching target text or selector.
        """
        log.info("OMNI_CLICK target=%s", target)

        # 1. If target is a valid CSS/XPath selector
        if target.startswith(("#", ".", "[", "xpath=")):
            try:
                loc = self.page.locator(target).first
                if loc.count() > 0 and loc.is_visible():
                    HumanMovement.human_click(self.page, loc)
                    return BotResult(success=True, text=f"Clicked selector '{target}'", action="click")
            except DOM_PROBE_RUNTIME_ERRORS as _exc:
                log.debug("Ignored CSS selector click error: %r", _exc)

        # 2. Match accessible buttons / links
        candidate_locators = [
            self.page.locator(f'button:has-text("{target}")'),
            self.page.locator(f'[role="button"]:has-text("{target}")'),
            self.page.locator(f'a:has-text("{target}")'),
            self.page.locator(f'[role="tab"]:has-text("{target}")'),
            self.page.locator(f'[role="menuitem"]:has-text("{target}")'),
            self.page.locator(f'button[aria-label*="{target}" i]'),
            self.page.locator(f'a[aria-label*="{target}" i]'),
            self.page.locator(f'[data-testid*="{target.lower()}" i]'),
        ]
        if hasattr(self.page, "get_by_role"):
            try:
                candidate_locators.append(self.page.get_by_role("button", name=target, exact=exact))
            except DOM_PROBE_ERRORS as _exc:
                log.debug("Ignored get_by_role error: %r", _exc)
        if hasattr(self.page, "get_by_text"):
            try:
                candidate_locators.append(self.page.get_by_text(target, exact=exact))
            except DOM_PROBE_ERRORS as _exc:
                log.debug("Ignored get_by_text error: %r", _exc)

        url_before = getattr(self.page, "url", "")

        for loc in candidate_locators:
            try:
                count = loc.count()
                for i in range(count):
                    el = loc.nth(i)
                    if el.is_visible():
                        el.scroll_into_view_if_needed(timeout=1500)
                        HumanMovement.human_click(self.page, el)
                        time.sleep(0.6)
                        url_after = getattr(self.page, "url", "")
                        title = self.page.title() if hasattr(self.page, "title") else ""
                        msg = f"Clicked element '{target}'"
                        if url_after and url_after != url_before:
                            msg += f" → Navigated to: {url_after}\n  Page Title: '{title}'"
                        return BotResult(
                            success=True,
                            text=msg,
                            data={"url_before": url_before, "url_after": url_after, "title": title},
                            action="click",
                        )
            except DOM_PROBE_RUNTIME_ERRORS as _exc:
                log.debug("Skipping click candidate after error: %r", _exc)
                continue

        # 3. Scan DOM elements via DeepUIScanner
        ui_elements = DeepUIScanner.scan_buttons(self.page)
        for ui_el in ui_elements:
            if target.lower() in ui_el.label.lower():
                try:
                    loc = self.page.locator(ui_el.selector).first
                    if loc.count() > 0 and loc.is_visible():
                        HumanMovement.human_click(self.page, loc)
                        time.sleep(0.6)
                        url_after = getattr(self.page, "url", "")
                        title = self.page.title() if hasattr(self.page, "title") else ""
                        msg = f"Clicked button '{ui_el.label}'"
                        if url_after and url_after != url_before:
                            msg += f" → Navigated to: {url_after}\n  Page Title: '{title}'"
                        return BotResult(
                            success=True,
                            text=msg,
                            data={"url_before": url_before, "url_after": url_after, "title": title},
                            action="click",
                        )
                except DOM_PROBE_RUNTIME_ERRORS as _exc:
                    log.debug("Skipping menu/text click candidate after error: %r", _exc)
                    continue

        # 4. Escalate to ResilientActor 7-Tier Fallback Pyramid
        from core.runtime.resilient_actor import ResilientActor
        resilient_res = ResilientActor.click(self.page, target, element_key=target)
        if resilient_res.success:
            return resilient_res

        return BotResult(success=False, error=f"Could not find clickable element matching '{target}'", action="click")

    def type(self, field_name: str, value: str, clear: bool = True) -> BotResult:
        """Types text into ANY input, textarea, or contenteditable field."""
        log.info("OMNI_TYPE field=%s", field_name)
        success = SettingsEngine.set_text_field(self.page, field_name, value)
        if success:
            return BotResult(success=True, text=f"Typed '{value}' into '{field_name}'", action="type")

        # Escalate to ResilientActor
        from core.runtime.resilient_actor import ResilientActor
        resilient_res = ResilientActor.type_text(self.page, field_name, value, element_key=field_name, clear=clear)
        if resilient_res.success:
            return resilient_res

        return BotResult(success=False, error=f"Could not locate input field matching '{field_name}'", action="type")

    def open_menu(self, path: str | Sequence[str]) -> BotResult:
        """Navigates multi-tiered sub-menus of arbitrary depth (e.g. 'Settings > Security > Keys')."""
        log.info("OMNI_OPEN_MENU path=%s", path)
        success = MenuNavigator.navigate_path(self.page, path)
        if success:
            return BotResult(success=True, text=f"Successfully navigated menu path: {path}", action="open_menu")
        return BotResult(success=False, error=f"Failed to navigate menu path: {path}", action="open_menu")

    def toggle(self, setting_name: str, enable: bool = True) -> BotResult:
        """Toggles ANY setting switch or checkbox."""
        log.info("OMNI_TOGGLE setting=%s enable=%s", setting_name, enable)
        success = SettingsEngine.toggle_setting(self.page, setting_name, enable=enable)
        if success:
            state_str = "ON" if enable else "OFF"
            return BotResult(success=True, text=f"Toggled setting '{setting_name}' to {state_str}", action="toggle")
        return BotResult(success=False, error=f"Could not find setting toggle '{setting_name}'", action="toggle")

    def select(self, field_name: str, option: str) -> BotResult:
        """Selects an option in ANY native dropdown or custom combobox."""
        log.info("OMNI_SELECT field=%s option=%s", field_name, option)
        success = SettingsEngine.select_option(self.page, field_name, option)
        if success:
            return BotResult(success=True, text=f"Selected option '{option}' in '{field_name}'", action="select")

        # Escalate to ResilientActor
        from core.runtime.resilient_actor import ResilientActor
        resilient_res = ResilientActor.select_option(self.page, field_name, option, element_key=field_name)
        if resilient_res.success:
            return resilient_res

        return BotResult(success=False, error=f"Could not select option '{option}' in '{field_name}'", action="select")

    def handle_modal(self, action: str = "submit", fields: dict[str, Any] | None = None, confirm_label: str | None = None) -> BotResult:
        """Fills, submits, or dismisses ANY active modal or drawer."""
        log.info("OMNI_HANDLE_MODAL action=%s", action)
        if not ModalController.is_modal_active(self.page):
            return BotResult(success=False, error="No active modal dialog detected on the screen.", action="modal")

        if fields:
            ModalController.fill_fields(self.page, fields)

        if action in ("submit", "confirm", "save"):
            ok = ModalController.submit(self.page, confirm_label=confirm_label)
            return BotResult(success=ok, text="Modal submitted successfully" if ok else "Failed to click modal submit button", action="modal")
        elif action in ("cancel", "dismiss", "close"):
            ok = ModalController.dismiss(self.page)
            return BotResult(success=ok, text="Modal dismissed successfully" if ok else "Failed to dismiss modal", action="modal")
        elif action == "fill":
            return BotResult(success=True, text="Modal fields filled", action="modal")

        return BotResult(success=False, error=f"Unknown modal action: '{action}'", action="modal")

    def list_buttons(self) -> list[dict[str, Any]]:
        """Returns inventory of all visible buttons on the page."""
        buttons = DeepUIScanner.scan_buttons(self.page)
        return [{"label": b.label, "selector": b.selector, "container": b.container} for b in buttons]

    def list_menus(self) -> list[dict[str, Any]]:
        """Returns inventory of all visible menus, tabs, and triggers."""
        menus = DeepUIScanner.scan_menus(self.page)
        return [{"label": m.label, "role": m.role, "selector": m.selector, "expanded": m.is_expanded} for m in menus]

    def list_settings(self) -> dict[str, Any]:
        """Returns dictionary of all visible settings and current states."""
        return SettingsEngine.dump_visible_settings(self.page)

    def list_modals(self) -> list[dict[str, Any]]:
        """Returns list of open modals or dialogs."""
        modals = DeepUIScanner.scan_modals(self.page)
        return [{"label": m.label, "selector": m.selector, "role": m.role} for m in modals]

    def execute_intent(self, intent: str, **kwargs) -> BotResult:
        """
        Parses and executes arbitrary natural or structured commands:
          - "click Save"
          - "type Search Query hello world"
          - "menu Settings > Account"
          - "toggle Dark Mode on"
          - "modal confirm"
        """
        intent = intent.strip()
        lower = intent.lower()

        # 1. Click command
        click_match = re.match(r"^click\s+(.+)$", intent, re.IGNORECASE)
        if click_match:
            return self.click(click_match.group(1).strip())

        # 2. Type command: type <field> <value>
        type_match = re.match(r"^type\s+([^\s]+)\s+(.+)$", intent, re.IGNORECASE)
        if type_match:
            return self.type(type_match.group(1).strip(), type_match.group(2).strip())

        # 3. Menu command: menu <path>
        menu_match = re.match(r"^menu\s+(.+)$", intent, re.IGNORECASE)
        if menu_match:
            return self.open_menu(menu_match.group(1).strip())

        # 4. Toggle command: toggle <setting> [on|off]
        toggle_match = re.match(r"^toggle\s+(.+?)(?:\s+(on|off|true|false))?$", intent, re.IGNORECASE)
        if toggle_match:
            s_name = toggle_match.group(1).strip()
            state_token = (toggle_match.group(2) or "on").lower()
            enable = state_token in ("on", "true")
            return self.toggle(s_name, enable=enable)

        # 5. Modal command: modal confirm / modal dismiss
        if lower.startswith("modal"):
            parts = lower.split()
            subaction = parts[1] if len(parts) > 1 else "submit"
            return self.handle_modal(action=subaction)

        # 6. Fallback to general click
        return self.click(intent)
