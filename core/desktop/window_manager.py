"""Windows top-level window discovery, launching, focusing, and closing via pywinauto UIA."""
from __future__ import annotations

import logging
import subprocess
import sys
import time
from dataclasses import dataclass, field
from typing import Any

from core.desktop.safety import DesktopSafetyGate

log = logging.getLogger("core.desktop.window_manager")


@dataclass
class DesktopWindow:
    handle: int
    title: str
    class_name: str = ""
    process_id: int = 0
    rect: dict[str, int] = field(default_factory=dict)
    backend: str = "uia"

    def to_dict(self) -> dict[str, Any]:
        return {
            "handle": self.handle,
            "title": self.title,
            "class_name": self.class_name,
            "process_id": self.process_id,
            "rect": dict(self.rect),
        }


class WindowManager:
    """Manages native Windows desktop windows lazily importing pywinauto only on win32."""

    @staticmethod
    def _ensure_windows() -> None:
        if sys.platform != "win32":
            raise RuntimeError("Windows UI Automation is only available on win32.")

    @classmethod
    def list_windows(cls, *, include_empty: bool = False, limit: int = 60) -> list[DesktopWindow]:
        cls._ensure_windows()
        windows: list[DesktopWindow] = []
        try:
            import win32gui
            import win32process

            def _enum_cb(hwnd: int, _extra: Any) -> bool:
                if len(windows) >= limit:
                    return False
                if not win32gui.IsWindowVisible(hwnd):
                    return True
                title = (win32gui.GetWindowText(hwnd) or "").strip()
                if not include_empty and not title:
                    return True
                left, top, right, bottom = win32gui.GetWindowRect(hwnd)
                if right <= left or bottom <= top:
                    return True
                _, pid = win32process.GetWindowThreadProcessId(hwnd)
                windows.append(DesktopWindow(
                    handle=int(hwnd),
                    title=title,
                    class_name=str(win32gui.GetClassName(hwnd) or ""),
                    process_id=int(pid or 0),
                    rect={"left": int(left), "top": int(top), "right": int(right), "bottom": int(bottom)},
                ))
                return True

            win32gui.EnumWindows(_enum_cb, None)
            return windows
        except ImportError:
            from pywinauto import Desktop
            desktop = Desktop(backend="uia")
            for win in desktop.windows():
                try:
                    if not win.is_visible():
                        continue
                    title = (win.window_text() or "").strip()
                    if not include_empty and not title:
                        continue
                    r = win.rectangle()
                    windows.append(DesktopWindow(
                        handle=int(win.handle),
                        title=title,
                        class_name=str(win.class_name() or ""),
                        process_id=int(win.process_id() or 0),
                        rect={"left": int(r.left), "top": int(r.top), "right": int(r.right), "bottom": int(r.bottom)},
                    ))
                    if len(windows) >= limit:
                        break
                except Exception as _exc:  # noqa: BLE001
                    log.debug("Skipping item after error: %r", _exc)
                    continue
            return windows

    @classmethod
    def find_window(cls, title_query: str, *, exact: bool = False) -> DesktopWindow | None:
        query = (title_query or "").strip().lower()
        if not query:
            return None
        wins = cls.list_windows(include_empty=False, limit=120)
        for w in wins:
            t = w.title.lower()
            if (exact and t == query) or (not exact and query in t):
                return w
        return None

    @classmethod
    def get_wrapper(cls, window: DesktopWindow | str) -> Any:
        cls._ensure_windows()
        from pywinauto import Application

        win = window if isinstance(window, DesktopWindow) else cls.find_window(window)
        if win is None:
            raise LookupError(f"Desktop window not found: {window!r}")
        app = Application(backend="uia").connect(handle=win.handle)
        return app.window(handle=win.handle)

    @classmethod
    def focus(cls, window: DesktopWindow | str) -> DesktopWindow:
        win = window if isinstance(window, DesktopWindow) else cls.find_window(window)
        if win is None:
            raise LookupError(f"Desktop window not found: {window!r}")
        wrapper = cls.get_wrapper(win)
        try:
            wrapper.restore()
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)
        wrapper.set_focus()
        return win

    @classmethod
    def launch(
        cls,
        exe_or_cmd: str,
        *,
        wait_title: str = "",
        timeout: float = 10.0,
        safety_gate: DesktopSafetyGate | None = None,
        operator_approved: bool = False,
    ) -> tuple[subprocess.Popen[Any], DesktopWindow | None]:
        cls._ensure_windows()
        gate = safety_gate or DesktopSafetyGate()
        dec = gate.check_launch(exe_or_cmd, operator_approved=operator_approved)
        if not dec.allowed:
            raise PermissionError(dec.reason)
        proc = subprocess.Popen([exe_or_cmd], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        found: DesktopWindow | None = None
        if wait_title:
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                found = cls.find_window(wait_title)
                if found is not None:
                    break
                time.sleep(0.35)
        return proc, found

    @classmethod
    def close(cls, window: DesktopWindow | str, *, force: bool = False) -> bool:
        win = window if isinstance(window, DesktopWindow) else cls.find_window(window)
        if win is None:
            return False
        try:
            wrapper = cls.get_wrapper(win)
            wrapper.close()
            return True
        except Exception:  # noqa: BLE001
            if force and win.process_id:
                try:
                    subprocess.run(["taskkill", "/PID", str(win.process_id), "/F"], capture_output=True, timeout=5, check=False)
                    return True
                except (OSError, subprocess.SubprocessError):
                    return False
            return False
