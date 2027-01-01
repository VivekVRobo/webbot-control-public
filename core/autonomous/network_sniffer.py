"""Explicit, page-scoped observation of completed, same-origin JSON requests."""

from __future__ import annotations

import json
from collections import deque
from typing import Any, Self
from urllib.parse import urlsplit

from playwright.sync_api import Frame, Page, Request

from core.errors import PLAYWRIGHT_ERRORS
from core.security.redactor import redact_data

_READ_ERRORS = PLAYWRIGHT_ERRORS + (ValueError, RecursionError, OverflowError)


def _origin(url: str) -> tuple[str, str, int]:
    parsed = urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username is not None:
        raise ValueError("JSON observation requires an HTTP(S) origin without credentials")
    port = parsed.port if parsed.port is not None else (443 if parsed.scheme == "https" else 80)
    return parsed.scheme, parsed.hostname, port


class NetworkSniffer:
    """One opt-in endpoint per page. No extra requests, interception, headers or query strings in results."""

    def __init__(self, page: Page, url: str, path: str, *, capacity: int = 8, max_bytes: int = 256 * 1024):
        if not path.startswith("/") or path.startswith("//") or any(ch in path for ch in "?#\\"):
            raise ValueError("Use a single absolute endpoint path, without query string or fragment")
        if not 1 <= capacity <= 32 or not 1 <= max_bytes <= 1024 * 1024:
            raise ValueError("Invalid JSON buffer limits")
        self.page = page
        self.origin = _origin(url)
        self.path = path
        self.max_bytes = max_bytes
        self._pending: deque[Request] = deque(maxlen=capacity)
        self._records: deque[dict[str, Any]] = deque(maxlen=capacity)
        self._generation = 0
        self.sequence = 0

    @staticmethod
    def current(page: Any) -> NetworkSniffer | None:
        observer = getattr(page, "_webbot_json_observer", None)
        return observer if isinstance(observer, NetworkSniffer) else None

    def __enter__(self) -> Self:
        if self.current(self.page):
            raise RuntimeError("JSON observer already attached")
        self.page.on("framenavigated", self._navigate)
        self.page.on("requestfinished", self._finished)
        self.page._webbot_json_observer = self  # type: ignore[attr-defined]
        return self

    def __exit__(self, *_: object) -> None:
        del self.page._webbot_json_observer  # type: ignore[attr-defined]
        self._pending.clear()
        self._records.clear()
        self.page.remove_listener("requestfinished", self._finished)
        self.page.remove_listener("framenavigated", self._navigate)

    def _navigate(self, frame: Frame) -> None:
        if frame == self.page.main_frame:
            self._generation += 1
            self._pending.clear()
            self._records.clear()

    def _finished(self, request: Request) -> None:
        # Defer all Playwright I/O until polling, outside the event callback.
        try:
            if (
                request.resource_type in {"fetch", "xhr"}
                and request.frame == self.page.main_frame
                and _origin(self.page.url) == self.origin == _origin(request.url)
                and urlsplit(request.url).path == self.path
                and request.redirected_from is None
            ):
                self._pending.append(request)
        except _READ_ERRORS:
            return

    def records(self, *, after: int = 0) -> list[dict[str, Any]]:
        generation = self._generation
        for _ in range(len(self._pending)):
            if not self._pending or generation != self._generation:
                break
            request = self._pending.popleft()
            try:
                response = request.response()
                if not response or not response.ok:
                    continue
                mime = response.headers.get("content-type", "").partition(";")[0].strip().lower()
                if mime != "application/json" and not (mime.startswith("application/") and mime.endswith("+json")):
                    continue
                # Playwright materializes the whole decoded body. Fail closed if its size is unknown.
                if response.headers.get("content-encoding", "identity").lower() != "identity":
                    continue
                size = int(response.headers.get("content-length", "0"))
                if not 0 < size <= self.max_bytes:
                    continue
                raw = response.body()
                if len(raw) != size:
                    continue
                payload = json.loads(raw.decode("utf-8"))
                if not isinstance(payload, (list, dict)) or generation != self._generation:
                    continue
                clean = redact_data(payload)
                json.dumps(clean, allow_nan=False)
                self.sequence += 1
                self._records.append({"sequence": self.sequence, "status": response.status, "data": clean})
            except _READ_ERRORS:
                continue
        return [row for row in self._records if row["sequence"] > after]
