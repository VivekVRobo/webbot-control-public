"""Crash-free parallel batch execution: multi-tab (1 account) or multi-process (multiple accounts)."""
from __future__ import annotations

import logging
from concurrent.futures import ProcessPoolExecutor, as_completed
from typing import Any

from core.engine.mission_runner import MissionRunner
from core.engine.workflow_compiler import WorkflowCompiler
from core.policy.safety_gate import SafetyGate
from core.runtime.context import ExecutionContext
from core.runtime.contracts import Mission
from core.state.sqlite_store import SQLiteStateStore

log = logging.getLogger("core.engine.batch_executor")


def _process_worker_entry(
    *,
    db_path: str,
    mission_id: str,
    workflow_path: str,
    app_id: str,
    browser_name: str,
    account_name: str,
    isolated: bool,
    headless: bool,
    output_dir: str,
) -> dict[str, Any]:
    """Top-level picklable worker process owning its own ProfileLock, Playwright loop, and DB connection."""
    from apps.registry import registry
    from core.browser import UniversalBrowser

    store = SQLiteStateStore(db_path)
    policy_rt = None
    try:
        from core.learning import PolicyRuntime, TrajectoryStore, is_self_heal_disabled
        if not is_self_heal_disabled():
            policy_rt = PolicyRuntime(TrajectoryStore())
    except Exception:  # noqa: BLE001
        policy_rt = None
    runner = MissionRunner(store=store, policy_runtime=policy_rt)
    registry.discover_all()
    adapter = None
    browser = None
    try:
        if registry.is_registered(app_id):
            adapter = registry.get_bot(
                app_id,
                browser_name=browser_name,
                account_name=account_name,
                shared_profile=not isolated,
                isolated=isolated,
                headless=headless,
            )
            page = adapter.start()
        else:
            browser = UniversalBrowser(
                app_id=app_id,
                browser_name=browser_name,
                account_name=account_name,
                shared_profile=not isolated,
                isolated=isolated,
                headless=headless,
            )
            page = browser.start()

        mission = store.load_mission_object(mission_id)
        if not mission:
            wf = WorkflowCompiler.from_yaml(workflow_path)
            mission = Mission(mission_id=mission_id, name=wf.name, workflow=wf)

        ctx = ExecutionContext(
            page=page,
            app_id=app_id,
            output_dir=output_dir,
            metadata={
                "adapter": adapter,
                "enforce_rate_limit": True,
                "safety_gate": SafetyGate(confirm_irreversible=True),
            } if adapter else {
                "enforce_rate_limit": True,
                "safety_gate": SafetyGate(confirm_irreversible=True),
            },
        )
        completed = 0
        failed = 0
        results: list[dict[str, Any]] = []
        while True:
            job = store.claim_job(runner.worker_id, mission_id=mission_id)
            if not job:
                break
            ctx.mission_id = mission_id
            ctx.workflow_id = mission.workflow.workflow_id
            ctx.job_id = job.job_id
            ctx.variables = dict(mission.workflow.variables)
            ctx.variables.update(job.input_data)
            ctx.store = store
            res = runner._run_workflow(mission.workflow, job, ctx)
            results.append(res)
            if res.get("success"):
                completed += 1
            else:
                failed += 1
        return {"account": account_name, "completed": completed, "failed": failed, "results": results}
    finally:
        if adapter is not None:
            adapter.close()
        elif browser is not None:
            browser.close()
        runner.close()


class BatchExecutor:
    """Executes DATR batch missions safely across N tabs (1 context) or N processes (N accounts)."""

    @staticmethod
    def run_multi_tab(
        mission: Mission,
        context: Any,
        runner: MissionRunner,
        *,
        num_tabs: int = 2,
        output_dir: str = "./output",
        safety_gate: SafetyGate | None = None,
        adapter: Any | None = None,
        policy_runtime: Any | None = None,
    ) -> dict[str, Any]:
        """Cooperatively multiplexes N tabs inside a single Playwright owner thread (no greenlet conflicts)."""
        if policy_runtime is not None and getattr(runner, "policy_runtime", None) is None:
            runner.policy_runtime = policy_runtime
        num_tabs = max(1, int(num_tabs))
        tabs = [context.pages[0] if (i == 0 and context.pages) else context.new_page() for i in range(num_tabs)]
        owned_extra = tabs[1:] if (context.pages and tabs[0] is context.pages[0]) else tabs
        results: list[dict[str, Any]] = []
        completed = 0
        failed = 0
        tab_idx = 0
        runner.store.update_mission_status(mission.mission_id, "running")
        try:
            while True:
                job = runner.store.claim_job(runner.worker_id, mission_id=mission.mission_id)
                if not job:
                    break
                tab = tabs[tab_idx % len(tabs)]
                tab_idx += 1
                ctx = ExecutionContext(
                    page=tab,
                    app_id=mission.workflow.app_id,
                    output_dir=output_dir,
                    variables={**mission.workflow.variables, **job.input_data},
                    metadata={
                        "adapter": adapter,
                        "enforce_rate_limit": True,
                        "safety_gate": safety_gate or SafetyGate(confirm_irreversible=True),
                    } if adapter else {
                        "enforce_rate_limit": True,
                        "safety_gate": safety_gate or SafetyGate(confirm_irreversible=True),
                    },
                )
                ctx.mission_id = mission.mission_id
                ctx.workflow_id = mission.workflow.workflow_id
                ctx.job_id = job.job_id
                ctx.store = runner.store
                res = runner._run_workflow(mission.workflow, job, ctx)
                results.append(res)
                if res.get("success"):
                    completed += 1
                else:
                    failed += 1
            status = "completed" if failed == 0 else ("partial" if completed > 0 else "failed")
            runner.store.update_mission_status(mission.mission_id, status)
            return {
                "mission_id": mission.mission_id,
                "mode": "multi_tab",
                "tabs_used": len(tabs),
                "status": status,
                "total_jobs": len(results),
                "completed": completed,
                "failed": failed,
                "results": results,
            }
        finally:
            for t in owned_extra:
                try:
                    if not t.is_closed():
                        t.close()
                except Exception as _exc:  # noqa: BLE001
                    log.debug("Ignored error: %r", _exc)

    @staticmethod
    def run_multi_process(
        mission: Mission,
        *,
        db_path: str,
        workflow_path: str,
        accounts: list[str],
        browser_name: str = "chrome",
        isolated: bool = False,
        headless: bool = True,
        output_dir: str = "./output",
    ) -> dict[str, Any]:
        """Runs N isolated OS processes (one per account/profile) sharing the WAL SQLite queue."""
        store = SQLiteStateStore(db_path)
        store.update_mission_status(mission.mission_id, "running")
        worker_summaries: list[dict[str, Any]] = []
        completed = 0
        failed = 0
        try:
            with ProcessPoolExecutor(max_workers=len(accounts)) as pool:
                futs = [
                    pool.submit(
                        _process_worker_entry,
                        db_path=db_path,
                        mission_id=mission.mission_id,
                        workflow_path=workflow_path,
                        app_id=mission.workflow.app_id,
                        browser_name=browser_name,
                        account_name=acc,
                        isolated=isolated,
                        headless=headless,
                        output_dir=output_dir,
                    )
                    for acc in accounts
                ]
                for fut in as_completed(futs):
                    summary = fut.result()
                    worker_summaries.append(summary)
                    completed += int(summary.get("completed", 0))
                    failed += int(summary.get("failed", 0))
            status = "completed" if failed == 0 else ("partial" if completed > 0 else "failed")
            store.update_mission_status(mission.mission_id, status)
            return {
                "mission_id": mission.mission_id,
                "mode": "multi_process",
                "accounts": accounts,
                "status": status,
                "total_jobs": completed + failed,
                "completed": completed,
                "failed": failed,
                "workers": worker_summaries,
            }
        finally:
            store.close()
