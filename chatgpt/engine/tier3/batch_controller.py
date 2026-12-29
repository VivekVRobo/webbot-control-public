"""
Instagram Posts AI Studio — Tier 3: Batch Controller

Campaign-level batch operation control.

Operations:
  pause(campaign_id)   — gates new claims; active jobs run to completion
  resume(campaign_id)  — clears pause flag
  cancel(campaign_id)  — QUEUED jobs → SKIPPED
  retry(campaign_id)   — FAILED retryable jobs → QUEUED
  inspect(campaign_id) → BatchStatus (counts by status, priority)
  export(campaign_id)  → CSV job manifest + JSON artifact inventory
  archive(campaign_id) → ARCHIVED status

Invariant: Pause never corrupts active jobs.
           Cancel only touches QUEUED (not IN_PROGRESS) jobs.
"""

from __future__ import annotations

import csv
import json
import logging
from datetime import UTC, datetime
from pathlib import Path

from chatgpt.models.campaign import BatchStatus

log = logging.getLogger("instagram.chatgpt.tier3.batch")


def _now() -> str:
    return datetime.now(UTC).isoformat()


class BatchController:
    """Controls campaign-level batch lifecycle operations."""

    def __init__(self, db_conn):
        self.conn = db_conn

    # ── Pause / Resume ────────────────────────────────────────────────────────

    def pause(self, campaign_id: str, reason: str = "") -> None:
        """
        Sets pause flag for this campaign.
        New claim_next calls should check is_paused() before claiming.
        Does NOT touch any active/in-flight jobs.
        """
        stamp = _now()
        self._ensure_control_row(campaign_id)
        self.conn.execute(
            "UPDATE batch_controls SET is_paused=1, paused_at=?, pause_reason=?, updated_at=? "
            "WHERE campaign_id=?",
            (stamp, reason, stamp, campaign_id),
        )
        self.conn.execute(
            "UPDATE campaigns SET status='PAUSED', updated_at=? WHERE campaign_id=?",
            (stamp, campaign_id),
        )
        self.conn.commit()
        log.info("CAMPAIGN_PAUSED id=%s reason=%s", campaign_id, reason)

    def resume(self, campaign_id: str) -> None:
        """Clears pause flag and returns campaign to ACTIVE status."""
        stamp = _now()
        self._ensure_control_row(campaign_id)
        self.conn.execute(
            "UPDATE batch_controls SET is_paused=0, resumed_at=?, updated_at=? WHERE campaign_id=?",
            (stamp, stamp, campaign_id),
        )
        self.conn.execute(
            "UPDATE campaigns SET status='ACTIVE', updated_at=? WHERE campaign_id=?",
            (stamp, campaign_id),
        )
        self.conn.commit()
        log.info("CAMPAIGN_RESUMED id=%s", campaign_id)

    def is_paused(self, campaign_id: str) -> bool:
        row = self.conn.execute(
            "SELECT is_paused FROM batch_controls WHERE campaign_id=?", (campaign_id,)
        ).fetchone()
        return bool(row and row[0])

    # ── Cancel ────────────────────────────────────────────────────────────────

    def cancel(self, campaign_id: str) -> int:
        """
        Marks all QUEUED jobs in this campaign as SKIPPED.
        Active/in-flight jobs are NOT touched.
        Returns count of cancelled jobs.
        """
        job_ids = self._get_campaign_job_ids(campaign_id)
        if not job_ids:
            return 0
        placeholders = ",".join("?" * len(job_ids))
        stamp = _now()
        cur = self.conn.execute(
            f"UPDATE jobs SET status='SKIPPED', updated_at=? "
            f"WHERE job_id IN ({placeholders}) AND status='QUEUED'",
            [stamp] + list(job_ids),
        )
        self.conn.commit()
        cancelled = cur.rowcount
        log.info("CAMPAIGN_CANCELLED id=%s jobs_cancelled=%d", campaign_id, cancelled)
        return cancelled

    # ── Retry ─────────────────────────────────────────────────────────────────

    def retry(self, campaign_id: str) -> int:
        """
        Requeues all FAILED retryable jobs in this campaign.
        Returns count of requeued jobs.
        """
        job_ids = self._get_campaign_job_ids(campaign_id)
        if not job_ids:
            return 0
        placeholders = ",".join("?" * len(job_ids))
        stamp = _now()
        cur = self.conn.execute(
            f"UPDATE jobs SET status='QUEUED', last_error_code=NULL, last_error=NULL, "
            f"claimed_by=NULL, claim_started_at=NULL, lease_expires_at=NULL, updated_at=? "
            f"WHERE job_id IN ({placeholders}) AND status='FAILED' AND retryable=1",
            [stamp] + list(job_ids),
        )
        self.conn.commit()
        requeued = cur.rowcount
        log.info("CAMPAIGN_RETRY id=%s jobs_requeued=%d", campaign_id, requeued)
        return requeued

    # ── Inspect ───────────────────────────────────────────────────────────────

    def inspect(self, campaign_id: str) -> BatchStatus:
        """Returns detailed status counts for the campaign."""
        job_ids = self._get_campaign_job_ids(campaign_id)
        by_status: dict[str, int] = {}
        by_priority: dict[str, int] = {}

        if job_ids:
            placeholders = ",".join("?" * len(job_ids))
            rows = self.conn.execute(
                f"SELECT status, COUNT(*) FROM jobs "
                f"WHERE job_id IN ({placeholders}) GROUP BY status",
                list(job_ids),
            ).fetchall()
            by_status = {r[0]: r[1] for r in rows}

            prows = self.conn.execute(
                "SELECT priority, COUNT(*) FROM campaign_jobs "
                "WHERE campaign_id=? GROUP BY priority",
                (campaign_id,),
            ).fetchall()
            by_priority = {r[0]: r[1] for r in prows}

        is_paused = self.is_paused(campaign_id)
        return BatchStatus(
            campaign_id=campaign_id,
            is_paused=is_paused,
            total=len(job_ids),
            by_status=by_status,
            by_priority=by_priority,
        )

    # ── Export ────────────────────────────────────────────────────────────────

    def export(self, campaign_id: str, output_dir: Path) -> tuple[Path, Path]:
        """
        Exports job manifest (CSV) and artifact inventory (JSON) for a campaign.
        Returns (manifest_path, inventory_path).
        """
        output_dir.mkdir(parents=True, exist_ok=True)
        job_ids = self._get_campaign_job_ids(campaign_id)
        stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")

        # CSV manifest
        manifest_path = output_dir / f"campaign_{campaign_id}_manifest_{stamp}.csv"
        if job_ids:
            placeholders = ",".join("?" * len(job_ids))
            jobs = self.conn.execute(
                f"SELECT * FROM jobs WHERE job_id IN ({placeholders})", list(job_ids)
            ).fetchall()
            with manifest_path.open("w", newline="", encoding="utf-8") as f:
                if jobs:
                    writer = csv.DictWriter(f, fieldnames=jobs[0].keys())
                    writer.writeheader()
                    writer.writerows([dict(j) for j in jobs])
        else:
            manifest_path.write_text("job_id\n", encoding="utf-8")

        # JSON artifact inventory
        inventory_path = output_dir / f"campaign_{campaign_id}_artifacts_{stamp}.json"
        artifacts: list[dict] = []
        if job_ids:
            placeholders = ",".join("?" * len(job_ids))
            art_rows = self.conn.execute(
                f"SELECT * FROM artifacts WHERE job_id IN ({placeholders})", list(job_ids)
            ).fetchall()
            artifacts = [dict(r) for r in art_rows]
        inventory_path.write_text(
            json.dumps({"campaign_id": campaign_id, "exported_at": _now(),
                        "artifacts": artifacts}, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        log.info("CAMPAIGN_EXPORTED id=%s manifest=%s", campaign_id, manifest_path)
        return manifest_path, inventory_path

    # ── Archive ───────────────────────────────────────────────────────────────

    def archive(self, campaign_id: str) -> None:
        """Move campaign to ARCHIVED status."""
        stamp = _now()
        self.conn.execute(
            "UPDATE campaigns SET status='ARCHIVED', updated_at=? WHERE campaign_id=?",
            (stamp, campaign_id),
        )
        self.conn.commit()
        log.info("CAMPAIGN_ARCHIVED id=%s", campaign_id)

    # ── Private ───────────────────────────────────────────────────────────────

    def _get_campaign_job_ids(self, campaign_id: str) -> list[str]:
        rows = self.conn.execute(
            "SELECT job_id FROM campaign_jobs WHERE campaign_id=?", (campaign_id,)
        ).fetchall()
        return [r[0] for r in rows]

    def _ensure_control_row(self, campaign_id: str) -> None:
        self.conn.execute(
            "INSERT OR IGNORE INTO batch_controls(campaign_id, is_paused, updated_at) VALUES(?,0,?)",
            (campaign_id, _now()),
        )
        self.conn.commit()
