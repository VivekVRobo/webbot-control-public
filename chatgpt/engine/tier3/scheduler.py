"""
Instagram Posts AI Studio — Tier 3: Scheduler

Durable schedule management for campaigns. Survives engine restarts.
All schedules are stored in SQLite — never in memory alone.

Supports:
  - ONCE   — one-time run at a specific UTC time
  - RECURRING — cron-style recurring schedule with optional campaign window

Cron parser: Minimal pure-Python evaluator supporting:
  minute hour day-of-month month day-of-week
  with */N interval syntax and exact values (no complex ranges needed here).
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

log = logging.getLogger("instagram.chatgpt.tier3.scheduler")


# ---------------------------------------------------------------------------
# Minimal pure-Python cron evaluator
# ---------------------------------------------------------------------------

def _parse_field(expr: str, value: int, min_v: int, max_v: int) -> bool:
    """Evaluate a single cron field against an integer value."""
    if expr == "*":
        return True
    if expr.startswith("*/"):
        try:
            step = int(expr[2:])
            return value % step == 0
        except ValueError:
            return False
    try:
        return int(expr) == value
    except ValueError:
        return False


def cron_matches(cron_expr: str, dt: datetime) -> bool:
    """
    Returns True if dt matches the cron expression.
    Format: minute hour day month weekday  (5 fields; weekday 0 or 7 = Sunday, 1 = Monday .. 6 = Saturday)
    """
    try:
        parts = cron_expr.strip().split()
        if len(parts) != 5:
            return False
        minute, hour, day, month, weekday = parts
        cron_weekday = (dt.weekday() + 1) % 7  # Python Mon=0..Sun=6 -> Cron Sun=0..Sat=6
        weekday_match = _parse_field(weekday, cron_weekday, 0, 6) or (
            cron_weekday == 0 and weekday == "7"
        )
        return (
            _parse_field(minute,  dt.minute, 0, 59) and
            _parse_field(hour,    dt.hour,   0, 23) and
            _parse_field(day,     dt.day,    1, 31) and
            _parse_field(month,   dt.month,  1, 12) and
            weekday_match
        )
    except Exception:  # noqa: BLE001
        return False


# ---------------------------------------------------------------------------
# Scheduler
# ---------------------------------------------------------------------------

def _now() -> str:
    return datetime.now(UTC).isoformat()


class Scheduler:
    """
    Creates and evaluates durable schedule entries.
    All entries are stored in the schedules table.
    """

    def __init__(self, db_conn):
        self.conn = db_conn

    # ── Create ────────────────────────────────────────────────────────────────

    def schedule_once(self, campaign_id: str, run_at_utc: datetime | str,
                      schedule_id: str | None = None) -> str:
        """Schedule a campaign to run once at run_at_utc."""
        sid = schedule_id or f"sched_{uuid.uuid4().hex[:8]}"
        run_at = run_at_utc.isoformat() if isinstance(run_at_utc, datetime) else run_at_utc
        self.conn.execute(
            """INSERT INTO schedules
               (schedule_id, campaign_id, schedule_type, run_at_utc, active, created_at)
               VALUES (?, ?, 'ONCE', ?, 1, ?)""",
            (sid, campaign_id, run_at, _now()),
        )
        self.conn.commit()
        log.info("SCHEDULE_ONCE created id=%s campaign=%s run_at=%s", sid, campaign_id, run_at)
        return sid

    def schedule_recurring(
        self, campaign_id: str, cron_expr: str,
        window_hours: int = 24, schedule_id: str | None = None
    ) -> str:
        """Schedule a campaign to run on a recurring cron schedule."""
        sid = schedule_id or f"sched_{uuid.uuid4().hex[:8]}"
        self.conn.execute(
            """INSERT INTO schedules
               (schedule_id, campaign_id, schedule_type, cron_expr, window_hours, active, created_at)
               VALUES (?, ?, 'RECURRING', ?, ?, 1, ?)""",
            (sid, campaign_id, cron_expr, window_hours, _now()),
        )
        self.conn.commit()
        log.info("SCHEDULE_RECURRING created id=%s campaign=%s cron=%s", sid, campaign_id, cron_expr)
        return sid

    # ── Query ─────────────────────────────────────────────────────────────────

    def get_due(self, now_utc: datetime | None = None) -> list[dict]:
        """
        Returns schedules that are due to trigger at now_utc.

        ONCE schedules: run_at_utc <= now and not yet triggered.
        RECURRING schedules: cron_matches(now) and haven't triggered this minute.
        """
        now = now_utc or datetime.now(UTC)
        now_str = now.isoformat()
        due: list[dict] = []

        rows = self.conn.execute(
            "SELECT * FROM schedules WHERE active=1"
        ).fetchall()

        for row in rows:
            row_d = dict(row)
            stype = row_d["schedule_type"]

            if stype == "ONCE":
                run_at = row_d.get("run_at_utc")
                if run_at and run_at <= now_str and row_d["trigger_count"] == 0:
                    due.append(row_d)

            elif stype == "RECURRING":
                cron = row_d.get("cron_expr")
                if not cron:
                    continue
                if not cron_matches(cron, now):
                    continue
                # Prevent double-trigger within same minute
                last = row_d.get("last_triggered")
                if last:
                    last_dt = datetime.fromisoformat(last)
                    if (now - last_dt) < timedelta(minutes=1):
                        continue
                due.append(row_d)

        return due

    def mark_triggered(self, schedule_id: str) -> None:
        """Record that a schedule has been triggered (idempotent within a minute)."""
        self.conn.execute(
            """UPDATE schedules
               SET last_triggered=?, trigger_count=trigger_count+1,
                   active=CASE WHEN schedule_type='ONCE' THEN 0 ELSE active END
               WHERE schedule_id=?""",
            (_now(), schedule_id),
        )
        self.conn.commit()
        log.info("SCHEDULE_TRIGGERED id=%s", schedule_id)

    def deactivate(self, schedule_id: str) -> None:
        self.conn.execute(
            "UPDATE schedules SET active=0 WHERE schedule_id=?", (schedule_id,)
        )
        self.conn.commit()

    def list_for_campaign(self, campaign_id: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM schedules WHERE campaign_id=? ORDER BY created_at",
            (campaign_id,),
        ).fetchall()
        return [dict(r) for r in rows]
