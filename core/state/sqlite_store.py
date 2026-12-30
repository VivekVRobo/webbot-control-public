"""
DATR State — SQLite Implementation of StateStore
Full persistent state machine backed by SQLite with WAL mode.
"""
from __future__ import annotations

import json
import logging
import os
import sqlite3
import time
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime, timedelta

from core.runtime.contracts import (
    Action,
    Artifact,
    CompletionCondition,
    CompletionPolicy,
    Event,
    Mission,
    StepDefinition,
    StepState,
    WorkflowDefinition,
    new_job_id,
    now_iso,
)
from core.security.redactor import redact_data
from core.state.models import Job
from core.state.store import StateStore

logger = logging.getLogger(__name__)


class SQLiteStateStore(StateStore):
    """SQLite-backed persistent state store with WAL mode for concurrency."""

    def __init__(self, db_path: str = "datr_state.db"):
        self.db_path = db_path
        os.makedirs(os.path.dirname(db_path) if os.path.dirname(db_path) else ".", exist_ok=True)
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA busy_timeout=5000")
        self._conn.row_factory = sqlite3.Row
        self._create_tables()

    def _create_tables(self) -> None:
        self._conn.executescript("""
            CREATE TABLE IF NOT EXISTS missions (
                mission_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                workflow_json TEXT NOT NULL,
                concurrency INTEGER DEFAULT 1,
                failure_budget INTEGER DEFAULT 5,
                status TEXT DEFAULT 'pending',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS jobs (
                job_id TEXT PRIMARY KEY,
                mission_id TEXT NOT NULL,
                input_data TEXT NOT NULL,
                idx INTEGER NOT NULL,
                status TEXT DEFAULT 'pending',
                claimed_by TEXT,
                lease_until TEXT,
                heartbeat_at TEXT,
                attempt_count INTEGER DEFAULT 0,
                last_checkpoint_step TEXT,
                idempotency_key TEXT,
                created_at TEXT NOT NULL,
                completed_at TEXT,
                error TEXT,
                artifacts_json TEXT,
                FOREIGN KEY (mission_id) REFERENCES missions(mission_id)
            );

            CREATE TABLE IF NOT EXISTS checkpoints (
                job_id TEXT NOT NULL,
                step_id TEXT NOT NULL,
                state TEXT NOT NULL,
                data_json TEXT DEFAULT '{}',
                timestamp TEXT NOT NULL,
                PRIMARY KEY (job_id, step_id)
            );

            CREATE TABLE IF NOT EXISTS events (
                event_id TEXT PRIMARY KEY,
                mission_id TEXT NOT NULL,
                workflow_id TEXT NOT NULL,
                step_id TEXT,
                event_type TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                payload_json TEXT DEFAULT '{}'
            );

            CREATE INDEX IF NOT EXISTS idx_jobs_mission ON jobs(mission_id);
            CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
            CREATE INDEX IF NOT EXISTS idx_events_mission ON events(mission_id);
            CREATE INDEX IF NOT EXISTS idx_events_type ON events(event_type);
            CREATE INDEX IF NOT EXISTS idx_events_ts ON events(timestamp);
        """)

    # ── Mission ────────────────────────────────────────────────────────

    def create_mission(self, mission: Mission) -> str:
        now = now_iso()
        workflow_json = json.dumps({
            "workflow_id": mission.workflow.workflow_id,
            "name": mission.workflow.name,
            "app_id": mission.workflow.app_id,
            "variables": redact_data(mission.workflow.variables),
            "steps": [asdict(s) for s in mission.workflow.steps],
            "edges": [list(e) for e in mission.workflow.edges],
        })
        self._conn.execute(
            """INSERT INTO missions (mission_id, name, workflow_json, concurrency, failure_budget, status, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, 'pending', ?, ?)""",
            (mission.mission_id, mission.name, workflow_json, mission.concurrency, mission.failure_budget, now, now),
        )
        self._conn.commit()
        logger.info(f"Mission created: {mission.mission_id} ({mission.name})")
        return mission.mission_id

    def list_missions(self, limit: int = 50, status: str | None = None) -> list[dict]:
        if status:
            rows = self._conn.execute(
                "SELECT * FROM missions WHERE status = ? ORDER BY updated_at DESC LIMIT ?",
                (status, limit),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM missions ORDER BY updated_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def load_mission_object(self, mission_id: str) -> Mission | None:
        """Reconstruct a full Mission (including workflow steps & edges) from SQLite."""
        row = self.get_mission(mission_id)
        if not row:
            return None
        wf_raw = json.loads(row["workflow_json"])
        steps: list[StepDefinition] = []
        for s_raw in wf_raw.get("steps", []):
            act_raw = s_raw.get("action", {})
            comp_raw = s_raw.get("completion")
            completion = None
            if isinstance(comp_raw, dict):
                completion = CompletionPolicy(
                    conditions=[CompletionCondition(**c) for c in comp_raw.get("conditions", [])],
                    mode=comp_raw.get("mode", "any"),
                    timeout_seconds=comp_raw.get("timeout_seconds", 30),
                    verify=comp_raw.get("verify", []),
                )
            steps.append(StepDefinition(
                step_id=s_raw["step_id"],
                action=Action(**act_raw),
                preconditions=s_raw.get("preconditions", []),
                completion=completion,
                postconditions=s_raw.get("postconditions", []),
                extract=s_raw.get("extract"),
                on_failure=s_raw.get("on_failure", "retry"),
                max_retries=s_raw.get("max_retries", 3),
            ))
        edges = [tuple(e) for e in wf_raw.get("edges", [])]
        workflow = WorkflowDefinition(
            workflow_id=wf_raw["workflow_id"],
            name=wf_raw["name"],
            app_id=wf_raw.get("app_id", "unknown"),
            steps=steps,
            edges=edges,
            variables=wf_raw.get("variables", {}),
        )
        jobs = self.get_mission_jobs(mission_id)
        return Mission(
            mission_id=row["mission_id"],
            name=row["name"],
            workflow=workflow,
            inputs=[j.input_data for j in jobs],
            concurrency=row["concurrency"],
            failure_budget=row["failure_budget"],
        )

    def get_mission(self, mission_id: str) -> dict | None:
        row = self._conn.execute("SELECT * FROM missions WHERE mission_id = ?", (mission_id,)).fetchone()
        return dict(row) if row else None

    def update_mission_status(self, mission_id: str, status: str) -> None:
        self._conn.execute(
            "UPDATE missions SET status = ?, updated_at = ? WHERE mission_id = ?",
            (status, now_iso(), mission_id),
        )
        self._conn.commit()

    # ── Jobs ───────────────────────────────────────────────────────────

    def create_job(self, mission_id: str, input_data: dict, index: int) -> str:
        job_id = new_job_id()
        now = now_iso()
        self._conn.execute(
            """INSERT INTO jobs (job_id, mission_id, input_data, idx, status, created_at)
               VALUES (?, ?, ?, ?, 'pending', ?)""",
            (job_id, mission_id, json.dumps(input_data), index, now),
        )
        self._conn.commit()
        return job_id

    def claim_job(self, worker_id: str, lease_seconds: int = 300, mission_id: str | None = None, *, exclusive: bool = False) -> Job | None:
        now = now_iso()
        lease_until = (datetime.now(UTC) + timedelta(seconds=lease_seconds)).isoformat()

        if mission_id:
            cursor = self._conn.execute(
                """UPDATE jobs SET status = 'claimed', claimed_by = ?, lease_until = ?,
                       heartbeat_at = ?, attempt_count = attempt_count + 1
                   WHERE job_id = (
                       SELECT job_id FROM jobs WHERE status = 'pending' AND mission_id = ?
                       AND (? = 0 OR NOT EXISTS (
                           SELECT 1 FROM jobs WHERE mission_id = ? AND
                           (status IN ('claimed', 'running') OR status LIKE 'paused%')
                       ))
                       ORDER BY idx ASC LIMIT 1
                   )
                   RETURNING *""",
                (worker_id, lease_until, now, mission_id, int(exclusive), mission_id),
            )
        else:
            cursor = self._conn.execute(
                """UPDATE jobs SET status = 'claimed', claimed_by = ?, lease_until = ?,
                       heartbeat_at = ?, attempt_count = attempt_count + 1
                   WHERE job_id = (
                       SELECT job_id FROM jobs WHERE status = 'pending'
                       ORDER BY idx ASC LIMIT 1
                   )
                   RETURNING *""",
                (worker_id, lease_until, now),
            )
        row = cursor.fetchone()
        self._conn.commit()
        if row:
            return self._row_to_job(row)
        return None

    def pause_job(self, job_id: str, reason: str, pause_state: str = "paused") -> None:
        self._conn.execute(
            """UPDATE jobs SET status = ?, error = ?, claimed_by = NULL, lease_until = NULL
               WHERE job_id = ?""",
            (pause_state, reason, job_id),
        )
        self._conn.commit()

    def release_paused_jobs(self, mission_id: str) -> int:
        cursor = self._conn.execute(
            """UPDATE jobs SET status = 'pending', claimed_by = NULL, lease_until = NULL
               WHERE mission_id = ? AND status LIKE 'paused%'""",
            (mission_id,),
        )
        self._conn.commit()
        return cursor.rowcount

    def heartbeat(self, job_id: str, worker_id: str) -> bool:
        now = now_iso()
        lease_until = (datetime.now(UTC) + timedelta(seconds=300)).isoformat()
        cursor = self._conn.execute(
            """UPDATE jobs SET heartbeat_at = ?, lease_until = ?
               WHERE job_id = ? AND claimed_by = ? AND status IN ('claimed', 'running')""",
            (now, lease_until, job_id, worker_id),
        )
        self._conn.commit()
        return cursor.rowcount > 0

    def completed_artifacts(self, mission_id: str) -> list[tuple[str, list[dict]]]:
        rows = self._conn.execute(
            "SELECT job_id, artifacts_json FROM jobs WHERE mission_id=? AND status='completed' ORDER BY idx",
            (mission_id,),
        )
        return [(row[0], json.loads(row[1] or "[]")) for row in rows]

    def resume_campaign(
        self, mission_id: str, *, retry_failed: bool, replay_safe: Callable[[dict], bool],
        skip_reviewed: str = "",
    ) -> None:
        """Reclaim only expired leases in this campaign. Uncertain writes need human review."""
        with self._conn:
            self._conn.execute("BEGIN IMMEDIATE")
            jobs = self.get_mission_jobs(mission_id)
            if skip_reviewed:
                reviewed = [j for j in jobs if j.status == "paused_review" and j.job_id == skip_reviewed]
                if not reviewed:
                    raise ValueError("Expected the job ID of a paused_review item")
                self._conn.execute(
                    "UPDATE jobs SET status='failed', error='Skipped after review' WHERE job_id=?",
                    (skip_reviewed,),
                )
            for job in jobs:
                expired = job.status in ("claimed", "running") and (job.lease_until or "") < now_iso()
                retry = (retry_failed and job.status == "failed"
                         and job.error != "Skipped after review" and replay_safe(job.input_data))
                paused = job.status.startswith("paused") and job.status != "paused_review"
                if not (expired or paused or retry):
                    continue
                if job.status == "paused_rate_limit":
                    checkpoint = self.get_checkpoint(job.job_id) or {}
                    if checkpoint.get("data", {}).get("resume_at", 0) > time.time():
                        continue
                status = "paused_review" if expired and not replay_safe(job.input_data) else "pending"
                self._conn.execute(
                    """UPDATE jobs SET status=?, claimed_by=NULL, lease_until=NULL, error='',
                           attempt_count=CASE WHEN ? THEN 0 ELSE attempt_count END WHERE job_id=?""",
                    (status, retry, job.job_id),
                )

    def complete_job(self, job_id: str, artifacts: list[Artifact]) -> None:
        now = now_iso()
        arts_json = json.dumps([{
            "artifact_id": a.artifact_id, "type": a.type,
            "path": a.path, "sha256": a.sha256, "content": a.content[:500] if a.content else "",
        } for a in artifacts])
        self._conn.execute(
            """UPDATE jobs SET status = 'completed', completed_at = ?, artifacts_json = ?, error = '', claimed_by = NULL, lease_until = NULL
               WHERE job_id = ?""",
            (now, arts_json, job_id),
        )
        self._conn.commit()
        logger.info(f"Job completed: {job_id} with {len(artifacts)} artifact(s)")

    def fail_job(self, job_id: str, error: str, retryable: bool) -> None:
        status = "pending" if retryable else "failed"
        self._conn.execute(
            """UPDATE jobs SET status = ?, error = ?, claimed_by = NULL, lease_until = NULL
               WHERE job_id = ?""",
            (status, error, job_id),
        )
        self._conn.commit()
        logger.warning(f"Job {'retryable' if retryable else 'failed'}: {job_id} — {error}")

    def get_job(self, job_id: str) -> Job | None:
        row = self._conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
        return self._row_to_job(row) if row else None

    def get_mission_jobs(self, mission_id: str) -> list[Job]:
        rows = self._conn.execute(
            "SELECT * FROM jobs WHERE mission_id = ? ORDER BY idx", (mission_id,)
        ).fetchall()
        return [self._row_to_job(r) for r in rows]

    # ── Checkpoints ────────────────────────────────────────────────────

    def checkpoint(self, job_id: str, step_id: str, state: StepState, data: dict) -> None:
        now = now_iso()
        safe_data = redact_data(data)
        self._conn.execute(
            """INSERT OR REPLACE INTO checkpoints (job_id, step_id, state, data_json, timestamp)
               VALUES (?, ?, ?, ?, ?)""",
            (job_id, step_id, state.value, json.dumps(safe_data), now),
        )
        job_status = state.value if state.value.startswith("paused") else "running"
        self._conn.execute(
            "UPDATE jobs SET last_checkpoint_step = ?, status = ? WHERE job_id = ?",
            (step_id, job_status, job_id),
        )
        self._conn.commit()

    def get_checkpoint(self, job_id: str) -> dict | None:
        row = self._conn.execute(
            """SELECT * FROM checkpoints WHERE job_id = ?
               ORDER BY timestamp DESC LIMIT 1""",
            (job_id,),
        ).fetchone()
        if row:
            return {
                "job_id": row["job_id"],
                "step_id": row["step_id"],
                "state": row["state"],
                "data": json.loads(row["data_json"]),
                "timestamp": row["timestamp"],
            }
        return None

    # ── Events ─────────────────────────────────────────────────────────

    def emit_event(self, event: Event) -> None:
        self._conn.execute(
            """INSERT INTO events (event_id, mission_id, workflow_id, step_id, event_type, timestamp, payload_json)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (event.event_id, event.mission_id, event.workflow_id,
             event.step_id, event.event_type, event.timestamp,
             json.dumps(event.payload)),
        )
        self._conn.commit()

    def get_events(self, mission_id: str, since: str | None = None) -> list[Event]:
        if since:
            rows = self._conn.execute(
                "SELECT * FROM events WHERE mission_id = ? AND timestamp > ? ORDER BY timestamp",
                (mission_id, since),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM events WHERE mission_id = ? ORDER BY timestamp",
                (mission_id,),
            ).fetchall()
        return [Event(
            event_id=r["event_id"], mission_id=r["mission_id"],
            workflow_id=r["workflow_id"], step_id=r["step_id"],
            event_type=r["event_type"], timestamp=r["timestamp"],
            payload=json.loads(r["payload_json"]),
        ) for r in rows]

    # ── Recovery ───────────────────────────────────────────────────────

    def recover_expired_leases(self, max_age_seconds: int = 0) -> list[Job]:
        cutoff = (datetime.now(UTC) - timedelta(seconds=max_age_seconds)).isoformat()
        rows = self._conn.execute(
            """SELECT * FROM jobs
               WHERE status IN ('claimed', 'running')
                 AND (
                     (lease_until IS NOT NULL AND lease_until < ?)
                     OR (lease_until IS NULL AND created_at < ?)
                 )""",
            (cutoff, cutoff),
        ).fetchall()

        recovered = []
        for row in rows:
            job = self._row_to_job(row)
            self._conn.execute(
                """UPDATE jobs SET status = 'pending', claimed_by = NULL,
                       lease_until = NULL WHERE job_id = ?""",
                (job.job_id,),
            )
            recovered.append(job)
            logger.warning(f"Recovered expired lease: {job.job_id} (was claimed by {job.claimed_by})")

        if recovered:
            self._conn.commit()
        return recovered

    def reconcile_interrupted_missions(self, max_age_seconds: int = 0) -> dict[str, int]:
        """Reclaim expired job leases and mark orphaned 'running' missions as 'interrupted'."""
        recovered_jobs = self.recover_expired_leases(max_age_seconds=max_age_seconds)
        rows = self._conn.execute("SELECT mission_id FROM missions WHERE status = 'running'").fetchall()
        interrupted_missions = 0
        for row in rows:
            mid = row["mission_id"]
            active_cnt = self._conn.execute(
                "SELECT COUNT(*) FROM jobs WHERE mission_id = ? AND status IN ('claimed', 'running')",
                (mid,),
            ).fetchone()[0]
            if active_cnt == 0:
                self.update_mission_status(mid, "interrupted")
                interrupted_missions += 1
        return {"recovered_jobs": len(recovered_jobs), "interrupted_missions": interrupted_missions}

    def get_stuck_counts(self) -> dict[str, int]:
        missions = self._conn.execute("SELECT COUNT(*) FROM missions WHERE status = 'running'").fetchone()[0]
        jobs = self._conn.execute("SELECT COUNT(*) FROM jobs WHERE status IN ('claimed', 'running')").fetchone()[0]
        paused = self._conn.execute("SELECT COUNT(*) FROM jobs WHERE status LIKE 'paused%'").fetchone()[0]
        return {"running_missions": missions, "running_jobs": jobs, "paused_jobs": paused}

    # ── Summary ────────────────────────────────────────────────────────

    def get_mission_summary(self, mission_id: str) -> dict:
        """Get a summary of mission progress."""
        mission = self.get_mission(mission_id)
        if not mission:
            return {"error": "Mission not found"}

        jobs = self.get_mission_jobs(mission_id)
        status_counts: dict[str, int] = {}
        for j in jobs:
            status_counts[j.status] = status_counts.get(j.status, 0) + 1

        return {
            "mission_id": mission_id,
            "name": mission["name"],
            "status": mission["status"],
            "total_jobs": len(jobs),
            "progress": status_counts,
            "completed": status_counts.get("completed", 0),
            "failed": status_counts.get("failed", 0),
            "pending": status_counts.get("pending", 0),
            "running": status_counts.get("claimed", 0) + status_counts.get("running", 0),
        }

    # ── Helpers ────────────────────────────────────────────────────────

    @staticmethod
    def _row_to_job(row: sqlite3.Row) -> Job:
        return Job(
            job_id=row["job_id"],
            mission_id=row["mission_id"],
            input_data=json.loads(row["input_data"]),
            index=row["idx"],
            status=row["status"],
            claimed_by=row["claimed_by"],
            lease_until=row["lease_until"],
            heartbeat_at=row["heartbeat_at"],
            attempt_count=row["attempt_count"],
            last_checkpoint_step=row["last_checkpoint_step"],
            idempotency_key=row["idempotency_key"],
            created_at=row["created_at"],
            completed_at=row["completed_at"],
            error=row["error"],
        )

    def close(self) -> None:
        self._conn.close()
