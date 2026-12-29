"""Layer 2 contextual bandits (Discounted Thompson Sampling + UCB1) with hard Safety Shielding."""
from __future__ import annotations

import math
import random
from collections.abc import Sequence
from typing import Protocol

from core.learning.trajectory_store import TrajectoryStore


class BanditPolicy(Protocol):
    def select_arm(
        self,
        context_key: str,
        decision_slot: str,
        candidate_arms: Sequence[str],
        *,
        shielded_arms: Sequence[str] = (),
    ) -> str: ...

    def update(
        self,
        context_key: str,
        decision_slot: str,
        arm_id: str,
        reward_01: float,
    ) -> None: ...


class ThompsonBandit:
    """Discounted Beta-Bernoulli Thompson Sampling adapting smoothly to website drift while respecting safety shields."""

    def __init__(
        self,
        store: TrajectoryStore,
        *,
        gamma: float = 0.98,
        seed: int | None = None,
    ):
        if not (0.5 <= gamma <= 1.0):
            raise ValueError("gamma must be in [0.5, 1.0]")
        self.store = store
        self.gamma = float(gamma)
        self._rng = random.Random(seed)

    def select_arm(
        self,
        context_key: str,
        decision_slot: str,
        candidate_arms: Sequence[str],
        *,
        shielded_arms: Sequence[str] = (),
    ) -> str:
        return self.select_ranked_arms(
            context_key, decision_slot, candidate_arms, shielded_arms=shielded_arms
        )[0]

    def select_ranked_arms(
        self,
        context_key: str,
        decision_slot: str,
        candidate_arms: Sequence[str],
        *,
        shielded_arms: Sequence[str] = (),
    ) -> list[str]:
        blocked = set(shielded_arms)
        safe_arms: list[tuple[str, dict]] = []
        for arm_id in dict.fromkeys(candidate_arms):
            if arm_id in blocked:
                continue
            state = self.store.get_bandit_arm(context_key, decision_slot, arm_id)
            if int(state.get("disabled", 0)):
                continue
            safe_arms.append((arm_id, state))
        if not safe_arms:
            raise ValueError(f"Safety shield left zero safe arms for {context_key}/{decision_slot}")

        scored: list[tuple[float, str]] = []
        for arm_id, state in safe_arms:
            a = max(1e-3, float(state["alpha"]))
            b = max(1e-3, float(state["beta"]))
            scored.append((self._rng.betavariate(a, b), arm_id))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [arm_id for _, arm_id in scored]

    def update(
        self,
        context_key: str,
        decision_slot: str,
        arm_id: str,
        reward_01: float,
    ) -> None:
        r = max(0.0, min(1.0, float(reward_01)))
        state = self.store.get_bandit_arm(context_key, decision_slot, arm_id)
        # Exponentially discount stale history so redesigned sites recover rapidly
        alpha = 1.0 + (max(1.0, float(state["alpha"])) - 1.0) * self.gamma + r
        beta = 1.0 + (max(1.0, float(state["beta"])) - 1.0) * self.gamma + (1.0 - r)
        pulls = int(state["pulls"]) + 1
        r_sum = float(state["reward_sum"]) + r
        r_sq = float(state["reward_sq_sum"]) + r * r
        self.store.save_bandit_arm(
            context_key=context_key,
            decision_slot=decision_slot,
            arm_id=arm_id,
            alpha=alpha,
            beta=beta,
            pulls=pulls,
            reward_sum=r_sum,
            reward_sq_sum=r_sq,
            disabled=int(state.get("disabled", 0)),
        )


class UCB1Bandit:
    """Deterministic Upper Confidence Bound bandit with identical Safety Shielding."""

    def __init__(self, store: TrajectoryStore, *, exploration_c: float = 1.2):
        self.store = store
        self.exploration_c = float(exploration_c)

    def select_arm(
        self,
        context_key: str,
        decision_slot: str,
        candidate_arms: Sequence[str],
        *,
        shielded_arms: Sequence[str] = (),
    ) -> str:
        blocked = set(shielded_arms)
        safe_arms: list[tuple[str, dict]] = []
        for arm_id in dict.fromkeys(candidate_arms):
            if arm_id in blocked:
                continue
            state = self.store.get_bandit_arm(context_key, decision_slot, arm_id)
            if int(state.get("disabled", 0)):
                continue
            safe_arms.append((arm_id, state))
        if not safe_arms:
            raise ValueError(f"Safety shield left zero safe arms for {context_key}/{decision_slot}")

        total_pulls = sum(int(s["pulls"]) for _, s in safe_arms)
        for arm_id, s in safe_arms:
            if int(s["pulls"]) == 0:
                return arm_id

        best_arm = safe_arms[0][0]
        best_score = float("-inf")
        for arm_id, s in safe_arms:
            n = int(s["pulls"])
            mean = float(s["reward_sum"]) / n
            bonus = self.exploration_c * math.sqrt(math.log(max(2, total_pulls)) / n)
            score = mean + bonus
            if score > best_score:
                best_score = score
                best_arm = arm_id
        return best_arm

    def update(
        self,
        context_key: str,
        decision_slot: str,
        arm_id: str,
        reward_01: float,
    ) -> None:
        r = max(0.0, min(1.0, float(reward_01)))
        state = self.store.get_bandit_arm(context_key, decision_slot, arm_id)
        pulls = int(state["pulls"]) + 1
        r_sum = float(state["reward_sum"]) + r
        r_sq = float(state["reward_sq_sum"]) + r * r
        self.store.save_bandit_arm(
            context_key=context_key,
            decision_slot=decision_slot,
            arm_id=arm_id,
            alpha=float(state["alpha"]) + r,
            beta=float(state["beta"]) + (1.0 - r),
            pulls=pulls,
            reward_sum=r_sum,
            reward_sq_sum=r_sq,
            disabled=int(state.get("disabled", 0)),
        )


def _fallback_context_chain(context_key: str) -> list[str]:
    """Expands 'domain/route|intent' -> ['domain/route|intent', 'domain:domain', 'global']."""
    chain = [context_key] if context_key else []
    base = context_key.split("|", 1)[0]
    if base and base != context_key and base != "global":
        chain.append(base)
    dom = base.split("/", 1)[0]
    if dom and dom not in ("global", "") and not dom.startswith("domain:"):
        chain.append(f"domain:{dom}")
    if "global" not in chain:
        chain.append("global")
    return chain


class HierarchicalBandit:
    """Cold-start-aware contextual bandit cascading from specific route -> domain -> global priors."""

    def __init__(self, base: ThompsonBandit | UCB1Bandit, *, min_pulls: int = 3):
        self.base = base
        self.store = base.store
        self.min_pulls = max(1, int(min_pulls))

    def _effective_context(self, context_key: str, decision_slot: str, candidate_arms: Sequence[str]) -> str:
        for ctx in _fallback_context_chain(context_key):
            total_pulls = sum(
                int(self.store.get_bandit_arm(ctx, decision_slot, a).get("pulls", 0))
                for a in candidate_arms
            )
            if total_pulls >= self.min_pulls:
                return ctx
        return context_key or "global"

    def select_arm(
        self,
        context_key: str,
        decision_slot: str,
        candidate_arms: Sequence[str],
        *,
        shielded_arms: Sequence[str] = (),
    ) -> str:
        return self.select_ranked_arms(
            context_key, decision_slot, candidate_arms, shielded_arms=shielded_arms
        )[0]

    def select_ranked_arms(
        self,
        context_key: str,
        decision_slot: str,
        candidate_arms: Sequence[str],
        *,
        shielded_arms: Sequence[str] = (),
    ) -> list[str]:
        eff_ctx = self._effective_context(context_key, decision_slot, candidate_arms)
        if hasattr(self.base, "select_ranked_arms"):
            return self.base.select_ranked_arms(eff_ctx, decision_slot, candidate_arms, shielded_arms=shielded_arms)
        first = self.base.select_arm(eff_ctx, decision_slot, candidate_arms, shielded_arms=shielded_arms)
        rest = [a for a in candidate_arms if a != first and a not in set(shielded_arms)]
        return [first, *rest]

    def update(self, context_key: str, decision_slot: str, arm_id: str, reward_01: float) -> None:
        # Update both the specific context AND rolled-up domain/global priors for faster transfer learning
        for ctx in _fallback_context_chain(context_key):
            self.base.update(ctx, decision_slot, arm_id, reward_01)
