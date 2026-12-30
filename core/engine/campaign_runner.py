"""Universal resumable campaign runner composed directly over DATR's existing engines.

Reuses SQLiteStateStore (Mission + Jobs), RateLimiter, SafetyGate, ChallengeDetector,
AutonomousPlanner (with SiteProfile + playbooks), and core.media.ArtifactDeduplicator.
Every campaign is visible to `bot.py mission list`, `dashboard`, and `mcp`.
"""
from __future__ import annotations

import csv
import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.autonomous.planner import AutonomousPlanner, PlanRunResult
from core.media.dedup import ArtifactDeduplicator
from core.policy.rate_limiter import RateLimiter
from core.policy.safety_gate import SafetyGate
from core.runtime.contracts import (
    Action,
    Artifact,
    Mission,
    StepDefinition,
    StepState,
    WorkflowDefinition,
    new_mission_id,
    new_worker_id,
)
from core.state.sqlite_store import SQLiteStateStore

log = logging.getLogger("core.engine.campaign_runner")


def load_campaign_manifest(
    manifest_path: str | Path,
    *,
    default_url: str = "",
    goal_template: str = "",
    limit: int = 0,
) -> list[dict[str, Any]]:
    """Load campaign jobs from JSON, JSONL, or CSV without mutating source data."""
    path = Path(manifest_path)
    if not path.exists():
        raise FileNotFoundError(f"Campaign manifest not found: {path}")

    suffix = path.suffix.lower()
    raw_rows: list[Any]
    if suffix == ".jsonl":
        raw_rows = [
            json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
    elif suffix == ".csv":
        with path.open("r", encoding="utf-8", newline="") as handle:
            raw_rows = list(csv.DictReader(handle))
    else:
        parsed = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(parsed, list):
            raw_rows = parsed
        elif isinstance(parsed, dict):
            for key in ("jobs", "items", "prompts", "records"):
                if isinstance(parsed.get(key), list):
                    raw_rows = list(parsed[key])
                    break
            else:
                raise ValueError(f"Unsupported JSON manifest object keys in {path.name}")
        else:
            raise ValueError(f"Manifest {path.name} must contain a list or dict")

    jobs: list[dict[str, Any]] = []
    for idx, entry in enumerate(raw_rows, 1):
        row = dict(entry) if isinstance(entry, dict) else {"prompt": str(entry)}
        url = str(row.get("url") or default_url or "").strip()
        goal = str(row.get("goal") or row.get("prompt") or "").strip()
        if not goal and goal_template:
            goal = goal_template.format(**{k: str(v) for k, v in row.items()})
        item_id = str(row.get("id") or row.get("job_id") or f"item_{idx:04d}")
        jobs.append({**row, "id": item_id, "url": url, "goal": goal})
        if limit > 0 and len(jobs) >= limit:
            break
    return jobs


@dataclass
class CampaignSummary:
    mission_id: str
    status: str
    total: int
    completed: int = 0
    failed: int = 0
    paused: int = 0
    skipped_duplicates: int = 0
    rotations: int = 0
    dry_run: bool = False
    items: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "mission_id": self.mission_id,
            "status": self.status,
            "total": self.total,
            "completed": self.completed,
            "failed": self.failed,
            "paused": self.paused,
            "skipped_duplicates": self.skipped_duplicates,
            "rotations": self.rotations,
            "dry_run": self.dry_run,
            "items": list(self.items),
        }


class CampaignRunner:
    """Thin batch orchestrator layering session rotation & dedup over DATR Mission/SQLite state."""

    def __init__(
        self,
        store: SQLiteStateStore,
        *,
        safety_gate: SafetyGate | None = None,
        rate_limiter: RateLimiter | None = None,
        dedup_enabled: bool = False,
        max_per_session: int = 15,
        inter_job_delay_s: float = 0.0,
        output_dir: str | Path = "./output/campaign",
    ):
        self.store = store
        self.safety_gate = safety_gate or SafetyGate(confirm_irreversible=True)
        self.rate_limiter = rate_limiter or RateLimiter()
        self.dedup_enabled = bool(dedup_enabled)
        self.max_per_session = max(0, int(max_per_session))
        self.inter_job_delay_s = max(0.0, float(inter_job_delay_s))
        self.output_dir = Path(output_dir)
        self.worker_id = new_worker_id()
        self.dedup = ArtifactDeduplicator(store._conn) if dedup_enabled else None

    def create_or_resume_mission(
        self,
        name: str,
        jobs: list[dict[str, Any]],
        *,
        mission_id: str = "",
        app_id: str = "universal",
        retry_failed: bool = False,
    ) -> str:
        if mission_id and self.store.get_mission(mission_id):
            if hasattr(self.store, "release_paused_jobs"):
                self.store.release_paused_jobs(mission_id)
            if retry_failed:
                self.store._conn.execute(
                    "UPDATE jobs SET status='pending', error='', claimed_by=NULL, lease_until=NULL WHERE mission_id=? AND status='failed'",
                    (mission_id,),
                )
                self.store._conn.commit()
            self.store.recover_expired_leases(max_age_seconds=0)
            return mission_id

        mid = mission_id or new_mission_id()
        wf = WorkflowDefinition(
            workflow_id=f"wf_{mid}",
            name=name,
            app_id=app_id,
            steps=[StepDefinition(step_id="campaign_goal", action=Action(type="capability", target="do"))],
        )
        mission = Mission(mission_id=mid, name=name, workflow=wf, inputs=jobs)
        self.store.create_mission(mission)
        for idx, inp in enumerate(jobs):
            self.store.create_job(mid, inp, idx)
        self.store.update_mission_status(mid, "running")
        return mid

    def dry_run_validate(self, mission_id: str, jobs: list[dict[str, Any]]) -> CampaignSummary:
        items: list[dict[str, Any]] = []
        paused = 0
        for row in jobs:
            url = str(row.get("url") or "")
            goal = str(row.get("goal") or "")
            dec = self.safety_gate.check_action(url, "navigate", goal) if url else self.safety_gate.check_action("", "read", goal)
            if dec.allowed:
                items.append({"id": row.get("id"), "url": url, "goal": goal, "status": "would_run", "risk": dec.risk.value})
            else:
                paused += 1
                items.append({"id": row.get("id"), "url": url, "goal": goal, "status": "blocked_by_policy", "reason": dec.reason})
        return CampaignSummary(
            mission_id=mission_id,
            status="dry_run_ok" if paused == 0 else "dry_run_warnings",
            total=len(jobs),
            paused=paused,
            dry_run=True,
            items=items,
        )

    def run(
        self,
        *,
        mission_id: str,
        page_factory: Callable[[], Any],
        page_closer: Callable[[Any], None] | None = None,
        app_id: str = "universal",
        planner: AutonomousPlanner | None = None,
        item_executor: Callable[[Any, dict[str, Any]], PlanRunResult] | None = None,
        enforce_rate_limit: bool = False,
    ) -> CampaignSummary:
        """Execute pending jobs for mission_id with tab rotation, dedup, and pause-on-challenge."""
        self.output_dir.mkdir(parents=True, exist_ok=True)
        active_planner = planner or AutonomousPlanner(
            safety_gate=self.safety_gate,
            output_dir=str(self.output_dir),
        )
        run_item = item_executor or (lambda pg, row: active_planner.run(pg, str(row.get("url") or ""), str(row.get("goal") or "")))

        summary = CampaignSummary(mission_id=mission_id, status="running", total=len(self.store.get_mission_jobs(mission_id)))
        page: Any = None
        since_rotate = 0
        try:
            while True:
                job = self.store.claim_job(self.worker_id, mission_id=mission_id)
                if job is None:
                    break
                if enforce_rate_limit:
                    self.rate_limiter.wait_if_needed(app_id)
                if page is None or (self.max_per_session > 0 and since_rotate >= self.max_per_session):
                    if page is not None:
                        summary.rotations += 1
                        if page_closer is not None:
                            page_closer(page)
                    page = page_factory()
                    since_rotate = 0

                row = dict(job.input_data)
                item_id = str(row.get("id") or job.job_id)
                res = run_item(page, row)
                since_rotate += 1

                if str(res.status).startswith("paused"):
                    self.store.checkpoint(job.job_id, "campaign_goal", StepState(res.status) if res.status in StepState._value2member_map_ else StepState.PAUSED_CONFIRM, {"reason": res.error})
                    self.store.pause_job(job.job_id, res.error or res.status, res.status)
                    self.store.update_mission_status(mission_id, res.status)
                    summary.paused += 1
                    summary.status = res.status
                    summary.items.append({"id": item_id, "status": res.status, "error": res.error, "playbooks": res.playbooks})
                    return summary

                if res.success:
                    artifacts: list[Artifact] = []
                    dup_found = False
                    for ext in res.extracted_data:
                        raw_path = ext.get("path") if isinstance(ext, dict) else None
                        if not raw_path:
                            continue
                        p = Path(str(raw_path))
                        if p.exists():
                            if self.dedup is not None and self.dedup.check_and_record(p, item_id):
                                dup_found = True
                                summary.skipped_duplicates += 1
                            else:
                                artifacts.append(
                                    Artifact(
                                        artifact_id=Artifact.new_id(),
                                        mission_id=mission_id,
                                        workflow_id=f"wf_{mission_id}",
                                        step_id="campaign_goal",
                                        attempt_id=job.job_id,
                                        source_app=app_id,
                                        source_url=str(row.get("url") or ""),
                                        type="file",
                                        path=str(p),
                                        sha256=str(ext.get("sha256") or ""),
                                        metadata={"item_id": item_id, "size_bytes": p.stat().st_size},
                                    )
                                )
                    self.store.complete_job(job.job_id, artifacts)
                    summary.completed += 1
                    summary.items.append({
                        "id": item_id,
                        "status": "duplicate_flagged" if dup_found else "completed",
                        "playbooks": res.playbooks,
                        "artifact_count": len(artifacts),
                    })
                else:
                    self.store.fail_job(job.job_id, res.error or "campaign item failed", retryable=True)
                    summary.failed += 1
                    summary.items.append({"id": item_id, "status": "failed", "error": res.error, "playbooks": res.playbooks})

                if self.inter_job_delay_s > 0:
                    time.sleep(self.inter_job_delay_s)

            final_status = "completed" if summary.failed == 0 else "completed_with_failures"
            self.store.update_mission_status(mission_id, final_status)
            summary.status = final_status
            return summary
        finally:
            if page is not None and page_closer is not None:
                page_closer(page)
