"""Aligned continuous self-improvement package (v6–v7): reward, trajectories, hierarchical bandits, live PolicyRuntime, auto-rollback, evolution, DPO/GRPO export."""
from core.learning.bandit import BanditPolicy, HierarchicalBandit, ThompsonBandit, UCB1Bandit
from core.learning.canary_monitor import AutoRollbackMonitor, RollbackCheckResult
from core.learning.evolution import (
    FORBIDDEN_PATCH_KEYS,
    CandidatePatch,
    EvalMetrics,
    FailureMiner,
    PolicyEvolutionEngine,
    PromotionDecision,
    PromotionGate,
)
from core.learning.policy_runtime import (
    KILL_SWITCH_ENV,
    PolicyRuntime,
    ResolvedPolicy,
    clamp_policy,
    is_self_heal_disabled,
)
from core.learning.preference_export import ExportStats, PreferenceExporter
from core.learning.reward import RewardBreakdown, RewardCalculator, RewardConfig, StepOutcome
from core.learning.strategy_arms import DECISION_SLOT_ARMS, SLOT_DEFAULTS, WAIT_PROFILES, shielded_arms_for
from core.learning.trajectory_store import DEFAULT_LEARNING_DB, TrajectoryStore

__all__ = [
    "DECISION_SLOT_ARMS",
    "DEFAULT_LEARNING_DB",
    "FORBIDDEN_PATCH_KEYS",
    "KILL_SWITCH_ENV",
    "SLOT_DEFAULTS",
    "WAIT_PROFILES",
    "AutoRollbackMonitor",
    "BanditPolicy",
    "CandidatePatch",
    "EvalMetrics",
    "ExportStats",
    "FailureMiner",
    "HierarchicalBandit",
    "PolicyEvolutionEngine",
    "PolicyRuntime",
    "PreferenceExporter",
    "PromotionDecision",
    "PromotionGate",
    "ResolvedPolicy",
    "RewardBreakdown",
    "RewardCalculator",
    "RewardConfig",
    "RollbackCheckResult",
    "StepOutcome",
    "ThompsonBandit",
    "TrajectoryStore",
    "UCB1Bandit",
    "clamp_policy",
    "is_self_heal_disabled",
    "shielded_arms_for",
]
