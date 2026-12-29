"""Single source of truth for safe, enumerable runtime strategy arms and safety shields."""
from __future__ import annotations

WAIT_PROFILES: dict[str, dict[str, int]] = {
    "fast_250ms": {"nav_settle_ms": 250, "hydration_retry_ms": 350, "click_timeout_ms": 2000},
    "normal_600ms": {"nav_settle_ms": 600, "hydration_retry_ms": 750, "click_timeout_ms": 2500},
    "patient_1500ms": {"nav_settle_ms": 1500, "hydration_retry_ms": 1200, "click_timeout_ms": 4000},
    "spa_heavy_3000ms": {"nav_settle_ms": 3000, "hydration_retry_ms": 1800, "click_timeout_ms": 5500},
}

DECISION_SLOT_ARMS: dict[str, tuple[str, ...]] = {
    "wait_profile": tuple(WAIT_PROFILES.keys()),
    "resolution_order": ("dom_first", "aria_first", "text_fallback_first", "visual_som_first"),
    "click_strategy": ("human_click", "playwright_click", "overlay_then_click", "js_click_last_resort"),
    "extract_strategy": ("auto", "standard_list", "card_grid", "table_first"),
    "planner_choice": ("claude", "gemini", "chatgpt"),
}

SLOT_DEFAULTS: dict[str, str] = {
    "wait_profile": "normal_600ms",
    "resolution_order": "dom_first",
    "click_strategy": "playwright_click",
    "extract_strategy": "auto",
    "planner_choice": "claude",
}


def shielded_arms_for(
    slot: str,
    *,
    has_visual_provider: bool = False,
    sensitive_context: bool = False,
) -> tuple[str, ...]:
    """Returns arms that must be stripped before bandit sampling for safety or availability."""
    blocked: list[str] = []
    if slot == "resolution_order" and not has_visual_provider:
        blocked.append("visual_som_first")
    if slot == "click_strategy" and sensitive_context:
        blocked.append("js_click_last_resort")
    return tuple(blocked)
