"""
Universal Base Web App Bot Interface
Defines the standardized contract implemented by all web application bots,
with automated failure diagnostic capture and lifecycle management.
"""
from __future__ import annotations

import logging
import time
from abc import ABC, abstractmethod
from collections.abc import Generator, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, ClassVar

from playwright.sync_api import Page

from core.browser import UniversalBrowser
from core.diagnostics import diagnostics
from core.diagnostics.trace import StepTrace
from core.diagnostics.trace import recorder as trace_recorder
from core.errors import DOM_PROBE_ERRORS, PLAYWRIGHT_ERRORS, PLAYWRIGHT_LIFECYCLE_ERRORS

log = logging.getLogger(__name__)


class BotCapability(StrEnum):
    CHAT = "chat"
    STREAM = "stream"
    FILE_UPLOAD = "file_upload"
    IMAGE_GEN = "image_gen"
    MODEL_SWITCH = "model_switch"
    WEB_SEARCH = "web_search"
    CANVAS = "canvas"
    CODE_INTERPRETER = "code_interpreter"
    CONVERSATION_MANAGEMENT = "conversation_management"
    EXPORT = "export"
    DATA_SCRAPE = "data_scrape"
    CODE_SEARCH = "code_search"
    ISSUE_TRACKING = "issue_tracking"


@dataclass
class HealthStatus:
    ok: bool
    browser_alive: bool
    authenticated: bool
    active_url: str = ""
    app_id: str = ""
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class BotResult:
    success: bool
    text: str = ""
    data: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    duration_seconds: float = 0.0
    action: str = "send"
    metadata: dict[str, Any] = field(default_factory=dict)


class BaseWebAppBot(ABC):
    """Abstract Base Class for all web application automation bots."""

    app_id: str = "base"
    app_name: str = "Base Web App"
    category: str = "general"
    default_url: str = "about:blank"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[str]] = [BotCapability.CHAT]

    def __init__(
        self,
        browser_name: str = "chrome",
        account_name: str = "default",
        profile_dir: str | None = None,
        shared_profile: bool = True,
        isolated: bool = False,
        headless: bool = False,
        **kwargs,
    ):
        from core.auth.session_vault import vault
        self.browser_name = browser_name
        self.account_name = account_name
        self.isolated = isolated or kwargs.get("isolated", False)
        self.shared_profile = (not self.isolated) and (shared_profile or (profile_dir == "shared"))
        self.headless = headless
        self.extra_config = kwargs
        self.log = logging.getLogger(f"bot.{self.app_id}")

        resolved_profile = vault.resolve_profile_dir(
            app_id=self.app_id,
            account_name=self.account_name,
            shared=self.shared_profile,
            isolated=self.isolated,
            custom_profile=profile_dir if profile_dir != "shared" else None,
            browser_name=self.browser_name,
        )
        self.profile_dir = str(resolved_profile)

        self.browser_engine = UniversalBrowser(
            app_id=self.app_id,
            account_name=self.account_name,
            browser_name=self.browser_name,
            custom_profile_dir=self.profile_dir,
            shared_profile=self.shared_profile,
            isolated=self.isolated,
            headless=self.headless,
            slow_mo=int(kwargs.get("slow_mo", 0)),
        )
        self.page: Page | None = None
        self._is_started = False

    def start(self) -> Page:
        """Launches browser and navigates to the app's default URL."""
        if self._is_started and self.page and not self.page.is_closed():
            return self.page

        self.page = self.browser_engine.start()
        if (
            self.default_url
            and self.default_url != "about:blank"
            and (self.page.url == "about:blank" or not self.page.url.startswith(self.default_url))
        ):
            self.log.info("NAVIGATING_TO_DEFAULT_URL url=%s", self.default_url)
            self.page.goto(self.default_url, wait_until="domcontentloaded")

        self._is_started = True
        return self.page

    def restart_page(self, navigate_default: bool = True) -> Page:
        """Restarts the active tab using the N+1 Tab Invariance Rule and optionally navigates to default URL."""
        self.page = self.browser_engine.restart_page()
        if navigate_default and self.default_url and self.default_url != "about:blank":
            try:
                self.log.info("RESTART_PAGE_NAVIGATING url=%s", self.default_url)
                self.page.goto(self.default_url, wait_until="domcontentloaded")
            except PLAYWRIGHT_ERRORS as exc:
                self.log.warning("RESTART_PAGE_NAVIGATION_FAILED error=%r", exc)
        return self.page

    def close(self) -> None:
        """Closes browser and resets session state."""
        self.browser_engine.close()
        self.page = None
        self._is_started = False

    def before_action(self) -> None:
        """Pre-action lifecycle hook: sweeps obstacles (modals, upsell popups, cookies, scroll locks)."""
        if self.page and not self.page.is_closed():
            try:
                from core.durability.autonomous_remediator import AutonomousRemediator
                AutonomousRemediator.sweep_obstacles(self.page)
            except PLAYWRIGHT_LIFECYCLE_ERRORS as _exc:
                log.debug("Ignored obstacle sweep error: %r", _exc)

    def evaluate_state(self, script: str, *args) -> Any:
        """Lightweight in-browser V8 JavaScript evaluation. ZERO IPC socket bloat."""
        if not self.page or self.page.is_closed():
            return None
        try:
            return self.page.evaluate(script, *args)
        except DOM_PROBE_ERRORS as exc:
            self.log.debug("EVALUATE_STATE_FAILED error=%r", exc)
            return None

    def evaluate_token(self, script: str, default: str = "UNKNOWN") -> str:
        """Evaluates an in-browser script returning an atomic status token string."""
        res = self.evaluate_state(script)
        return str(res).strip().upper() if res is not None else default

    def find_element(self, selectors: Sequence[str], element_key: str = "", timeout_ms: int = 3000):
        """Finds element using the Self-Healing Locator Engine with empirical cache ranking."""
        from core.locators.engine import locators
        if not self.page or self.page.is_closed():
            return None, None
        return locators.find(self.page, selectors, timeout_ms=timeout_ms, element_key=element_key)

    def wait_element(self, selectors: Sequence[str], element_key: str = "", timeout_ms: int = 15000):
        """Waits for element using the Self-Healing Locator Engine."""
        from core.locators.engine import locators
        if not self.page or self.page.is_closed():
            raise RuntimeError("Browser page is closed or not initialized")
        return locators.wait(self.page, selectors, timeout_ms=timeout_ms, element_key=element_key)

    def escalated_click(self, target: str | Any) -> bool:
        """Performs 4-tier escalated click (native -> force -> synthetic JS -> CDP coordinates)."""
        from core.durability.autonomous_remediator import AutonomousRemediator
        if not self.page or self.page.is_closed():
            return False
        return AutonomousRemediator.escalated_click(self.page, target)

    @abstractmethod
    def health_check(self) -> HealthStatus:
        """Performs a non-destructive check of session health, auth, and DOM readiness."""
        ...

    @abstractmethod
    def authenticate(self, manual: bool = False) -> bool:
        """Verifies session credentials, or opens visible window for interactive login."""
        ...

    def has_capability(self, capability: BotCapability | str) -> bool:
        """Checks if this bot supports the requested feature."""
        cap_val = capability.value if isinstance(capability, BotCapability) else capability
        return cap_val in self.capabilities

    @property
    def omni(self):
        """Returns the Omni Deep UI Controller for this bot's page."""
        from core.omni.omni_controller import OmniController
        return OmniController(self)

    def click(self, target: str) -> BotResult:
        """Omni-Clicks any button, link, tab, or element on screen."""
        return self.omni.click(target)

    def type_text(self, field_name: str, value: str) -> BotResult:
        """Omni-Types into any input or text field on screen."""
        return self.omni.type(field_name, value)

    def open_menu(self, path: str | Sequence[str]) -> BotResult:
        """Omni-Navigates any nested sub-menu or flyout path."""
        return self.omni.open_menu(path)

    def toggle_setting(self, setting_name: str, enable: bool = True) -> BotResult:
        """Omni-Toggles any switch, toggle, or checkbox setting."""
        return self.omni.toggle(setting_name, enable=enable)

    def select_option(self, field_name: str, option: str) -> BotResult:
        """Omni-Selects any option in native or custom dropdowns."""
        return self.omni.select(field_name, option)

    def handle_modal(self, action: str = "submit", fields: dict[str, Any] | None = None, confirm_label: str | None = None) -> BotResult:
        """Omni-Controls any modal dialog or popup drawer."""
        return self.omni.handle_modal(action=action, fields=fields, confirm_label=confirm_label)

    def inspect_ui(self) -> dict[str, Any]:
        """Returns complete inventory of all interactive buttons, menus, settings, and modals."""
        return {
            "buttons": self.omni.list_buttons(),
            "menus": self.omni.list_menus(),
            "settings": self.omni.list_settings(),
            "modals": self.omni.list_modals(),
        }

    def execute_safe(self, action: str, **kwargs) -> BotResult:
        """Executes an action with automatic pre-action obstacle sweeping, tracing, and diagnostic remediation."""
        start_t = time.perf_counter()
        self.before_action()
        result: BotResult | None = None
        try:
            # Check for Universal Omni Actions
            if action in ("click", "omni_click"):
                target = kwargs.get("target") or kwargs.get("name") or kwargs.get("query") or ""
                result = self.omni.click(target)
            elif action in ("type", "omni_type"):
                field = kwargs.get("field") or kwargs.get("name") or ""
                val = kwargs.get("value") or kwargs.get("text") or ""
                result = self.omni.type(field, val)
            elif action in ("menu", "open_menu", "omni_menu"):
                path = kwargs.get("path") or kwargs.get("menu") or ""
                result = self.omni.open_menu(path)
            elif action in ("toggle", "toggle_setting", "omni_toggle"):
                setting = kwargs.get("setting") or kwargs.get("name") or ""
                enable = kwargs.get("enable", True)
                result = self.omni.toggle(setting, enable=enable)
            elif action in ("select", "select_option", "omni_select"):
                field = kwargs.get("field") or kwargs.get("name") or ""
                option = kwargs.get("option") or kwargs.get("value") or ""
                result = self.omni.select(field, option)
            elif action in ("modal", "handle_modal", "omni_modal"):
                m_action = kwargs.get("modal_action") or kwargs.get("subaction") or "submit"
                m_fields = kwargs.get("fields")
                m_confirm = kwargs.get("confirm_label")
                result = self.omni.handle_modal(action=m_action, fields=m_fields, confirm_label=m_confirm)
            elif action in ("inspect", "inspect_ui", "omni_inspect"):
                inventory = self.inspect_ui()
                result = BotResult(success=True, text="UI inspection complete", data=inventory, action="inspect")
            elif action in ("omni", "omni_intent", "intent"):
                cmd = kwargs.get("command") or kwargs.get("intent") or kwargs.get("text") or ""
                result = self.omni.execute_intent(cmd)
            else:
                # Delegate to specialized app action
                result = self.execute(action, **kwargs)
            return result
        except Exception as exc:  # noqa: BLE001
            # Fast-path return for programming or contract errors without wasteful DOM scans
            if isinstance(exc, (NotImplementedError, TypeError, KeyError)):
                self.log.error("ACTION_NOT_SUPPORTED action=%s error=%r", action, exc)
                result = BotResult(
                    success=False,
                    error=f"{type(exc).__name__}: {exc}",
                    action=action,
                    duration_seconds=round(time.perf_counter() - start_t, 3),
                )
                return result

            self.log.warning("ACTION_INITIAL_FAILURE action=%s error=%r; running autonomous diagnostic remediation", action, exc)
            try:
                from core.durability.autonomous_remediator import AutonomousRemediator
                from core.durability.diagnostic_reasoner import DiagnosticReasoner

                if self.page is None:
                    raise
                target_hint = kwargs.get("target") or kwargs.get("name") or kwargs.get("selector") or ""
                report = DiagnosticReasoner.diagnose_action_failure(self.page, target_hint, action=action, error=exc)
                remediated = AutonomousRemediator.remediate(self.page, report, target_hint)

                if remediated:
                    self.log.info("AUTONOMOUS_REMEDIATION_APPLIED reason=%s remediation=%s; retrying action=%s", report.reason, report.recommended_remediation, action)
                    time.sleep(0.5)
                    # Retry action after successful remediation
                    if action in ("click", "omni_click"):
                        result = self.omni.click(target_hint)
                    elif action in ("type", "omni_type"):
                        result = self.omni.type(kwargs.get("field", target_hint), kwargs.get("value", ""))
                    else:
                        result = self.execute(action, **kwargs)
                    return result
            except Exception as rem_err:  # noqa: BLE001
                self.log.debug("AUTONOMOUS_REMEDIATION_RETRY_FAILED error=%r", rem_err)

            self.log.error("ACTION_FAILED action=%s error=%r", action, exc)
            bundle = diagnostics.capture_bundle(self.app_id, self.page, exc, {"action": action, "kwargs": kwargs})
            result = BotResult(
                success=False,
                error=f"{type(exc).__name__}: {exc} (diagnostic saved to {bundle.name})",
                action=action,
                duration_seconds=round(time.perf_counter() - start_t, 3),
            )
            return result
        finally:
            trace_recorder.record(StepTrace(
                domain=self.app_id,
                action=action,
                intent=str(kwargs.get("target") or kwargs.get("field") or kwargs.get("command") or action)[:120],
                resolution_tier="adapter",
                duration_ms=(time.perf_counter() - start_t) * 1000.0,
                verified=bool(result and result.success),
                error_code="" if (result and result.success) else "BOT_ACTION_FAILED",
                error=(result.error or "") if result else "",
            ))

    @abstractmethod
    def execute(self, action: str, **kwargs) -> BotResult:
        """Dispatches an action to the bot implementation."""
        ...

    def send(self, message: str, **kwargs) -> BotResult:
        """Convenience method for sending a prompt/message."""
        return self.execute_safe("send", message=message, **kwargs)

    def stream(self, message: str, **kwargs) -> Generator[str, None, None]:
        """Convenience method for streaming response tokens."""
        yield self.send(message, **kwargs).text

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
