"""Cross-platform backend protocol for core/desktop/ (Windows UIA implemented; macOS/Linux extension hooks)."""
from __future__ import annotations

import sys
from typing import Any, Protocol


class DesktopBackend(Protocol):
    """Contract allowing future macOS (AXUIElement) and Linux (AT-SPI2/xdotool) backends."""
    name: str

    def list_windows(self, *, include_empty: bool = False, limit: int = 60) -> list[Any]: ...
    def capture_snapshot(self, window: Any, *, max_elements: int = 80, max_depth: int = 6) -> Any: ...
    def capture_screenshot(self, window: Any) -> bytes: ...


class UnsupportedPlatformBackend:
    """Explicit placeholder for non-Windows hosts so imports succeed and errors stay actionable."""

    def __init__(self, platform_name: str | None = None):
        self.name = platform_name or sys.platform

    def _fail(self) -> Any:
        hint = "AXUIElement/pyobjc" if self.name == "darwin" else "AT-SPI2/pyatspi + xdotool"
        raise NotImplementedError(
            f"Native desktop backend for '{self.name}' is not installed yet (recommended adapter: {hint})."
        )

    def list_windows(self, *, include_empty: bool = False, limit: int = 60) -> list[Any]:
        return self._fail()

    def capture_snapshot(self, window: Any, *, max_elements: int = 80, max_depth: int = 6) -> Any:
        return self._fail()

    def capture_screenshot(self, window: Any) -> bytes:
        return self._fail()


def get_platform_backend_name() -> str:
    if sys.platform == "win32":
        return "windows_uia"
    if sys.platform == "darwin":
        return "macos_unsupported"
    return "linux_unsupported"
