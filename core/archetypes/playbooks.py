"""Composable capability playbook mixins merged per SiteProfile (never mutually exclusive)."""
from __future__ import annotations

from dataclasses import dataclass, field

from core.archetypes.profile import SiteProfile


@dataclass
class PlaybookDirectives:
    """Merged runtime hints applied directly by AutonomousPlanner, CompletionEngine, and SafetyGate."""

    playbooks: list[str] = field(default_factory=list)
    preferred_extract_kind: str = "auto"
    completion_strategy: str = "dom_stable"
    nav_settle_bonus_ms: int = 0
    confirm_mutating: bool = False
    session_rotation_hint: int = 0  # 0 = no forced rotation; >0 = suggested items per fresh tab/chat
    media_capture_enabled: bool = False
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {
            "playbooks": list(self.playbooks),
            "preferred_extract_kind": self.preferred_extract_kind,
            "completion_strategy": self.completion_strategy,
            "nav_settle_bonus_ms": self.nav_settle_bonus_ms,
            "confirm_mutating": self.confirm_mutating,
            "session_rotation_hint": self.session_rotation_hint,
            "media_capture_enabled": self.media_capture_enabled,
            "warnings": list(self.warnings),
        }


def select_playbooks(profile: SiteProfile) -> list[str]:
    """Select all matching composable playbooks for a SiteProfile (ordered by specificity)."""
    caps = profile.capabilities
    schema_low = {s.lower() for s in profile.schema_types}
    chosen: list[str] = []

    if caps.has_chat_composer or caps.has_streaming_response:
        chosen.append("ai_chat_generator")
    if caps.has_code_editor:
        chosen.append("dev_tracker")
    if caps.has_data_table:
        chosen.append("structured_table_db")
    if caps.has_checkout_or_pay_risk or "product" in schema_low or "offer" in schema_low:
        chosen.append("search_listing_ecom")
    if caps.has_send_or_post_risk:
        chosen.append("messaging_social")
    if caps.has_multi_step_form:
        chosen.append("forms_and_workflows")
    if caps.has_media_player:
        chosen.append("media_player")
    if caps.has_canvas_surface:
        chosen.append("canvas_fallback")
    if (
        "article" in schema_low
        or "techarticle" in schema_low
        or "faqpage" in schema_low
        or (caps.has_search and not caps.has_chat_composer and not caps.has_data_table)
    ):
        chosen.append("knowledge_docs")
    if caps.has_card_grid_or_list and "search_listing_ecom" not in chosen and "knowledge_docs" not in chosen:
        chosen.append("listing_feed")
    if not chosen:
        chosen.append("generic_fallback")
    return chosen


def merge_playbooks(profile: SiteProfile) -> PlaybookDirectives:
    """Merge directives across every active playbook mixin into a single runtime configuration."""
    names = list(profile.playbooks) if profile.playbooks else select_playbooks(profile)
    directives = PlaybookDirectives(playbooks=names)
    caps = profile.capabilities

    if "ai_chat_generator" in names:
        directives.completion_strategy = "streaming_idle"
        directives.nav_settle_bonus_ms = max(directives.nav_settle_bonus_ms, 800)
        directives.session_rotation_hint = 15
        directives.media_capture_enabled = True

    if "structured_table_db" in names:
        directives.preferred_extract_kind = "table"
        if caps.has_json_api_traffic:
            directives.completion_strategy = "api_json_received"

    if "search_listing_ecom" in names:
        if directives.preferred_extract_kind == "auto":
            directives.preferred_extract_kind = "list"
        if caps.has_checkout_or_pay_risk:
            directives.confirm_mutating = True
            directives.warnings.append("Checkout/payment risk detected: mutating actions require explicit confirmation.")

    if "messaging_social" in names and caps.has_send_or_post_risk:
        directives.confirm_mutating = True
        directives.warnings.append("Send/post surface detected: confirm before sending or publishing.")

    if "forms_and_workflows" in names:
        directives.confirm_mutating = True
        directives.warnings.append("Multi-field form detected: preview values before irreversible submit.")

    if "media_player" in names:
        directives.media_capture_enabled = True

    if "canvas_fallback" in names:
        directives.warnings.append(
            "Dominant canvas/WebGL surface detected: DOM selectors may not reach inner controls; use keyboard shortcuts, export APIs, or optional visual grounding."
        )

    if "knowledge_docs" in names and directives.preferred_extract_kind == "auto":
        directives.preferred_extract_kind = "text"

    if profile.is_rtl:
        directives.warnings.append(f"RTL layout detected (lang={profile.lang}); prefer structural/ARIA cues over English text.")

    return directives
