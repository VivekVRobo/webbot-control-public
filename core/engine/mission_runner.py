"""
DATR Engine — Mission Runner
Orchestrates full mission execution: creates jobs from inputs,
runs the workflow's step graph for each job, handles retries and recovery.
"""
from __future__ import annotations

import logging
import threading
from typing import Any

from core.durability.recovery import RecoveryEngine
from core.engine.step_executor import StepExecutor
from core.notifications.notifier import CompositeNotifier, NotificationEvent
from core.policy.rate_limiter import RateLimiter
from core.runtime.context import ExecutionContext
from core.runtime.contracts import (
    Artifact,
    Mission,
    RecoveryAction,
    StepDefinition,
    StepResult,
    StepState,
    WorkflowDefinition,
    new_mission_id,
    new_worker_id,
)
from core.runtime.worker_pool import BrowserWorkerPool
from core.state.events import EventTypes, create_event
from core.state.models import Job
from core.state.sqlite_store import SQLiteStateStore

logger = logging.getLogger(__name__)


class MissionRunner:
    """
    Top-level orchestrator that:
    1. Creates a mission with N jobs (one per batch input)
    2. Claims and executes jobs through the workflow step graph
    3. Handles retries, checkpointing, and recovery
    """

    def __init__(
        self,
        store: SQLiteStateStore | None = None,
        db_path: str = "data/datr_state.db",
        recovery_engine: RecoveryEngine | None = None,
        rate_limiter: RateLimiter | None = None,
        worker_pool: BrowserWorkerPool | None = None,
        notifier: CompositeNotifier | None = None,
        policy_runtime: Any | None = None,
        heartbeat_interval_seconds: float = 30.0,
    ):
        self.store = store or SQLiteStateStore(db_path)
        self.executor = StepExecutor()
        self.recovery = recovery_engine or RecoveryEngine()
        self.rate_limiter = rate_limiter or RateLimiter()
        self.worker_pool = worker_pool
        self.notifier = notifier
        self.policy_runtime = policy_runtime
        self.heartbeat_interval_seconds = heartbeat_interval_seconds
        self.worker_id = new_worker_id()
        self._heartbeat_thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._current_job_id: str | None = None
        self._running = False

    # ── Mission Lifecycle ─────────────────────────────────────────────

    def create_mission(
        self,
        name: str,
        workflow: WorkflowDefinition,
        inputs: list[dict[str, Any]] | None = None,
        concurrency: int = 1,
        failure_budget: int = 5,
    ) -> Mission:
        """Create a new mission with jobs for each input."""
        mission = Mission(
            mission_id=new_mission_id(),
            name=name,
            workflow=workflow,
            inputs=inputs or [{}],
            concurrency=concurrency,
            failure_budget=failure_budget,
        )

        # Persist the mission
        self.store.create_mission(mission)
        self.store.emit_event(create_event(
            mission_id=mission.mission_id,
            workflow_id=workflow.workflow_id,
            event_type=EventTypes.MISSION_CREATED,
            payload={"name": name, "job_count": len(mission.inputs)},
        ))

        # Create one job per input
        for i, inp in enumerate(mission.inputs):
            job_id = self.store.create_job(mission.mission_id, inp, i)
            self.store.emit_event(create_event(
                mission_id=mission.mission_id,
                workflow_id=workflow.workflow_id,
                event_type=EventTypes.JOB_CREATED,
                payload={"job_id": job_id, "index": i},
            ))

        logger.info(f"Mission created: {mission.mission_id} with {len(mission.inputs)} job(s)")
        return mission

    def run_mission(self, mission: Mission, ctx: ExecutionContext) -> dict:
        """
        Execute a mission: claim jobs and run the workflow for each.
        Returns a summary of results.
        """
        self._running = True
        self._stop_event.clear()
        self._current_job_id = None
        results: list[dict] = []
        consecutive_failures = 0
        aborted_by_budget = False
        paused_state = ""

        # Link context to mission
        ctx.mission_id = mission.mission_id
        ctx.workflow_id = mission.workflow.workflow_id
        ctx.store = self.store
        original_variables = ctx.variables
        defaults = {**mission.workflow.variables, **original_variables}

        self.store.update_mission_status(mission.mission_id, "running")
        self.store.emit_event(create_event(
            mission_id=mission.mission_id,
            workflow_id=mission.workflow.workflow_id,
            event_type=EventTypes.MISSION_STARTED,
        ))

        # Start heartbeat thread
        self._start_heartbeat()

        try:
            while self._running:
                # Claim next available job (scoped to this mission so concurrent missions stay isolated)
                job = self.store.claim_job(self.worker_id, mission_id=mission.mission_id)
                if not job:
                    # No more jobs to claim
                    break

                ctx.job_id = job.job_id
                self._current_job_id = job.job_id
                # A missing key must never inherit the preceding job's input.
                ctx.variables = {**defaults, **job.input_data}

                self.store.emit_event(create_event(
                    mission_id=mission.mission_id,
                    workflow_id=mission.workflow.workflow_id,
                    event_type=EventTypes.JOB_CLAIMED,
                    payload={"job_id": job.job_id, "worker_id": self.worker_id},
                ))

                # Execute workflow for this job (borrowing from BrowserWorkerPool when no fixed page was supplied)
                if ctx.page is None and self.worker_pool is not None:
                    with self.worker_pool.acquire(app_id=mission.workflow.app_id) as pooled_page:
                        ctx.page = pooled_page
                        try:
                            job_result = self._run_workflow(mission.workflow, job, ctx)
                        finally:
                            ctx.page = None
                else:
                    job_result = self._run_workflow(mission.workflow, job, ctx)
                results.append(job_result)

                if job_result["success"]:
                    consecutive_failures = 0
                elif job_result.get("paused"):
                    paused_state = str(job_result.get("pause_state") or "paused")
                    break
                else:
                    consecutive_failures += 1
                    if consecutive_failures >= mission.failure_budget:
                        logger.error(
                            f"Failure budget exhausted ({consecutive_failures} consecutive failures). "
                            f"Aborting mission."
                        )
                        aborted_by_budget = True
                        self.store.update_mission_status(mission.mission_id, "aborted")
                        self.store.emit_event(create_event(
                            mission_id=mission.mission_id,
                            workflow_id=mission.workflow.workflow_id,
                            event_type=EventTypes.MISSION_ABORTED,
                            payload={"reason": "failure_budget_exhausted"},
                        ))
                        break

        finally:
            ctx.variables = original_variables
            self._running = False
            self._current_job_id = None
            self._stop_event.set()
            if self._heartbeat_thread and self._heartbeat_thread.is_alive():
                self._heartbeat_thread.join(timeout=2.0)

        # Determine final status without clobbering aborted or paused states
        completed = sum(1 for r in results if r["success"])
        failed = sum(1 for r in results if not r["success"])
        if aborted_by_budget:
            status = "aborted"
        elif paused_state:
            status = paused_state
        else:
            status = "completed" if failed == 0 else "partial" if completed > 0 else "failed"

        self.store.update_mission_status(mission.mission_id, status)
        if not aborted_by_budget and not paused_state:
            self.store.emit_event(create_event(
                mission_id=mission.mission_id,
                workflow_id=mission.workflow.workflow_id,
                event_type=EventTypes.MISSION_COMPLETED,
                payload={"completed": completed, "failed": failed, "status": status},
            ))

        if self.notifier is not None and not paused_state:
            lvl = "error" if status in ("aborted", "failed") else ("warning" if status == "partial" else "info")
            self.notifier.notify(NotificationEvent(
                title=f"Mission {status.capitalize()}: {mission.name}",
                body=f"{completed}/{len(results)} job(s) completed, {failed} failed.",
                level=lvl,
                mission_id=mission.mission_id,
                pause_state="",
                url=getattr(ctx.page, "url", "") if ctx.page else "",
            ))

        summary = {
            "mission_id": mission.mission_id,
            "status": status,
            "total_jobs": len(results),
            "completed": completed,
            "failed": failed,
            "results": results,
        }
        logger.info(f"Mission {mission.mission_id}: {status} ({completed}/{len(results)} succeeded)")
        return summary

    # ── Workflow Execution ────────────────────────────────────────────

    def _run_workflow(self, workflow: WorkflowDefinition, job: Job, ctx: ExecutionContext) -> dict:
        """Execute a workflow's step graph for a single job."""
        artifacts: list[Artifact] = []
        step_results: dict[str, StepResult] = {}

        self.store.emit_event(create_event(
            mission_id=ctx.mission_id,
            workflow_id=workflow.workflow_id,
            event_type=EventTypes.WORKFLOW_STARTED,
            payload={"job_id": job.job_id},
        ))

        # Build execution order from edges (topological sort for linear chains)
        execution_order = self._resolve_execution_order(workflow)

        # Apply PolicyRuntime clamping & per-domain overrides when configured
        if self.policy_runtime is not None:
            try:
                start_url = str(ctx.variables.get("start_url") or ctx.variables.get("url") or (getattr(ctx.page, "url", "") if ctx.page else ""))
                pol = self.policy_runtime.resolve(start_url)
                ctx.metadata["policy"] = pol
                ctx.timeout_ms = max(int(ctx.timeout_ms), int(pol.click_timeout_ms) * 4)
            except Exception as exc:  # noqa: BLE001
                logger.debug("MISSION_POLICY_RESOLVE_ERR error=%r", exc)

        # Check for resume from checkpoint
        checkpoint = self.store.get_checkpoint(job.job_id)
        resume_from: str | None = None
        if checkpoint and checkpoint["state"] not in ("succeeded", "failed_fatal"):
            resume_from = checkpoint["step_id"]
            logger.info(f"Resuming job {job.job_id} from step {resume_from}")

        skip_until_found = resume_from is not None

        for step in execution_order:
            if not self._running:
                break

            # Skip steps we've already passed during resume
            if skip_until_found:
                if step.step_id == resume_from:
                    skip_until_found = False
                else:
                    continue

            # Execute the step with retry logic
            result = self._execute_with_retry(step, ctx)
            step_results[step.step_id] = result

            if result.artifact:
                artifacts.append(result.artifact)

            # Handle HITL pause cleanly without failing the job
            if result.state.value.startswith("paused"):
                meta = result.metadata or {}
                self.store.update_mission_status(ctx.mission_id, result.state.value)
                self.store._conn.execute(
                    "UPDATE jobs SET status = ?, error = ? WHERE job_id = ?",
                    (result.state.value, result.error or "", job.job_id),
                )
                self.store._conn.commit()
                if self.notifier is not None:
                    self.notifier.notify(NotificationEvent(
                        title=f"Mission Paused ({result.state.value})",
                        body=f"Step '{step.step_id}' requires attention: {result.error or ''}",
                        level="warning",
                        mission_id=ctx.mission_id,
                        pause_state=result.state.value,
                        challenge_kind=str(meta.get("challenge_kind", "")),
                        guidance=str(meta.get("guidance", "")),
                        screenshot_path=str(meta.get("screenshot_path", "")),
                        url=getattr(ctx.page, "url", "") if ctx.page else "",
                    ))
                return {
                    "success": False,
                    "paused": True,
                    "pause_state": result.state.value,
                    "challenge_kind": str(meta.get("challenge_kind", "")),
                    "guidance": str(meta.get("guidance", "")),
                    "screenshot_path": str(meta.get("screenshot_path", "")),
                    "job_id": job.job_id,
                    "step_id": step.step_id,
                    "error": result.error,
                    "artifacts": [],
                }

            # Handle failure
            if result.state in (StepState.FAILED_FATAL, StepState.CANCELLED):
                self.store.fail_job(job.job_id, result.error or "Step failed", retryable=False)
                self.store.emit_event(create_event(
                    mission_id=ctx.mission_id,
                    workflow_id=workflow.workflow_id,
                    event_type=EventTypes.WORKFLOW_FAILED,
                    payload={"job_id": job.job_id, "failed_step": step.step_id, "error": result.error},
                ))
                return {"success": False, "job_id": job.job_id, "error": result.error, "artifacts": []}

            if result.state == StepState.SKIPPED:
                continue

        # All steps succeeded
        self.store.complete_job(job.job_id, artifacts)
        self.store.emit_event(create_event(
            mission_id=ctx.mission_id,
            workflow_id=workflow.workflow_id,
            event_type=EventTypes.WORKFLOW_COMPLETED,
            payload={"job_id": job.job_id, "artifact_count": len(artifacts)},
        ))

        return {
            "success": True,
            "job_id": job.job_id,
            "artifacts": [
                {
                    "id": a.artifact_id,
                    "type": a.type,
                    "path": a.path or "(inline)",
                    **({"preview": " ".join(str(a.content).split())[:200]} if a.content else {}),
                }
                for a in artifacts
            ],
        }

    def _execute_with_retry(self, step: StepDefinition, ctx: ExecutionContext) -> StepResult:
        """Execute a step with rate limiting, recovery-engine decisions, and retry logic."""
        for attempt in range(step.max_retries + 1):
            ctx.attempt_count = attempt

            if ctx.metadata.get("enforce_rate_limit", False) and ctx.app_id:
                self.rate_limiter.wait_if_needed(ctx.app_id)

            if attempt > 0:
                self.store.emit_event(create_event(
                    mission_id=ctx.mission_id,
                    workflow_id=ctx.workflow_id,
                    event_type=EventTypes.STEP_RETRYING,
                    step_id=step.step_id,
                    payload={"attempt": attempt},
                ))
                # Exponential backoff via RateLimiter policy
                wait_time = min(self.rate_limiter.get_backoff(ctx.app_id, attempt - 1), 30.0)
                logger.info(f"Retrying step {step.step_id} (attempt {attempt + 1}/{step.max_retries + 1}) after {wait_time:.1f}s")
                if self._stop_event.wait(wait_time):
                    return StepResult(state=StepState.CANCELLED, error="Mission aborted during retry backoff")

            result = self.executor.execute(step, ctx)

            if result.state == StepState.SUCCEEDED:
                return result
            if result.state == StepState.SKIPPED:
                return result
            if result.state == StepState.FAILED_FATAL:
                return result

            # Consult RecoveryEngine before retrying (prevents duplicating unsafe side-effects)
            decision = self.recovery.decide(result.error or "step_failed", step, ctx)
            if decision == RecoveryAction.RESUME_CHECKPOINT:
                return StepResult(state=StepState.SUCCEEDED, metadata={"recovered_via": "verify_before_retry"})

            pause_map = {
                RecoveryAction.REAUTHENTICATE: StepState.PAUSED_AUTH,
                RecoveryAction.PAUSE_FOR_2FA: StepState.PAUSED_2FA,
                RecoveryAction.PAUSE_FOR_CAPTCHA: StepState.PAUSED_CAPTCHA,
                RecoveryAction.PAUSE_FOR_CONFIRM: StepState.PAUSED_CONFIRM,
                RecoveryAction.PAUSE_FOR_OPERATOR: StepState.PAUSED,
            }
            if decision in pause_map:
                pause_state = pause_map[decision]
                if ctx.job_id:
                    self.store.checkpoint(ctx.job_id, step.step_id, pause_state, {"reason": result.error or ""})
                    if hasattr(self.store, "pause_job"):
                        self.store.pause_job(ctx.job_id, result.error or decision.value, pause_state.value)
                self.store.emit_event(create_event(
                    mission_id=ctx.mission_id,
                    workflow_id=ctx.workflow_id,
                    event_type=EventTypes.RECOVERY_TRIGGERED,
                    step_id=step.step_id,
                    payload={"decision": decision.value, "pause_state": pause_state.value, "error": result.error},
                ))
                return StepResult(state=pause_state, error=f"{decision.value}: {result.error}")

            if decision == RecoveryAction.ABORT_MISSION:
                self.store.emit_event(create_event(
                    mission_id=ctx.mission_id,
                    workflow_id=ctx.workflow_id,
                    event_type=EventTypes.RECOVERY_TRIGGERED,
                    step_id=step.step_id,
                    payload={"decision": decision.value, "error": result.error},
                ))
                return StepResult(state=StepState.FAILED_FATAL, error=f"{decision.value}: {result.error}")

            # Retryable failure — continue loop
            if result.state != StepState.FAILED_RETRYABLE:
                return result

        # Exhausted retries — escalate based on on_failure policy
        if step.on_failure == "skip":
            logger.warning(f"Step {step.step_id} failed after {step.max_retries + 1} attempts, skipping")
            return StepResult(state=StepState.SKIPPED, error="Max retries exceeded, skipped")
        elif step.on_failure == "abort":
            return StepResult(state=StepState.FAILED_FATAL, error="Max retries exceeded")
        else:
            return StepResult(state=StepState.FAILED_FATAL, error=f"Max retries ({step.max_retries}) exceeded")

    # ── Execution Order ───────────────────────────────────────────────

    @staticmethod
    def _resolve_execution_order(workflow: WorkflowDefinition) -> list[StepDefinition]:
        """
        Resolve step execution order from edges (topological sort).
        For linear chains, this is just the step list in order.
        """
        if not workflow.edges:
            return list(workflow.steps)

        # Build adjacency list
        step_map = {s.step_id: s for s in workflow.steps}
        in_degree: dict[str, int] = {s.step_id: 0 for s in workflow.steps}
        adjacency: dict[str, list[str]] = {s.step_id: [] for s in workflow.steps}

        for from_id, to_id, _ in workflow.edges:
            adjacency[from_id].append(to_id)
            in_degree[to_id] = in_degree.get(to_id, 0) + 1

        # Kahn's algorithm
        queue = [sid for sid, deg in in_degree.items() if deg == 0]
        ordered: list[StepDefinition] = []

        while queue:
            current = queue.pop(0)
            if current in step_map:
                ordered.append(step_map[current])
            for neighbor in adjacency.get(current, []):
                in_degree[neighbor] -= 1
                if in_degree[neighbor] == 0:
                    queue.append(neighbor)

        return ordered

    # ── Heartbeat ─────────────────────────────────────────────────────

    def _start_heartbeat(self) -> None:
        """Start a background heartbeat thread renewing the active job's lease."""
        def heartbeat_loop():
            while not self._stop_event.wait(self.heartbeat_interval_seconds):
                job_id = self._current_job_id
                if self._running and job_id:
                    try:
                        renewed = self.store.heartbeat(job_id, self.worker_id)
                        if not renewed:
                            logger.warning(f"Heartbeat did not renew lease for job {job_id}")
                    except Exception as e:  # noqa: BLE001
                        logger.debug(f"Heartbeat error: {e}")

        self._heartbeat_thread = threading.Thread(target=heartbeat_loop, daemon=True)
        self._heartbeat_thread.start()

    # ── Status & Control ──────────────────────────────────────────────

    def get_status(self, mission_id: str) -> dict:
        """Get current mission status and progress."""
        return self.store.get_mission_summary(mission_id)

    def abort(self, mission_id: str) -> None:
        """Abort a running mission."""
        self._running = False
        self._stop_event.set()
        self.store.update_mission_status(mission_id, "aborted")

    def resume(self, mission_id: str, ctx: ExecutionContext) -> dict:
        """Resume a paused/interrupted/failed mission from SQLite checkpoints."""
        mission = None
        if hasattr(self.store, "load_mission_object"):
            mission = self.store.load_mission_object(mission_id)
        if not mission:
            mission_data = self.store.get_mission(mission_id)
            if not mission_data:
                return {"error": f"Mission {mission_id} not found"}
            return {"error": f"Mission {mission_id} lacks persisted workflow steps and cannot be resumed automatically"}

        if hasattr(self.store, "release_paused_jobs"):
            self.store.release_paused_jobs(mission_id)
        if hasattr(self.store, "recover_expired_leases"):
            self.store.recover_expired_leases(max_age_seconds=0)

        logger.info(f"Resuming mission {mission_id} ({len(mission.workflow.steps)} steps)")
        return self.run_mission(mission, ctx)

    def close(self) -> None:
        """Clean up resources."""
        self._running = False
        self._stop_event.set()
        if self._heartbeat_thread and self._heartbeat_thread.is_alive():
            self._heartbeat_thread.join(timeout=2.0)
        if self.worker_pool is not None:
            self.worker_pool.close_all()
        self.store.close()
