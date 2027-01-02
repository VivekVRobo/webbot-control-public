"""Unit tests for portable YAML Site Packs and profile-based drift detection."""
from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from core.archetypes import (
    SiteCapabilities,
    SitePack,
    SitePackParameter,
    SitePackStep,
    SiteProfile,
    build_site_pack_from_profile,
    check_site_pack_drift,
    list_site_packs,
    load_site_pack,
    save_site_pack,
)


def _sample_profile(**cap_kwargs: bool) -> SiteProfile:
    caps = SiteCapabilities(**cap_kwargs)
    return SiteProfile(
        domain="docs.example.org",
        url="https://docs.example.org/search",
        lang="en",
        is_rtl=False,
        capabilities=caps,
        playbooks=["search_filter", "pagination"] if caps.has_pagination else ["search_filter"],
        detected_at="2027-01-02T05:40:00Z",
    )


def test_site_pack_save_load_list_roundtrip(tmp_path: Path):
    profile = _sample_profile(has_search=True, has_pagination=True, has_checkout_or_pay_risk=True)
    pack = build_site_pack_from_profile(
        profile,
        flow_id="docs_search",
        route_pattern="/search",
        parameters=[SitePackParameter(name="query", pattern=r".+", description="Search phrase")],
        steps=[
            SitePackStep(action="search", instruction="search {query}"),
            SitePackStep(action="extract", params={"kind": "list"}),
        ],
        status="verified",
    )
    assert "checkout_hard_pause" in pack.safety_hints

    saved = save_site_pack(pack, base_dir=tmp_path)
    assert saved == (tmp_path / "docs.example.org" / "docs_search.yaml").resolve()

    loaded = load_site_pack(saved)
    assert loaded == pack
    assert list_site_packs(tmp_path) == [pack]
    assert list_site_packs(tmp_path / "nonexistent") == []


def test_site_pack_validation_rejects_bad_inputs(tmp_path: Path):
    step = SitePackStep(action="click", instruction="click Search")

    with pytest.raises(ValidationError):
        SitePack(domain="https://example.com/path", flow_id="ok", steps=[step])
    with pytest.raises(ValidationError):
        SitePack(domain="example.com", flow_id="../escape", steps=[step])
    with pytest.raises(ValidationError):
        SitePack(domain="example.com", flow_id="empty_steps", steps=[])
    with pytest.raises(ValidationError):
        SitePack(domain="example.com", flow_id="bad_extra", steps=[step], unknown_field="nope")  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        SitePackParameter(name="bad-name", pattern=r".+")
    with pytest.raises(ValidationError):
        SitePackParameter(name="q", pattern=r"[unclosed")
    with pytest.raises(ValidationError):
        SitePack(
            domain="example.com",
            flow_id="dup_params",
            parameters=[SitePackParameter(name="q"), SitePackParameter(name="q")],
            steps=[step],
        )

    bad_yaml = tmp_path / "list.yaml"
    bad_yaml.write_text("- not-a-mapping\n", encoding="utf-8")
    with pytest.raises(TypeError, match="mapping"):
        load_site_pack(bad_yaml)


def test_check_site_pack_drift_scenarios():
    base = _sample_profile(has_search=True, has_pagination=True)
    pack = build_site_pack_from_profile(
        base,
        flow_id="browse",
        steps=[SitePackStep(action="search", instruction="search docs")],
        status="verified",
    )

    same = check_site_pack_drift(pack, base)
    assert same["drifted"] is False
    assert same["recommended_status"] == "verified"

    expanded = _sample_profile(has_search=True, has_pagination=True, has_data_table=True)
    res_added = check_site_pack_drift(pack, expanded)
    assert res_added["drifted"] is False
    assert res_added["added_flags"] == ["has_data_table"]

    broken = _sample_profile(has_search=True, has_pagination=False)
    res_missing = check_site_pack_drift(pack, broken)
    assert res_missing["drifted"] is True
    assert res_missing["missing_flags"] == ["has_pagination"]
    assert res_missing["missing_playbooks"] == ["pagination"]
    assert res_missing["recommended_status"] == "drifted"

    rtl_flipped = SiteProfile(
        domain="docs.example.org",
        url="https://docs.example.org/search",
        lang="ar",
        is_rtl=True,
        capabilities=SiteCapabilities(has_search=True, has_pagination=True),
        playbooks=["search_filter", "pagination"],
    )
    res_rtl = check_site_pack_drift(pack, rtl_flipped)
    assert res_rtl["drifted"] is True
    assert res_rtl["lang_changed"] is True
    assert res_rtl["rtl_changed"] is True


def test_build_site_pack_adds_send_and_auth_hints():
    profile = _sample_profile(has_send_or_post_risk=True, has_auth_wall=True)
    pack = build_site_pack_from_profile(
        profile,
        flow_id="send_msg",
        steps=[SitePackStep(action="click", instruction="click Send")],
    )
    assert "send_confirmation_required" in pack.safety_hints
    assert "auth_handoff_required" in pack.safety_hints
