"""
Instagram Posts AI Studio — Tier 3: Resource Monitor

Tracks engine resource state and enforces hard safety limits.
Snapshots are persisted to resource_snapshots table for trend analysis.

Tracked metrics:
  - active_workers    (how many claim_next calls are in-flight)
  - queue_depth       (QUEUED job count)
  - retry_load        (FAILED retryable job count)
  - completed_last_min (jobs completed in last 60 seconds — throughput proxy)
  - memory_mb         (process memory via psutil if available)

Hard limits (from EngineConfig — immutable at runtime):
  - max_workers
  - max_queue_depth
  - max_retry_load
"""

from __future__ import annotations

import logging
import sqlite3
import threading
from datetime import UTC, datetime, timedelta

from chatgpt.models.campaign import ResourceSnapshot

log = logging.getLogger("instagram.chatgpt.tier3.resource")


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _memory_mb() -> float | None:
    """Returns current process RSS memory in MB, or None if psutil not available."""
    try:
        import os

        import psutil
        proc = psutil.Process(os.getpid())
        return round(proc.memory_info().rss / 1_048_576, 2)
    except Exception:  # noqa: BLE001
        return None


class ResourceMonitor:
    """
    Monitors engine resources and enforces hard limits.
    Thread-safe worker count tracking via a lock.
    """

    def __init__(self, db_conn, max_workers: int = 4,
                 max_queue_depth: int = 1000, max_retry_load: int = 50):
        self.conn = db_conn
        self.max_workers = max_workers
        self.max_queue_depth = max_queue_depth
        self.max_retry_load = max_retry_load
        self._active_workers = 0
        self._lock = threading.Lock()

    # ── Worker Tracking ───────────────────────────────────────────────────────

    def worker_started(self) -> None:
        with self._lock:
            self._active_workers += 1

    def worker_finished(self) -> None:
        with self._lock:
            self._active_workers = max(0, self._active_workers - 1)

    def active_worker_count(self) -> int:
        with self._lock:
            return self._active_workers

    # ── Snapshot ─────────────────────────────────────────────────────────────

    def snapshot(self, run_id: str | None = None) -> ResourceSnapshot:
        """
        Captures current resource state, persists to DB, and returns snapshot.
        Never raises — errors are logged and a safe snapshot is returned.
        """
        try:
            queue_depth = self._count_status("QUEUED")
            retry_load = self._count_retryable_failed()
            completed_last_min = self._count_completed_since(
                (datetime.now(UTC) - timedelta(minutes=1)).isoformat()
            )
            mem = _memory_mb()
            active = self.active_worker_count()

            snap = ResourceSnapshot(
                run_id=run_id,
                active_workers=active,
                queue_depth=queue_depth,
                retry_load=retry_load,
                completed_last_min=completed_last_min,
                memory_mb=mem,
            )
            self._persist(snap)
            return snap

        except Exception as exc:  # noqa: BLE001
            log.warning("RESOURCE_SNAPSHOT_FAILED error=%r", exc)
            return ResourceSnapshot(
                run_id=run_id, active_workers=0, queue_depth=0,
                retry_load=0, completed_last_min=0, memory_mb=None,
            )

    def is_within_limits(self, snap: ResourceSnapshot | None = None) -> bool:
        """Returns True if all resources are within hard limits."""
        s = snap or self.snapshot()
        return s.is_within_limits(self.max_workers, self.max_queue_depth, self.max_retry_load)

    # ── Private ───────────────────────────────────────────────────────────────

    def _count_status(self, status: str) -> int:
        try:
            row = self.conn.execute(
                "SELECT COUNT(*) FROM jobs WHERE status=?", (status,)
            ).fetchone()
            return int(row[0]) if row else 0
        except (sqlite3.Error, TypeError, ValueError):
            return 0

    def _count_retryable_failed(self) -> int:
        try:
            row = self.conn.execute(
                "SELECT COUNT(*) FROM jobs WHERE status='FAILED' AND retryable=1"
            ).fetchone()
            return int(row[0]) if row else 0
        except (sqlite3.Error, TypeError, ValueError):
            return 0

    def _count_completed_since(self, since_iso: str) -> int:
        try:
            row = self.conn.execute(
                "SELECT COUNT(*) FROM jobs WHERE status='COMPLETED' AND completed_at >= ?",
                (since_iso,),
            ).fetchone()
            return int(row[0]) if row else 0
        except (sqlite3.Error, TypeError, ValueError):
            return 0

    def _persist(self, snap: ResourceSnapshot) -> None:
        try:
            self.conn.execute(
                """INSERT INTO resource_snapshots
                   (run_id, active_workers, queue_depth, retry_load,
                    completed_last_min, memory_mb, snapshot_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (snap.run_id, snap.active_workers, snap.queue_depth,
                 snap.retry_load, snap.completed_last_min,
                 snap.memory_mb, snap.snapshot_at),
            )
            self.conn.commit()
        except sqlite3.Error as exc:
            log.warning("RESOURCE_PERSIST_FAILED error=%r", exc)
