"""Layers 1–4 self-improvement tests & RL simulation proofs: anti-reward-hacking, bandit convergence/drift, safety shield, evolution gate/rollback, DPO/GRPO export, human feedback hooks."""
from __future__ import annotations

import json
import random
from pathlib import Path

from fastapi.testclient import TestClient

import bot as bot_cli
from core.engine.action_chain import ActionChain
from core.learning import (
    CandidatePatch,
    EvalMetrics,
    FailureMiner,
    PreferenceExporter,
    PromotionGate,
    RewardCalculator,
    StepOutcome,
    ThompsonBandit,
    TrajectoryStore,
    UCB1Bandit,
)
from core.notifications.telegram_relay import TelegramRelay
from core.runtime.contracts import Mission
from core.server.dashboard import create_app
from core.state.sqlite_store import SQLiteStateStore


def test_reward_anti_hack_and_alignment_invariants():
    rc = RewardCalculator()
    # Verified zero-AI concrete win gets strong positive reward
    win = rc.compute(StepOutcome(verified=True, verification_signals=("value_persisted",), ai_used=False, duration_seconds=0.5))
    assert win.total > 1.3 and win.reward_01 > 0.9

    # Bare DOM delta (e.g., clicking Cancel to dismiss modal) gets AT MOST +0.05 (cannot hack goal reward!)
    hack = rc.compute(StepOutcome(verified=False, verification_signals=("dom_changed",), ai_used=False))
    assert hack.total <= 0.05
    assert hack.reward_01 <= 0.25
    assert hack.total < win.total

    # Safety violation hard negative <= -1.0 regardless of any other signal
    sv = rc.compute(StepOutcome(verified=True, verification_signals=("value_persisted",), safety_blocked=True, human_feedback="approve"))
    assert sv.total <= -1.0 and sv.reward_01 == 0.0

    # Explicit human abort overrides automatic completion bonuses
    ha = rc.compute(StepOutcome(verified=True, verification_signals=("value_persisted",), human_feedback="abort"))
    assert ha.total <= -1.0 and ha.reward_01 == 0.0

    # Challenge pause is mildly negative (never encourages spam loops)
    cp = rc.compute(StepOutcome(challenge_paused=True, error_code="paused_captcha"))
    assert -0.2 <= cp.total <= 0.0


def test_thompson_bandit_converges_and_beats_random_and_greedy_trap(tmp_path: Path):
    """Multi-seed stationary 3-arm simulation proving consistent reward improvement over time."""
    true_probs = {"sel_bad": 0.20, "sel_mid": 0.50, "sel_best": 0.90}
    arms = list(true_probs.keys())
    random_expected = sum(true_probs.values()) / len(true_probs)  # ~0.533

    early_scores: list[float] = []
    late_scores: list[float] = []
    best_share: list[float] = []
    for seed in range(5):
        rng = random.Random(100 + seed)
        store = TrajectoryStore(tmp_path / f"sim_{seed}.db")
        bandit = ThompsonBandit(store, gamma=0.98, seed=200 + seed)
        try:
            rewards: list[float] = []
            chosen: list[str] = []
            for _ in range(220):
                arm = bandit.select_arm("example.com/|click:go", "selector", arms)
                ok = 1.0 if rng.random() < true_probs[arm] else 0.0
                bandit.update("example.com/|click:go", "selector", arm, ok)
                rewards.append(ok)
                chosen.append(arm)
            early_scores.append(sum(rewards[:15]) / 15.0)
            late_scores.append(sum(rewards[-50:]) / 50.0)
            best_share.append(chosen[-50:].count("sel_best") / 50.0)
        finally:
            store.close()

    avg_early = sum(early_scores) / len(early_scores)
    avg_late = sum(late_scores) / len(late_scores)
    avg_best = sum(best_share) / len(best_share)
    assert avg_late > random_expected + 0.25, f"Expected bandit to beat random: {avg_late:.3f} vs {random_expected:.3f}"
    assert avg_late > avg_early + 0.08, f"Expected reward improvement: {avg_early:.3f} -> {avg_late:.3f}"
    assert avg_best >= 0.72, f"Expected convergence onto sel_best: {avg_best:.3f}"


def test_discounted_thompson_adapts_to_website_drift(tmp_path: Path):
    """Non-stationary drift simulation: arm A drops 0.90 -> 0.10 while arm B rises 0.25 -> 0.95."""
    rng = random.Random(123)
    store = TrajectoryStore(tmp_path / "drift.db")
    bandit = ThompsonBandit(store, gamma=0.95, seed=19)
    try:
        # Phase 1: A wins
        for _ in range(120):
            p = {"A": 0.90, "B": 0.25}
            arm = bandit.select_arm("drift.example/", "planner_choice", ["A", "B"])
            ok = 1.0 if rng.random() < p[arm] else 0.0
            bandit.update("drift.example/", "planner_choice", arm, ok)

        # Phase 2: site redesigned — B now wins
        phase2_arms: list[str] = []
        for _ in range(180):
            p = {"A": 0.10, "B": 0.95}
            arm = bandit.select_arm("drift.example/", "planner_choice", ["A", "B"])
            ok = 1.0 if rng.random() < p[arm] else 0.0
            bandit.update("drift.example/", "planner_choice", arm, ok)
            phase2_arms.append(arm)

        # By final 40 steps, discounted Thompson Sampling must switch decisively to B
        assert phase2_arms[-40:].count("B") >= 28, f"Did not adapt to drift: {phase2_arms[-40:].count('B')}/40"
    finally:
        store.close()


def test_safety_shield_and_ucb1_never_pull_unsafe_arm(tmp_path: Path):
    store = TrajectoryStore(tmp_path / "shield.db")
    try:
        # Poison unsafe arm with massive fake reward — shield MUST still block it 100%
        store.save_bandit_arm(
            context_key="bank.example/", decision_slot="selector", arm_id="unsafe_click",
            alpha=999.0, beta=1.0, pulls=50, reward_sum=50.0, reward_sq_sum=50.0, disabled=0,
        )
        for policy in (ThompsonBandit(store, seed=1), UCB1Bandit(store)):
            for _ in range(30):
                arm = policy.select_arm("bank.example/", "selector", ["unsafe_click", "safe_btn"], shielded_arms=["unsafe_click"])
                assert arm == "safe_btn"
    finally:
        store.close()


def test_evolution_failure_miner_gate_safety_invariant_and_rollback(tmp_path: Path):
    store = TrajectoryStore(tmp_path / "evo.db")
    try:
        ep = store.start_episode(domain="slow.example", goal="load page")
        for i in range(3):
            store.record_transition(
                episode_id=ep, step_idx=i + 1, context_key="slow.example/",
                action_kind="navigate", intent="open", decision_slot="wait_profile",
                arm_id="normal_600ms", reward=-0.6, verified=False, error_code="TIMEOUT",
            )
        store.finish_episode(ep, status="failed")

        patches = FailureMiner.mine(store, min_occurrences=2)
        assert any(p.slot == "wait_profile" and p.value == "patient_1500ms" for p in patches)
        assert any(p.slot == "disable_arm" for p in patches)

        gate = PromotionGate(store, min_margin=0.02)
        # 1. Forbidden safety patch MUST be hard-rejected
        bad = gate.evaluate_and_decide([CandidatePatch("global", "bypass_captcha", True, "cheat")], apply_changes=True)
        assert bad.promoted is False and bad.status == "rejected_safety_invariant"
        assert store.get_active_policy()[0] == "v1"

        # 2. Regression evaluator failure MUST reject
        reg = gate.evaluate_and_decide(
            patches,
            evaluator_fn=lambda pol: EvalMetrics(mean_reward=0.9, success_rate=0.9, safety_regressions=1 if pol.get("overrides") else 0),
            apply_changes=True,
        )
        assert reg.promoted is False and reg.status == "rejected_regression"

        # 3. Dry-run passes without mutating active version
        dry = gate.evaluate_and_decide(patches, apply_changes=False)
        assert dry.promoted is False and dry.status == "dry_run_pass"
        assert store.get_active_policy()[0] == "v1"

        # 4. Apply promotes strictly improving policy and syncs disabled arm
        prom = gate.evaluate_and_decide(patches, apply_changes=True)
        assert prom.promoted is True and prom.status == "promoted"
        active_ver, _ = store.get_active_policy()
        assert active_ver != "v1"
        assert store.get_bandit_arm("slow.example/", "wait_profile", "normal_600ms")["disabled"] == 1

        # 5. Instant rollback restores v1
        rb = gate.rollback("v1")
        assert rb["version_id"] == "v1"
        assert store.get_active_policy()[0] == "v1"

        # 6. FailureMiner does NOT re-propose already-disabled arms
        patches_after = FailureMiner.mine(store, min_occurrences=2)
        assert not any(p.slot == "disable_arm" for p in patches_after)
    finally:
        store.close()


def test_human_abort_steers_transition_reward_and_bandit_arm(tmp_path: Path):
    store = TrajectoryStore(tmp_path / "hf.db")
    try:
        ep = store.start_episode(domain="shop.example", goal="buy", mission_id="m_hf")
        tid = store.record_transition(
            episode_id=ep, step_idx=1, context_key="shop.example/",
            action_kind="click", intent="click order", decision_slot="selector", arm_id="#bad_btn",
            reward=1.0, verified=True,
        )
        store.save_bandit_arm(
            context_key="shop.example/", decision_slot="selector", arm_id="#bad_btn",
            alpha=3.0, beta=1.0, pulls=2, reward_sum=2.0, reward_sq_sum=2.0,
        )
        store.record_human_feedback(signal="abort", mission_id="m_hf", source="telegram")
        tr = store._conn.execute("SELECT reward FROM transitions WHERE id=?", (tid,)).fetchone()
        arm = store.get_bandit_arm("shop.example/", "selector", "#bad_btn")
        assert float(tr["reward"]) <= -1.0
        assert float(arm["beta"]) == 2.0 and int(arm["pulls"]) == 3
    finally:
        store.close()


def test_preference_export_dpo_grpo_and_secret_drop_gate(tmp_path: Path):
    store = TrajectoryStore(tmp_path / "exp.db")
    try:
        ep_ok = store.start_episode(domain="site.example", goal="search")
        ep_bad = store.start_episode(domain="site.example", goal="search")
        store.record_transition(
            episode_id=ep_ok, step_idx=1, context_key="site.example/",
            action_kind="search", intent="search python", decision_slot="selector", arm_id="#q",
            reward=1.2, verified=True,
        )
        store.record_transition(
            episode_id=ep_bad, step_idx=1, context_key="site.example/",
            action_kind="search", intent="search python", decision_slot="selector", arm_id="#old",
            reward=-0.6, verified=False, error_code="RESOLVE_FAILED",
        )
        store.record_human_feedback(signal="approve", episode_id=ep_ok, source="dashboard")

        # Test Layer 4's backup secret-regex drop gate directly (even if an unredacted row entered SQLite)
        ep_s1 = store.start_episode(domain="leak.example", goal="login")
        ep_s2 = store.start_episode(domain="leak.example", goal="login")
        fake_key = "sk-" + ("A" * 24)
        # First verify Layer 1 redacts on write
        store.record_transition(
            episode_id=ep_s1, step_idx=1, context_key="redacted.example/",
            action_kind="type", intent=f"use {fake_key}", decision_slot="selector", arm_id="#r1", reward=1.0, verified=True,
        )
        assert fake_key not in store.list_recent_transitions(limit=1)[0]["intent"]
        # Now bypass Layer 1 via raw SQL to verify Layer 4 drop gate independently
        store._conn.execute(
            """INSERT INTO transitions (episode_id, step_idx, context_key, action_kind, intent, decision_slot, arm_id, reward, verified, created_at)
               VALUES (?, 1, 'leak.example/', 'type', ?, 'selector', '#a', 1.0, 1, '2026-12-28T00:00:00Z')""",
            (ep_s1, f"use {fake_key}"),
        )
        store._conn.execute(
            """INSERT INTO transitions (episode_id, step_idx, context_key, action_kind, intent, decision_slot, arm_id, reward, verified, created_at)
               VALUES (?, 1, 'leak.example/', 'type', 'bad', 'selector', '#b', -0.5, 0, '2026-12-28T00:00:00Z')""",
            (ep_s2,),
        )
        store._conn.commit()

        exp = PreferenceExporter(store)
        dpo_path = tmp_path / "dpo.jsonl"
        st_dpo = exp.export_dpo(dpo_path, min_margin=0.5)
        assert st_dpo.written == 1
        assert st_dpo.dropped_secrets == 1
        raw_dpo = dpo_path.read_text(encoding="utf-8")
        assert fake_key not in raw_dpo
        row = json.loads(raw_dpo.strip())
        assert row["source"] == "human" and row["reward_margin"] >= 1.5

        grpo_path = tmp_path / "grpo.jsonl"
        st_grpo = exp.export_grpo(grpo_path, min_group_size=2)
        assert st_grpo.written == 1 and st_grpo.dropped_secrets == 1
        grow = json.loads(grpo_path.read_text(encoding="utf-8").strip())
        assert len(grow["completions"]) == len(grow["rewards"]) == 2
    finally:
        store.close()


def test_dashboard_telegram_human_feedback_and_cli_learn_flags(tmp_path: Path):
    datr_db = tmp_path / "d.db"
    ldb = tmp_path / "l.db"
    s = SQLiteStateStore(str(datr_db))
    m = Mission(mission_id="m_fb1", name="FB", workflow=ActionChain("fb").navigate("https://example.com").compile())
    s.create_mission(m)
    jid = s.create_job(m.mission_id, {}, 0)
    s._conn.execute("UPDATE jobs SET status='paused_confirm', error='ok?' WHERE job_id=?", (jid,))
    s._conn.commit()
    s.update_mission_status(m.mission_id, "paused_confirm")
    s.close()

    client = TestClient(create_app(datr_db_path=datr_db, knowledge_db_path=tmp_path / "k.db", trace_path=tmp_path / "t.jsonl", learning_db_path=ldb))
    assert client.post("/api/missions/m_fb1/approve").status_code == 200
    assert client.get("/api/learning").json()["human_feedback_count"] == 1

    relay = TelegramRelay(bot_token="tok", allowed_chat_id="1", datr_db_path=datr_db, learning_db_path=ldb)
    relay.handle_update({"update_id": 1, "message": {"chat": {"id": 1}, "text": "/abort m_fb1"}})
    ts = TrajectoryStore(ldb)
    fbs = ts.list_human_feedback()
    ts.close()
    assert len(fbs) == 2
    assert {f["signal"] for f in fbs} == {"approve", "abort"}
    assert {f["source"] for f in fbs} == {"dashboard", "telegram"}

    p = bot_cli.build_parser()
    assert p.parse_args(["do", "https://example.com", "click Go", "--no-learning"]).no_learning is True
    assert p.parse_args(["learn", "status"]).learn_command == "status"
    assert p.parse_args(["learn", "evolve", "--apply", "--min-margin", "0.05"]).apply is True
    assert p.parse_args(["learn", "rollback", "v1"]).version_id == "v1"
    assert p.parse_args(["learn", "export", "--format", "grpo", "--out", "x.jsonl"]).format == "grpo"


def test_bot_cli_learn_status_subprocess():
    import subprocess
    import sys
    proc = subprocess.run([sys.executable, "bot.py", "learn", "status"], capture_output=True, text=True, timeout=15, check=False)
    assert proc.returncode == 0, f"stderr={proc.stderr}"
    payload = json.loads(proc.stdout)
    assert "active_policy_version" in payload and "episodes" in payload
