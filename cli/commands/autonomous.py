"""CLI command handlers: autonomous."""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from typing import TYPE_CHECKING

from apps.registry import registry
from core.errors import DOM_PROBE_SQLITE_ERRORS, SQLITE_ERRORS

if TYPE_CHECKING:
    from core.autonomous.resolver import GroundingProvider

log = logging.getLogger(__name__)

def cmd_inspect(args: argparse.Namespace) -> int:
    from core.autonomous.inspector import PageInspector
    from core.browser import UniversalBrowser

    raw_b = getattr(args, "browser", None) or "chrome"
    b_choice = "edge" if raw_b == "msedge" else raw_b
    browser = UniversalBrowser(
        app_id="inspector",
        browser_name=b_choice,
        headless=getattr(args, "headless", False),
    )
    try:
        stream = sys.stderr if getattr(args, "profile_only", False) else sys.stdout
        print("=" * 70, file=stream)
        print(f"🔍 INSPECTING WEBPAGE: {args.url}", file=stream)
        print(f"   Browser:  {b_choice.upper()} (headless={getattr(args, 'headless', False)})", file=stream)
        print("=" * 70, file=stream)
        page = browser.start()
        page.goto(args.url, wait_until="domcontentloaded")
        time.sleep(2.0)
        if getattr(args, "profile_only", False):
            from core.archetypes.playbooks import merge_playbooks
            from core.archetypes.profiler import profile_page
            prof = profile_page(page)
            data = prof.to_dict()
            data["directives"] = merge_playbooks(prof).to_dict()
            print(json.dumps(data, indent=2))
            return 0
        elements = PageInspector.inspect_page(page)
        print(f"Discovered {len(elements)} visible interactive elements:")
        print()
        print(PageInspector.format_inventory(elements, limit=40))
        print("=" * 70)
        return 0
    finally:
        browser.close()


def cmd_auto(args: argparse.Namespace) -> int:
    from core.autonomous.actor import AutonomousActor
    from core.autonomous.learner import AutonomousLearner
    from core.browser import UniversalBrowser
    from core.locators.knowledge_store import KnowledgeStore

    raw_b = getattr(args, "browser", None) or "chrome"
    b_choice = "edge" if raw_b == "msedge" else raw_b
    isolated_mode = getattr(args, "isolated", False)
    shared_mode = not isolated_mode
    profile_choice = getattr(args, "profile", None)

    browser = UniversalBrowser(
        app_id="autonomous",
        browser_name=b_choice,
        custom_profile_dir=profile_choice,
        shared_profile=shared_mode,
        isolated=isolated_mode,
        headless=getattr(args, "headless", False),
    )
    kb = KnowledgeStore()
    try:
        print("=" * 70)
        print(f"🤖 AUTONOMOUS EXECUTION ON: {args.url}")
        print(f"🎯 Instruction: '{args.instruction}'")
        print(f"   Browser:     {b_choice.upper()} (headless={getattr(args, 'headless', False)})")
        print("=" * 70)
        page = browser.start()
        page.goto(args.url, wait_until="domcontentloaded")
        time.sleep(2.0)
        res = AutonomousActor.execute_instruction(page, args.instruction, knowledge_store=kb)
        if res.success:
            print("─" * 70)
            print(f"✅ {res.text}")
            print(f"   URL Before: {res.data.get('url_before')}")
            print(f"   URL After:  {res.data.get('url_after')}")
            print(f"   Confidence: {res.data.get('confidence', 0) * 100:.0f}%")
            print("─" * 70)
            # Auto-cache to learner
            if res.data.get("selector"):
                try:
                    loc = page.locator(res.data["selector"]).first
                    AutonomousLearner.record_success(page, res.action, res.data["selector"], loc)
                except DOM_PROBE_SQLITE_ERRORS as _exc:
                    log.debug("Ignored error: %r", _exc)
            return 0
        else:
            print(f"❌ Error: {res.error}", file=sys.stderr)
            return 1
    finally:
        kb.close()
        browser.close()


def cmd_do(args: argparse.Namespace) -> int:
    from contextlib import ExitStack

    from core.autonomous.network_sniffer import NetworkSniffer
    from core.autonomous.plan_cache import PlanCache
    from core.autonomous.planner import AutonomousPlanner
    from core.autonomous.providers import (
        BrowserBotGroundingProvider,
        BrowserBotPlannerProvider,
        attach_bot_to_shared_tab,
        create_grounding_provider,
    )
    from core.browser import UniversalBrowser
    from core.locators.knowledge_store import KnowledgeStore
    from core.policy.safety_gate import SafetyGate

    raw_b = getattr(args, "browser", None) or "chrome"
    b_choice = "edge" if raw_b == "msedge" else raw_b
    isolated_mode = getattr(args, "isolated", False)
    account_choice = getattr(args, "account", None) or "default"
    browser = UniversalBrowser(
        app_id="universal",
        account_name=account_choice,
        browser_name=b_choice,
        custom_profile_dir=getattr(args, "profile", None),
        shared_profile=not isolated_mode,
        isolated=isolated_mode,
        headless=getattr(args, "headless", False),
    )
    kb = KnowledgeStore()
    cache = PlanCache(kb)
    json_path = getattr(args, "observe_json", None)
    no_cache = bool(getattr(args, "no_cache", False) or json_path)
    observation = ExitStack()
    replan = bool(getattr(args, "replan", False))
    dry_run = bool(getattr(args, "dry_run", False))
    auto_yes = getattr(args, "yes", False)
    output_dir = getattr(args, "output", "./output")
    gate = SafetyGate(
        allowed_domains=getattr(args, "allow_domain", None) or None,
        confirm_irreversible=not auto_yes,
        dry_run=dry_run,
    )
    def _confirm_callback(target_url: str, instr: str) -> bool:
        if not sys.stdin or not sys.stdin.isatty():
            return False
        ans = input(f"⚠️  Confirm irreversible action on {target_url}: '{instr}'? [y/N]: ").strip().lower()
        return ans in ("y", "yes")

    def _notify_and_record_do_pause(
        status: str,
        target_url: str,
        goal: str,
        reason: str,
        *,
        challenge_kind: str = "",
        guidance: str = "",
        screenshot_path: str = "",
    ) -> None:
        try:
            from core.notifications.notifier import CompositeNotifier, NotificationEvent
            from core.runtime.contracts import Action, Mission, StepDefinition, WorkflowDefinition, new_mission_id
            from core.state.sqlite_store import SQLiteStateStore

            store = SQLiteStateStore("data/datr_state.db")
            try:
                wf = WorkflowDefinition(
                    workflow_id=f"do_{new_mission_id()}",
                    name=f"do: {goal[:60]}",
                    app_id="autonomous",
                    steps=[StepDefinition(step_id="do_goal", action=Action(type="navigate", target=target_url))],
                )
                m = Mission(mission_id=new_mission_id(), name=wf.name, workflow=wf, inputs=[{"goal": goal, "url": target_url}])
                store.create_mission(m)
                jid = store.create_job(m.mission_id, {"goal": goal, "url": target_url}, 0)
                store._conn.execute("UPDATE jobs SET status = ?, error = ? WHERE job_id = ?", (status, reason, jid))
                store._conn.commit()
                store.update_mission_status(m.mission_id, status)
                CompositeNotifier().notify(NotificationEvent(
                    title=f"bot.py do Paused ({status})",
                    body=f"{goal[:120]} — {reason[:160]}",
                    level="warning",
                    mission_id=m.mission_id,
                    pause_state=status,
                    challenge_kind=challenge_kind,
                    guidance=guidance,
                    screenshot_path=screenshot_path,
                    url=target_url,
                ))
            finally:
                store.close()
        except SQLITE_ERRORS as _exc:
            log.debug("Ignored error: %r", _exc)

    planner_kind = getattr(args, "planner", "none")
    provider_kind = getattr(args, "provider", "none")
    planner_account = getattr(args, "planner_account", None)
    no_learning = bool(getattr(args, "no_learning", False) or json_path)
    traj_store = None
    bandit_policy = None
    policy_rt = None
    if not no_learning:
        try:
            from core.learning import (
                HierarchicalBandit,
                PolicyRuntime,
                ThompsonBandit,
                TrajectoryStore,
                is_self_heal_disabled,
            )
            if not is_self_heal_disabled():
                traj_store = TrajectoryStore()
                bandit_policy = HierarchicalBandit(ThompsonBandit(traj_store))
                policy_rt = PolicyRuntime(traj_store)
        except SQLITE_ERRORS:
            traj_store = None
            bandit_policy = None
            policy_rt = None
    helper_bot = None
    helper_owns_browser = False
    planner_provider = None
    grounding_provider: GroundingProvider | None = None
    try:
        page = browser.start()

        if json_path:
            try:
                observation.enter_context(NetworkSniffer(page, args.url, json_path))
            except ValueError as exc:
                print(str(exc), file=sys.stderr)
                return 2

        # 1. Fast zero-AI cache replay BEFORE lazily opening any planner tab
        if not no_cache and not replan:
            cached = cache.lookup(args.url, args.goal)
            if cached is not None:
                replay_res = cache.replay(
                    page,
                    args.url,
                    args.goal,
                    cached,
                    safety_gate=gate,
                    output_dir=output_dir,
                )
                if replay_res.success or replay_res.status.startswith("paused"):
                    if replay_res.status.startswith("paused"):
                        _notify_and_record_do_pause(replay_res.status, args.url, args.goal, replay_res.error or "")
                    if traj_store is not None:
                        try:
                            from core.learning.reward import RewardCalculator, StepOutcome
                            from core.locators.knowledge_store import normalize_route
                            dom_r, rt_r = normalize_route(args.url)
                            ep_r = traj_store.start_episode(domain=dom_r or "unknown", route_template=rt_r, goal=args.goal, surface="web")
                            rb_r = RewardCalculator().compute(StepOutcome(
                                verified=bool(replay_res.success),
                                verification_signals=("url_changed",) if replay_res.success else (),
                                ai_used=False,
                                safety_blocked=(replay_res.status == "paused_policy"),
                                error_code="" if replay_res.success else replay_res.status,
                            ))
                            traj_store.record_transition(
                                episode_id=ep_r, step_idx=1, context_key=f"{dom_r}{rt_r}",
                                action_kind="plan_cache_replay", intent=args.goal,
                                decision_slot="plan_cache", arm_id=str(cached["plan_key"]),
                                reward=rb_r.total, reward_breakdown=rb_r.components,
                                verified=bool(replay_res.success), error_code="" if replay_res.success else replay_res.status, done=True,
                            )
                            if bandit_policy is not None:
                                bandit_policy.update(f"{dom_r}{rt_r}", "plan_cache", str(cached["plan_key"]), rb_r.reward_01)
                            traj_store.finish_episode(ep_r, status=replay_res.status, ai_calls=0, safety_blocks=1 if replay_res.status == "paused_policy" else 0)
                        except SQLITE_ERRORS as _exc:
                            log.debug("Ignored error: %r", _exc)
                    print(json.dumps({
                        "success": replay_res.success,
                        "status": replay_res.status,
                        "cache_hit": True,
                        "planner_used": False,
                        "plan_key": cached["plan_key"],
                        "workflow_path": cached["workflow_path"],
                        "final_url": replay_res.final_url,
                        "site_profile": getattr(replay_res, "site_profile", None),
                        "playbooks": getattr(replay_res, "playbooks", []),
                        "steps": replay_res.steps,
                        "extracted_data": replay_res.extracted_data,
                        "error": replay_res.error,
                    }, indent=2))
                    return 0 if replay_res.success else 1
                print(f"⚠️  Cached plan failed ({replay_res.error}); falling back to planner...", file=sys.stderr)
                if planner_kind == "none":
                    print(json.dumps({
                        "success": False,
                        "status": "failed",
                        "cache_hit": True,
                        "planner_used": False,
                        "final_url": replay_res.final_url,
                        "site_profile": getattr(replay_res, "site_profile", None),
                        "playbooks": getattr(replay_res, "playbooks", []),
                        "steps": replay_res.steps,
                        "error": f"{replay_res.error} (re-run with --planner claude to heal & refresh cache)",
                    }, indent=2))
                    return 1

        # 2. Lazy planner attach (runs ONLY on cache miss, drift failure, or --replan)
        if planner_kind != "none":
            if planner_account and planner_account != account_choice:
                registry.discover_all()
                helper_bot = registry.get_bot(planner_kind, browser_name=b_choice, account_name=planner_account, headless=getattr(args, "headless", False))
                helper_bot.start()
                helper_owns_browser = True
                planner_provider = BrowserBotPlannerProvider(helper_bot, owns_tab=False)
            else:
                helper_bot = attach_bot_to_shared_tab(planner_kind, browser.context)
                planner_provider = BrowserBotPlannerProvider(helper_bot, owns_tab=True)

        if provider_kind in ("claude", "gemini", "chatgpt") and helper_bot is not None and provider_kind == planner_kind:
            grounding_provider = BrowserBotGroundingProvider(helper_bot, owns_tab=False)
        elif provider_kind in ("claude", "gemini", "chatgpt") and not (provider_kind == "gemini" and os.getenv("GEMINI_API_KEY")):
            g_bot = attach_bot_to_shared_tab(provider_kind, browser.context)
            grounding_provider = BrowserBotGroundingProvider(g_bot, owns_tab=True)
        else:
            grounding_provider = create_grounding_provider(provider_kind)

        planner = AutonomousPlanner(
            safety_gate=gate,
            knowledge_store=kb,
            planner_provider=planner_provider,
            grounding_provider=grounding_provider,
            output_dir=output_dir,
            confirm_callback=_confirm_callback,
            trajectory_store=traj_store,
            bandit=bandit_policy,
            policy_runtime=policy_rt,
        )
        res = planner.run(page, args.url, args.goal)
        if str(res.status).startswith("paused"):
            _notify_and_record_do_pause(
                str(res.status),
                args.url,
                args.goal,
                res.error or "",
                challenge_kind=getattr(res, "challenge_kind", ""),
                guidance=getattr(res, "guidance", ""),
                screenshot_path=getattr(res, "screenshot_path", ""),
            )
        saved_path = None
        if res.success and not json_path:
            explicit_name = getattr(args, "save_workflow", None)
            if explicit_name:
                saved_path = cache.save(args.url, args.goal, res.steps, name=explicit_name, allow_unsafe=True, planner_bot=helper_bot)
            elif not no_cache and not dry_run:
                saved_path = cache.save(args.url, args.goal, res.steps, planner_bot=helper_bot)
        print(json.dumps({
            "success": res.success,
            "status": res.status,
            "cache_hit": False,
            "planner_used": planner_provider is not None,
            "plan_saved_to": str(saved_path) if saved_path else None,
            "final_url": res.final_url,
            "site_profile": getattr(res, "site_profile", None),
            "playbooks": getattr(res, "playbooks", []),
            "steps": res.steps,
            "extracted_data": res.extracted_data,
            "error": res.error,
        }, indent=2))
        if saved_path:
            print(f"Crystallized workflow saved to: {saved_path}", file=sys.stderr)
        return 0 if res.success else 1
    finally:
        observation.close()
        if planner_provider is not None and hasattr(planner_provider, "close"):
            planner_provider.close()
        if grounding_provider is not None and hasattr(grounding_provider, "close"):
            grounding_provider.close()
        if helper_owns_browser and helper_bot is not None:
            helper_bot.close()
        if traj_store is not None:
            traj_store.close()
        kb.close()
        browser.close()


def cmd_swarm(args: argparse.Namespace) -> int:
    from core.engine.swarm_orchestrator import SwarmOrchestrator
    orchestrator = SwarmOrchestrator()
    result = orchestrator.run_swarm(
        prompt=args.prompt,
        apps=args.apps,
        timeout=args.timeout,
        headless=getattr(args, "headless", False),
    )
    print("═" * 70)
    print(f"🏆 SWARM CONSENSUS WINNER: {result.recommended_model.upper()}")
    print(f"   Consensus: {result.consensus_summary}")
    if result.report_path:
        print(f"   Report:    {result.report_path.resolve()}")
    print("═" * 70)
    return 0


def cmd_code_heal(args: argparse.Namespace) -> int:
    from core.engine.code_healer import CodeHealer
    bot = registry.get_bot(args.app, headless=getattr(args, "headless", False))
    try:
        bot.start()
        healer = CodeHealer()
        result = healer.heal(
            bot=bot,
            task_prompt=args.prompt,
            language=args.language,
            max_iterations=args.max_iterations,
            output_path=getattr(args, "output", None),
        )
        return 0 if result.success else 1
    finally:
        bot.close()


