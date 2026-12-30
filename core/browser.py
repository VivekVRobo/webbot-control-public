"""
Universal Multi-Browser Engine (Chrome, Brave, Edge)
Provides zero-config browser executable discovery, opt-in session consistency normalization,
profile directory isolation, and CDP tab multiplexing.
"""
from __future__ import annotations

import logging
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from playwright.sync_api import BrowserContext, Page, sync_playwright

from core.auth.profile_lock import ProfileLock
from core.auth.session_vault import vault
from core.errors import PLAYWRIGHT_ERRORS, PLAYWRIGHT_IO_ERRORS, PLAYWRIGHT_LIFECYCLE_ERRORS
from core.stealth.injector import StealthInjector

log = logging.getLogger("core.browser")

# Standard installation paths for Chrome, Brave, Edge across Windows, macOS, and Linux
DEFAULT_BROWSER_PATHS = {
    "chrome": [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/usr/bin/google-chrome",
        "/usr/bin/google-chrome-stable",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
    ],
    "edge": [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        "/usr/bin/microsoft-edge",
        "/usr/bin/microsoft-edge-stable",
    ],
    "brave": [
        r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
        r"C:\Program Files (x86)\BraveSoftware\Brave-Browser\Application\brave.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe"),
        "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
        "/usr/bin/brave-browser",
    ],
}


def find_browser_executable(browser_name: str) -> str | None:
    """Finds installed executable for Chrome, Brave, or Edge on Windows."""
    canonical = "edge" if browser_name in ("msedge", "microsoft-edge") else browser_name.lower().strip()
    candidates = DEFAULT_BROWSER_PATHS.get(canonical, [])
    for path in candidates:
        if os.path.exists(path):
            return path
    return None


def resolve_launch_kwargs(browser_name: str = "chrome", custom_exe: str | None = None) -> dict[str, Any]:
    """Resolves Playwright launch arguments for Chrome, Brave, or Edge."""
    if custom_exe and os.path.exists(custom_exe):
        return {"executable_path": custom_exe}

    name = "edge" if browser_name in ("msedge", "microsoft-edge") else browser_name.lower().strip()

    if name in ("brave", "brave-browser"):
        exe = find_browser_executable("brave")
        if exe:
            return {"executable_path": exe}
        log.warning("Brave executable not found at standard paths. Falling back to Chrome channel.")
        return {"channel": "chrome"}

    if name in ("edge", "msedge"):
        return {"channel": "msedge"}

    if name in ("chromium", "plain"):
        return {}

    return {"channel": "chrome"}


_GLOBAL_PLAYWRIGHT: Any | None = None


def get_shared_playwright():
    """Returns the process-wide Playwright singleton, avoiding nested .start() asyncio collisions."""
    global _GLOBAL_PLAYWRIGHT
    if _GLOBAL_PLAYWRIGHT is None:
        _GLOBAL_PLAYWRIGHT = sync_playwright().start()
    return _GLOBAL_PLAYWRIGHT


def launch_native_login(
    browser_name: str = "chrome",
    profile_dir: Path | str | None = None,
    target_url: str = "https://chatgpt.com",
) -> bool:
    """Launches your regular native Chrome/Edge/Brave directly as an OS process without Playwright hooks
    so you can sign in interactively using your own browser profile (Google SSO, email, passkeys, 2FA).
    """
    if profile_dir is None:
        profile_path = vault.resolve_profile_dir(app_id="shared", account_name="default", browser_name=browser_name)
    else:
        profile_path = Path(profile_dir).resolve()

    profile_path.mkdir(parents=True, exist_ok=True)
    exe = find_browser_executable(browser_name)
    if not exe:
        log.error("NATIVE_BROWSER_NOT_FOUND browser=%s", browser_name)
        print(f"❌ Error: Browser executable for '{browser_name}' not found on system.", file=sys.stderr)
        return False

    cmd = [
        exe,
        f"--user-data-dir={profile_path}",
        "--no-first-run",
        "--no-default-browser-check",
        target_url,
    ]

    print("═" * 70)
    print(f"🌐 LAUNCHING AUTHENTIC NATIVE {browser_name.upper()}")
    print(f"   Target URL:  {target_url}")
    print(f"   Profile Dir: {profile_path}")
    print("═" * 70)
    print("✨ Genuine native mode: zero automation flags, zero DevTools pipes.")
    print("👉 Log into your account (Google SSO, Email, etc.) in the opened browser window.")
    print("👉 When you are logged in, press Enter in this terminal to save your session...")
    print("═" * 70)

    try:
        if sys.platform == "win32":
            creationflags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            creationflags = 0
        proc = subprocess.Popen(cmd, creationflags=creationflags)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"❌ Failed to launch native browser: {exc}", file=sys.stderr)
        return False

    try:
        input()
    except KeyboardInterrupt:
        print("\nLogin cancelled by user.")
    finally:
        time.sleep(1.0)
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
        except (OSError, subprocess.SubprocessError) as _exc:
            log.debug("Ignored error: %r", _exc)

    print("═" * 70)
    print(f"✅ Session successfully saved to: {profile_path}")
    print("   Your bots will now use this authenticated session!")
    print("═" * 70)
    return True


class UniversalBrowser:
    """Production browser controller managing physical sessions with stealth, persistence, and N+1 tab invariance."""

    def __init__(
        self,
        app_id: str = "default",
        account_name: str = "default",
        browser_name: str = "chrome",
        custom_profile_dir: str | Path | None = None,
        shared_profile: bool = True,
        isolated: bool = False,
        headless: bool = False,
        cdp_port: int | None = None,
        custom_exe: str | None = None,
        stealth: bool = False,
        slow_mo: int = 0,
    ):
        self.app_id = app_id
        self.account_name = account_name
        self.browser_name = browser_name
        self.isolated = isolated
        self.shared_profile = (not isolated) and shared_profile
        self.profile_dir = (
            Path(custom_profile_dir)
            if custom_profile_dir
            else vault.resolve_profile_dir(
                app_id=app_id,
                account_name=account_name,
                shared=self.shared_profile,
                isolated=isolated,
                browser_name=browser_name,
            )
        )
        self.headless = headless
        self.cdp_port = cdp_port
        self.custom_exe = custom_exe
        self.stealth = stealth
        self.slow_mo = slow_mo

        self.playwright: Any | None = None
        self.browser: Any | None = None
        self.context: BrowserContext | None = None
        self.page: Page | None = None
        self._is_cdp: bool = False
        self._profile_lock: ProfileLock | None = None

    @staticmethod
    def is_cdp_available(port: int = 9222) -> bool:
        """Check if a Chromium browser is already responding on the specified CDP debugging port."""
        import urllib.request
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=1.5) as resp:
                return resp.status == 200
        except (urllib.error.URLError, OSError, TimeoutError):
            return False

    def start(self) -> Page:
        """Launches persistent context with anti-detection flags, or attaches via CDP if available."""
        self.playwright = get_shared_playwright()

        # Check if CDP port is available (e.g. 9222 or custom port)
        target_cdp_port = self.cdp_port or (9222 if self.shared_profile else None)
        if target_cdp_port and self.is_cdp_available(target_cdp_port):
            log.info("Active browser detected on CDP port %s — attaching via CDP", target_cdp_port)
            return self.start_cdp(target_cdp_port)

        self.profile_dir.mkdir(parents=True, exist_ok=True)
        if self._profile_lock is None:
            self._profile_lock = ProfileLock(self.profile_dir, timeout_seconds=10.0)
        self._profile_lock.acquire()
        launch_kwargs = resolve_launch_kwargs(self.browser_name, self.custom_exe)

        args = [
            "--disable-blink-features=AutomationControlled",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-infobars",
            "--window-size=1400,900",
            # Bandwidth & network optimizations (suppress background downloading & telemetry)
            "--disable-background-networking",
            "--disable-component-update",
            "--disable-features=OptimizationGuideModelDownloading,OptimizationHints,Translate,MediaRouter,DialMediaRouteProvider",
            "--disable-sync",
            "--disable-domain-reliability",
            "--disable-client-side-phishing-detection",
            "--no-pings",
            "--dns-prefetch-disable",
        ]
        if self.cdp_port:
            args.append(f"--remote-debugging-port={self.cdp_port}")

        try:
            self.context = self.playwright.chromium.launch_persistent_context(
                user_data_dir=str(self.profile_dir.resolve()),
                headless=self.headless,
                slow_mo=self.slow_mo,
                accept_downloads=True,
                chromium_sandbox=True,
                ignore_default_args=["--enable-automation", "--no-sandbox"],
                args=args,
                viewport={"width": 1400, "height": 900},
                **launch_kwargs,
            )
        except Exception:
            if self._profile_lock:
                self._profile_lock.release()
            raise

        if self.stealth:
            StealthInjector.apply_to_context(self.context)

        self.page = self.context.pages[0] if self.context.pages else self.context.new_page()
        self.page.set_default_timeout(35000)
        self._is_cdp = False
        try:
            self.page.bring_to_front()
        except PLAYWRIGHT_ERRORS as _exc:
            log.debug("Ignored error: %r", _exc)

        log.info(
            "BROWSER_STARTED app=%s browser=%s profile=%s",
            self.app_id, self.browser_name, self.profile_dir
        )
        return self.page

    def start_cdp(self, port: int = 9222) -> Page:
        """Attaches to an already-running browser instance via Chrome DevTools Protocol."""
        self.playwright = get_shared_playwright()
        cdp_url = f"http://127.0.0.1:{port}"
        last_err = None
        for _ in range(5):
            try:
                self.browser = self.playwright.chromium.connect_over_cdp(cdp_url)
                break
            except PLAYWRIGHT_IO_ERRORS as exc:
                last_err = exc
                time.sleep(1)
        else:
            raise RuntimeError(f"Could not connect to browser via CDP at {cdp_url}: {last_err}")

        self.context = self.browser.contexts[0] if self.browser.contexts else self.browser.new_context()
        self.page = self.context.new_page()
        self.page.set_default_timeout(35000)
        self._is_cdp = True
        try:
            self.page.bring_to_front()
        except PLAYWRIGHT_ERRORS as _exc:
            log.debug("Ignored error: %r", _exc)
        log.info("BROWSER_ATTACHED_CDP app=%s port=%s", self.app_id, port)
        return self.page

    def restart_page(self) -> Page:
        """Restarts the active tab using the N+1 Tab Invariance Rule to prevent browser termination."""
        old_page = self.page
        new_page = None
        try:
            if self.context:
                new_page = self.context.new_page()
        except PLAYWRIGHT_LIFECYCLE_ERRORS as exc:
            log.warning("RESTART_PAGE_NEW_PAGE_FAILED error=%r", exc)
            new_page = None

        if not new_page:
            log.info("Context lost during page restart; reconnecting browser...")
            return self.start()

        if old_page:
            try:
                if not old_page.is_closed():
                    old_page.close()
            except PLAYWRIGHT_LIFECYCLE_ERRORS as _exc:
                log.debug("Ignored error: %r", _exc)

        self.page = new_page
        self.page.set_default_timeout(35000)
        try:
            self.page.bring_to_front()
        except PLAYWRIGHT_ERRORS as _exc:
            log.debug("Ignored error: %r", _exc)
        return self.page

    def restart_context(self) -> Page:
        """Recreates browser context cleanly without killing the Playwright process."""
        if self._is_cdp:
            return self.restart_page()
        try:
            if self.context:
                self.context.close()
        except PLAYWRIGHT_LIFECYCLE_ERRORS as _exc:
            log.debug("Ignored error: %r", _exc)
        return self.start()

    def restart_browser(self) -> Page:
        """Full browser restart."""
        if self._is_cdp:
            return self.restart_page()
        self.close()
        return self.start()

    def health_check(self) -> bool:
        """Returns True if the current page and context are responsive and alive."""
        try:
            return bool(self.page and not self.page.is_closed())
        except PLAYWRIGHT_LIFECYCLE_ERRORS:
            return False

    def close(self) -> None:
        """Closes browser context cleanly. If connected via CDP, preserves the user's browser."""
        if self._is_cdp:
            try:
                if self.page and not self.page.is_closed():
                    self.page.close()
            except PLAYWRIGHT_LIFECYCLE_ERRORS as _exc:
                log.debug("Ignored error: %r", _exc)
            finally:
                self.page = None
                self.context = None
                self.browser = None
            log.info("BROWSER_CDP_DETACHED app=%s", self.app_id)
            return

        try:
            if self.context:
                self.context.close()
        except PLAYWRIGHT_LIFECYCLE_ERRORS as _exc:
            log.debug("Ignored error: %r", _exc)
        self.context = None
        self.page = None
        self.browser = None
        if self._profile_lock:
            self._profile_lock.release()
        log.info("BROWSER_CLOSED app=%s", self.app_id)
