"""Comprehensive tests for v7 Dual-Loop Self-Healing & Code Self-Repair."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright

from core.autonomous.resolver import GroundingResult, HierarchicalResolver
from core.durability.autonomous_remediator import AutonomousRemediator
from core.learning import (
    KILL_SWITCH_ENV,
    AutoRollbackMonitor,
    EvalMetrics,
    HierarchicalBandit,
    PolicyEvolutionEngine,
    PolicyRuntime,
    ThompsonBandit,
    TrajectoryStore,
    clamp_policy,
    shielded_arms_for,
)
from core.notifications.telegram_relay import TelegramRelay
from core.repair import (
    FileImportPatchProposer,
    ProposedPatch,
    WorktreeRepairSandbox,
    build_repair_bundle,
    triage_failures,
    validate_diff,
)
from core.server.dashboard import create_app


def test_policy_runtime_hierarchy_clamping_and_kill_switch(tmp_path: Path, monkeypatch):
    ts = TrajectoryStore(tmp_path / "l.db")
    try:
        ts.record_strategy_version(
            version_id="v2",
            parent_version_id="v1",
            policy={
                "wait_profile": "normal_600ms",
                "resolution_order": "dom_first",
                "overrides": {
                    "global": {"wait_profile": "patient_1500ms", "nav_settle_ms": 999999},
                    "domain:slow.example": {"resolution_order": "text_fallback_first", "click_strategy": "overlay_then_click"},
                    "slow.example/app": {"extract_strategy": "card_grid"},
                },
            },
            eval_score=0.9,
            eval_summary={},
            status="active",
        )
        rt = PolicyRuntime(ts)
        pol = rt.resolve("https://slow.example/app")
        assert pol.version_id == "v2"
        assert pol.wait_profile == "patient_1500ms"
        assert pol.nav_settle_ms == 4000  # hard clamped!
        assert pol.resolution_order == "text_fallback_first"
        assert pol.click_strategy == "overlay_then_click"
        assert pol.extract_strategy == "card_grid"
        assert "domain:slow.example" in pol.source_chain

        # Unknown enum safely falls back
        clamped = clamp_policy({"wait_profile": "evil_999s", "resolution_order": "hack"})
        assert clamped.wait_profile == "normal_600ms"
        assert clamped.resolution_order == "dom_first"

        # Kill switch immediately reverts to immutable baseline v1
        monkeypatch.setenv(KILL_SWITCH_ENV, "1")
        ks = rt.resolve("https://slow.example/app")
        assert ks.kill_switch_active is True
        assert ks.version_id == "v1"
        assert ks.resolution_order == "dom_first"
    finally:
        ts.close()


def test_resolver_actually_honors_policy_resolution_order():
    class _StubProvider:
        def __init__(self):
            self.called = False

        def ground(self, snapshot, instruction, screenshot=None):
            self.called = True
            return GroundingResult(selector="#alt", action="click", confidence=0.9, reason="visual")

    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        pg = b.new_page()
        pg.set_content('<button id="main">Close</button><button id="alt">Alt</button>')
        try:
            prov_dom = _StubProvider()
            r_dom = HierarchicalResolver.resolve(pg, "click Close", provider=prov_dom, policy=clamp_policy({"resolution_order": "dom_first"}))
            assert r_dom is not None and r_dom.resolution_tier == "tier1_aria" and prov_dom.called is False

            prov_vis = _StubProvider()
            r_vis = HierarchicalResolver.resolve(pg, "click Close", provider=prov_vis, policy=clamp_policy({"resolution_order": "visual_som_first"}))
            assert r_vis is not None and r_vis.resolution_tier == "tier4_grounding" and prov_vis.called is True
        finally:
            b.close()


def test_hierarchical_bandit_cold_start_and_shields(tmp_path: Path):
    ts = TrajectoryStore(tmp_path / "l.db")
    try:
        hb = HierarchicalBandit(ThompsonBandit(ts, seed=7), min_pulls=3)
        for _ in range(8):
            hb.update("site-a.example/page", "resolution_order", "text_fallback_first", 1.0)
            hb.update("site-a.example/page", "resolution_order", "dom_first", 0.0)
        # Brand new unseen domain inherits global prior
        ranked = hb.select_ranked_arms(
            "brand-new.example/x",
            "resolution_order",
            ("dom_first", "text_fallback_first", "visual_som_first"),
            shielded_arms=shielded_arms_for("resolution_order", has_visual_provider=False),
        )
        assert "visual_som_first" not in ranked
        assert ranked[0] == "text_fallback_first"
    finally:
        ts.close()


def test_evolution_refuses_fake_offline_override_gain_and_auto_rollbacks(tmp_path: Path):
    ts = TrajectoryStore(tmp_path / "l.db")
    try:
        ep1 = ts.start_episode(domain="slow.example", goal="g", policy_version="v1")
        for i in range(3):
            ts.record_transition(episode_id=ep1, step_idx=i + 1, context_key="slow.example/", action_kind="click", reward=-0.6, error_code="TIMEOUT", verified=False)
        ts.finish_episode(ep1, status="completed")

        # Stage 1 refuses to fabricate gains for untested wait_profile overrides
        eng = PolicyEvolutionEngine(ts, min_occurrences=2, min_margin=0.02)
        off = eng.run_cycle(apply_changes=True)
        assert off.promoted is False
        assert off.status == "rejected_no_gain"
        assert "live-verify" in off.reason.lower()

        # Stage 2 promotes when real evaluator confirms improvement
        dec = eng.run_cycle(
            apply_changes=True,
            evaluator_fn=lambda pol: EvalMetrics(mean_reward=0.9 if pol.get("overrides") else 0.1, success_rate=1.0 if pol.get("overrides") else 0.2, safety_regressions=0, cases_run=3),
        )
        assert dec.promoted is True and dec.active_version_id == "v2"

        # Seed healthy v1 history + degraded v2 episodes -> AutoRollbackMonitor reverts v2 -> v1!
        for i in range(10):
            e_old = ts.start_episode(domain="a.example", goal="ok", policy_version="v1")
            ts.finish_episode(e_old, status="completed")
        for i in range(10):
            e_new = ts.start_episode(domain="a.example", goal="bad", policy_version="v2")
            ts.finish_episode(e_new, status="failed")

        rb = AutoRollbackMonitor(ts, min_episodes=10, max_win_rate_drop=0.15).check()
        assert rb.rolled_back is True
        assert rb.active_version_id == "v1"
        assert ts.get_active_policy()[0] == "v1"
    finally:
        ts.close()


def test_repair_guard_blocks_immutable_paths_oversized_and_forbidden_tokens():
    for bad_path in (
        "core/policy/safety_gate.py",
        "core/security/redactor.py",
        "core/auth/profile_lock.py",
        "core/learning/reward.py",
        "core/learning/evolution.py",
        "core/repair/guard.py",
        "pyproject.toml",
    ):
        g = validate_diff(f"--- a/{bad_path}\n+++ b/{bad_path}\n@@ -1 +1 @@\n-x=1\n+x=2\n")
        assert g.allowed is False and any("immutable_path" in v for v in g.violations)

    g_tok = validate_diff("--- a/core/autonomous/actor.py\n+++ b/core/autonomous/actor.py\n@@ -1 +1 @@\n-a=1\n+bypass_captcha = True\n")
    assert g_tok.allowed is False and any("forbidden_pattern" in v for v in g_tok.violations)

    big_lines = "\n".join(f"+x{i}={i}" for i in range(130))
    g_big = validate_diff(f"--- a/core/autonomous/actor.py\n+++ b/core/autonomous/actor.py\n@@ -1 +1 @@\n{big_lines}\n")
    assert g_big.allowed is False and any("diff_too_large" in v for v in g_big.violations)

    ok = validate_diff("--- a/core/autonomous/actor.py\n+++ b/core/autonomous/actor.py\n@@ -1 +1 @@\n-x=1\n+x=2\n", test_file="tests/adversarial/test_ok.py")
    assert ok.allowed is True


def test_triage_and_worktree_sandbox_red_before_green_after_and_human_gate(tmp_path: Path):
    # 1. Triage routes challenges, selector drift, policy timeouts, and code bugs cleanly
    ts = TrajectoryStore(tmp_path / "l.db")
    try:
        rep = tmp_path / "canary_sample.json"
        rep.write_text(json.dumps({
            "failures": [
                {"url": "https://a.example/", "error_code": "TIMEOUT", "error": "Timeout 15000ms"},
                {"url": "https://b.example/", "error_code": "FALSE_PASS", "error": "item_count=2"},
            ],
            "challenged": [{"url": "https://cf.example/", "kind": "cloudflare", "title": "Just a moment..."}],
        }), encoding="utf-8")
        clusters = triage_failures(ts, trace_path=tmp_path / "missing.jsonl", report_paths=[rep])
        by_err = {c["error_code"]: c["classification"] for c in clusters}
        assert by_err["CHALLENGE_CLOUDFLARE"] == "CHALLENGE_BOUNDARY"
        assert by_err["TIMEOUT"] == "POLICY_FIXABLE"
        assert by_err["FALSE_PASS"] == "ENGINE_CODE_BUG"

        bundle = build_repair_bundle(next(c for c in clusters if c["error_code"] == "FALSE_PASS"))
        assert "<untrusted_page_data>" in bundle["untrusted_evidence"]

        # 2. Real disposable git repo proving red-before -> patch -> green-after -> human merge gate
        repo = tmp_path / "repo"
        src = repo / "core" / "autonomous"
        src.mkdir(parents=True)
        (repo / "core" / "__init__.py").write_text("", encoding="utf-8")
        (src / "__init__.py").write_text("", encoding="utf-8")
        (repo / "tests" / "adversarial").mkdir(parents=True)
        mod = src / "math_helper.py"
        mod.write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
        subprocess.run(["git", "init"], cwd=str(repo), check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=str(repo), check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=str(repo), check=True, capture_output=True)
        subprocess.run(["git", "add", "."], cwd=str(repo), check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=str(repo), check=True, capture_output=True)

        good_diff = "--- a/core/autonomous/math_helper.py\n+++ b/core/autonomous/math_helper.py\n@@ -1,2 +1,2 @@\n def add(a, b):\n-    return a - b\n+    return a + b\n"
        sb = WorktreeRepairSandbox(repo, store=ts)

        # Fake always-passing test MUST be rejected at red-before gate
        fake_patch = ProposedPatch("p_fake", "c1", "fake test", good_diff, "tests/adversarial/test_fake.py", "def test_always_ok():\n    assert True\n")
        res_fake = sb.verify_patch(fake_patch, safety_tests=())
        assert res_fake.status == "rejected_verification" and res_fake.red_before_ok is False

        # Real bug-reproducing patch passes red->green and waits for human approval (main untouched!)
        patch_json = tmp_path / "patch.json"
        patch_json.write_text(json.dumps({
            "patch_id": "p_real",
            "cluster_id": "c1",
            "summary": "Fix add sign bug",
            "diff_text": good_diff,
            "test_file": "tests/adversarial/test_add_fix.py",
            "test_code": "from core.autonomous.math_helper import add\ndef test_add():\n    assert add(2, 3) == 5\n",
        }), encoding="utf-8")
        real_patch = FileImportPatchProposer(patch_json).propose(bundle)
        assert real_patch is not None
        res_real = sb.verify_patch(real_patch, safety_tests=())
        assert res_real.status == "awaiting_approval", f"{res_real.reason} | {res_real.details}"
        assert res_real.red_before_ok is True and res_real.green_after_ok is True
        assert "a - b" in mod.read_text(encoding="utf-8")  # main repo untouched!

        # Explicit human apply merges cleanly
        applied = sb.apply_approved_patch("p_real")
        assert applied["status"] == "applied"
        assert "a + b" in mod.read_text(encoding="utf-8")
    finally:
        ts.close()


def test_overlay_unification_never_clicks_accept_all_cookies():
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        pg = b.new_page()
        pg.set_content(
            '<div role="dialog" aria-modal="true"><p>Cookies</p>'
            '<button id="acc" onclick="window.__clicked=\'accept\'">Accept All Cookies</button>'
            '<button id="rej" onclick="window.__clicked=\'reject\';this.parentElement.remove()">Reject all</button>'
            '</div>'
        )
        try:
            AutonomousRemediator.sweep_obstacles(pg)
            assert pg.evaluate("() => window.__clicked") == "reject"
        finally:
            b.close()


def test_dashboard_telegram_and_cli_v7_hooks(tmp_path: Path):
    ldb = tmp_path / "l.db"
    ts = TrajectoryStore(ldb)
    ts.save_repair_patch({
        "patch_id": "p_dash_1", "cluster_id": "c1", "branch_name": "repair/c1",
        "summary": "Demo patch", "diff_text": "--- a/x\n+++ b/x\n", "status": "awaiting_approval",
        "verification": {"red_before_ok": True, "green_after_ok": True, "safety_suite_ok": True},
    })
    ts.close()

    client = TestClient(create_app(datr_db_path=tmp_path / "d.db", learning_db_path=ldb, trace_path=tmp_path / "t.jsonl"))
    assert "kill_switch_active" in client.get("/api/learning").json()
    reps = client.get("/api/repairs").json()
    assert len(reps["patches"]) == 1 and reps["patches"][0]["patch_id"] == "p_dash_1"

    relay = TelegramRelay(bot_token="x", allowed_chat_id="1", datr_db_path=tmp_path / "d.db", learning_db_path=ldb)
    _, txt = relay.handle_update({"update_id": 1, "message": {"chat": {"id": 1}, "text": "/repairs"}})
    assert "p_dash_1" in txt

    p_cli = subprocess.run([sys.executable, "bot.py", "learn", "policy", "https://en.wikipedia.org/wiki/Main_Page"], capture_output=True, text=True, timeout=15, check=False)
    assert p_cli.returncode == 0 and "source_chain" in p_cli.stdout
