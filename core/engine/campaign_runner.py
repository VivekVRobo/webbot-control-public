"""Universal resumable campaign runner composed directly over DATR's existing engines.

Reuses SQLiteStateStore (Mission + Jobs), RateLimiter, SafetyGate, ChallengeDetector,
AutonomousPlanner (with SiteProfile + playbooks), and core.media.ArtifactDeduplicator.
Every campaign is visible to `bot.py mission list`, `dashboard`, and `mcp`.
"""
from __future__ import annotations

import csv
import json
import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from PIL import Image

from core.autonomous.planner import AutonomousPlanner, PlanRunResult, split_goal_steps
from core.autonomous.primitives import capture_media_artifact
from core.errors import PLAYWRIGHT_IO_ERRORS
from core.media.acquisition import MediaAcquisitionError
from core.media.dedup import ArtifactDeduplicator
from core.media.validator import parse_ratio, sha256_file, validate_media_artifact
from core.policy.rate_limiter import RateLimiter, RateLimitExceeded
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
from core.state.models import Job
from core.state.sqlite_store import SQLiteStateStore

log = logging.getLogger("core.engine.campaign_runner")
_OUTPUT_ERRORS = PLAYWRIGHT_IO_ERRORS + (MediaAcquisitionError, Image.DecompressionBombError)


def _safe_to_repeat(row: dict[str, Any]) -> bool:
    steps = split_goal_steps(str(row.get("goal", "")))
    return bool(steps) and all(
        re.fullmatch(r"(?:extract|scrape)(?: (?:text|table|links|list|auto))?", step, re.IGNORECASE)
        for step in steps
    )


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
        max_retries: int = 2,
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
        self.max_retries = min(10, max(0, max_retries))

    def create_or_resume_mission(
        self,
        name: str,
        jobs: list[dict[str, Any]],
        *,
        mission_id: str = "",
        app_id: str = "universal",
        retry_failed: bool = False,
        skip_reviewed: str = "",
    ) -> str:
        if not jobs or any(not row.get("goal") or not row.get("url") for row in jobs):
            raise ValueError("Every campaign job requires a URL and goal")
        if mission_id:
            saved = self.store.load_mission_object(mission_id)
            if not saved or saved.workflow.workflow_id != f"wf_{mission_id}":
                raise ValueError("Unknown campaign mission ID")
            if saved.inputs != jobs or saved.workflow.app_id != app_id:
                raise ValueError("Resume requires the original manifest, count and app")
            if saved.workflow.variables.get("dedup", "") not in ("", str(self.dedup_enabled)):
                raise ValueError("Resume requires the original dedup setting")
            self._restore_index(mission_id)
            self.store.resume_campaign(
                mission_id, retry_failed=retry_failed, replay_safe=_safe_to_repeat, skip_reviewed=skip_reviewed,
            )
            return mission_id

        mid = new_mission_id()
        wf = WorkflowDefinition(
            workflow_id=f"wf_{mid}",
            name=name,
            app_id=app_id,
            variables={"dedup": str(self.dedup_enabled)},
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
            if not goal or not url:
                paused += 1
                items.append({"id": row.get("id"), "status": "invalid", "reason": "Missing URL or goal"})
            elif dec.allowed:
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

    def _restore_index(self, mid: str) -> ArtifactDeduplicator | None:
        """Use only verified outputs committed to this mission. Never index a failed attempt."""
        index = ArtifactDeduplicator() if self.dedup_enabled else None
        for job_id, outputs in self.store.completed_artifacts(mid):
            try:
                for output in outputs:
                    path = Path(output["path"])
                    if not path.is_file() or not path.stat().st_size:
                        raise ValueError("Saved output is missing or empty")
                    if output.get("sha256") and sha256_file(path) != output["sha256"]:
                        raise ValueError("Saved output changed since completion")
                if index:
                    for i, output in enumerate(outputs):
                        index.check_and_record(Path(output["path"]), f"{job_id}:{i}")
            except _OUTPUT_ERRORS as exc:
                self.store.fail_job(job_id, str(exc), retryable=False)
        return index

    def _verify_outputs(
        self, job: Job, res: PlanRunResult, app_id: str, index: ArtifactDeduplicator | None,
    ) -> list[Artifact]:
        row = job.input_data
        outputs = [d for d in res.extracted_data if isinstance(d, dict) and "path" in d]
        if not outputs and (row.get("image_selector") or row.get("expected_ratio") or row.get("require_artifact")
                            or any(s.get("action") == "download" for s in res.steps)):
            raise ValueError("Expected an artifact but received none")
        artifacts = []
        for i, output in enumerate(outputs):
            path = Path(str(output["path"] or "")).resolve()
            if not path.is_file() or path.stat().st_size < max(1, int(row.get("min_bytes") or 1)):
                raise ValueError("Artifact missing, empty or too small")
            if row.get("image_selector") or row.get("expected_ratio") or path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
                ratio = parse_ratio(str(row["expected_ratio"])) if row.get("expected_ratio") else None
                digest = validate_media_artifact(path, min_bytes=1, expected_ratio=ratio).sha256
            else:
                digest = sha256_file(path)
            if output.get("sha256") and output["sha256"] != digest:
                raise ValueError("Artifact checksum mismatch")
            if index and index.check_and_record(path, f"{job.job_id}:{i}"):
                raise ValueError("Duplicate artifact")
            artifacts.append(Artifact(
                artifact_id=Artifact.new_id(), mission_id=job.mission_id, workflow_id=f"wf_{job.mission_id}",
                step_id="campaign_goal", attempt_id=job.job_id, source_app=app_id,
                source_url=str(row["url"]), type="file", path=str(path), sha256=digest,
                metadata={"item_id": row.get("id"), "size_bytes": path.stat().st_size},
            ))
        return artifacts

    def _finish(self, summary: CampaignSummary) -> CampaignSummary:
        jobs = self.store.get_mission_jobs(summary.mission_id)
        summary.completed = sum(j.status == "completed" for j in jobs)
        summary.failed = sum(j.status == "failed" for j in jobs)
        summary.paused = sum(j.status.startswith("paused") for j in jobs)
        summary.skipped_duplicates = sum(j.status == "failed" and j.error == "Duplicate artifact" for j in jobs)
        if summary.paused:
            for job in jobs:
                if job.status == "paused_review" and not any(i.get("job_id") == job.job_id for i in summary.items):
                    summary.items.append({"id": job.input_data.get("id"), "job_id": job.job_id, "status": job.status})
            summary.status = next(j.status for j in jobs if j.status.startswith("paused"))
        elif not jobs or summary.completed + summary.failed != len(jobs):
            summary.status = "running"
        else:
            summary.status = "completed_with_failures" if summary.failed else "completed"
        self.store.update_mission_status(summary.mission_id, summary.status)
        return summary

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
        jobs = self.store.get_mission_jobs(mission_id)
        if not jobs:
            raise ValueError("Unknown or empty campaign")
        summary = CampaignSummary(mission_id=mission_id, status="running", total=len(jobs))
        index = self._restore_index(mission_id)
        page: Any = None
        since_rotate = 0
        rotation_limit = self.max_per_session
        try:
            while True:
                job = self.store.claim_job(self.worker_id, mission_id=mission_id, exclusive=True)
                if job is None:
                    break
                row = job.input_data
                item_id = str(row.get("id") or job.job_id)
                key = app_id if app_id != "universal" else urlsplit(row["url"]).hostname or app_id
                if enforce_rate_limit:
                    try:
                        self.rate_limiter.wait_if_needed(key)
                    except RateLimitExceeded as exc:
                        self.store.checkpoint(job.job_id, "campaign_goal", StepState.PAUSED,
                                              {"reason": str(exc), "resume_at": time.time() + 86400})
                        self.store.pause_job(job.job_id, str(exc), "paused_rate_limit")
                        break
                if page is None or (rotation_limit and since_rotate >= rotation_limit):
                    if page is not None:
                        summary.rotations += 1
                        if page_closer:
                            page_closer(page)
                    page = None
                    try:
                        page = page_factory()
                    except PLAYWRIGHT_IO_ERRORS as exc:
                        self.store.pause_job(job.job_id, str(exc), "paused_browser")
                        break
                    since_rotate = 0
                    rotation_limit = self.max_per_session
                since_rotate += 1
                folder = self.output_dir / job.job_id / str(job.attempt_count)
                try:
                    if item_executor:
                        res = item_executor(page, row)
                    else:
                        active = planner or AutonomousPlanner(
                            safety_gate=self.safety_gate, output_dir=str(folder), app_id=app_id,
                        )
                        res = active.run(page, row["url"], row["goal"])
                except PLAYWRIGHT_IO_ERRORS as exc:
                    res = PlanRunResult(False, row["goal"], "failed", error=str(exc))

                hints = (res.site_profile or {}).get("directives") or {}
                if rotation_limit and hints.get("session_rotation_hint"):
                    rotation_limit = min(rotation_limit, int(hints["session_rotation_hint"]))
                entry = {"id": item_id, "job_id": job.job_id, "status": res.status, "playbooks": res.playbooks, "attempt": job.attempt_count}
                if not self.store.heartbeat(job.job_id, self.worker_id):
                    break
                if res.status.startswith("paused"):
                    data: dict[str, Any] = {"reason": res.error}
                    if res.status == "paused_rate_limit":
                        cooldown = self.rate_limiter.record_rate_limit(key, res.retry_after_seconds)
                        data["resume_at"] = time.time() + max(cooldown, res.retry_after_seconds or 0)
                    if res.steps and not _safe_to_repeat(row):
                        # A partially applied write cannot be safely replayed from the start.
                        res.status = "paused_review"
                    self.store.checkpoint(job.job_id, "campaign_goal", StepState.PAUSED, data)
                    self.store.pause_job(job.job_id, res.error or res.status, res.status)
                    summary.items.append({**entry, "status": res.status, "error": res.error})
                    break
                if not res.success:
                    safe = _safe_to_repeat(row)
                    if not safe:
                        self.store.pause_job(job.job_id, res.error or res.status, "paused_review")
                        summary.items.append({**entry, "status": "paused_review", "error": res.error})
                        break
                    retry = job.attempt_count <= self.max_retries
                    self.store.fail_job(job.job_id, res.error or "campaign item failed", retryable=retry)
                    if retry:
                        time.sleep(min(60, 2 ** (job.attempt_count - 1)))
                        continue
                    summary.items.append({**entry, "status": "failed", "error": res.error})
                else:
                    staged = index.staged_copy() if index else None
                    try:
                        selector = row.get("image_selector")
                        if not selector and row.get("require_artifact") and hints.get("media_capture_enabled") and not any(
                            d.get("path") for d in res.extracted_data
                        ):
                            selector = '[data-message-author-role="assistant"] img:visible, [data-generated-image] img:visible'
                        if selector:
                            locator = page.locator(str(selector))
                            if locator.count() != 1:
                                raise ValueError("Expected exactly one image")
                            capture = capture_media_artifact(
                                page, locator, item_id=job.job_id, output_dir=folder,
                                min_bytes=int(row.get("min_bytes") or 1024),
                                expected_ratio=parse_ratio(row["expected_ratio"]) if row.get("expected_ratio") else None,
                            )
                            if not capture.get("captured"):
                                raise ValueError(capture.get("error", "Image capture failed"))
                            res.extracted_data.append(capture)
                        artifacts = self._verify_outputs(job, res, app_id, staged)
                    except _OUTPUT_ERRORS as exc:
                        self.store.fail_job(job.job_id, str(exc), retryable=False)
                        summary.items.append({**entry, "status": "failed", "error": str(exc)})
                    else:
                        self.store.complete_job(job.job_id, artifacts)
                        index = staged
                        summary.items.append({**entry, "status": "completed", "artifact_count": len(artifacts)})
                if self.inter_job_delay_s:
                    time.sleep(self.inter_job_delay_s)
            return self._finish(summary)
        finally:
            if page is not None and page_closer:
                page_closer(page)
