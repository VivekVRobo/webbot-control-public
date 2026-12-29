"""
Cookie & LocalStorage State Manager
Exports, imports, and validates serialized authentication cookies and storage state
for backup, migration, and headless fast-restoration.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from playwright.sync_api import BrowserContext

log = logging.getLogger("core.auth.cookies")


class CookieManager:
    """Handles serialization and restoration of cookies and localStorage."""

    @staticmethod
    def export_state(context: BrowserContext, target_file: Path | str) -> None:
        """Dumps all cookies and origin storage state to target JSON file."""
        target_path = Path(target_file)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        state = context.storage_state()
        target_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
        log.info("STORAGE_STATE_EXPORTED path=%s", target_path)

    @staticmethod
    def import_state(context: BrowserContext, source_file: Path | str) -> bool:
        """Injects cookies from source JSON file into context."""
        source_path = Path(source_file)
        if not source_path.exists():
            log.warning("STORAGE_STATE_NOT_FOUND path=%s", source_path)
            return False
        try:
            state = json.loads(source_path.read_text(encoding="utf-8"))
            cookies = state.get("cookies", [])
            if cookies:
                context.add_cookies(cookies)
                log.info("COOKIES_IMPORTED count=%d", len(cookies))
                return True
        except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            log.warning("COOKIE_IMPORT_FAILED error=%r", exc)
        return False
