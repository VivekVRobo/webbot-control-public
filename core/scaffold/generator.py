"""Generate starter packages for new web app adapters."""
from __future__ import annotations

import keyword
import logging
from pathlib import Path

log = logging.getLogger("core.scaffold")

APPS_ROOT = Path(__file__).resolve().parent.parent.parent / "apps"


class BotScaffolder:
    """Create new BaseWebAppBot adapters without replacing existing work."""

    @staticmethod
    def scaffold(
        app_id: str,
        category: str = "ai",
        app_name: str | None = None,
        default_url: str | None = None,
    ) -> Path:
        clean_id = app_id.lower().strip().replace(" ", "_")
        clean_cat = category.lower().strip().replace(" ", "_")
        name = app_name or clean_id.capitalize()
        url = default_url or f"https://{clean_id}.com"

        for label, value in (("app ID", clean_id), ("category", clean_cat)):
            if not value.isidentifier() or keyword.iskeyword(value):
                raise ValueError(f"The {label} must be a valid Python package name.")

        class_name = f"{''.join(w.capitalize() for w in clean_id.split('_'))}Bot"
        if not class_name.isidentifier():
            class_name = f"_{class_name}"

        category_dir = APPS_ROOT / clean_cat
        if category_dir.resolve().parent != APPS_ROOT.resolve():
            raise ValueError("The category must be directly inside the apps directory.")
        if any(APPS_ROOT.glob(f"*/{clean_id}/adapter.py")):
            raise FileExistsError(f"An adapter with ID '{clean_id}' already exists.")

        target_dir = category_dir / clean_id
        # Reserve the directory before writing any files, even for concurrent calls.
        target_dir.mkdir(parents=True, exist_ok=False)

        # 1. __init__.py
        init_code = (
            '"""Web application adapter."""\n'
            f'from .adapter import {class_name}\n\n'
            f'__all__ = ["{class_name}"]\n'
        )
        (target_dir / "__init__.py").write_text(init_code, encoding="utf-8")

        # 2. selectors.py — includes auth_indicators and login_screen_markers
        selectors_code = '''"""Starter selectors. Verify them before using the adapter."""
from __future__ import annotations

SELECTORS = {
    "composer": [
        'div[contenteditable="true"]',
        'textarea',
        'input[type="text"]',
    ],
    "send_button": [
        'button[type="submit"]',
        'button:has-text("Send")',
        'button[aria-label*="Send"]',
    ],
    "response_container": [
        'div[class*="message"]',
        'div[class*="response"]',
        'div.markdown',
    ],
    "auth_indicators": [
        'button[aria-label="User menu"]',
        'button[aria-label*="Account"]',
        'img[alt*="avatar" i]',
        'img[alt*="profile" i]',
        'a[href*="/settings"]',
        'a[href*="/profile"]',
    ],
    "login_screen_markers": [
        'button:has-text("Log in")',
        'button:has-text("Sign in")',
        'button:has-text("Sign up")',
        'a[href*="/login"]',
        'a[href*="/signup"]',
        'input[type="email"]',
    ],
}
'''
        (target_dir / "selectors.py").write_text(selectors_code, encoding="utf-8")

        # 3. adapter.py — with honest 4-layer auth detection
        adapter_code = f'''"""Starter automation adapter."""
from __future__ import annotations

import time
from typing import ClassVar

from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators
from core.stealth import HumanMovement

from .selectors import SELECTORS


class {class_name}(BaseWebAppBot):
    """Customize actions and health checks for this application."""

    app_id = "{clean_id}"
    app_name = {name!r}
    category = "{clean_cat}"
    default_url = {url!r}
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.CHAT,
        BotCapability.STREAM,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url

        # 1. Cloudflare challenge detection
        is_cloudflare = "__cf_chl_rt_tk" in current_url or "_chl_rt_tk" in current_url

        # 2. Login page detection
        is_login = "/login" in current_url or "/signup" in current_url or "/auth" in current_url
        if not is_login and not is_cloudflare:
            login_marker, _ = locators.find(self.page, SELECTORS["login_screen_markers"], timeout_ms=800)
            if login_marker and login_marker.count() > 0:
                is_login = True

        # 3. Composer detection (page is functional)
        composer, _ = locators.find(self.page, SELECTORS["composer"], timeout_ms=1500)

        # 4. Account menu detection (proves ACTUAL login, not guest)
        auth_indicator, _ = locators.find(self.page, SELECTORS["auth_indicators"], timeout_ms=1000)
        has_account_menu = auth_indicator is not None and auth_indicator.count() > 0

        # HONEST: authenticated ONLY when account menu is confirmed
        authenticated = (not is_login) and (not is_cloudflare) and has_account_menu

        return HealthStatus(
            ok=authenticated,
            browser_alive=True,
            authenticated=authenticated,
            active_url=current_url,
            app_id=self.app_id,
            details={{
                "composer_available": composer is not None,
                "has_account_menu": has_account_menu,
                "is_login_page": is_login,
                "is_cloudflare": is_cloudflare,
                "is_guest_mode": (composer is not None) and (not has_account_menu) and (not is_login),
            }},
        )

    def authenticate(self, manual: bool = True) -> bool:
        if not self._is_started:
            self.start()
        status = self.health_check()
        if status.authenticated:
            return True
        if manual:
            print("=" * 65)
            print(f"🔑 {{self.app_name}} AUTHENTICATION REQUIRED")
            print("   Please log in in the browser window and press Enter...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False

            print("⏳ Verifying authentication and screen readiness...")
            for _ in range(15):
                status = self.health_check()
                if status.authenticated:
                    print(f"✅ Authentication verified at {{status.active_url}}")
                    return True
                time.sleep(1)

            final_status = self.health_check()
            if not final_status.authenticated:
                print(f"⚠️ Verification failed: url='{{final_status.active_url}}', composer_ready={{final_status.details.get('composer_available')}}")
            return final_status.authenticated
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action == "send":
            msg = kwargs.get("message") or kwargs.get("prompt") or ""
            composer, _ = locators.wait(self.page, SELECTORS["composer"], timeout_ms=10000)
            composer.click()
            HumanMovement.type_text(composer, msg)
            time.sleep(0.3)

            send_btn, _ = locators.find(self.page, SELECTORS["send_button"], timeout_ms=1500)
            if send_btn and send_btn.is_enabled():
                HumanMovement.human_click(send_btn)
            else:
                self.page.keyboard.press("Enter")

            time.sleep(2.0)
            resp, _ = locators.find(self.page, SELECTORS["response_container"], timeout_ms=5000)
            text_out = resp.inner_text().strip() if resp else ""
            return BotResult(success=True, text=text_out, action="send")

        raise NotImplementedError(f"Action '{{action}}' not supported by {{self.app_name}}")
'''
        (target_dir / "adapter.py").write_text(adapter_code, encoding="utf-8")

        log.info("SCAFFOLDED_BOT app=%s path=%s", clean_id, target_dir)
        return target_dir
