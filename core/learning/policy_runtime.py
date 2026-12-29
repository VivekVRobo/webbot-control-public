"""Live runtime PolicyRuntime resolving immutable-clamped overrides from TrajectoryStore."""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

from core.learning.strategy_arms import DECISION_SLOT_ARMS, SLOT_DEFAULTS, WAIT_PROFILES
from core.locators.knowledge_store import normalize_route

KILL_SWITCH_ENV = "WEBBOT_DISABLE_SELF_HEAL"


def is_self_heal_disabled() -> bool:
    return os.getenv(KILL_SWITCH_ENV, "").strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class ResolvedPolicy:
    version_id: str = "v1"
    wait_profile: str = "normal_600ms"
    nav_settle_ms: int = 600
    hydration_retry_ms: int = 750
    click_timeout_ms: int = 2500
    resolution_order: str = "dom_first"
    click_strategy: str = "playwright_click"
    extract_strategy: str = "auto"
    planner_choice: str = "claude"
    max_step_retries: int = 2
    source_chain: tuple[str, ...] = ("baseline",)
    kill_switch_active: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "version_id": self.version_id,
            "wait_profile": self.wait_profile,
            "nav_settle_ms": self.nav_settle_ms,
            "hydration_retry_ms": self.hydration_retry_ms,
            "click_timeout_ms": self.click_timeout_ms,
            "resolution_order": self.resolution_order,
            "click_strategy": self.click_strategy,
            "extract_strategy": self.extract_strategy,
            "planner_choice": self.planner_choice,
            "max_step_retries": self.max_step_retries,
            "source_chain": list(self.source_chain),
            "kill_switch_active": self.kill_switch_active,
        }


def _clamp_int(val: Any, low: int, high: int, default: int) -> int:
    try:
        return max(low, min(high, int(val)))
    except (TypeError, ValueError):
        return default


def clamp_policy(raw: dict[str, Any], *, version_id: str = "v1", source_chain: tuple[str, ...] = ("baseline",)) -> ResolvedPolicy:
    """Clamps every runtime knob to safe immutable enums and bounded timeouts."""
    wp = str(raw.get("wait_profile") or SLOT_DEFAULTS["wait_profile"])
    if wp not in WAIT_PROFILES:
        wp = SLOT_DEFAULTS["wait_profile"]
    timing = WAIT_PROFILES[wp]

    res_ord = str(raw.get("resolution_order") or SLOT_DEFAULTS["resolution_order"])
    if res_ord not in DECISION_SLOT_ARMS["resolution_order"]:
        res_ord = SLOT_DEFAULTS["resolution_order"]

    clk = str(raw.get("click_strategy") or SLOT_DEFAULTS["click_strategy"])
    if clk not in DECISION_SLOT_ARMS["click_strategy"]:
        clk = SLOT_DEFAULTS["click_strategy"]

    ext = str(raw.get("extract_strategy") or SLOT_DEFAULTS["extract_strategy"])
    if ext not in DECISION_SLOT_ARMS["extract_strategy"]:
        ext = SLOT_DEFAULTS["extract_strategy"]

    pln = str(raw.get("planner_choice") or SLOT_DEFAULTS["planner_choice"])
    if pln not in DECISION_SLOT_ARMS["planner_choice"]:
        pln = SLOT_DEFAULTS["planner_choice"]

    return ResolvedPolicy(
        version_id=version_id,
        wait_profile=wp,
        nav_settle_ms=_clamp_int(raw.get("nav_settle_ms", timing["nav_settle_ms"]), 150, 4000, timing["nav_settle_ms"]),
        hydration_retry_ms=_clamp_int(raw.get("hydration_retry_ms", timing["hydration_retry_ms"]), 250, 2500, timing["hydration_retry_ms"]),
        click_timeout_ms=_clamp_int(raw.get("click_timeout_ms", timing["click_timeout_ms"]), 1500, 8000, timing["click_timeout_ms"]),
        resolution_order=res_ord,
        click_strategy=clk,
        extract_strategy=ext,
        planner_choice=pln,
        max_step_retries=_clamp_int(raw.get("max_step_retries", 2), 1, 3, 2),
        source_chain=source_chain,
        kill_switch_active=False,
    )


class PolicyRuntime:
    """Resolves active strategy_versions hierarchically: baseline -> global -> domain -> route -> intent."""

    def __init__(self, store: Any | None = None):
        self.store = store

    def resolve(
        self,
        url: str = "",
        *,
        intent_key: str = "",
        surface: str = "web",
    ) -> ResolvedPolicy:
        if is_self_heal_disabled():
            return ResolvedPolicy(version_id="v1", source_chain=("kill_switch_baseline",), kill_switch_active=True)
        if self.store is None:
            return ResolvedPolicy()

        try:
            ver_id, active_pol = self.store.get_active_policy()
        except Exception:  # noqa: BLE001
            return ResolvedPolicy()

        merged: dict[str, Any] = {
            k: v for k, v in (active_pol or {}).items()
            if k in (*SLOT_DEFAULTS.keys(), "nav_settle_ms", "hydration_retry_ms", "click_timeout_ms", "max_step_retries")
        }
        chain: list[str] = [f"baseline:{ver_id}"]
        overrides = (active_pol or {}).get("overrides") or {}
        if not isinstance(overrides, dict):
            return clamp_policy(merged, version_id=ver_id, source_chain=tuple(chain))

        dom, rt = normalize_route(url) if url else ("", "/")
        route_key = f"{dom}{rt}" if dom else ""
        candidates: list[str] = ["global"]
        if surface and surface != "web":
            candidates.append(f"surface:{surface}")
        if dom:
            candidates.append(f"domain:{dom}")
        if route_key:
            candidates.append(route_key)
        if route_key and intent_key:
            candidates.append(f"{route_key}|{intent_key}")

        for key in candidates:
            ov = overrides.get(key)
            if isinstance(ov, dict) and ov:
                for k, v in ov.items():
                    if k in (*SLOT_DEFAULTS.keys(), "nav_settle_ms", "hydration_retry_ms", "click_timeout_ms", "max_step_retries"):
                        merged[k] = v
                chain.append(key)

        return clamp_policy(merged, version_id=ver_id, source_chain=tuple(chain))
