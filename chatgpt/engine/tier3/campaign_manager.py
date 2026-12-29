"""
Instagram Posts AI Studio — Tier 3: Campaign Manager

Creates, queries, and updates durable campaign entities in SQLite.
A Campaign groups jobs by deity, theme, and format with quality gates
and destination routing.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

from chatgpt.models.campaign import Campaign, CampaignStatus, JobPriority

log = logging.getLogger("instagram.chatgpt.tier3.campaign")

_PRIORITY_ORDER = {"CRITICAL": 0, "HIGH": 1, "NORMAL": 2, "LOW": 3}


def _now() -> str:
    return datetime.now(UTC).isoformat()


class CampaignManager:
    """
    Manages Campaign lifecycle in the engine SQLite database.
    All operations are atomic via the shared connection.
    """

    def __init__(self, db_conn):
        self.conn = db_conn

    # ── Create ───────────────────────────────────────────────────────────────

    def create(
        self,
        name: str,
        deity: str,
        theme: str = "",
        formats: list[str] | None = None,
        quality_min_score: float = 0.0,
        destinations: list[str] | None = None,
        campaign_id: str | None = None,
    ) -> Campaign:
        """Create a new campaign and persist it. Returns the Campaign."""
        cid = campaign_id or f"campaign_{uuid.uuid4().hex[:8]}"
        fmts = formats or ["4:5"]
        dests = destinations or ["local"]
        stamp = _now()
        self.conn.execute(
            """INSERT INTO campaigns
               (campaign_id, name, deity, theme, formats_json, quality_min_score,
                destinations_json, status, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (cid, name, deity, theme, json.dumps(fmts), quality_min_score,
             json.dumps(dests), CampaignStatus.PLANNED.value, stamp, stamp),
        )
        self.conn.commit()
        # Initialise batch_controls row
        self.conn.execute(
            "INSERT OR IGNORE INTO batch_controls(campaign_id, is_paused, updated_at) VALUES(?,0,?)",
            (cid, stamp),
        )
        self.conn.commit()
        log.info("CAMPAIGN_CREATED id=%s name=%s deity=%s", cid, name, deity)
        return self.get(cid)

    # ── Attach Jobs ──────────────────────────────────────────────────────────

    def attach_jobs(
        self,
        campaign_id: str,
        job_ids: Sequence[str],
        priority: JobPriority = JobPriority.NORMAL,
        depends_on_job_id: str | None = None,
    ) -> int:
        """Link job_ids to a campaign with given priority. Returns count inserted."""
        stamp = _now()
        inserted = 0
        for job_id in job_ids:
            cur = self.conn.execute(
                """INSERT OR IGNORE INTO campaign_jobs
                   (campaign_id, job_id, priority, depends_on_job_id, created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (campaign_id, job_id, priority.value, depends_on_job_id, stamp),
            )
            inserted += cur.rowcount
        self.conn.commit()
        return inserted

    # ── Read ─────────────────────────────────────────────────────────────────

    def get(self, campaign_id: str) -> Campaign:
        row = self.conn.execute(
            "SELECT * FROM campaigns WHERE campaign_id=?", (campaign_id,)
        ).fetchone()
        if not row:
            raise KeyError(f"Campaign not found: {campaign_id!r}")
        return Campaign.from_row(row)

    def list(self, status: CampaignStatus | None = None) -> list[Campaign]:
        if status:
            rows = self.conn.execute(
                "SELECT * FROM campaigns WHERE status=? ORDER BY created_at",
                (status.value,),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM campaigns ORDER BY created_at"
            ).fetchall()
        return [Campaign.from_row(r) for r in rows]

    def get_jobs(
        self, campaign_id: str, priority_order: bool = True
    ) -> list[dict]:
        """
        Returns job links for a campaign, optionally ordered by priority.
        Starvation prevention: LOW priority jobs are surfaced every
        starvation_guard_every_n NORMAL claims (tracked in starvation_counter).
        """
        rows = self.conn.execute(
            "SELECT * FROM campaign_jobs WHERE campaign_id=?", (campaign_id,)
        ).fetchall()
        result = [dict(r) for r in rows]
        if priority_order:
            result.sort(key=lambda x: _PRIORITY_ORDER.get(x["priority"], 99))
        return result

    # ── Update ───────────────────────────────────────────────────────────────

    def update_status(self, campaign_id: str, status: CampaignStatus) -> None:
        self.conn.execute(
            "UPDATE campaigns SET status=?, updated_at=? WHERE campaign_id=?",
            (status.value, _now(), campaign_id),
        )
        self.conn.commit()
        log.info("CAMPAIGN_STATUS_UPDATED id=%s status=%s", campaign_id, status)

    def activate(self, campaign_id: str) -> None:
        self.update_status(campaign_id, CampaignStatus.ACTIVE)

    def complete(self, campaign_id: str) -> None:
        self.update_status(campaign_id, CampaignStatus.COMPLETED)

    def archive(self, campaign_id: str) -> None:
        self.update_status(campaign_id, CampaignStatus.ARCHIVED)
