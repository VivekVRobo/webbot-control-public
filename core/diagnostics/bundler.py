"""
Automated Diagnostic Bundler
Captures redacted full-resolution screenshots, ARIA accessibility snapshots,
redacted DOM HTML snapshots, console/network errors, and error traces on failure.
"""
from __future__ import annotations

import json
import logging
import traceback
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from playwright.sync_api import Page

from core.security.redactor import redact_data, redact_html, redact_text

log = logging.getLogger("core.diagnostics")

DEFAULT_FAILED_DIR = Path.cwd() / "failed"


class DiagnosticBundler:
    """Creates auditable, secret-redacted post-mortem failure packages."""

    def __init__(self, root_failed_dir: Path | str | None = None):
        self.root_failed_dir = Path(root_failed_dir) if root_failed_dir else DEFAULT_FAILED_DIR

    def capture_bundle(
        self,
        app_id: str,
        page: Page | None,
        exc: Exception | None = None,
        context_data: dict[str, Any] | None = None,
        console_errors: list[str] | None = None,
        network_failures: list[str] | None = None,
    ) -> Path:
        """Saves screenshot, ARIA snapshot, redacted HTML, error lists, and metadata bundle."""
        stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S_%f")
        bundle_dir = self.root_failed_dir / app_id / stamp
        bundle_dir.mkdir(parents=True, exist_ok=True)

        # 1. Capture Screenshot
        if page:
            try:
                ss_path = bundle_dir / "screenshot.png"
                page.screenshot(path=str(ss_path), full_page=True)
            except Exception as ss_err:  # noqa: BLE001
                log.warning("SCREENSHOT_CAPTURE_FAILED error=%r", ss_err)

        # 2. Capture ARIA Accessibility Snapshot (Playwright 1.58 native primitive)
        if page:
            try:
                aria_yaml = page.locator("body").aria_snapshot(timeout=3000)
                (bundle_dir / "aria_snapshot.yaml").write_text(redact_text(aria_yaml), encoding="utf-8")
            except Exception as aria_err:  # noqa: BLE001
                log.debug("ARIA_SNAPSHOT_CAPTURE_FAILED error=%r", aria_err)

        # 3. Capture Redacted & Bounded HTML DOM
        if page:
            try:
                html_path = bundle_dir / "page.html"
                html_path.write_text(redact_html(page.content()), encoding="utf-8")
            except Exception as html_err:  # noqa: BLE001
                log.warning("HTML_CAPTURE_FAILED error=%r", html_err)

        # 4. Console & Network Failure Logs
        if console_errors is not None:
            (bundle_dir / "console_errors.json").write_text(
                json.dumps(redact_data(console_errors[-100:]), indent=2),
                encoding="utf-8",
            )
        if network_failures is not None:
            (bundle_dir / "network_failures.json").write_text(
                json.dumps(redact_data(network_failures[-100:]), indent=2),
                encoding="utf-8",
            )

        # 5. Capture Redacted Metadata & Trace
        metadata = {
            "app_id": app_id,
            "timestamp": datetime.now(UTC).isoformat(),
            "url": redact_text(page.url) if page else "unknown",
            "error_type": type(exc).__name__ if exc else "None",
            "error_message": redact_text(str(exc)) if exc else "None",
            "stack_trace": redact_text(traceback.format_exc()) if exc else "",
            "context": redact_data(context_data or {}),
        }
        meta_path = bundle_dir / "diagnostics.json"
        meta_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")

        log.error("DIAGNOSTIC_BUNDLE_CAPTURED app=%s path=%s", app_id, bundle_dir)
        return bundle_dir


# Global default instance
diagnostics = DiagnosticBundler()
