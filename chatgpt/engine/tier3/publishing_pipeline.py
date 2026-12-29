"""
Instagram Posts AI Studio — Tier 3: Publishing Pipeline

Separates generation success from publishing success.

Pipeline:
    validated artifact → metadata enrichment → versioned filename
    → destination upload → publish record

Destinations (pluggable):
    local — copy artifact to a configured output directory
    (s3, gcs — stubs registered but not implemented yet)

Invariants:
    - Publishing failure NEVER destroys the generated artifact
    - Generation status is NEVER changed by publishing operations
    - Every publish attempt is an auditable publish_records row
"""

from __future__ import annotations

import logging
import shutil
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from chatgpt.models.campaign import PublishRecord, PublishStatus

log = logging.getLogger("instagram.chatgpt.tier3.publish")


def _now() -> str:
    return datetime.now(UTC).isoformat()


# ---------------------------------------------------------------------------
# Destination drivers (pluggable)
# ---------------------------------------------------------------------------

class DestinationDriver:
    """Base class for publish destinations."""
    name: str = "base"

    def upload(self, artifact_path: Path, versioned_name: str,
               campaign_id: str | None) -> Path:
        raise NotImplementedError


class LocalDestination(DestinationDriver):
    """Copies artifact to a local output directory organized by account."""
    name = "local"

    def __init__(self, output_dir: Path):
        self.output_dir = output_dir

    def upload(self, artifact_path: Path, versioned_name: str,
               campaign_id: str | None) -> Path:
        from ..artifacts import resolve_account_folder
        folder = campaign_id or resolve_account_folder(versioned_name)
        sub = self.output_dir / folder
        sub.mkdir(parents=True, exist_ok=True)
        dest = sub / versioned_name
        shutil.copy2(artifact_path, dest)
        return dest


class StubDestination(DestinationDriver):
    """Placeholder for future cloud destinations (S3, GCS, etc.)."""
    def __init__(self, name: str):
        self.name = name

    def upload(self, artifact_path: Path, versioned_name: str,
               campaign_id: str | None) -> Path:
        raise NotImplementedError(
            f"Destination '{self.name}' is not yet implemented. "
            "Register a driver in PublishingPipeline._drivers."
        )


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------

class PublishingPipeline:
    """
    Orchestrates publishing from validated artifact to destination.
    All attempts are recorded in publish_records.
    Publishing failures are non-destructive to the generated artifact.
    """

    def __init__(self, db_conn, output_dir: Path):
        self.conn = db_conn
        self.output_dir = output_dir
        self._drivers: dict[str, DestinationDriver] = {
            "local": LocalDestination(output_dir),
            "s3":    StubDestination("s3"),
            "gcs":   StubDestination("gcs"),
        }

    def register_driver(self, name: str, driver: DestinationDriver) -> None:
        """Register a custom destination driver."""
        self._drivers[name] = driver

    def publish(
        self,
        job_id: str,
        artifact_path: Path,
        destination: str = "local",
        campaign_id: str | None = None,
        attempt: int = 1,
    ) -> PublishRecord:
        """
        Publish artifact_path to destination.
        Returns a PublishRecord regardless of success/failure.
        Never raises — failures are captured in the record.
        The original artifact_path is NEVER deleted.
        """
        record = PublishRecord(
            job_id=job_id,
            campaign_id=campaign_id,
            artifact_path=str(artifact_path),
            destination=destination,
            status=PublishStatus.UPLOADING,
            attempt=attempt,
        )

        driver = self._drivers.get(destination)
        if not driver:
            record.status = PublishStatus.FAILED
            record.error_message = f"Unknown destination: {destination!r}"
            self._save_record(record)
            log.warning("PUBLISH_FAILED job=%s destination=%s error=%s",
                        job_id, destination, record.error_message)
            return record

        versioned_name = self._versioned_name(job_id, artifact_path)
        try:
            record.status = PublishStatus.UPLOADING
            output_path = driver.upload(artifact_path, versioned_name, campaign_id)
            record.status = PublishStatus.PUBLISHED
            record.output_path = str(output_path)
            record.published_at = _now()
            log.info("PUBLISH_SUCCESS job=%s dest=%s output=%s",
                     job_id, destination, output_path)
        except Exception as exc:  # noqa: BLE001
            # Failure recorded — source artifact untouched
            record.status = PublishStatus.FAILED
            record.error_message = str(exc)
            log.warning("PUBLISH_FAILED job=%s dest=%s error=%r", job_id, destination, exc)

        self._save_record(record)
        return record

    def get_records(self, job_id: str) -> list[dict]:
        """Return all publish records for a job."""
        rows = self.conn.execute(
            "SELECT * FROM publish_records WHERE job_id=? ORDER BY id",
            (job_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    # ── Private ───────────────────────────────────────────────────────────────

    def _versioned_name(self, job_id: str, artifact_path: Path) -> str:
        stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
        return f"{job_id}__{stamp}{artifact_path.suffix}"

    def _save_record(self, record: PublishRecord) -> None:
        try:
            self.conn.execute(
                """INSERT INTO publish_records
                   (job_id, campaign_id, artifact_path, destination, status,
                    output_path, error_message, attempt, published_at, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (record.job_id, record.campaign_id, record.artifact_path,
                 record.destination, record.status.value, record.output_path,
                 record.error_message, record.attempt,
                 record.published_at, record.created_at),
            )
            self.conn.commit()
        except sqlite3.Error as exc:
            log.warning("PUBLISH_RECORD_SAVE_FAILED error=%r", exc)
