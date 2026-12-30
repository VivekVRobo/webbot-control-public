from __future__ import annotations

import json
import os
import socket
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Self


class EngineLockedError(RuntimeError):
    pass


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        # os.kill(pid, 0) is not a harmless existence probe on Windows.
        # Query the process handle directly and always close it.
        process_query_limited_information = 0x1000
        handle = ctypes.windll.kernel32.OpenProcess(process_query_limited_information, False, pid)
        if not handle:
            # If Windows denies inspection, the safe choice is to preserve the
            # lock; deleting it could allow a second engine onto a live profile.
            return ctypes.windll.kernel32.GetLastError() == 5  # ERROR_ACCESS_DENIED
        try:
            exit_code = wintypes.DWORD()
            if not ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return False
            return exit_code.value == 259  # STILL_ACTIVE
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


class EngineLock:
    def __init__(self, path: Path, profile_path: Path, engine_version: str):
        self.path, self.profile_path, self.engine_version = path, profile_path, engine_version
        self.acquired = False

    def acquire(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"pid": os.getpid(), "hostname": socket.gethostname(),
                   "process_start_time": datetime.now(UTC).isoformat(),
                   "engine_version": self.engine_version, "profile_path": str(self.profile_path)}
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            existing = self._read()
            existing_pid = int(existing.get("pid", -1)) if existing else -1
            if pid_alive(existing_pid):
                raise EngineLockedError(f"Another engine is running (PID {existing_pid}, profile {existing.get('profile_path', 'unknown')}).")
            self.path.unlink(missing_ok=True)
            return self.acquire()
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle)
            handle.flush()
            os.fsync(handle.fileno())
        self.acquired = True

    def _read(self) -> dict:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def release(self) -> None:
        if not self.acquired:
            return
        existing = self._read()
        if int(existing.get("pid", -1)) == os.getpid():
            self.path.unlink(missing_ok=True)
        self.acquired = False

    def __enter__(self) -> Self:
        self.acquire()
        return self

    def __exit__(self, *_: object) -> None:
        self.release()
