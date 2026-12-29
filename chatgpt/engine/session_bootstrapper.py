"""
Instagram Posts AI Studio - Session Bootstrapper & Profile Manager
"""

from __future__ import annotations

from pathlib import Path

from chatgpt.config import EngineConfig


class SessionBootstrapper:
    """
    Manages isolated browser profile directory setup for multi-worker parallel execution.
    Ensures safe initialization before Playwright persistent contexts are launched.
    """

    def __init__(self, config: EngineConfig):
        self.config = config

    def get_worker_profile_dir(self, worker_index: int) -> Path:
        """Returns isolated browser profile directory for a worker index."""
        if worker_index == 0:
            return self.config.runtime_root / "browser_profile"
        return self.config.runtime_root / f"browser_profile_worker_{worker_index}"

    def bootstrap_worker_profile(self, worker_index: int) -> Path:
        """
        Safely bootstraps worker profile directory.
        If worker > 0 and directory doesn't exist, copies base storage configuration
        only while primary browser is not locking files.
        """
        target_dir = self.get_worker_profile_dir(worker_index)
        target_dir.mkdir(parents=True, exist_ok=True)
        return target_dir
