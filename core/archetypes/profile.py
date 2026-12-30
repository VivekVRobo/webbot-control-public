"""Serializable multi-label SiteCapabilities and SiteProfile bridging AppCapabilities."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from core.runtime.capabilities import AppCapabilities


@dataclass
class SiteCapabilities:
    """Composable UI/purpose flags detected at runtime (mirrors AppCapabilities philosophy)."""

    has_search: bool = False
    has_chat_composer: bool = False
    has_streaming_response: bool = False
    has_data_table: bool = False
    has_card_grid_or_list: bool = False
    has_pagination: bool = False
    has_infinite_scroll: bool = False
    has_multi_step_form: bool = False
    has_file_upload: bool = False
    has_media_player: bool = False
    has_code_editor: bool = False
    has_canvas_surface: bool = False
    has_auth_wall: bool = False
    has_checkout_or_pay_risk: bool = False
    has_send_or_post_risk: bool = False
    has_json_api_traffic: bool = False

    def active_flags(self) -> list[str]:
        return [k for k, v in asdict(self).items() if v]

    def to_app_capabilities(self, *, base: AppCapabilities | None = None) -> AppCapabilities:
        """Bridge detected runtime flags into core.runtime.capabilities.AppCapabilities."""
        return AppCapabilities(
            navigation=True if base is None else base.navigation,
            streaming=(
                (base.streaming if base else False)
                or self.has_streaming_response
                or self.has_chat_composer
            ),
            authentication_required=(
                (base.authentication_required if base else False)
                or self.has_auth_wall
            ),
            stateful=(
                (base.stateful if base else False)
                or self.has_chat_composer
                or self.has_auth_wall
                or self.has_multi_step_form
                or self.has_checkout_or_pay_risk
            ),
            batchable=(
                (base.batchable if base else False)
                or self.has_search
                or self.has_data_table
                or self.has_card_grid_or_list
                or self.has_chat_composer
            ),
            transactional=(
                (base.transactional if base else False)
                or self.has_checkout_or_pay_risk
                or self.has_send_or_post_risk
            ),
            downloadable=(
                (base.downloadable if base else False)
                or self.has_media_player
                or self.has_canvas_surface
                or self.has_data_table
            ),
            idempotency_required=(
                (base.idempotency_required if base else False)
                or self.has_checkout_or_pay_risk
                or self.has_send_or_post_risk
            ),
        )


@dataclass
class SiteProfile:
    """Point-in-time profile of any URL: capabilities, language/RTL, schema.org, and playbooks."""

    domain: str
    url: str
    lang: str = "en"
    is_rtl: bool = False
    schema_types: list[str] = field(default_factory=list)
    capabilities: SiteCapabilities = field(default_factory=SiteCapabilities)
    confidence: dict[str, float] = field(default_factory=dict)
    playbooks: list[str] = field(default_factory=list)
    app_id: str = ""
    detected_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "domain": self.domain,
            "url": self.url,
            "lang": self.lang,
            "is_rtl": self.is_rtl,
            "schema_types": list(self.schema_types),
            "capabilities": asdict(self.capabilities),
            "active_flags": self.capabilities.active_flags(),
            "confidence": dict(self.confidence),
            "playbooks": list(self.playbooks),
            "app_id": self.app_id,
            "detected_at": self.detected_at,
        }
