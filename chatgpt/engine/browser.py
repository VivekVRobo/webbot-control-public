import logging
import os
import sys
from pathlib import Path
from typing import Any

from chatgpt.config import EngineConfig

log = logging.getLogger("chatgpt.browser")


def resolve_browser_launch_args(browser_name: str = "chrome", custom_path: str | None = None) -> dict[str, Any]:
    """Resolves Playwright launch parameters for Chrome, Brave, Edge, or Chromium."""
    if custom_path and os.path.exists(custom_path):
        return {"executable_path": custom_path}

    name = (browser_name or "chrome").lower().strip()
    if name in ("brave", "brave-browser"):
        candidates = [
            r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
            r"C:\Program Files (x86)\BraveSoftware\Brave-Browser\Application\brave.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe"),
        ]
        found = next((p for p in candidates if os.path.exists(p)), None)
        if found:
            return {"executable_path": found}
        log.warning("Brave executable not found at standard paths. Falling back to Chrome channel.")
        return {"channel": "chrome"}

    if name in ("edge", "msedge", "microsoft-edge"):
        return {"channel": "msedge"}

    if name in ("chromium", "plain"):
        return {}

    return {"channel": "chrome"}


class BrowserController:
    """Controls a Playwright browser instance.

    Supports Chrome, Brave, Edge, and Chromium browsers.

    Two modes:
      • **Primary** (default): Launches browser with the user's profile AND
        enables remote debugging so other workers can connect.
      • **Shared / CDP** (`start_shared`): Connects to an already-running
        browser via CDP and opens a new tab. Same cookies, same login,
        zero SingletonLock conflicts.
    """

    def __init__(self, config: EngineConfig, worker_id: str | None = None):
        self.config = config
        self.worker_id = worker_id
        self.playwright: Any | None = None
        self.browser: Any | None = None   # only set when connecting via CDP
        self.context: Any | None = None
        self.page: Any | None = None
        self._is_primary = False   # True when WE launched Chrome
        self._is_cdp = False       # True when connected via CDP
        self._owns_playwright = False

    def _acquire_playwright(self) -> Any:
        """Reuses the process-wide Playwright singleton when available to avoid asyncio collisions."""
        try:
            from core.browser import get_shared_playwright
            self._owns_playwright = False
            return get_shared_playwright()
        except Exception:  # noqa: BLE001
            from playwright.sync_api import sync_playwright
            self._owns_playwright = True
            return sync_playwright().start()

    @property
    def profile_path(self) -> Path:
        return self.config.profile_dir

    @staticmethod
    def _is_cdp_available(port: int = 9222) -> bool:
        """Check if a Chromium browser is already responding on the specified CDP debugging port."""
        import urllib.request
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=1.5) as resp:
                return resp.status == 200
        except (urllib.error.URLError, OSError, TimeoutError):
            return False

    def _launch_native_browser(self, port: int = 9222) -> None:
        """Launch the native everyday browser executable with remote debugging enabled (zero automation flags)."""
        import subprocess
        import time
        launch_kwargs = resolve_browser_launch_args(self.config.browser_name, self.config.browser_executable_path)
        exe = launch_kwargs.get("executable_path")
        if not exe or not Path(exe).exists():
            candidates = [
                r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
                r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            ]
            exe = next((c for c in candidates if Path(c).exists()), None)
        if exe:
            log.info("Launching regular native browser %s with CDP port %s", exe, port)
            cmd = [exe, f"--remote-debugging-port={port}", "https://chatgpt.com/"]
            if sys.platform == "win32":
                creationflags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
            else:
                creationflags = 0
            subprocess.Popen(cmd, creationflags=creationflags)
            for _ in range(30):
                time.sleep(0.5)
                if self._is_cdp_available(port):
                    log.info("Regular native browser CDP endpoint is ready on port %s", port)
                    return

    # ── Primary launch (Worker 1) ─────────────────────────────────────

    def start(self) -> Any:
        """Launch browser (Chrome, Brave, Edge) with the user profile + remote debugging enabled."""
        from .shared_browser import DEFAULT_CDP_PORT, save_cdp_info

        port = self.config.cdp_port or DEFAULT_CDP_PORT

        # Auto-connect if browser is already running on CDP port
        if self.config.cdp_port or self._is_cdp_available(port):
            log.info("Active browser detected on CDP port %s — attaching directly via CDP", port)
            return self.start_shared()

        # If regular system profile is requested, launch native browser without automation flags
        if self.config.use_system_profile or str(self.config.custom_profile_dir or "").lower() == "system":
            self._launch_native_browser(port)
            if self._is_cdp_available(port):
                return self.start_shared()

        self.profile_path.mkdir(parents=True, exist_ok=True)
        self.playwright = self._acquire_playwright()

        browser_kwargs = resolve_browser_launch_args(
            self.config.browser_name,
            self.config.browser_executable_path,
        )

        args = [
            "--disable-blink-features=AutomationControlled",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-infobars",
            "--window-size=1400,900",
            "--disable-background-networking",
            "--disable-component-update",
            "--disable-features=OptimizationGuideModelDownloading,OptimizationHints,Translate,MediaRouter,DialMediaRouteProvider",
            "--disable-sync",
            "--disable-domain-reliability",
            "--disable-client-side-phishing-detection",
            "--no-pings",
            "--dns-prefetch-disable",
            f"--remote-debugging-port={port}",
        ]

        self.context = self.playwright.chromium.launch_persistent_context(
            user_data_dir=str(self.profile_path),
            headless=False,
            accept_downloads=True,
            chromium_sandbox=True,
            ignore_default_args=["--enable-automation", "--no-sandbox"],
            args=args,
            **browser_kwargs,
        )

        if getattr(self.config, "stealth", False):
            try:
                from core.stealth.injector import StealthInjector
                StealthInjector.apply_to_context(self.context)
            except Exception as _exc:  # noqa: BLE001
                log.debug("Ignored error: %r", _exc)

        self.page = self.context.pages[0] if self.context.pages else self.context.new_page()
        self.page.set_default_timeout(self.config.composer_timeout_seconds * 1000)
        self._is_primary = True

        try:
            save_cdp_info(self.config, port, f"http://127.0.0.1:{port}")
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)

        return self.page

    # ── CDP connect (Worker 2+ / Regular Browser Profile) ────────────

    def start_shared(self) -> Any:
        """Connect to an existing Chrome/Brave via CDP and attach to active tab or open a new tab."""
        import time

        from .shared_browser import DEFAULT_CDP_PORT, load_cdp_info

        port = self.config.cdp_port or DEFAULT_CDP_PORT
        if not self._is_cdp_available(port):
            log.info("CDP port %s not currently responding. Auto-launching native browser...", port)
            self._launch_native_browser(port)

        cdp_url = f"http://127.0.0.1:{port}"
        info = load_cdp_info(self.config)
        if info and not self.config.cdp_port:
            cdp_url = info.get("ws_endpoint", cdp_url)

        if not self.playwright:
            self.playwright = self._acquire_playwright()

        if self.browser:
            try:
                self.browser.close()
            except Exception as _exc:  # noqa: BLE001
                log.debug("Ignored error: %r", _exc)
            self.browser = None

        last_err = None
        for attempt in range(8):
            try:
                self.browser = self.playwright.chromium.connect_over_cdp(cdp_url)
                break
            except Exception as exc:  # noqa: BLE001
                last_err = exc
                time.sleep(2)
        else:
            raise RuntimeError(
                f"Could not connect to browser via CDP at {cdp_url}. "
                f"Make sure browser is running with --remote-debugging-port={port}. Last error: {last_err}"
            )

        if self.browser.contexts:
            self.context = self.browser.contexts[0]
        else:
            self.context = self.browser.new_context()

        # Find existing active ChatGPT tab if already open, otherwise open new page
        chatgpt_page = None
        for p in self.context.pages:
            try:
                if "chatgpt.com" in p.url:
                    chatgpt_page = p
                    break
            except Exception as _exc:  # noqa: BLE001
                log.debug("Ignored error: %r", _exc)

        if chatgpt_page:
            log.info("Reusing existing active ChatGPT tab: %s", chatgpt_page.url)
            self.page = chatgpt_page
        else:
            self.page = self.context.new_page()

        self.page.set_default_timeout(self.config.composer_timeout_seconds * 1000)
        self._is_cdp = True
        return self.page

    # ── Utilities ─────────────────────────────────────────────────────

    @staticmethod
    def chromium_available() -> bool:
        from playwright.sync_api import sync_playwright
        playwright = sync_playwright().start()
        try:
            return Path(playwright.chromium.executable_path).exists()
        finally:
            playwright.stop()

    def health_check(self) -> bool:
        try:
            return bool(self.page and not self.page.is_closed())
        except Exception:  # noqa: BLE001
            return False

    # ── Recovery ──────────────────────────────────────────────────────

    def restart_page(self) -> Any:
        old_page = self.page
        new_page = None
        try:
            if self.context:
                new_page = self.context.new_page()
        except Exception:  # noqa: BLE001
            new_page = None

        if not new_page:
            log.info("Browser context was closed or disconnected. Reconnecting via start_shared/start...")
            if self._is_cdp:
                return self.start_shared()
            return self.start()

        if old_page:
            try:
                if not old_page.is_closed():
                    old_page.close()
            except Exception as _exc:  # noqa: BLE001
                log.debug("Ignored error: %r", _exc)

        self.page = new_page
        self.page.set_default_timeout(self.config.composer_timeout_seconds * 1000)
        return self.page

    def restart_context(self) -> Any:
        if self._is_cdp:
            # CDP worker: can't restart the shared context. Just open a fresh tab.
            return self.restart_page()
        if self.context:
            try:
                self.context.close()
            except Exception as _exc:  # noqa: BLE001
                log.debug("Ignored error: %r", _exc)
        if not self.playwright:
            return self.start()
        from .shared_browser import DEFAULT_CDP_PORT
        port = self.config.cdp_port or DEFAULT_CDP_PORT
        browser_kwargs = resolve_browser_launch_args(
            self.config.browser_name,
            self.config.browser_executable_path,
        )
        self.context = self.playwright.chromium.launch_persistent_context(
            user_data_dir=str(self.profile_path),
            headless=self.config.headless,
            accept_downloads=True,
            chromium_sandbox=True,
            ignore_default_args=["--enable-automation", "--no-sandbox"],
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-infobars",
                "--window-size=1400,900",
                f"--remote-debugging-port={port}",
            ],
            **browser_kwargs,
        )
        if getattr(self.config, "stealth", False):
            try:
                from core.stealth.injector import StealthInjector
                StealthInjector.apply_to_context(self.context)
            except Exception as _exc:  # noqa: BLE001
                log.debug("Ignored error: %r", _exc)
        self.page = self.context.pages[0] if self.context.pages else self.context.new_page()
        self.page.set_default_timeout(self.config.composer_timeout_seconds * 1000)
        return self.page

    def restart_browser(self) -> Any:
        if self._is_cdp:
            # CDP worker: never kill the shared browser. Just open a fresh tab.
            return self.restart_page()
        self.close()
        return self.start()

    # ── Cleanup ───────────────────────────────────────────────────────

    def close(self) -> None:
        if self._is_cdp:
            # CDP connection: NEVER terminate the user's regular browser process!
            # Only disconnect Playwright cleanly if we own the instance.
            try:
                if self._owns_playwright and self.playwright:
                    self.playwright.stop()
            except Exception as _exc:  # noqa: BLE001
                log.debug("Ignored error: %r", _exc)
            finally:
                self.page = None
                self.browser = None
                self.context = None
                self.playwright = None
            return

        # Primary worker: close everything and remove CDP info
        from .shared_browser import cleanup_cdp_info
        try:
            if self.context:
                self.context.close()
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)
        finally:
            self.context = self.page = None
            if self._owns_playwright and self.playwright:
                try:
                    self.playwright.stop()
                except Exception as _exc:  # noqa: BLE001
                    log.debug("Ignored error: %r", _exc)
            self.playwright = None
            try:
                cleanup_cdp_info(self.config)
            except Exception as _exc:  # noqa: BLE001
                log.debug("Ignored error: %r", _exc)
