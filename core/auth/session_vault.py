"""
Session Vault & Profile Manager
Maintains isolated browser profile directories, multi-account workspaces,
and session validation locks across web applications.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

log = logging.getLogger("core.auth.vault")

ROOT_PROFILES_DIR = Path.cwd() / "profiles"


class SessionVault:
    """Manages isolated browser profiles per application and account."""

    def __init__(self, root_dir: Path | str | None = None):
        self.root_dir = Path(root_dir) if root_dir else ROOT_PROFILES_DIR
        # resolve_profile_dir creates parents on demand. CLI imports must stay read-only.

    def resolve_profile_dir(
        self,
        app_id: str,
        account_name: str = "default",
        shared: bool = True,
        isolated: bool = False,
        custom_profile: str | Path | None = None,
        browser_name: str = "chrome",
    ) -> Path:
        """Resolves the profile path for an app, account, shared profile, or custom directory.

        Default Behavior (Zero Flags):
            - Chrome uses the unified shared profile: `profiles/shared/<account_name>` (default: 'default')
              This means all logins (Google, Claude, Gemini, ChatGPT, etc.) are available across all apps by default.

        Alternative Accounts / Multi-Profile:
            - Specifying `--account share1` or `--account share2` uses `profiles/shared/share1` or `profiles/shared/share2`.
            - Specifying `--browser edge` or `--browser brave` uses `profiles/edge/<account_name>` or `profiles/brave/<account_name>`.
            - Specifying `--isolated` forces a dedicated per-app profile: `profiles/<app_id>/<account_name>`.
            - Specifying `--profile <name>` uses `profiles/<name>/<account_name>`.
        """
        clean_acc = re.sub(r"[^a-zA-Z0-9_-]", "_", account_name.lower().strip()) if account_name else "default"
        clean_browser = re.sub(r"[^a-zA-Z0-9_-]", "_", browser_name.lower().strip()) if browser_name else "chrome"
        if clean_browser == "msedge":
            clean_browser = "edge"

        # 1. Custom profile explicitly passed via --profile
        if custom_profile:
            if custom_profile == "shared":
                target = self.root_dir / "shared" / clean_acc
            else:
                p = Path(custom_profile)
                if not p.is_absolute() and len(p.parts) == 1:
                    clean_name = re.sub(r"[^a-zA-Z0-9_-]", "_", str(custom_profile).lower().strip())
                    target = self.root_dir / clean_name / clean_acc
                else:
                    target = p if p.is_absolute() else Path.cwd() / p
            target.mkdir(parents=True, exist_ok=True)
            return target

        # 2. Explicit isolated per-app profile requested via --isolated
        if isolated:
            clean_app = re.sub(r"[^a-zA-Z0-9_-]", "_", app_id.lower().strip())
            target = self.root_dir / clean_app / clean_acc
            target.mkdir(parents=True, exist_ok=True)
            return target

        # 3. Non-Chrome browser (Edge, Brave) -> segregated by browser engine
        if clean_browser not in ("chrome", "chromium", "google-chrome"):
            target = self.root_dir / clean_browser / clean_acc
            target.mkdir(parents=True, exist_ok=True)
            return target

        # 4. Default: unified Chrome shared profile (profiles/shared/<account_name>)
        # account_name="default" -> profiles/shared/default (where Gemini, Claude, Google cookies live!)
        # account_name="share1" -> profiles/shared/share1
        # account_name="share2" -> profiles/shared/share2
        target = self.root_dir / "shared" / clean_acc
        target.mkdir(parents=True, exist_ok=True)
        return target

    def list_accounts_for_app(self, app_id: str) -> list[str]:
        """Lists existing account profiles for a given app ID."""
        clean_app = re.sub(r"[^a-zA-Z0-9_-]", "_", app_id.lower().strip())
        app_dir = self.root_dir / clean_app
        if not app_dir.exists():
            return []
        return [d.name for d in app_dir.iterdir() if d.is_dir()]

    def list_all_apps_with_profiles(self) -> dict[str, list[str]]:
        """Returns mapping of all apps to their active account profiles."""
        result: dict[str, list[str]] = {}
        if not self.root_dir.exists():
            return result
        for app_dir in self.root_dir.iterdir():
            if app_dir.is_dir():
                result[app_dir.name] = [acc.name for acc in app_dir.iterdir() if acc.is_dir()]
        return result


# Global default vault
vault = SessionVault()
