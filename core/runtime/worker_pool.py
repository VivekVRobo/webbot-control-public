"""Managed browser context pool with recycling caps and per-profile lock serialization."""
from __future__ import annotations

import logging
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from core.browser import UniversalBrowser
from core.errors import PLAYWRIGHT_LIFECYCLE_IO_ERRORS

log = logging.getLogger("core.runtime.worker_pool")


class BrowserWorkerPool:
    """Reuses persistent browser instances safely across tasks with max-task recycling."""

    def __init__(self, *, max_tasks_per_context: int = 50, headless: bool = True, browser_name: str = "chrome"):
        self.max_tasks_per_context = max_tasks_per_context
        self.headless = headless
        self.browser_name = browser_name
        self._lock = threading.Lock()
        self._pool: dict[str, UniversalBrowser] = {}
        self._task_counts: dict[str, int] = {}

    @contextmanager
    def acquire(
        self,
        app_id: str = "default",
        account_name: str = "default",
        *,
        isolated: bool = False,
        custom_profile_dir: str | Path | None = None,
    ) -> Iterator[Any]:
        profile_tag = str(Path(custom_profile_dir).resolve()).lower() if custom_profile_dir else ""
        key = f"{app_id}:{account_name}:{'iso' if isolated else 'shared'}:{profile_tag}"
        with self._lock:
            browser = self._pool.get(key)
            count = self._task_counts.get(key, 0)
            if browser is None or not browser.health_check() or count >= self.max_tasks_per_context:
                if browser is not None:
                    try:
                        browser.close()
                    except PLAYWRIGHT_LIFECYCLE_IO_ERRORS as _exc:
                        log.debug("Ignored error: %r", _exc)
                browser = UniversalBrowser(
                    app_id=app_id,
                    account_name=account_name,
                    browser_name=self.browser_name,
                    custom_profile_dir=custom_profile_dir,
                    shared_profile=not isolated,
                    isolated=isolated,
                    headless=self.headless,
                )
                browser.start()
                self._pool[key] = browser
                self._task_counts[key] = 0
                log.info("WORKER_POOL_STARTED key=%s", key)
            self._task_counts[key] = self._task_counts.get(key, 0) + 1
            yield browser.page

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                k: {"healthy": b.health_check(), "tasks_served": self._task_counts.get(k, 0)}
                for k, b in self._pool.items()
            }

    def close_all(self) -> None:
        with self._lock:
            for k, browser in list(self._pool.items()):
                try:
                    browser.close()
                except PLAYWRIGHT_LIFECYCLE_IO_ERRORS as _exc:
                    log.debug("Ignored error: %r", _exc)
                log.info("WORKER_POOL_CLOSED key=%s", k)
            self._pool.clear()
            self._task_counts.clear()
