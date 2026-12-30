"""CLI command handlers: evolution."""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from apps.registry import registry

log = logging.getLogger(__name__)

def cmd_learn(args: argparse.Namespace) -> int:
    from core.learning import (
        AutoRollbackMonitor,
        PolicyEvolutionEngine,
        PolicyRuntime,
        PreferenceExporter,
        TrajectoryStore,
        is_self_heal_disabled,
    )
    ts = TrajectoryStore()
    try:
        lc = getattr(args, "learn_command", None) or "status"
        if lc == "status":
            stats = ts.summary_stats()
            stats["kill_switch_active"] = is_self_heal_disabled()
            print(json.dumps(stats, indent=2))
            return 0
        if lc == "policy":
            pol = PolicyRuntime(ts).resolve(args.url)
            print(json.dumps(pol.to_dict(), indent=2))
            return 0
        if lc == "monitor":
            from core.notifications.notifier import CompositeNotifier
            res = AutoRollbackMonitor(ts).check(notifier=CompositeNotifier())
            print(json.dumps(res.__dict__, indent=2))
            return 0
        if lc == "evolve":
            eng = PolicyEvolutionEngine(
                ts,
                min_occurrences=max(1, int(getattr(args, "min_occurrences", 2))),
                min_margin=float(getattr(args, "min_margin", 0.02)),
            )
            live_eval = None
            if getattr(args, "live_verify", False):
                from core.learning.evolution import EvalMetrics
                from core.learning.policy_runtime import clamp_policy
                def _live_eval(pol_dict: dict) -> EvalMetrics:
                    import tempfile

                    from core.autonomous.planner import AutonomousPlanner
                    from core.browser import UniversalBrowser
                    from core.locators.knowledge_store import KnowledgeStore
                    from core.policy.safety_gate import SafetyGate
                    p_res = clamp_policy(pol_dict)
                    recent = [r for r in ts.list_recent_transitions(limit=100) if not int(r.get("verified", 0)) and str(r.get("state_sig", "")).startswith("http")]
                    seen_u: list[str] = []
                    for r in recent:
                        u = str(r["state_sig"])
                        if u not in seen_u:
                            seen_u.append(u)
                        if len(seen_u) >= 3:
                            break
                    if not seen_u:
                        return EvalMetrics(mean_reward=0.0, success_rate=0.0, safety_regressions=0, cases_run=0, notes="no_live_urls")
                    ok_n = 0
                    br = UniversalBrowser(app_id="universal", account_name="evo_verify_tmp", isolated=True, headless=True)
                    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp_kb:
                        tmp_kb_path = tmp_kb.name
                    kb_v = KnowledgeStore(db_path=tmp_kb_path)
                    class _StaticRT:
                        def resolve(self, *_a, **_kw):
                            return p_res
                    try:
                        pg = br.start()
                        pl = AutonomousPlanner(safety_gate=SafetyGate(confirm_irreversible=False), knowledge_store=kb_v, policy_runtime=_StaticRT(), max_steps=3)
                        for u in seen_u:
                            rr = pl.run(pg, u, "extract text")
                            if rr.success:
                                ok_n += 1
                    finally:
                        kb_v.close()
                        br.close()
                        Path(tmp_kb.name).unlink(missing_ok=True)
                    sr = round(ok_n / len(seen_u), 4)
                    return EvalMetrics(mean_reward=sr, success_rate=sr, safety_regressions=0, cases_run=len(seen_u), notes="live_canary")
                live_eval = _live_eval
            dec = eng.run_cycle(apply_changes=bool(getattr(args, "apply", False)), evaluator_fn=live_eval)
            print(json.dumps({
                "promoted": dec.promoted,
                "status": dec.status,
                "active_version_id": dec.active_version_id,
                "candidate_version_id": dec.candidate_version_id,
                "active_metrics": dec.active_metrics.__dict__ if dec.active_metrics else None,
                "candidate_metrics": dec.candidate_metrics.__dict__ if dec.candidate_metrics else None,
                "patches": [p.__dict__ for p in dec.patches],
                "reason": dec.reason,
            }, indent=2))
            return 0 if (dec.status in ("promoted", "dry_run_pass") or dec.reason == "No candidate patches mined.") else 1
        if lc == "rollback":
            out = ts.rollback_to(args.version_id)
            print(json.dumps({"rolled_back_to": out["version_id"], "policy": out["policy"]}, indent=2))
            return 0
        if lc == "export":
            exp = PreferenceExporter(ts)
            fmt = getattr(args, "format", "dpo")
            if fmt == "grpo":
                st = exp.export_grpo(args.out)
            else:
                st = exp.export_dpo(args.out, min_margin=float(getattr(args, "min_margin", 0.5)))
            print(json.dumps(st.__dict__, indent=2))
            return 0
        print("Usage: python bot.py learn <status|policy|evolve|monitor|rollback|export>", file=sys.stderr)
        return 2
    finally:
        ts.close()


def cmd_repair(args: argparse.Namespace) -> int:
    from core.learning import TrajectoryStore
    from core.repair import (
        BrowserTabPatchProposer,
        FileImportPatchProposer,
        WorktreeRepairSandbox,
        build_repair_bundle,
        triage_failures,
    )
    ts = TrajectoryStore()
    try:
        rc = getattr(args, "repair_command", None) or "scan"
        if rc == "scan":
            clusters = triage_failures(ts)
            print(json.dumps({"cluster_count": len(clusters), "clusters": clusters[:40]}, indent=2))
            return 0
        if rc == "list":
            print(json.dumps({"patches": ts.list_repair_patches()}, indent=2))
            return 0
        if rc == "show":
            rec = ts.get_repair_patch(args.patch_id)
            if not rec:
                print(f"Repair patch not found: {args.patch_id}", file=sys.stderr)
                return 1
            print(json.dumps(rec, indent=2))
            return 0
        if rc == "propose":
            clusters = [c for c in ts.list_repair_clusters(limit=200) if c["cluster_id"] == args.cluster_id]
            if not clusters:
                print(f"Cluster not found: {args.cluster_id}. Run `python bot.py repair scan` first.", file=sys.stderr)
                return 1
            cl = clusters[0]
            if cl["classification"] == "CHALLENGE_BOUNDARY":
                print("Refusing to propose code repair for CHALLENGE_BOUNDARY (human handoff only).", file=sys.stderr)
                return 1
            bundle = build_repair_bundle(cl, source_files=list(getattr(args, "source", []) or []))
            proposer: FileImportPatchProposer | BrowserTabPatchProposer
            if args.provider == "file":
                if not args.patch_json:
                    print("Pass --patch-json <file> when using --provider file", file=sys.stderr)
                    return 2
                proposer = FileImportPatchProposer(args.patch_json)
                patch = proposer.propose(bundle)
            else:
                registry.discover_all()
                p_bot = registry.get_bot(args.provider, account_name=getattr(args, "account", None))
                p_bot.start()
                try:
                    proposer = BrowserTabPatchProposer(p_bot)
                    patch = proposer.propose(bundle)
                finally:
                    p_bot.close()
            if patch is None:
                detail = getattr(proposer, "last_error", "")
                print(f"No valid patch proposed.{(' Reason: ' + detail) if detail else ''}", file=sys.stderr)
                return 1
            ver = WorktreeRepairSandbox(".", store=ts).verify_patch(patch)
            print(json.dumps(ver.__dict__, indent=2))
            return 0 if ver.status == "awaiting_approval" else 1
        if rc == "apply":
            rec = ts.get_repair_patch(args.patch_id)
            if not rec:
                print(f"Repair patch not found: {args.patch_id}", file=sys.stderr)
                return 1
            if not getattr(args, "yes", False):
                if not sys.stdin or not sys.stdin.isatty():
                    print("Interactive approval required (or pass --yes explicitly).", file=sys.stderr)
                    return 2
                ans = input(f"Merge approved repair branch {rec['branch_name']} ({rec['summary']})? [y/N]: ").strip().lower()
                if ans not in ("y", "yes"):
                    print("Aborted.")
                    return 1
            out = WorktreeRepairSandbox(".", store=ts).apply_approved_patch(args.patch_id)
            print(json.dumps(out, indent=2))
            return 0
        if rc == "reject":
            out = WorktreeRepairSandbox(".", store=ts).reject_patch(args.patch_id, reason=getattr(args, "reason", "Rejected by operator"))
            print(json.dumps(out, indent=2))
            return 0
        print("Usage: python bot.py repair <scan|propose|list|show|apply|reject>", file=sys.stderr)
        return 2
    finally:
        ts.close()


