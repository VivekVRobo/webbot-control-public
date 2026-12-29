"""
WeTransfer Production Automation Adapter
Provides full-capability browser automation for https://wetransfer.com across Chrome, Brave, and Edge.
"""
from __future__ import annotations

import logging
import time
from typing import ClassVar

from apps.storage.wetransfer.selectors import WETRANSFER_SELECTORS
from core.base_bot import BaseWebAppBot, BotCapability, BotResult, HealthStatus
from core.locators import locators

log = logging.getLogger("bot.wetransfer")


class WeTransferBot(BaseWebAppBot):
    """Production automation adapter for WeTransfer."""

    app_id = "wetransfer"
    app_name = "WeTransfer"
    category = "storage"
    default_url = "https://wetransfer.com/"
    supported_browsers: ClassVar[list[str]] = ["chrome", "brave", "edge"]
    capabilities: ClassVar[list[BotCapability]] = [
        BotCapability.FILE_UPLOAD,
        BotCapability.DATA_SCRAPE,
        BotCapability.EXPORT,
    ]

    def health_check(self) -> HealthStatus:
        if not self._is_started or not self.page or self.page.is_closed():
            return HealthStatus(ok=False, browser_alive=False, authenticated=False, app_id=self.app_id)

        current_url = self.page.url
        auth_indicator, _ = locators.find(self.page, WETRANSFER_SELECTORS["auth_indicators"], timeout_ms=1000, element_key="wetransfer_auth_indicators")
        has_user = auth_indicator is not None and auth_indicator.count() > 0

        # WeTransfer allows free anonymous file sharing
        return HealthStatus(
            ok=True,
            browser_alive=True,
            authenticated=has_user,
            active_url=current_url,
            app_id=self.app_id,
            details={
                "has_user": has_user,
                "is_guest_mode": not has_user,
            },
        )

    def authenticate(self, manual: bool = True) -> bool:
        if not self._is_started:
            self.start()
        status = self.health_check()
        if status.authenticated:
            return True
        if manual:
            print("=" * 65)
            print(f"🔑 {self.app_name} AUTHENTICATION (OPTIONAL)")
            print("   Log in or press Enter to continue as Guest transfer...")
            print("=" * 65)
            try:
                input()
            except KeyboardInterrupt:
                return False
            return True
        return False

    def execute(self, action: str, **kwargs) -> BotResult:
        if not self._is_started:
            self.start()

        if action in ("upload", "send"):
            file_path = kwargs.get("payload") or kwargs.get("path") or ""
            return self._upload_file(file_path)

        raise NotImplementedError(f"Action '{action}' is not supported by {self.app_name}")

    def _upload_file(self, file_path: str) -> BotResult:
        """Uploads a file to WeTransfer."""
        if not file_path:
            return BotResult(success=False, error="File path is required.", action="upload")

        file_input = self.page.locator('input[type="file"]').first
        if file_input.count() == 0:
            return BotResult(success=False, error="Could not locate file input on WeTransfer.", action="upload")

        file_input.set_input_files(file_path)
        time.sleep(2.0)

        return BotResult(
            success=True,
            text=f"✅ Uploaded '{file_path}' to WeTransfer",
            data={"file": file_path},
            action="upload",
        )
