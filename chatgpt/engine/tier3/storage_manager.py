"""
Instagram Posts AI Studio — Tier 3: Storage & Retention Manager

Classifies artifacts and enforces retention policies.

Storage Classes & Retention Policies:
  - FINAL      : Published/approved output — kept forever (NULL retain_until)
  - SOURCE     : Immutable raw generated source artifact — kept forever
  - DIAGNOSTIC : Screenshots, HTML dumps for failed jobs — default 30 days
  - FAILED     : Quarantined / rejected artifacts — default 14 days
  - AUDIT      : Event logs, failure fingerprints — default 90 days
  - TEMPORARY  : Intermediate in-flight temp files — default 1 day

Invariants:
  - Never deletes FINAL or SOURCE artifacts.
  - Never deletes forensic evidence within retention window.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

from chatgpt.models.campaign import StorageClass

log = logging.getLogger("instagram.chatgpt.tier3.storage")


def _now() -> str:
    return datetime.now(UTC).isoformat()


class StorageManager:
    """
    Manages storage classification and retention cleanup policies.
    Metadata persisted in SQLite table storage_catalog.
    """

    def __init__(self, db_conn, config):
        self.conn = db_conn
        self.config = config
        self.retention_map: dict[StorageClass, int | None] = {
            StorageClass.FINAL: None,
            StorageClass.SOURCE: None,
            StorageClass.DIAGNOSTIC: config.retention_days_diagnostic,
            StorageClass.FAILED: config.retention_days_failed,
            StorageClass.AUDIT: config.retention_days_audit,
            StorageClass.TEMPORARY: config.retention_days_temporary,
        }

    def classify(self, path: Path, storage_class: StorageClass, job_id: str | None = None) -> None:
        """
        Classifies an artifact and records it in storage_catalog.
        Computes retain_until based on retention policy.
        """
        days = self.retention_map.get(storage_class)
        retain_until = (
            (datetime.now(UTC) + timedelta(days=days)).isoformat()
            if days is not None
            else None
        )
        stamp = _now()
        self.conn.execute(
            """INSERT OR REPLACE INTO storage_catalog
               (job_id, path, storage_class, retain_until, classified_at)
               VALUES (?, ?, ?, ?, ?)""",
            (job_id, str(path), storage_class.value, retain_until, stamp),
        )
        self.conn.commit()
        log.debug("STORAGE_CLASSIFIED path=%s class=%s retain_until=%s", path, storage_class.value, retain_until)

    def apply_retention_policy(self) -> int:
        """
        Deletes files whose retain_until date has passed.
        Never touches FINAL or SOURCE files.
        Returns count of files unlinked.
        """
        now_str = _now()
        rows = self.conn.execute(
            "SELECT id, path, storage_class FROM storage_catalog "
            "WHERE retain_until IS NOT NULL AND retain_until <= ?",
            (now_str,),
        ).fetchall()

        deleted_count = 0
        for row in rows:
            row_id, file_path_str, s_class = row["id"], row["path"], row["storage_class"]
            if s_class in (StorageClass.FINAL.value, StorageClass.SOURCE.value):
                continue
            path = Path(file_path_str)
            try:
                if path.exists() and path.is_file():
                    path.unlink()
                    log.info("RETENTION_DELETED path=%s class=%s", path, s_class)
                deleted_count += 1
                self.conn.execute("DELETE FROM storage_catalog WHERE id=?", (row_id,))
            except OSError as exc:
                log.warning("RETENTION_DELETE_FAILED path=%s error=%r", path, exc)

        self.conn.commit()
        return deleted_count

    def get_catalog(self, storage_class: StorageClass | None = None) -> list[dict]:
        """Query storage catalog entries."""
        if storage_class:
            rows = self.conn.execute(
                "SELECT * FROM storage_catalog WHERE storage_class=?",
                (storage_class.value,),
            ).fetchall()
        else:
            rows = self.conn.execute("SELECT * FROM storage_catalog").fetchall()
        return [dict(r) for r in rows]
