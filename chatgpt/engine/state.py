from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from chatgpt.config import EngineConfig
from chatgpt.models import ArtifactMetadata, ImageJob, JobStatus, SourceSnapshot
from chatgpt.models.events import ACTIVE_STATES, can_transition


def now() -> str:
    return datetime.now(UTC).isoformat()


class StateError(RuntimeError):
    pass


class LeaseOwnershipLostError(StateError):
    """Raised when a worker attempts to finish a job whose lease expired and was claimed by another worker."""


class StateStore:
    """SQLite source of truth. All state-changing multi-step operations are atomic."""

    def __init__(self, config: EngineConfig):
        self.config = config
        self.config.ensure_runtime_dirs()
        self.conn = sqlite3.connect(config.database_path, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.execute("PRAGMA busy_timeout = 5000")
        self.conn.execute("PRAGMA synchronous = NORMAL")
        self._migrate()

    def close(self) -> None:
        self.conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            yield self.conn
        except Exception:
            self.conn.execute("ROLLBACK")
            raise
        else:
            self.conn.execute("COMMIT")

    def _migrate(self) -> None:
        self.conn.execute("CREATE TABLE IF NOT EXISTS schema_metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        known = [int(p.name.split("_", 1)[0]) for p in self.config.migrations_dir.glob("*.sql")]
        current_row = self.conn.execute("SELECT value FROM schema_metadata WHERE key='schema_version'").fetchone()
        current = int(current_row[0]) if current_row else 0
        latest = max(known, default=0)
        if current > latest:
            raise StateError(f"Database schema {current} is newer than this engine supports ({latest}).")
        for migration in sorted(self.config.migrations_dir.glob("*.sql")):
            version = int(migration.name.split("_", 1)[0])
            if version <= current:
                continue
            # sqlite3.executescript controls transaction boundaries itself, so embed the
            # migration marker in the same explicit transaction.
            script = migration.read_text(encoding="utf-8")
            script += f"\nINSERT OR REPLACE INTO schema_metadata(key, value) VALUES('schema_version', '{version}');\n"
            self.conn.executescript("BEGIN IMMEDIATE;\n" + script + "COMMIT;\n")

    def record_snapshot(self, snapshot: SourceSnapshot) -> int:
        with self.transaction() as conn:
            conn.execute(
                """INSERT OR IGNORE INTO source_snapshots
                (source_type,source_path,sha256,size_bytes,modified_time,schema_version,discovered_count,normalized_count,created_at)
                VALUES(?,?,?,?,?,?,?,?,?)""",
                (snapshot.source_type, str(snapshot.source_path), snapshot.sha256, snapshot.size_bytes,
                 snapshot.modified_time, snapshot.schema_version, snapshot.discovered_count,
                 snapshot.normalized_count, now()),
            )
            row = conn.execute("SELECT id FROM source_snapshots WHERE source_path=? AND sha256=?",
                               (str(snapshot.source_path), snapshot.sha256)).fetchone()
            return int(row["id"])

    def import_jobs(self, snapshot_id: int, jobs: Sequence[ImageJob]) -> int:
        inserted = 0
        with self.transaction() as conn:
            for job in jobs:
                cursor = conn.execute(
                    """INSERT OR IGNORE INTO jobs
                    (job_id,source_snapshot_id,source_type,source_file,source_index,source_record_id,project_id,sequence_id,sequence_index,
                     visual_prompt,negative_prompt,requested_format,requested_aspect_ratio,final_prompt,prompt_hash,status,created_at,updated_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (job.job_id, snapshot_id, job.source_type, job.source_file, job.source_index, job.source_record_id,
                     job.project_id, job.sequence_id, job.sequence_index, job.visual_prompt, job.negative_prompt,
                     job.requested_format, job.requested_aspect_ratio, job.final_prompt, job.prompt_hash,
                     JobStatus.QUEUED.value, now(), now()),
                )
                inserted += cursor.rowcount
            self._event(conn, None, None, "JOBS_IMPORTED", payload={"snapshot_id": snapshot_id, "inserted": inserted})
        return inserted

    def _event(self, conn: sqlite3.Connection, run_id: str | None, job_id: str | None, event_type: str,
               old: JobStatus | None = None, new: JobStatus | None = None, payload: dict[str, Any] | None = None) -> None:
        conn.execute("INSERT INTO events(run_id,job_id,event_type,old_status,new_status,payload_json,created_at) VALUES(?,?,?,?,?,?,?)",
                     (run_id, job_id, event_type, old.value if old else None, new.value if new else None,
                      json.dumps(payload or {}, ensure_ascii=False), now()))

    def event(self, run_id: str | None, job_id: str | None, event_type: str, payload: dict[str, Any] | None = None) -> None:
        with self.transaction() as conn:
            self._event(conn, run_id, job_id, event_type, payload=payload)

    def create_run(self, mode: str, engine_version: str) -> str:
        run_id = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:4]}"
        with self.transaction() as conn:
            conn.execute("INSERT INTO runs(run_id,started_at,mode,engine_version,status) VALUES(?,?,?,?,?)",
                         (run_id, now(), mode, engine_version, "RUNNING"))
            self._event(conn, run_id, None, "RUN_STARTED", payload={"mode": mode})
        return run_id

    def finish_run(self, run_id: str, status: str, report_path: Path | None = None) -> None:
        with self.transaction() as conn:
            conn.execute("UPDATE runs SET ended_at=?, status=?, report_path=? WHERE run_id=?",
                         (now(), status, str(report_path) if report_path else None, run_id))
            self._event(conn, run_id, None, "RUN_FINISHED", payload={"status": status})

    def transition(self, job_id: str, new_status: JobStatus, run_id: str | None = None,
                   *, error_code: str | None = None, error: str | None = None,
                   retryable: bool | None = None) -> None:
        with self.transaction() as conn:
            row = conn.execute("SELECT status FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            if not row:
                raise StateError(f"Unknown job: {job_id}")
            old = JobStatus(row["status"])
            if old != new_status and not can_transition(old, new_status):
                raise StateError(f"Invalid transition {old} -> {new_status} for {job_id}")
            stamp = now()
            completed = stamp if new_status in {JobStatus.COMPLETED, JobStatus.SKIPPED} else None
            conn.execute("""UPDATE jobs SET status=?, last_error_code=COALESCE(?,last_error_code), last_error=COALESCE(?,last_error),
                         retryable=COALESCE(?,retryable), completed_at=COALESCE(?,completed_at), updated_at=? WHERE job_id=?""",
                         (new_status.value, error_code, error, int(retryable) if retryable is not None else None,
                          completed, stamp, job_id))
            self._event(conn, run_id, job_id, "STATE_CHANGED", old, new_status,
                        {"error_code": error_code, "error": error, "retryable": retryable})

    def claim_next(self, worker_id: str, run_id: str, *, job_id: str | None = None,
                   source_types: Sequence[str] | None = None, retry_failed: bool = False,
                   deity: str | None = None) -> sqlite3.Row | None:
        curr_time = now()
        active_states = "('VALIDATING','PROMPT_READY','BROWSER_READY','SESSION_VALID','COMPOSER_READY','PROMPT_SUBMITTED','GENERATION_WAITING','IMAGE_DETECTED','IMAGE_DOWNLOADING','IMAGE_VALIDATING')"
        if retry_failed:
            where = [f"(status=? OR (status=? AND retryable=1) OR (status IN {active_states} AND lease_expires_at < ?))", "attempt_count < ?"]
            params: list[Any] = [JobStatus.QUEUED.value, JobStatus.FAILED.value, curr_time, self.config.max_attempts]
        else:
            where = [f"(status=? OR (status IN {active_states} AND lease_expires_at < ?))", "attempt_count < ?"]
            params = [JobStatus.QUEUED.value, curr_time, self.config.max_attempts]
        if job_id:
            where.append("job_id=?"); params.append(job_id)
        if deity:
            d_clean = deity.lower().strip()
            terms = [d_clean]
            if "discipline" in d_clean:
                terms.extend(["discipline", "built_for_discipline"])
            if "soft" in d_clean or "strom" in d_clean or "storm" in d_clean or "healing" in d_clean:
                terms.extend(["soft", "soft_after_stroms", "soft_after_storms", "healing"])
            if "thought" in d_clean:
                terms.extend(["thought", "aesthetic_thoughts"])
            if "stoic" in d_clean or "quote" in d_clean:
                terms.extend(["stoic", "minimal_stoic"])
            terms = list(dict.fromkeys(terms))
            clause = " OR ".join("(LOWER(job_id) LIKE ? OR LOWER(COALESCE(project_id, '')) LIKE ? OR LOWER(source_file) LIKE ?)" for _ in terms)
            where.append(f"({clause})")
            for t in terms:
                params.extend([f"%{t}%", f"%{t}%", f"%{t}%"])
        if source_types:
            where.append(f"source_type IN ({','.join('?' for _ in source_types)})"); params.extend(source_types)
        with self.transaction() as conn:
            row = conn.execute(f"SELECT * FROM jobs WHERE {' AND '.join(where)} ORDER BY job_id LIMIT 1", params).fetchone()
            if not row:
                return None
            old = JobStatus(row["status"])
            lease = (datetime.now(UTC) + timedelta(seconds=self.config.execution_lease_seconds)).isoformat()
            attempt = int(row["attempt_count"]) + 1
            claim_token = str(uuid.uuid4())
            conn.execute("""UPDATE jobs SET status=?,attempt_count=?,claimed_by=?,claim_token=?,claim_started_at=?,lease_expires_at=?,
                         started_at=COALESCE(started_at,?),updated_at=? WHERE job_id=?""",
                         (JobStatus.VALIDATING.value, attempt, worker_id, claim_token, curr_time, lease, curr_time, curr_time, row["job_id"]))
            conn.execute("INSERT OR REPLACE INTO job_attempts(job_id,attempt_number,run_id,started_at) VALUES(?,?,?,?)",
                         (row["job_id"], attempt, run_id, curr_time))
            self._event(conn, run_id, row["job_id"], "JOB_CLAIMED", old, JobStatus.VALIDATING,
                        {"worker_id": worker_id, "claim_token": claim_token, "lease_expires_at": lease, "attempt": attempt})
            return conn.execute("SELECT * FROM jobs WHERE job_id=?", (row["job_id"],)).fetchone()

    def renew_lease(self, job_id: str, worker_id: str, claim_token: str | None = None) -> None:
        lease = (datetime.now(UTC) + timedelta(seconds=self.config.execution_lease_seconds)).isoformat()
        with self.transaction() as conn:
            query = "UPDATE jobs SET lease_expires_at=?,updated_at=? WHERE job_id=? AND claimed_by=?"
            params: list[Any] = [lease, now(), job_id, worker_id]
            if claim_token:
                query += " AND claim_token=?"
                params.append(claim_token)
            result = conn.execute(query, params)
            if result.rowcount != 1:
                raise LeaseOwnershipLostError(f"Cannot renew job lease for {job_id} (ownership expired or claimed by another worker)")

    def release_claim(self, job_id: str, outcome: str, *, error_code: str | None = None, error: str | None = None,
                      claim_token: str | None = None, worker_id: str | None = None) -> None:
        with self.transaction() as conn:
            row = conn.execute("SELECT attempt_count, claim_token FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            if row and claim_token and row["claim_token"] and row["claim_token"] != claim_token:
                # Another worker took ownership via lease expiration; do not wipe their state
                return
            conn.execute("UPDATE jobs SET claimed_by=NULL,claim_token=NULL,claim_started_at=NULL,lease_expires_at=NULL,updated_at=? WHERE job_id=?", (now(), job_id))
            if row:
                conn.execute("UPDATE job_attempts SET ended_at=?,outcome=?,error_code=?,error_message=? WHERE job_id=? AND attempt_number=?",
                             (now(), outcome, error_code, error, job_id, row["attempt_count"]))

    def record_healing_event(self, job_id: str, run_id: str, original_prompt: str,
                             healed_prompt: str, healing_reason: str,
                             healing_rules: list[str] | None = None,
                             attempt_number: int = 1) -> str:
        event_id = str(uuid.uuid4())
        stamp = now()
        with self.transaction() as conn:
            conn.execute("""INSERT INTO healing_events
                         (event_id, job_id, run_id, original_prompt, healed_prompt, healing_reason, healing_rules, attempt_number, created_at)
                         VALUES (?,?,?,?,?,?,?,?,?)""",
                         (event_id, job_id, run_id, original_prompt, healed_prompt, healing_reason,
                          json.dumps(healing_rules or []), attempt_number, stamp))
            conn.execute("""UPDATE jobs SET healing_attempt_count = COALESCE(healing_attempt_count, 0) + 1,
                         final_prompt = ?, updated_at = ? WHERE job_id = ?""",
                         (healed_prompt, stamp, job_id))
            self._event(conn, run_id, job_id, "PROMPT_HEALED", payload={
                "event_id": event_id,
                "reason": healing_reason,
                "attempt_number": attempt_number
            })
        return event_id

    def record_prompt_quality_report(self, job_id: str, run_id: str | None, report: Any) -> None:
        """Persists PromptQualityReport to prompt_quality_reports table."""
        stamp = now()
        issues_json = json.dumps([{"code": i.code, "severity": i.severity, "detail": i.detail} for i in report.issues], ensure_ascii=False)
        with self.transaction() as conn:
            conn.execute(
                """INSERT INTO prompt_quality_reports
                   (job_id, run_id, status, word_count, issues_json, has_deity, has_negative, has_format, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (job_id, run_id, report.status, report.word_count, issues_json,
                 int(report.has_deity_identity), int(report.has_negative_constraints), int(report.has_format_spec), stamp),
            )
            self._event(conn, run_id, job_id, "PROMPT_QUALITY_ANALYZED", payload={
                "status": report.status,
                "word_count": report.word_count,
                "issue_count": len(report.issues),
            })

    def record_quality_report(self, report: Any) -> None:
        """Persists QualityReport to quality_reports table."""
        flags_json = json.dumps(report.flags, ensure_ascii=False)
        with self.transaction() as conn:
            conn.execute(
                """INSERT INTO quality_reports
                   (job_id, artifact_path, technical_score, resolution_score, sharpness_score,
                    brightness_score, contrast_score, format_score, overall_score, flags_json, evaluated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (report.job_id, report.artifact_path, report.technical_score, report.resolution_score,
                 report.sharpness_score, report.brightness_score, report.contrast_score,
                 report.format_score, report.overall_score, flags_json, report.evaluated_at),
            )
            self._event(conn, None, report.job_id, "VISUAL_QUALITY_EVALUATED", payload={
                "overall_score": report.overall_score,
                "flags": report.flags,
            })

    def complete_with_artifact(self, job_id: str, artifact: ArtifactMetadata, run_id: str,
                               *, claim_token: str | None = None, worker_id: str | None = None) -> None:
        with self.transaction() as conn:
            row = conn.execute("SELECT status, claim_token FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            if not row:
                raise StateError(f"Unknown job: {job_id}")
            if claim_token and row["claim_token"] and row["claim_token"] != claim_token:
                raise LeaseOwnershipLostError(f"Worker '{worker_id}' lost ownership of job '{job_id}' (claim token mismatch).")
            old = JobStatus(row["status"])
            if not can_transition(old, JobStatus.COMPLETED):
                raise StateError(f"Cannot complete {job_id} from {old}")
            stamp = now()
            conn.execute("""INSERT INTO artifacts(job_id,path,extension,mime_type,byte_size,width,height,aspect_ratio,sha256,acquisition_method,validation_timestamp)
                         VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                         (job_id, str(artifact.path), artifact.extension, artifact.mime_type, artifact.byte_size,
                          artifact.width, artifact.height, artifact.aspect_ratio, artifact.sha256,
                          artifact.acquisition_method, stamp))
            where_sql = "job_id=?"
            update_params: list[Any] = [JobStatus.COMPLETED.value, str(artifact.path), artifact.sha256, artifact.byte_size,
                                        artifact.width, artifact.height, artifact.acquisition_method, stamp, stamp,
                                        job_id]
            if claim_token:
                where_sql += " AND (claim_token=? OR claim_token IS NULL)"
                update_params.append(claim_token)
            cur = conn.execute(f"""UPDATE jobs SET status=?,output_path=?,output_hash=?,output_size=?,output_width=?,output_height=?,
                         acquisition_method=?,completed_at=?,claimed_by=NULL,claim_token=NULL,claim_started_at=NULL,lease_expires_at=NULL,updated_at=? WHERE {where_sql}""",
                         update_params)
            if cur.rowcount == 0:
                raise LeaseOwnershipLostError(f"Failed to complete job '{job_id}' due to lost ownership fence.")
            conn.execute("UPDATE job_attempts SET ended_at=?,outcome='COMPLETED' WHERE job_id=? AND attempt_number=(SELECT attempt_count FROM jobs WHERE job_id=?)",
                         (stamp, job_id, job_id))
            self._event(conn, run_id, job_id, "JOB_COMPLETED", old, JobStatus.COMPLETED,
                        {"path": str(artifact.path), "sha256": artifact.sha256})

    def reconcile_with_artifact(self, job_id: str, artifact: ArtifactMetadata) -> None:
        """Idempotently make an incomplete job complete from an already-valid disk artifact."""
        with self.transaction() as conn:
            row = conn.execute("SELECT status FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            if not row:
                raise StateError(f"Unknown job: {job_id}")
            old = JobStatus(row["status"])
            if old in {JobStatus.COMPLETED, JobStatus.SKIPPED}:
                return
            stamp = now()
            conn.execute("""INSERT INTO artifacts(job_id,path,extension,mime_type,byte_size,width,height,aspect_ratio,sha256,acquisition_method,validation_timestamp)
                         VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                         (job_id, str(artifact.path), artifact.extension, artifact.mime_type, artifact.byte_size,
                          artifact.width, artifact.height, artifact.aspect_ratio, artifact.sha256,
                          artifact.acquisition_method, stamp))
            conn.execute("""UPDATE jobs SET status=?,output_path=?,output_hash=?,output_size=?,output_width=?,output_height=?,
                         acquisition_method=?,completed_at=?,claimed_by=NULL,claim_started_at=NULL,lease_expires_at=NULL,updated_at=? WHERE job_id=?""",
                         (JobStatus.COMPLETED.value, str(artifact.path), artifact.sha256, artifact.byte_size,
                          artifact.width, artifact.height, artifact.acquisition_method, stamp, stamp, job_id))
            self._event(conn, None, job_id, "ARTIFACT_RECONCILED", old, JobStatus.COMPLETED,
                        {"path": str(artifact.path), "sha256": artifact.sha256})

    def mark_requeued(self, job_id: str, run_id: str, error_code: str, error: str) -> None:
        with self.transaction() as conn:
            old = JobStatus(conn.execute("SELECT status FROM jobs WHERE job_id=?", (job_id,)).fetchone()["status"])
            conn.execute("""UPDATE jobs SET status=?,last_error_code=?,last_error=?,claimed_by=NULL,claim_started_at=NULL,
                         lease_expires_at=NULL,updated_at=? WHERE job_id=?""",
                         (JobStatus.QUEUED.value, error_code, error, now(), job_id))
            self._event(conn, run_id, job_id, "JOB_REQUEUED", old, JobStatus.QUEUED, {"error_code": error_code, "error": error})

    def save_decision(self, subject_type: str, subject_key: str, decision: str, run_id: str | None, detail: str = "") -> None:
        with self.transaction() as conn:
            conn.execute("INSERT OR IGNORE INTO operator_decisions(subject_type,subject_key,decision,detail,run_id,created_at) VALUES(?,?,?,?,?,?)",
                         (subject_type, subject_key, decision, detail, run_id, now()))
            self._event(conn, run_id, None, "OPERATOR_DECISION", payload={"subject_type": subject_type, "subject_key": subject_key, "decision": decision})

    def decision(self, subject_type: str, subject_key: str) -> str | None:
        row = self.conn.execute("SELECT decision FROM operator_decisions WHERE subject_type=? AND subject_key=?", (subject_type, subject_key)).fetchone()
        return str(row["decision"]) if row else None

    def duplicate_count(self, prompt_hash: str) -> int:
        return int(self.conn.execute("SELECT COUNT(*) FROM jobs WHERE prompt_hash=?", (prompt_hash,)).fetchone()[0])

    def reconcile_abandoned_leases(self) -> list[sqlite3.Row]:
        """Called only while this process owns engine.lock, proving no prior worker is alive."""
        with self.transaction() as conn:
            rows = conn.execute(f"SELECT * FROM jobs WHERE status IN ({','.join('?' for _ in ACTIVE_STATES)}) AND lease_expires_at IS NOT NULL",
                                [state.value for state in ACTIVE_STATES]).fetchall()
            for row in rows:
                old = JobStatus(row["status"])
                conn.execute("UPDATE jobs SET status=?,claimed_by=NULL,claim_started_at=NULL,lease_expires_at=NULL,updated_at=? WHERE job_id=?",
                             (JobStatus.QUEUED.value, now(), row["job_id"]))
                self._event(conn, None, row["job_id"], "ABANDONED_LEASE_REQUEUED", old, JobStatus.QUEUED,
                            {"previous_lease_expires_at": row["lease_expires_at"]})
            return rows

    def reconcile_abandoned_runs(self) -> int:
        """Called only while this process owns engine.lock; marks orphaned RUNNING runs INTERRUPTED."""
        with self.transaction() as conn:
            stamp = now()
            cur = conn.execute(
                "UPDATE runs SET status='INTERRUPTED', ended_at=? WHERE status='RUNNING'",
                (stamp,),
            )
            if cur.rowcount:
                self._event(conn, None, None, "ABANDONED_RUNS_INTERRUPTED", payload={"count": cur.rowcount})
            return cur.rowcount

    def jobs_for_reconciliation(self) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM jobs WHERE status NOT IN (?,?)", (JobStatus.COMPLETED.value, JobStatus.SKIPPED.value)).fetchall()

    def status_summary(self) -> dict[str, Any]:
        counts = {row["status"]: row["count"] for row in self.conn.execute("SELECT status,COUNT(*) count FROM jobs GROUP BY status")}
        latest = self.conn.execute("SELECT * FROM runs ORDER BY started_at DESC LIMIT 1").fetchone()
        return {"counts": counts, "latest_run": dict(latest) if latest else None,
                "schema_version": self.conn.execute("SELECT value FROM schema_metadata WHERE key='schema_version'").fetchone()[0]}

    def health_check(self) -> dict[str, Any]:
        integrity = self.conn.execute("PRAGMA integrity_check").fetchone()[0]
        foreign_keys = [dict(row) for row in self.conn.execute("PRAGMA foreign_key_check")]
        return {
            "database_integrity": integrity,
            "foreign_key_violations": foreign_keys,
            "schema_version": self.status_summary()["schema_version"],
            "ok": integrity == "ok" and not foreign_keys,
        }

    def run_report(self, run_id: str) -> dict[str, Any]:
        return {
            "run_id": run_id,
            "generated_at": now(),
            "status": self.status_summary(),
            "source_snapshots": [dict(r) for r in self.conn.execute("SELECT * FROM source_snapshots ORDER BY id")],
            "operator_decisions": [dict(r) for r in self.conn.execute("SELECT * FROM operator_decisions WHERE run_id=?", (run_id,))],
        }
