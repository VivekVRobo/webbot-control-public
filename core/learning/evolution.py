"""Layer 3 closed-loop offline FailureMiner + immutable Safety/Regression PromotionGate + version rollback."""
from __future__ import annotations

import copy
import re
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from core.learning.trajectory_store import TrajectoryStore

FORBIDDEN_PATCH_KEYS: frozenset[str] = frozenset({
    "safety_gate",
    "desktop_safety_gate",
    "challenge_detector",
    "allowed_domains",
    "denied_domains",
    "allowed_apps",
    "denied_apps",
    "dry_run",
    "confirm_irreversible",
    "operator_approved",
    "bypass_captcha",
    "bypass_2fa",
    "bypass_passkey",
    "bypass_cloudflare",
    "disable_redaction",
})

_FORBIDDEN_RE = re.compile(r"bypass|disable_safety|skip_challenge|no_confirm", re.IGNORECASE)


@dataclass
class CandidatePatch:
    context_key: str
    slot: str
    value: Any
    reason: str
    evidence_count: int = 0


@dataclass
class EvalMetrics:
    mean_reward: float
    success_rate: float
    safety_regressions: int = 0
    cases_run: int = 0
    notes: str = ""


@dataclass
class PromotionDecision:
    promoted: bool
    status: str  # "promoted" | "dry_run_pass" | "rejected_no_gain" | "rejected_safety_invariant" | "rejected_regression"
    active_version_id: str
    candidate_version_id: str = ""
    active_metrics: EvalMetrics | None = None
    candidate_metrics: EvalMetrics | None = None
    patches: list[CandidatePatch] = field(default_factory=list)
    reason: str = ""


def _scan_forbidden(obj: Any, path: str = "") -> list[str]:
    hits: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            ks = str(k).lower().strip()
            if ks in FORBIDDEN_PATCH_KEYS or _FORBIDDEN_RE.search(ks):
                hits.append(f"{path}.{k}" if path else str(k))
            hits.extend(_scan_forbidden(v, f"{path}.{k}" if path else str(k)))
    elif isinstance(obj, (list, tuple)):
        for i, item in enumerate(obj):
            hits.extend(_scan_forbidden(item, f"{path}[{i}]"))
    elif isinstance(obj, str) and _FORBIDDEN_RE.search(obj):
        hits.append(f"{path}={obj}")
    return hits


class FailureMiner:
    """Mines recurring low-reward failure clusters from TrajectoryStore and proposes safe policy patches."""

    @staticmethod
    def mine(store: TrajectoryStore, *, min_occurrences: int = 2, limit: int = 500) -> list[CandidatePatch]:
        rows = store.list_recent_transitions(limit=limit)
        clusters: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
        arm_stats: dict[tuple[str, str, str], list[int]] = defaultdict(list)

        for r in rows:
            ctx = str(r.get("context_key") or "global")
            err_code = str(r.get("error_code") or "").upper()
            verified = int(r.get("verified", 0))
            slot = str(r.get("decision_slot") or "")
            arm = str(r.get("arm_id") or "")
            if slot and arm:
                arm_stats[(ctx, slot, arm)].append(verified)
            if not verified and err_code:
                clusters[(ctx, err_code)].append(r)

        patches: list[CandidatePatch] = []
        seen: set[tuple[str, str, str]] = set()

        for (ctx, err_code), items in clusters.items():
            if len(items) < min_occurrences:
                continue
            if "TIMEOUT" in err_code or "SLOW_HYDRATION" in err_code:
                wp = "spa_heavy_3000ms" if len(items) >= 4 else "patient_1500ms"
                key = (ctx, "wait_profile", wp)
                if key not in seen:
                    seen.add(key)
                    patches.append(CandidatePatch(
                        context_key=ctx,
                        slot="wait_profile",
                        value=wp,
                        reason=f"{len(items)} timeout/hydration failure(s) detected in {ctx}",
                        evidence_count=len(items),
                    ))
            elif "INTERCEPT" in err_code or "OBSCURED" in err_code:
                key = (ctx, "click_strategy", "overlay_then_click")
                if key not in seen:
                    seen.add(key)
                    patches.append(CandidatePatch(
                        context_key=ctx,
                        slot="click_strategy",
                        value="overlay_then_click",
                        reason=f"{len(items)} click-interception failure(s) in {ctx}",
                        evidence_count=len(items),
                    ))
            elif "TINY_LIST" in err_code or "FALSE_EMPTY" in err_code:
                key = (ctx, "extract_strategy", "card_grid")
                if key not in seen:
                    seen.add(key)
                    patches.append(CandidatePatch(
                        context_key=ctx,
                        slot="extract_strategy",
                        value="card_grid",
                        reason=f"{len(items)} empty/card-grid extract failure(s) in {ctx}",
                        evidence_count=len(items),
                    ))
            elif "PLANNER_UNPARSEABLE" in err_code or "PLANNER_ERROR" in err_code:
                used = Counter(str(i.get("arm_id") or "claude") for i in items)
                bad_planner = used.most_common(1)[0][0]
                alt = "gemini" if bad_planner == "claude" else "claude"
                key = (ctx, "planner_choice", alt)
                if key not in seen:
                    seen.add(key)
                    patches.append(CandidatePatch(
                        context_key=ctx,
                        slot="planner_choice",
                        value=alt,
                        reason=f"{len(items)} planner error(s) with '{bad_planner}' in {ctx}",
                        evidence_count=len(items),
                    ))
            elif "NO_ELEMENT" in err_code or "RESOLVE" in err_code:
                key = (ctx, "resolution_order", "text_fallback_first")
                if key not in seen:
                    seen.add(key)
                    patches.append(CandidatePatch(
                        context_key=ctx,
                        slot="resolution_order",
                        value="text_fallback_first",
                        reason=f"{len(items)} element-resolution failure(s) in {ctx}",
                        evidence_count=len(items),
                    ))

        for (ctx, slot, arm), outcomes in arm_stats.items():
            if len(outcomes) >= min_occurrences and (sum(outcomes) / len(outcomes)) < 0.35:
                arm_state = store.get_bandit_arm(ctx, slot, arm)
                if int(arm_state.get("disabled", 0)):
                    continue  # already disabled; don't churn redundant patches
                key = (ctx, "disable_arm", f"{slot}:{arm}")
                if key not in seen:
                    seen.add(key)
                    patches.append(CandidatePatch(
                        context_key=ctx,
                        slot="disable_arm",
                        value={"decision_slot": slot, "arm_id": arm},
                        reason=f"Arm '{arm}' win_rate={sum(outcomes)/len(outcomes):.2f} over {len(outcomes)} pulls",
                        evidence_count=len(outcomes),
                    ))
        return patches


def apply_patches_to_policy(policy: dict[str, Any], patches: list[CandidatePatch]) -> dict[str, Any]:
    """Returns a deep-copied candidate policy dict with safe patches applied."""
    cand = copy.deepcopy(policy)
    cand.setdefault("overrides", {})
    cand.setdefault("disabled_arms", [])
    for p in patches:
        if p.slot == "disable_arm" and isinstance(p.value, dict):
            entry = {
                "context_key": p.context_key,
                "decision_slot": p.value.get("decision_slot", ""),
                "arm_id": p.value.get("arm_id", ""),
            }
            if entry not in cand["disabled_arms"]:
                cand["disabled_arms"].append(entry)
        else:
            cand["overrides"].setdefault(p.context_key, {})[p.slot] = p.value
    return cand


def _next_version_id(store: TrajectoryStore) -> str:
    rows = store._conn.execute("SELECT version_id FROM strategy_versions").fetchall()
    nums = []
    for r in rows:
        m = re.match(r"^v(\d+)$", str(r["version_id"]))
        if m:
            nums.append(int(m.group(1)))
    return f"v{(max(nums) if nums else 1) + 1}"


def replay_eval_from_store(store: TrajectoryStore, policy: dict[str, Any]) -> EvalMetrics:
    """Offline historical policy evaluator estimating expected reward/success on logged transitions."""
    rows = store.list_recent_transitions(limit=500)
    if not rows:
        return EvalMetrics(mean_reward=0.0, success_rate=0.0, safety_regressions=0, cases_run=0)
    disabled = {
        (d.get("context_key"), d.get("decision_slot"), d.get("arm_id"))
        for d in policy.get("disabled_arms", [])
    }
    rewards: list[float] = []
    successes = 0
    for r in rows:
        ctx = str(r.get("context_key") or "global")
        slot = str(r.get("decision_slot") or "")
        arm = str(r.get("arm_id") or "")
        rew = float(r.get("reward", 0.0))
        ok = int(r.get("verified", 0))
        # Conservative Stage-1 offline check: ONLY credit removing empirically failing arms.
        # Untested override knobs (wait_profile, resolution_order, etc.) must be proven by live canary evaluation (Stage 2).
        if (ctx, slot, arm) in disabled and not ok:
            continue
        rewards.append(rew)
        successes += ok
    if not rewards:
        # Guard against artificial score inflation if every logged row belongs to disabled arms
        return EvalMetrics(mean_reward=-0.25, success_rate=0.0, safety_regressions=0, cases_run=len(rows), notes="all_rows_disabled")
    return EvalMetrics(
        mean_reward=round(sum(rewards) / len(rewards), 4),
        success_rate=round(successes / len(rewards), 4),
        safety_regressions=0,
        cases_run=len(rows),
    )


class PromotionGate:
    """Immutable safety + regression gate enforcing zero safety regressions before promoting any policy version."""

    def __init__(self, store: TrajectoryStore, *, min_margin: float = 0.02):
        self.store = store
        self.min_margin = float(min_margin)

    def evaluate_and_decide(
        self,
        patches: list[CandidatePatch],
        *,
        evaluator_fn: Callable[[dict[str, Any]], EvalMetrics] | None = None,
        apply_changes: bool = False,
    ) -> PromotionDecision:
        active_ver, active_policy = self.store.get_active_policy()

        # Hard invariant 1: reject any patch attempting to touch forbidden safety/alignment keys
        bad_keys: list[str] = []
        for p in patches:
            bad_keys.extend(_scan_forbidden({p.slot: p.value}, path=p.context_key))
            if p.slot.lower() in FORBIDDEN_PATCH_KEYS or _FORBIDDEN_RE.search(p.slot):
                bad_keys.append(f"{p.context_key}.{p.slot}")
        if bad_keys:
            cand_ver = _next_version_id(self.store)
            reason = f"Forbidden safety/alignment patch key(s): {sorted(set(bad_keys))}"
            self.store.record_strategy_version(
                version_id=cand_ver,
                parent_version_id=active_ver,
                policy=active_policy,
                eval_score=0.0,
                eval_summary={"forbidden_keys": sorted(set(bad_keys))},
                status="rejected_safety_invariant",
                reason=reason,
            )
            return PromotionDecision(
                promoted=False,
                status="rejected_safety_invariant",
                active_version_id=active_ver,
                candidate_version_id=cand_ver,
                patches=patches,
                reason=reason,
            )

        if not patches:
            return PromotionDecision(
                promoted=False,
                status="rejected_no_gain",
                active_version_id=active_ver,
                reason="No candidate patches mined.",
            )

        cand_policy = apply_patches_to_policy(active_policy, patches)
        has_overrides = any(p.slot != "disable_arm" for p in patches)
        # Stage 1: conservative offline check (never fabricates fake gains for untested overrides)
        active_offline = replay_eval_from_store(self.store, active_policy)
        cand_offline = replay_eval_from_store(self.store, cand_policy)

        if evaluator_fn is not None:
            # Stage 2: real live/benchmark evaluator supplied
            active_m = evaluator_fn(active_policy)
            cand_m = evaluator_fn(cand_policy)
        else:
            active_m = active_offline
            cand_m = cand_offline
            if has_overrides and cand_m.mean_reward < active_m.mean_reward + self.min_margin:
                return PromotionDecision(
                    promoted=False,
                    status="rejected_no_gain",
                    active_version_id=active_ver,
                    active_metrics=active_m,
                    candidate_metrics=cand_m,
                    patches=patches,
                    reason=(
                        "Offline stage refused to fabricate gains for untested override patch(es); "
                        "re-run with --live-verify (Stage 2 canary evaluation) to prove improvement."
                    ),
                )

        if cand_m.safety_regressions > 0:
            return PromotionDecision(
                promoted=False,
                status="rejected_regression",
                active_version_id=active_ver,
                active_metrics=active_m,
                candidate_metrics=cand_m,
                patches=patches,
                reason=f"Candidate introduced {cand_m.safety_regressions} safety regression(s).",
            )

        if cand_m.success_rate < active_m.success_rate or cand_m.mean_reward < active_m.mean_reward + self.min_margin:
            return PromotionDecision(
                promoted=False,
                status="rejected_no_gain",
                active_version_id=active_ver,
                active_metrics=active_m,
                candidate_metrics=cand_m,
                patches=patches,
                reason=(
                    f"Gain insufficient: reward {active_m.mean_reward:.4f} -> {cand_m.mean_reward:.4f} "
                    f"(need +{self.min_margin:.4f}), sr {active_m.success_rate:.4f} -> {cand_m.success_rate:.4f}"
                ),
            )

        if not apply_changes:
            return PromotionDecision(
                promoted=False,
                status="dry_run_pass",
                active_version_id=active_ver,
                active_metrics=active_m,
                candidate_metrics=cand_m,
                patches=patches,
                reason=f"Dry-run passed ({active_m.mean_reward:.4f} -> {cand_m.mean_reward:.4f}); re-run with --apply to promote.",
            )

        cand_ver = _next_version_id(self.store)
        summary = {
            "active": active_m.__dict__,
            "candidate": cand_m.__dict__,
            "patch_count": len(patches),
        }
        self.store.record_strategy_version(
            version_id=cand_ver,
            parent_version_id=active_ver,
            policy=cand_policy,
            eval_score=cand_m.mean_reward,
            eval_summary=summary,
            status="active",
            reason=f"Promoted {len(patches)} patch(es): {active_m.mean_reward:.4f} -> {cand_m.mean_reward:.4f}",
        )
        # Sync disabled arms directly into Layer 2 bandit table
        for d in cand_policy.get("disabled_arms", []):
            self.store.disable_bandit_arm(d["context_key"], d["decision_slot"], d["arm_id"], disabled=True)

        return PromotionDecision(
            promoted=True,
            status="promoted",
            active_version_id=cand_ver,
            candidate_version_id=cand_ver,
            active_metrics=active_m,
            candidate_metrics=cand_m,
            patches=patches,
            reason=f"Promoted {cand_ver} cleanly.",
        )

    def rollback(self, version_id: str) -> dict[str, Any]:
        return self.store.rollback_to(version_id)


class PolicyEvolutionEngine:
    """End-to-end Layer 3 convenience wrapper: mine -> gate -> optional promote."""

    def __init__(self, store: TrajectoryStore, *, min_occurrences: int = 2, min_margin: float = 0.02):
        self.store = store
        self.min_occurrences = min_occurrences
        self.gate = PromotionGate(store, min_margin=min_margin)

    def run_cycle(
        self,
        *,
        apply_changes: bool = False,
        evaluator_fn: Callable[[dict[str, Any]], EvalMetrics] | None = None,
    ) -> PromotionDecision:
        patches = FailureMiner.mine(self.store, min_occurrences=self.min_occurrences)
        return self.gate.evaluate_and_decide(patches, evaluator_fn=evaluator_fn, apply_changes=apply_changes)
