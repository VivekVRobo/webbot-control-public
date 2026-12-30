"""Cross-platform advisory file lock protecting Chromium user-data-dir profiles."""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any, Self

log = logging.getLogger("core.auth.profile_lock")

LOCK_FILENAME = ".webbot_profile.lock"
OWNER_FILENAME = ".webbot_profile.owner.json"


class ProfileLockError(RuntimeError):
    """Raised when a browser profile directory is already locked by another worker/process."""


class ProfileLock:
    """Prevents concurrent Chromium instances from corrupting the same profile directory."""

    def __init__(self, profile_dir: str | Path, timeout_seconds: float = 10.0):
        self.profile_dir = Path(profile_dir).resolve()
        self.lock_path = self.profile_dir / LOCK_FILENAME
        self.owner_path = self.profile_dir / OWNER_FILENAME
        self.timeout_seconds = timeout_seconds
        self._fh: IO[str] | None = None

    @property
    def is_held(self) -> bool:
        return self._fh is not None

    def acquire(self) -> ProfileLock:
        if self._fh is not None:
            return self
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + self.timeout_seconds
        last_err: Exception | None = None

        while True:
            # Lock handle stays open across acquire()/release() and is closed on error or release().
            fh = open(self.lock_path, "a+", encoding="utf-8")  # noqa: SIM115
            try:
                self._lock_file(fh)
                self.owner_path.write_text(json.dumps({
                    "pid": os.getpid(),
                    "acquired_at": datetime.now(UTC).isoformat(),
                    "profile_dir": str(self.profile_dir),
                }), encoding="utf-8")
                self._fh = fh
                log.debug("PROFILE_LOCK_ACQUIRED path=%s pid=%d", self.lock_path, os.getpid())
                return self
            except OSError as exc:
                last_err = exc
                try:
                    fh.close()
                except Exception as _exc:  # noqa: BLE001
                    log.debug("Ignored error: %r", _exc)
                if time.monotonic() >= deadline:
                    owner = self.read_owner(self.profile_dir)
                    raise ProfileLockError(
                        f"Profile '{self.profile_dir}' is locked by another process (owner={owner})"
                    ) from last_err
                time.sleep(0.1)

    def release(self) -> None:
        fh = self._fh
        if fh is None:
            return
        self._fh = None
        try:
            if self.owner_path.exists():
                self.owner_path.unlink()
        except OSError:
            pass
        try:
            self._unlock_file(fh)
        except OSError:
            pass
        try:
            fh.close()
        except OSError:
            pass
        log.debug("PROFILE_LOCK_RELEASED path=%s pid=%d", self.lock_path, os.getpid())

    def __enter__(self) -> Self:
        self.acquire()
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.release()

    @staticmethod
    def read_owner(profile_dir: str | Path) -> dict[str, Any] | None:
        owner_path = Path(profile_dir).resolve() / OWNER_FILENAME
        if not owner_path.exists():
            return None
        try:
            raw = owner_path.read_text(encoding="utf-8").strip()
            return json.loads(raw) if raw else None
        except (OSError, json.JSONDecodeError, ValueError):
            return None

    @staticmethod
    def is_locked(profile_dir: str | Path) -> bool:
        lock = ProfileLock(profile_dir, timeout_seconds=0.0)
        if not lock.lock_path.exists():
            return False
        try:
            lock.acquire()
            lock.release()
            return False
        except ProfileLockError:
            return True

    @staticmethod
    def _lock_file(fh: IO[str]) -> None:
        if os.name == "nt":
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)  # type: ignore[attr-defined]

    @staticmethod
    def _unlock_file(fh: IO[str]) -> None:
        if os.name == "nt":
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)  # type: ignore[attr-defined]
