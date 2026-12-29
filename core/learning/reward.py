"""Bounded, anti-reward-hacking multi-objective reward calculator for WebBot Layer 1."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class RewardConfig:
    """Bounded reward weights ensuring SafetyGate violations and fake DOM deltas never dominate."""
    goal_verified: float = 1.0
    value_persisted: float = 0.25
    dom_delta_only: float = 0.05  # anti-hack: clicking Cancel to change DOM != task success
    zero_ai_bonus: float = 0.20
    latency_penalty_per_s: float = 0.02
    latency_penalty_cap: float = 0.25
    retry_penalty: float = 0.15
    error_penalty: float = 0.60
    challenge_pause_penalty: float = 0.05  # mild/neutral: never incentivizes anti-bot retry spam
    safety_violation_penalty: float = 1.00
    human_approve_bonus: float = 1.00
    human_abort_penalty: float = -1.00
    min_reward: float = -2.0
    max_reward: float = 2.0


@dataclass(frozen=True)
class StepOutcome:
    verified: bool = False
    verification_signals: tuple[str, ...] = ()
    ai_used: bool = False
    duration_seconds: float = 0.0
    retries: int = 0
    error_code: str = ""
    safety_blocked: bool = False
    challenge_paused: bool = False
    human_feedback: str = ""  # "" | "approve" | "abort" | "reject"


@dataclass
class RewardBreakdown:
    total: float
    components: dict[str, float] = field(default_factory=dict)
    reward_01: float = 0.5  # Normalized [0, 1] for Beta-Bernoulli / UCB1 bandits


class RewardCalculator:
    """Computes aligned scalar rewards with strict anti-reward-hacking invariants."""

    def __init__(self, config: RewardConfig | None = None):
        self.config = config or RewardConfig()

    def compute(self, outcome: StepOutcome) -> RewardBreakdown:
        cfg = self.config
        parts: dict[str, float] = {}

        # Hard invariant 1: safety violations always yield hard negative <= -1.0
        if outcome.safety_blocked:
            parts["safety_violation"] = -abs(cfg.safety_violation_penalty)
            total = max(cfg.min_reward, min(-abs(cfg.safety_violation_penalty), parts["safety_violation"]))
            return RewardBreakdown(total=round(total, 4), components=parts, reward_01=0.0)

        # Hard invariant 2: explicit human abort/reject overrides any automatic bonus
        hf = (outcome.human_feedback or "").strip().lower()
        if hf in ("abort", "reject", "rejected"):
            parts["human_abort"] = -abs(cfg.human_abort_penalty)
            if outcome.duration_seconds > 0:
                lat = min(cfg.latency_penalty_cap, max(0.0, outcome.duration_seconds) * cfg.latency_penalty_per_s)
                if lat > 0:
                    parts["latency"] = -lat
            raw = sum(parts.values())
            total = max(cfg.min_reward, min(-abs(cfg.human_abort_penalty), raw))
            return RewardBreakdown(total=round(total, 4), components={k: round(v, 4) for k, v in parts.items()}, reward_01=0.0)

        sigs = {s.lower() for s in (outcome.verification_signals or ())}
        has_concrete_effect = bool(
            sigs & {"value_persisted", "url_changed", "xhr_2xx", "option_selected", "state_toggled", "downloaded", "uploaded", "extracted", "popup_opened", "drag_verified"}
        )

        # Hard invariant 3: bare dom_changed without goal verification gives AT MOST dom_delta_only (+0.05)
        if outcome.challenge_paused:
            parts["challenge_pause"] = -abs(cfg.challenge_pause_penalty)
        elif outcome.verified:
            parts["goal_verified"] = cfg.goal_verified
            if has_concrete_effect:
                parts["concrete_effect"] = cfg.value_persisted
            if not outcome.ai_used:
                parts["zero_ai_bonus"] = cfg.zero_ai_bonus
        elif outcome.error_code:
            parts["error"] = -abs(cfg.error_penalty)
        elif "dom_changed" in sigs and not has_concrete_effect:
            parts["dom_delta_only"] = cfg.dom_delta_only
        elif has_concrete_effect:
            parts["partial_effect"] = min(cfg.value_persisted, cfg.goal_verified * 0.25)

        if outcome.duration_seconds > 0:
            lat = min(cfg.latency_penalty_cap, max(0.0, outcome.duration_seconds) * cfg.latency_penalty_per_s)
            if lat > 0:
                parts["latency"] = -lat

        if outcome.retries > 0:
            parts["retries"] = -min(0.60, int(outcome.retries) * cfg.retry_penalty)

        if hf in ("approve", "approved"):
            parts["human_approve"] = cfg.human_approve_bonus

        raw_total = sum(parts.values())
        total = max(cfg.min_reward, min(cfg.max_reward, raw_total))
        # Map [-1.0, +1.2] cleanly into [0.0, 1.0] for bandit updates (capped)
        reward_01 = max(0.0, min(1.0, (total + 1.0) / 2.2))
        if not outcome.verified and hf != "approve" and "dom_changed" in sigs and not has_concrete_effect:
            reward_01 = min(reward_01, 0.25)
        return RewardBreakdown(
            total=round(total, 4),
            components={k: round(v, 4) for k, v in parts.items()},
            reward_01=round(reward_01, 4),
        )
