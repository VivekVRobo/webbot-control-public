"""CLI command handlers: workflows."""
from __future__ import annotations

import argparse
import csv
import json
import logging
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from apps.registry import registry

if TYPE_CHECKING:
    from core.base_bot import BaseWebAppBot

log = logging.getLogger(__name__)

def cmd_chain(args: argparse.Namespace) -> int:

    from core.browser import UniversalBrowser
    from core.engine.action_chain import ActionChain
    from core.engine.step_executor import StepExecutor
    from core.runtime.context import ExecutionContext
    from core.runtime.contracts import StepState

    raw_b = getattr(args, "browser", None) or "chrome"
    b_choice = "edge" if raw_b == "msedge" else raw_b
    isolated_choice = getattr(args, "isolated", False)
    shared = not isolated_choice
    profile = getattr(args, "profile", None)
    account = getattr(args, "account", None) or "default"
    headless = getattr(args, "headless", False)
    if getattr(args, "watch", False):
        headless = False

    # Parse action tokens into ActionChain
    chain = ActionChain(args.app)
    tokens = list(args.actions)
    i = 0
    while i < len(tokens):
        cmd = tokens[i].lower()
        if cmd == "navigate" and i + 1 < len(tokens):
            chain.navigate(tokens[i + 1])
            i += 2
        elif cmd == "click" and i + 1 < len(tokens):
            chain.click(tokens[i + 1])
            i += 2
        elif cmd == "type" and i + 2 < len(tokens):
            chain.type(tokens[i + 1], tokens[i + 2])
            i += 3
        elif cmd == "wait" and i + 1 < len(tokens):
            chain.wait(tokens[i + 1])
            i += 2
        elif cmd == "scrape" and i + 1 < len(tokens):
            chain.scrape(tokens[i + 1])
            i += 2
        elif cmd == "screenshot":
            chain.screenshot()
            i += 1
        else:
            print(f"Unknown or incomplete chain action at token {i + 1}. See 'webbot chain --help'.", file=sys.stderr)
            return 1

    workflow = chain.compile()
    print("═" * 60)
    print(f"⛓️  ACTION CHAIN: {args.app}")
    print(f"   Steps: {len(workflow.steps)}")
    for s in workflow.steps:
        print(f"   • {s.step_id}: {s.action.type} → {s.action.target}")
    print("═" * 60)

    # Get or create browser
    registry.discover_all()
    bot: BaseWebAppBot | None = None
    if registry.is_registered(args.app):
        bot = registry.get_bot(args.app, browser_name=b_choice, account_name=account,
                               profile_dir=profile, shared_profile=shared, isolated=isolated_choice, headless=headless)
        try:
            bot.start()
            page = bot.page
        except Exception:  # noqa: BLE001  # boundary: fallback to failed start message for arbitrary adapter start() errors
            page = None
            bot = None
    else:
        browser = UniversalBrowser(
            app_id=args.app, browser_name=b_choice, account_name=account,
            custom_profile_dir=profile, shared_profile=shared, isolated=isolated_choice, headless=headless,
        )
        page = browser.start()
        bot = None

    if not page:
        print("❌ Failed to start browser", file=sys.stderr)
        return 1

    ctx = ExecutionContext(page=page, app_id=args.app, output_dir=getattr(args, "output", "./output"))
    executor = StepExecutor()

    try:
        for step in workflow.steps:
            result = executor.execute(step, ctx)
            succeeded = result.state == StepState.SUCCEEDED
            status_icon = "✅" if succeeded else "❌"
            print(f"  {status_icon} {step.step_id} ({step.action.type}:{step.action.target}) → {result.state}")
            if result.error:
                print(f"     Error: {result.error}")
            if result.artifact:
                art = result.artifact
                if art.content:
                    print(f"     📄 Extracted: {art.content[:200]}")
                if art.path:
                    print(f"     💾 Saved: {art.path}")
            if not succeeded:
                print(f"Chain stopped at {step.step_id} ({result.state}).", file=sys.stderr)
                return 1
    finally:
        if bot:
            bot.close()
        elif browser:
            browser.close()

    print("═" * 60)
    print("✅ Chain completed successfully")
    return 0


def _preview_workflow(path: str, variables: dict[str, str]) -> int:
    """Show template structure without resolving an adapter or creating a mission."""
    from yaml import YAMLError

    from core.engine.workflow_compiler import WorkflowCompiler

    try:
        workflow = WorkflowCompiler.from_yaml(path)
        # Targets, parameters and variable values can contain private inputs.
        outline = {
            "name": workflow.name,
            "app": workflow.app_id,
            "variable_names": sorted(workflow.variables.keys() | variables.keys()),
            "steps": [
                {
                    "id": step.step_id,
                    "action": step.action.type,
                    "extract": step.extract.get("type") if step.extract else None,
                }
                for step in workflow.steps
            ],
        }
        output = json.dumps(outline, indent=2)
    except (OSError, YAMLError, ValueError, TypeError, KeyError, AttributeError) as exc:
        # YAML exceptions may include source lines. Only report the error class.
        print(f"Cannot preview workflow ({type(exc).__name__}).", file=sys.stderr)
        return 1
    print(output)
    return 0


def cmd_workflow(args: argparse.Namespace) -> int:
    from core.browser import UniversalBrowser
    from core.engine.mission_runner import MissionRunner
    from core.engine.workflow_compiler import WorkflowCompiler
    from core.runtime.context import ExecutionContext

    raw_b = getattr(args, "browser", None) or "chrome"
    b_choice = "edge" if raw_b == "msedge" else raw_b
    isolated_choice = getattr(args, "isolated", False)
    shared = not isolated_choice
    profile = getattr(args, "profile", None)
    account = getattr(args, "account", None) or "default"
    headless = getattr(args, "headless", False)

    # Find the workflow file
    workflows = WorkflowCompiler.discover_workflows()
    if args.name not in workflows:
        print(f"❌ Workflow '{args.name}' not found. Available:", file=sys.stderr)
        for name in sorted(workflows.keys()):
            print(f"   • {name}", file=sys.stderr)
        return 1

    # Never silently run with a template default after a malformed override.
    variables = {}
    for index, assignment in enumerate(getattr(args, "var", []), start=1):
        key, separator, value = assignment.partition("=")
        if not separator or not key.strip():
            print(f"Invalid --var #{index}. Expected key=value with a nonblank key.", file=sys.stderr)
            return 1
        variables[key.strip()] = value.strip()
    if getattr(args, "preview", False):
        return _preview_workflow(workflows[args.name], variables)

    workflow = WorkflowCompiler.from_yaml(workflows[args.name])
    workflow.variables.update(variables)

    print("═" * 60)
    print(f"📋 WORKFLOW: {workflow.name}")
    print(f"   App: {workflow.app_id}")
    print(f"   Steps: {len(workflow.steps)}")
    print(f"   Variables: {len(workflow.variables)}")
    print("═" * 60)

    registry.discover_all()
    adapter = None
    if registry.is_registered(workflow.app_id):
        adapter = registry.get_bot(
            workflow.app_id,
            browser_name=b_choice,
            account_name=account,
            profile_dir=profile,
            shared_profile=shared,
            isolated=isolated_choice,
            headless=headless,
        )
        page = adapter.start()
        browser = None
    else:
        browser = UniversalBrowser(
            app_id=workflow.app_id, browser_name=b_choice, account_name=account,
            custom_profile_dir=profile, shared_profile=shared, isolated=isolated_choice, headless=headless,
        )
        page = browser.start()

    from core.policy.safety_gate import SafetyGate
    runner = MissionRunner()
    ctx = ExecutionContext(
        page=page, app_id=workflow.app_id,
        output_dir=getattr(args, "output", "./output"),
        variables=workflow.variables,
        metadata={
            "adapter": adapter,
            "enforce_rate_limit": True,
            "safety_gate": SafetyGate(confirm_irreversible=True),
        } if adapter else {
            "enforce_rate_limit": True,
            "safety_gate": SafetyGate(confirm_irreversible=True),
        },
    )

    try:
        mission = runner.create_mission(workflow.name, workflow, inputs=[variables or {}])
        result = runner.run_mission(mission, ctx)
        print("═" * 60)
        print(f"{'✅' if result['status'] == 'completed' else '⚠️'} Mission {result['status']}")
        print(f"   Jobs: {result['completed']}/{result['total_jobs']} completed")
        for r in result.get("results", []):
            for art in r.get("artifacts", []):
                preview = art.get("preview")
                if preview and art["path"] == "(inline)":
                    print(f"   📦 {art['type']}: {preview}")
                else:
                    print(f"   📦 {art['type']}: {art['path']}")
        print("═" * 60)
        return 0 if result["status"] == "completed" else 1
    finally:
        if adapter:
            adapter.close()
        elif browser:
            browser.close()
        runner.close()


def _load_batch_inputs(path: Path) -> list[dict]:
    """Validate the entire batch before starting any jobs, including the first one."""
    suffix = path.suffix.lower()
    if suffix not in {".csv", ".json"}:
        raise ValueError("expected a .csv or .json file")

    rows: list[dict] = []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        if suffix == ".csv":
            reader = csv.DictReader(handle, strict=True)
            headers = reader.fieldnames or []
            if any(not field.strip() for field in headers):
                raise ValueError("blank CSV column name")
            if len(set(headers)) != len(headers):
                raise ValueError("duplicate CSV column name")
            for row in reader:
                # DictReader uses a None key for extra columns and None values for missing ones.
                if None in row or None in row.values():
                    raise ValueError(f"wrong number of columns on CSV line {reader.line_num}")
                rows.append(row)
        else:
            data = json.load(handle)
            rows = data if isinstance(data, list) else [data]
            for index, item in enumerate(rows, 1):
                if not isinstance(item, dict):
                    raise TypeError(f"JSON item {index} must be an object")

    # MissionRunner defaults to a single job when given an empty list.
    if not rows:
        raise ValueError("no jobs found in batch input")
    return rows


def cmd_batch(args: argparse.Namespace) -> int:
    from core.browser import UniversalBrowser
    from core.engine.mission_runner import MissionRunner
    from core.engine.workflow_compiler import WorkflowCompiler
    from core.runtime.context import ExecutionContext

    raw_b = getattr(args, "browser", None) or "chrome"
    b_choice = "edge" if raw_b == "msedge" else raw_b
    isolated_choice = getattr(args, "isolated", False)
    shared = not isolated_choice
    profile = getattr(args, "profile", None)
    account = getattr(args, "account", None) or "default"

    workflows = WorkflowCompiler.discover_workflows()
    if args.name not in workflows:
        print(f"❌ Workflow '{args.name}' not found.", file=sys.stderr)
        return 1

    workflow = WorkflowCompiler.from_yaml(workflows[args.name])

    try:
        inputs = _load_batch_inputs(Path(args.input))
    except OSError as exc:
        print(f"Cannot read batch input ({exc.strerror}).", file=sys.stderr)
        return 1
    except UnicodeDecodeError:
        print("Batch input must use UTF-8.", file=sys.stderr)
        return 1
    except json.JSONDecodeError as exc:
        print(f"Invalid JSON at line {exc.lineno}, column {exc.colno}.", file=sys.stderr)
        return 1
    except csv.Error:
        print("Invalid CSV. Check quoting and field sizes.", file=sys.stderr)
        return 1
    except (TypeError, ValueError) as exc:
        print(f"Invalid batch input: {exc}.", file=sys.stderr)
        return 1

    print("═" * 60)
    print(f"📦 BATCH EXECUTION: {workflow.name}")
    print(f"   App: {workflow.app_id}")
    print(f"   Jobs: {len(inputs)}")
    print(f"   Workers: {args.workers}")
    print(f"   Failure Budget: {getattr(args, 'failure_budget', 5)}")
    print("═" * 60)

    from core.engine.batch_executor import BatchExecutor
    from core.notifications.notifier import CompositeNotifier
    from core.policy.safety_gate import SafetyGate

    accounts_arg = getattr(args, "accounts", None)
    accounts_list = [a.strip() for a in accounts_arg.split(",") if a.strip()] if accounts_arg else []
    headless_mode = not getattr(args, "headed", False)
    use_async_tabs = bool(getattr(args, "async_tabs", False))
    runner = MissionRunner(notifier=CompositeNotifier())

    # Async overlapping multi-tab path when --async-tabs is passed
    if use_async_tabs and args.workers > 1 and not (len(accounts_list) > 1):
        from core.engine.async_batch_executor import AsyncBatchExecutor
        try:
            mission = runner.create_mission(
                workflow.name, workflow, inputs=inputs,
                concurrency=args.workers,
                failure_budget=getattr(args, "failure_budget", 5),
            )
            result = AsyncBatchExecutor.run(
                mission,
                db_path="data/datr_state.db",
                concurrency=args.workers,
                headless=headless_mode,
                safety_gate=SafetyGate(confirm_irreversible=True),
                notifier=CompositeNotifier(),
            )
            print(json.dumps(result, indent=2))
            return 0 if result["status"] == "completed" else 1
        finally:
            runner.close()

    # Multi-process path when multiple accounts or --isolated with --workers > 1
    if args.workers > 1 and (len(accounts_list) > 1 or isolated_choice):
        eff_accounts = accounts_list if len(accounts_list) > 1 else [f"{account}_w{i+1}" for i in range(args.workers)]
        try:
            mission = runner.create_mission(
                workflow.name, workflow, inputs=inputs,
                concurrency=len(eff_accounts),
                failure_budget=getattr(args, "failure_budget", 5),
            )
            result = BatchExecutor.run_multi_process(
                mission,
                db_path="data/datr_state.db",
                workflow_path=workflows[args.name],
                accounts=eff_accounts,
                browser_name=b_choice,
                isolated=isolated_choice,
                headless=headless_mode,
                output_dir=getattr(args, "output", "./output"),
            )
            print(json.dumps(result, indent=2))
            return 0 if result["status"] == "completed" else 1
        finally:
            runner.close()

    registry.discover_all()
    adapter = None
    if registry.is_registered(workflow.app_id):
        adapter = registry.get_bot(
            workflow.app_id,
            browser_name=b_choice,
            account_name=account,
            profile_dir=profile,
            shared_profile=shared,
            isolated=isolated_choice,
            headless=headless_mode,
        )
        page = adapter.start()
        browser = None
    else:
        browser = UniversalBrowser(
            app_id=workflow.app_id, browser_name=b_choice, account_name=account,
            custom_profile_dir=profile, shared_profile=shared, isolated=isolated_choice, headless=headless_mode,
        )
        page = browser.start()

    ctx = ExecutionContext(
        page=page, app_id=workflow.app_id,
        output_dir=getattr(args, "output", "./output"),
        metadata={
            "adapter": adapter,
            "enforce_rate_limit": True,
            "safety_gate": SafetyGate(confirm_irreversible=True),
        } if adapter else {
            "enforce_rate_limit": True,
            "safety_gate": SafetyGate(confirm_irreversible=True),
        },
    )

    try:
        mission = runner.create_mission(
            workflow.name, workflow, inputs=inputs,
            concurrency=args.workers,
            failure_budget=getattr(args, "failure_budget", 5),
        )
        if args.workers > 1:
            result = BatchExecutor.run_multi_tab(
                mission,
                page.context,
                runner,
                num_tabs=args.workers,
                output_dir=getattr(args, "output", "./output"),
                safety_gate=SafetyGate(confirm_irreversible=True),
                adapter=adapter,
            )
        else:
            result = runner.run_mission(mission, ctx)
        print("═" * 60)
        print(f"{'✅' if result['status'] == 'completed' else '⚠️'} Batch {result['status']}")
        print(f"   Completed: {result['completed']}/{result['total_jobs']}")
        print(f"   Failed: {result['failed']}")
        print(f"   Mission ID: {result['mission_id']}")
        print("═" * 60)
        return 0 if result["status"] == "completed" else 1
    finally:
        if adapter:
            adapter.close()
        elif browser:
            browser.close()
        runner.close()


def cmd_mission(args: argparse.Namespace) -> int:
    from core.state.sqlite_store import SQLiteStateStore

    store = SQLiteStateStore("data/datr_state.db")
    mc = getattr(args, "mission_command", None)

    if mc == "list":
        # List all missions from DB
        conn = store._conn
        rows = conn.execute("SELECT * FROM missions ORDER BY created_at DESC LIMIT 20").fetchall()
        print("═" * 60)
        print(f"📋 MISSIONS ({len(rows)} found)")
        print("═" * 60)
        for r in rows:
            print(f"  {r['mission_id']} │ {r['name']:<30} │ {r['status']:<10} │ {r['created_at']}")
        store.close()
        return 0

    if mc == "status":
        summary = store.get_mission_summary(args.mission_id)
        print("═" * 60)
        print(f"📊 MISSION STATUS: {summary.get('mission_id', 'N/A')}")
        print(f"   Name: {summary.get('name', 'N/A')}")
        print(f"   Status: {summary.get('status', 'N/A')}")
        print(f"   Total Jobs: {summary.get('total_jobs', 0)}")
        print(f"   Completed: {summary.get('completed', 0)}")
        print(f"   Failed: {summary.get('failed', 0)}")
        print(f"   Pending: {summary.get('pending', 0)}")
        print(f"   Running: {summary.get('running', 0)}")
        print("═" * 60)
        store.close()
        return 0

    if mc == "events":
        events = store.get_events(args.mission_id, since=getattr(args, "since", None))
        print("═" * 60)
        print(f"📜 EVENTS for {args.mission_id} ({len(events)} events)")
        print("═" * 60)
        for e in events:
            step = f" [{e.step_id}]" if e.step_id else ""
            print(f"  {e.timestamp} │ {e.event_type:<25}{step} │ {json.dumps(e.payload)[:60]}")
        store.close()
        return 0

    if mc == "abort":
        store.update_mission_status(args.mission_id, "aborted")
        print(f"⛔ Mission {args.mission_id} aborted")
        store.close()
        return 0

    if mc == "resume":
        from core.browser import UniversalBrowser
        from core.engine.mission_runner import MissionRunner
        from core.notifications.notifier import CompositeNotifier
        from core.policy.safety_gate import SafetyGate
        from core.runtime.context import ExecutionContext

        loaded = store.load_mission_object(args.mission_id)
        if loaded and any(step.step_id == "campaign_goal" for step in loaded.workflow.steps):
            print("Use campaign --manifest FILE --resume --mission-id ID for campaigns.", file=sys.stderr)
            store.close()
            return 2
        print(f"▶️  Resuming mission {args.mission_id}")
        store._conn.execute(
            "UPDATE jobs SET status = 'pending', claimed_by = NULL, lease_until = NULL WHERE mission_id = ? AND status IN ('failed', 'interrupted')",
            (args.mission_id,),
        )
        store._conn.commit()
        if not loaded or not loaded.workflow.steps:
            store.update_mission_status(args.mission_id, "pending")
            print("   Legacy mission lacks persisted workflow steps; jobs reset to pending.")
            store.close()
            return 0

        raw_b = getattr(args, "browser", "chrome") or "chrome"
        b_choice = "edge" if raw_b == "msedge" else raw_b
        acc_choice = getattr(args, "account", "default") or "default"
        iso_choice = bool(getattr(args, "isolated", False))
        hl_choice = bool(getattr(args, "headless", False))
        runner = MissionRunner(store=store, notifier=CompositeNotifier())
        adapter = None
        browser = None
        registry.discover_all()
        if registry.is_registered(loaded.workflow.app_id):
            adapter = registry.get_bot(
                loaded.workflow.app_id,
                browser_name=b_choice,
                account_name=acc_choice,
                shared_profile=not iso_choice,
                isolated=iso_choice,
                headless=hl_choice,
            )
            page = adapter.start()
        else:
            browser = UniversalBrowser(
                app_id=loaded.workflow.app_id,
                browser_name=b_choice,
                account_name=acc_choice,
                shared_profile=not iso_choice,
                isolated=iso_choice,
                headless=hl_choice,
            )
            page = browser.start()
        try:
            ctx = ExecutionContext(
                page=page,
                app_id=loaded.workflow.app_id,
                variables=loaded.workflow.variables,
                metadata={
                    "adapter": adapter,
                    "enforce_rate_limit": True,
                    "safety_gate": SafetyGate(confirm_irreversible=True),
                } if adapter else {
                    "enforce_rate_limit": True,
                    "safety_gate": SafetyGate(confirm_irreversible=True),
                },
            )
            result = runner.resume(args.mission_id, ctx)
            print(json.dumps(result, indent=2))
            return 0 if result.get("status") == "completed" else 1
        finally:
            if adapter is not None:
                adapter.close()
            elif browser is not None:
                browser.close()
            runner.close()

    print(" Unknown mission subcommand. Use: list, status, events, resume, abort", file=sys.stderr)
    store.close()
    return 1


def cmd_unified(args: argparse.Namespace) -> int:
    from core.browser import UniversalBrowser
    from core.desktop import DesktopSafetyGate
    from core.engine.unified_orchestrator import UnifiedOrchestrator
    from core.notifications.notifier import CompositeNotifier
    from core.policy.safety_gate import SafetyGate

    spec = UnifiedOrchestrator.from_yaml(args.workflow)
    needs_web = any(str(s.get("kind") or ("desktop" if "window" in s else "web")).lower() == "web" for s in spec.get("steps", []))
    browser = None
    page = None
    try:
        if needs_web:
            browser = UniversalBrowser(
                app_id="unified",
                browser_name="chrome",
                account_name=getattr(args, "account", "default") or "default",
                headless=bool(getattr(args, "headless", False)),
            )
            page = browser.start()
        orch = UnifiedOrchestrator(
            web_safety_gate=SafetyGate(confirm_irreversible=True),
            desktop_safety_gate=DesktopSafetyGate(confirm_irreversible=True),
            notifier=CompositeNotifier(),
            output_dir=getattr(args, "output", "./output"),
            operator_approved=bool(getattr(args, "yes", False)),
        )
        res = orch.run(spec, page=page)
        print(json.dumps(res.__dict__, indent=2, default=str))
        return 0 if res.success else 1
    finally:
        if browser is not None:
            browser.close()



def cmd_campaign(args: argparse.Namespace) -> int:
    """Run or dry-run a universal resumable campaign over DATR SQLiteStateStore + SafetyGate."""
    from core.browser import UniversalBrowser
    from core.engine.campaign_runner import CampaignRunner, load_campaign_manifest
    from core.policy.safety_gate import SafetyGate
    from core.state.sqlite_store import SQLiteStateStore

    app_id = getattr(args, "app", "") or "universal"
    default_url = getattr(args, "url", "") or ""
    if app_id != "universal":
        if not registry.is_registered(app_id):
            print("ERROR: Unknown app ID", file=sys.stderr)
            return 2
        default_url = default_url or registry.get_adapter(app_id).default_url
    if args.resume != bool(args.mission_id) or ((args.retry_failed or args.skip_reviewed) and not args.resume):
        print("ERROR: Resume needs both --resume and --mission-id. --retry-failed and --skip-reviewed require resume.", file=sys.stderr)
        return 2
    try:
        jobs = load_campaign_manifest(
            args.manifest,
            default_url=default_url,
            goal_template=getattr(args, "goal_template", "") or "",
            limit=int(getattr(args, "count", 0) or 0),
        )
    except (FileNotFoundError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if not jobs:
        print("ERROR: Campaign manifest contains zero jobs.", file=sys.stderr)
        return 2

    store = SQLiteStateStore(getattr(args, "db_path", "data/datr_state.db"))
    gate = SafetyGate(confirm_irreversible=True, dry_run=bool(getattr(args, "dry_run", False)))
    runner = CampaignRunner(
        store,
        safety_gate=gate,
        dedup_enabled=bool(getattr(args, "dedup", False)),
        max_per_session=int(getattr(args, "max_per_session", 15)),
        max_retries=args.max_retries,
        inter_job_delay_s=float(getattr(args, "delay", 0.0) or 0.0),
        output_dir=getattr(args, "output_dir", "./output/campaign"),
    )
    mission_id = getattr(args, "mission_id", "") or ""
    try:
        if getattr(args, "dry_run", False):
            summary = runner.dry_run_validate(mission_id or "dry_run", jobs)
            print(json.dumps(summary.to_dict(), indent=2))
            return 0

        mid = runner.create_or_resume_mission(
            f"campaign_{app_id}",
            jobs,
            mission_id=mission_id if getattr(args, "resume", False) else "",
            app_id=app_id,
            retry_failed=bool(getattr(args, "retry_failed", False)),
            skip_reviewed=args.skip_reviewed,
        )
        raw_b = getattr(args, "browser", None) or "chrome"
        b_choice = "edge" if raw_b == "msedge" else raw_b
        headless = False if getattr(args, "headed", False) else bool(getattr(args, "headless", True))
        browser = UniversalBrowser(
            app_id=app_id,
            browser_name=b_choice,
            account_name=getattr(args, "account", "default") or "default",
            headless=headless,
        )
        browser.start()
        try:
            ctx = browser.context
            if ctx is None:
                print("ERROR: Browser context failed to initialize.", file=sys.stderr)
                return 1
            summary = runner.run(
                mission_id=mid,
                page_factory=ctx.new_page,
                page_closer=lambda pg: pg.close(),
                app_id=app_id,
                enforce_rate_limit=True,
            )
            print(json.dumps(summary.to_dict(), indent=2))
            return 0 if summary.status == "completed" else 1
        finally:
            browser.close()
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    finally:
        store.close()
