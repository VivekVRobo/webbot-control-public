"""Schema-validated, portable YAML Site Packs with profile-based drift detection."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

from core.archetypes.profile import SiteProfile

DEFAULT_SITE_PACKS_DIR = Path("workflows") / "site_packs"

_DOMAIN_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*$")
_FLOW_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_PARAM_NAME_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]{0,63}$")


class SitePackParameter(BaseModel):
    """Named runtime slot backed by a validated regular expression."""

    model_config = ConfigDict(extra="forbid")

    name: str
    pattern: str = r".+"
    required: bool = True
    default: str | None = None
    description: str = ""

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        clean = value.strip()
        if not _PARAM_NAME_RE.fullmatch(clean):
            raise ValueError(f"Invalid parameter name: {value!r}")
        return clean

    @field_validator("pattern")
    @classmethod
    def _validate_regex(cls, value: str) -> str:
        try:
            re.compile(value)
        except re.error as exc:
            raise ValueError(f"Invalid parameter regex {value!r}: {exc}") from exc
        return value


class SitePackStep(BaseModel):
    """Single portable step within a declarative Site Pack."""

    model_config = ConfigDict(extra="forbid")

    action: str = Field(min_length=1)
    instruction: str = ""
    selector: str = ""
    params: dict[str, Any] = Field(default_factory=dict)
    expected_outcome: str = ""


class SitePack(BaseModel):
    """Versioned, zero-code YAML recipe capturing a verified site flow."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"] = "1.0"
    domain: str
    flow_id: str
    route_pattern: str = "/"
    profile_snapshot: dict[str, Any] = Field(default_factory=dict)
    parameters: list[SitePackParameter] = Field(default_factory=list)
    steps: list[SitePackStep] = Field(min_length=1)
    completion: dict[str, Any] = Field(default_factory=dict)
    extraction_schema: dict[str, Any] = Field(default_factory=dict)
    safety_hints: list[str] = Field(default_factory=list)
    last_verified: str = ""
    status: Literal["draft", "verified", "drifted"] = "draft"

    @field_validator("domain")
    @classmethod
    def _validate_domain(cls, value: str) -> str:
        clean = value.strip().lower().rstrip(".")
        if not clean or "://" in clean or "/" in clean or not _DOMAIN_RE.fullmatch(clean):
            raise ValueError(f"Invalid site-pack domain (expected bare hostname): {value!r}")
        return clean

    @field_validator("flow_id")
    @classmethod
    def _validate_flow_id(cls, value: str) -> str:
        clean = value.strip().lower()
        if not _FLOW_ID_RE.fullmatch(clean):
            raise ValueError(f"Invalid flow_id slug: {value!r}")
        return clean

    @field_validator("parameters")
    @classmethod
    def _validate_unique_params(cls, value: list[SitePackParameter]) -> list[SitePackParameter]:
        seen: set[str] = set()
        for param in value:
            if param.name in seen:
                raise ValueError(f"Duplicate parameter name: {param.name!r}")
            seen.add(param.name)
        return value


def site_pack_path(pack: SitePack, base_dir: str | Path = DEFAULT_SITE_PACKS_DIR) -> Path:
    """Resolve and guard the target YAML path strictly under base_dir."""
    root = Path(base_dir).resolve()
    target = (root / pack.domain / f"{pack.flow_id}.yaml").resolve()
    if not target.is_relative_to(root):
        raise ValueError(f"Site pack path escapes base_dir: {target}")
    return target


def load_site_pack(path: str | Path) -> SitePack:
    """Load and strictly validate a Site Pack YAML file."""
    p = Path(path)
    raw = yaml.safe_load(p.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise TypeError(f"Site pack YAML must be a mapping, got {type(raw).__name__}")
    return SitePack.model_validate(raw)


def save_site_pack(pack: SitePack, base_dir: str | Path = DEFAULT_SITE_PACKS_DIR) -> Path:
    """Serialize a validated Site Pack deterministically to YAML."""
    target = site_pack_path(pack, base_dir=base_dir)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = pack.model_dump(mode="json")
    target.write_text(
        yaml.safe_dump(payload, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    return target


def list_site_packs(base_dir: str | Path = DEFAULT_SITE_PACKS_DIR) -> list[SitePack]:
    """Load all valid Site Packs under base_dir in deterministic path order."""
    root = Path(base_dir)
    if not root.exists():
        return []
    packs: list[SitePack] = []
    for yaml_path in sorted(root.rglob("*.yaml")):
        packs.append(load_site_pack(yaml_path))
    return packs


def build_site_pack_from_profile(
    profile: SiteProfile,
    *,
    flow_id: str,
    steps: list[SitePackStep],
    route_pattern: str = "/",
    parameters: list[SitePackParameter] | None = None,
    safety_hints: list[str] | None = None,
    status: Literal["draft", "verified", "drifted"] = "draft",
) -> SitePack:
    """Create a SitePack pre-populated with a SiteProfile snapshot."""
    hints = list(safety_hints or [])
    if profile.capabilities.has_checkout_or_pay_risk and "checkout_hard_pause" not in hints:
        hints.append("checkout_hard_pause")
    if profile.capabilities.has_send_or_post_risk and "send_confirmation_required" not in hints:
        hints.append("send_confirmation_required")
    if profile.capabilities.has_auth_wall and "auth_handoff_required" not in hints:
        hints.append("auth_handoff_required")

    return SitePack(
        domain=profile.domain,
        flow_id=flow_id,
        route_pattern=route_pattern,
        profile_snapshot=profile.to_dict(),
        parameters=list(parameters or []),
        steps=steps,
        safety_hints=hints,
        last_verified=profile.detected_at,
        status=status,
    )


def check_site_pack_drift(pack: SitePack, current_profile: SiteProfile) -> dict[str, Any]:
    """Compare a Site Pack's recorded SiteProfile snapshot against a live SiteProfile."""
    snap = pack.profile_snapshot
    expected_flags = set(str(f) for f in snap.get("active_flags", ()))
    current_flags = set(current_profile.capabilities.active_flags())
    expected_playbooks = set(str(p) for p in snap.get("playbooks", ()))
    current_playbooks = set(current_profile.playbooks)

    missing_flags = sorted(expected_flags - current_flags)
    added_flags = sorted(current_flags - expected_flags)
    missing_playbooks = sorted(expected_playbooks - current_playbooks)
    added_playbooks = sorted(current_playbooks - expected_playbooks)

    expected_lang = str(snap.get("lang") or "")
    lang_changed = bool(expected_lang) and expected_lang != current_profile.lang
    expected_rtl = snap.get("is_rtl")
    rtl_changed = isinstance(expected_rtl, bool) and expected_rtl != current_profile.is_rtl

    drifted = bool(missing_flags or missing_playbooks or rtl_changed)
    return {
        "domain": pack.domain,
        "flow_id": pack.flow_id,
        "drifted": drifted,
        "missing_flags": missing_flags,
        "added_flags": added_flags,
        "missing_playbooks": missing_playbooks,
        "added_playbooks": added_playbooks,
        "lang_changed": lang_changed,
        "rtl_changed": rtl_changed,
        "recommended_status": "drifted" if drifted else "verified",
    }
