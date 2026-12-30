"""Integration tests for composable SiteProfiler, playbooks, core/media promotion, and CampaignRunner."""
from __future__ import annotations

import base64
import io
import json
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from chatgpt.config import default_config as chatgpt_default_config
from chatgpt.engine.acquisition import AcquisitionManager
from chatgpt.engine.tier2.duplicate_detector import compute_ahash as cg_compute_ahash
from chatgpt.engine.validation import validate_artifact as cg_validate_artifact
from cli.commands.workflows import cmd_campaign
from cli.parser import build_parser
from core.archetypes import (
    SiteCapabilities,
    merge_playbooks,
    profile_page,
    profile_page_from_signals,
)
from core.autonomous.perception import PagePerceiver
from core.autonomous.planner import AutonomousPlanner, PlanRunResult
from core.autonomous.primitives import capture_media_artifact
from core.engine.campaign_runner import CampaignRunner, load_campaign_manifest
from core.media import (
    ArtifactDeduplicator,
    MediaAcquisitionManager,
    MediaValidationError,
    compute_ahash,
    hamming_distance,
    parse_ratio,
    validate_media_artifact,
)
from core.policy.safety_gate import SafetyGate
from core.server.mcp_server import WebBotMCPServer
from core.state.sqlite_store import SQLiteStateStore


def _make_png_bytes(width: int = 160, height: int = 90, color: tuple[int, int, int] = (40, 120, 200)) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (width, height), color)
    img.save(buf, format="PNG")
    # Pad PNG slightly with benign tEXt chunk via PIL PNGInfo so size clears min_bytes cleanly
    from PIL import PngImagePlugin
    info = PngImagePlugin.PngInfo()
    info.add_text("comment", "x" * 1400)
    buf2 = io.BytesIO()
    img.save(buf2, format="PNG", pnginfo=info)
    return buf2.getvalue()


def test_site_profile_app_capabilities_bridge_and_playbooks():
    # Hybrid AI chat + file upload + streaming merged with static APP_CAPABILITIES
    ai_prof = profile_page_from_signals(
        "https://chat.example/",
        {"hasChatComposer": True, "hasFileUpload": True, "hasStreamingCue": True},
        app_id="chatgpt",
    )
    assert "ai_chat_generator" in ai_prof.playbooks
    d_ai = merge_playbooks(ai_prof)
    assert d_ai.completion_strategy == "streaming_idle"
    assert d_ai.session_rotation_hint == 15
    assert d_ai.media_capture_enabled is True
    app_caps = ai_prof.capabilities.to_app_capabilities()
    assert app_caps.streaming is True and app_caps.batchable is True and app_caps.stateful is True

    # Hybrid table + search + pagination + JSON API
    tbl_prof = profile_page_from_signals(
        "https://dash.example/orders",
        {"hasTable": True, "hasSearch": True, "hasPagination": True},
        has_json_api_traffic=True,
    )
    assert "structured_table_db" in tbl_prof.playbooks
    d_tbl = merge_playbooks(tbl_prof)
    assert d_tbl.preferred_extract_kind == "table"
    assert d_tbl.completion_strategy == "api_json_received"

    # E-commerce checkout + JSON-LD Product
    ecom_prof = profile_page_from_signals(
        "https://shop.example/checkout",
        {"hasCheckoutRisk": True, "schemaTypes": ["Product"], "hasCardGridOrList": True},
    )
    d_ecom = merge_playbooks(ecom_prof)
    assert "search_listing_ecom" in ecom_prof.playbooks
    assert d_ecom.confirm_mutating is True
    assert any("Checkout/payment" in w for w in d_ecom.warnings)

    # RTL + Canvas + Messaging + Multi-step form + generic fallback
    rtl_prof = profile_page_from_signals(
        "https://app.example/draw",
        {"lang": "ar", "isRtl": True, "hasCanvas": True, "maxCanvasRatio": 0.6, "hasSendOrPostRisk": True, "hasMultiStepForm": True, "hasMedia": True, "hasCodeEditor": True},
    )
    assert {"canvas_fallback", "messaging_social", "forms_and_workflows", "media_player", "dev_tracker"}.issubset(set(rtl_prof.playbooks))
    d_rtl = merge_playbooks(rtl_prof)
    assert any("RTL" in w for w in d_rtl.warnings)
    assert any("canvas" in w.lower() for w in d_rtl.warnings)

    generic_prof = profile_page_from_signals("https://plain.example/", {})
    assert generic_prof.playbooks == ["generic_fallback"]
    assert SiteCapabilities().active_flags() == []


def test_site_profiler_live_dom_perception_and_planner_integration(fresh_page):
    html = """<!doctype html><html lang="en"><head>
      <title>Orders Table</title>
      <script type="application/ld+json">{"@type": "TechArticle"}</script>
    </head><body>
      <input type="search" placeholder="Filter orders" />
      <table>
        <thead><tr><th>Order</th><th>Status</th></tr></thead>
        <tbody><tr><td>#101</td><td>Shipped</td></tr><tr><td>#102</td><td>Pending</td></tr></tbody>
      </table>
      <a rel="next" href="#page2">Next</a>
    </body></html>"""
    fresh_page.route("https://table-demo.example/", lambda r: r.fulfill(status=200, content_type="text/html", body=html))
    fresh_page.goto("https://table-demo.example/")

    prof = profile_page(fresh_page)
    assert prof.capabilities.has_data_table is True
    assert prof.capabilities.has_search is True
    assert prof.capabilities.has_pagination is True
    assert "TechArticle" in prof.schema_types
    assert "structured_table_db" in prof.playbooks

    # PagePerceiver attaches site_profile automatically
    snap = PagePerceiver.capture(fresh_page, include_aria_snapshot=False, include_frames=False)
    assert snap.site_profile is not None
    assert "structured_table_db" in snap.site_profile["playbooks"]

    # AutonomousPlanner enriches bare "extract" using table playbook -> extracts real table rows!
    res = AutonomousPlanner().run(fresh_page, "https://table-demo.example/", "extract")
    assert res.success is True, res.error
    assert "structured_table_db" in res.playbooks
    assert res.site_profile is not None
    assert res.extracted_data and res.extracted_data[0]["kind"] == "table"


def test_core_media_acquisition_validation_dedup_and_chatgpt_wrappers(fresh_page, tmp_path: Path):
    png_bytes = _make_png_bytes(160, 90)
    b64 = base64.b64encode(png_bytes).decode("ascii")
    data_uri = f"data:image/png;base64,{b64}"

    fresh_page.set_content(f'<html><body><img id="hero" src="{data_uri}" width="160" height="90" /></body></html>')
    loc = fresh_page.locator("#hero")

    # 1. End-to-end primitive wrapper (4-tier acquire + validate + promote)
    out = capture_media_artifact(fresh_page, loc, item_id="hero_1", output_dir=tmp_path / "media", expected_ratio=16 / 9)
    assert out["captured"] is True
    assert out["method"] == "DIRECT_ASSET"
    p1 = Path(out["path"])
    assert p1.exists() and out["width"] == 160 and out["height"] == 90

    # 2. Validation error + quarantine path
    tiny_file = tmp_path / "tiny.png"
    tiny_file.write_bytes(b"bad")
    try:
        validate_media_artifact(tiny_file, min_bytes=512)
        raise AssertionError("Expected MediaValidationError")
    except MediaValidationError:
        pass
    assert abs(parse_ratio("16:9") - (16 / 9)) < 1e-6

    mgr = MediaAcquisitionManager(tmp_path / "media", min_bytes=1024)
    q = mgr.quarantine(tiny_file, "too_small")
    assert q.exists() and "quarantine" in str(q)

    # 3. Dedup (in-memory & SQLite exact SHA-256 + aHash)
    copy_path = tmp_path / "copy.png"
    copy_path.write_bytes(png_bytes)
    assert hamming_distance(compute_ahash(p1), compute_ahash(copy_path)) == 0
    dedup = ArtifactDeduplicator()
    assert dedup.check_and_record(p1, "item_a") == []
    dupes = dedup.check_and_record(copy_path, "item_b")
    assert any(m["kind"] == "exact_sha256" and m["item_id"] == "item_a" for m in dupes)

    # 4. Backwards-compatible chatgpt/ wrappers delegate cleanly to core/media
    from dataclasses import replace as _dc_replace
    cfg = _dc_replace(chatgpt_default_config(), custom_output_dir=tmp_path / "cg_out", min_artifact_bytes=1024)
    cg_mgr = AcquisitionManager(cfg)
    tmp_cg, cg_method = cg_mgr.acquire(fresh_page, loc, "cg_1", "abcdef123456")
    cg_meta = cg_validate_artifact(tmp_cg, "16:9", cfg, cg_method)
    assert cg_meta.width == 160 and cg_meta.height == 90
    assert cg_compute_ahash(tmp_cg) == compute_ahash(p1)

    # 5. Exercise Tier 2 (canvas export), Tier 3 (context network), and Tier 4 (sanitized screenshot)
    fresh_page.route("https://media-test.example/", lambda r: r.fulfill(status=200, content_type="text/html", body='<html><body><img id="netimg" src="https://media-test.example/img.png" width="160" height="90" /></body></html>'))
    fresh_page.route("https://media-test.example/img.png", lambda r: r.fulfill(status=200, content_type="image/png", body=png_bytes))
    fresh_page.goto("https://media-test.example/")
    net_loc = fresh_page.locator("#netimg")

    class _FakeResp:
        ok = True

        def __init__(self):
            self.headers = {"content-type": "image/png"}

        def body(self):
            return png_bytes

    with patch.object(fresh_page.context.request, "get", return_value=_FakeResp()):
        net_bytes = MediaAcquisitionManager._read_src_network(fresh_page, "https://media-test.example/img.png")
        assert net_bytes and len(net_bytes) > 1000
    canvas_bytes = MediaAcquisitionManager._read_canvas_export(net_loc)
    assert canvas_bytes and len(canvas_bytes) > 200
    fallback_path = tmp_path / "fallback.png"
    MediaAcquisitionManager._sanitize_and_capture(fresh_page, net_loc, fallback_path)
    assert fallback_path.exists() and fallback_path.stat().st_size > 200

    # Tier 3/4 path through acquire() when JS fetch & canvas export fail
    with (
        patch.object(MediaAcquisitionManager, "_read_src_in_browser", return_value=None),
        patch.object(MediaAcquisitionManager, "_read_canvas_export", return_value=None),
        patch.object(fresh_page.context.request, "get", return_value=_FakeResp()),
    ):
        t3_tmp, t3_method = mgr.acquire(fresh_page, net_loc, "t3", "1234567890ab")
        assert t3_method == "DIRECT_ASSET" and t3_tmp.exists()
    with (
        patch.object(MediaAcquisitionManager, "_read_src_in_browser", return_value=None),
        patch.object(MediaAcquisitionManager, "_read_canvas_export", return_value=None),
        patch.object(MediaAcquisitionManager, "_read_src_network", return_value=None),
    ):
        t4_tmp, t4_method = mgr.acquire(fresh_page, net_loc, "t4", "1234567890cd")
        assert t4_method == "RENDERED_CAPTURE_FALLBACK" and t4_tmp.exists()


def test_campaign_runner_manifest_rotation_pause_resume_dedup_and_cli(tmp_path: Path):
    # JSONL manifest + CSV manifest loading
    jsonl_path = tmp_path / "jobs.jsonl"
    jsonl_path.write_text(
        "\n".join([
            json.dumps({"id": "j1", "url": "https://a.example/", "goal": "extract text"}),
            json.dumps({"id": "j2", "url": "https://a.example/", "goal": "extract text"}),
            json.dumps({"id": "j3", "url": "https://a.example/", "goal": "extract text"}),
            json.dumps({"id": "j4", "url": "https://a.example/", "goal": "pay now"}),
        ]),
        encoding="utf-8",
    )
    jobs = load_campaign_manifest(jsonl_path)
    assert len(jobs) == 4

    csv_path = tmp_path / "jobs.csv"
    csv_path.write_text("id,query\nc1,python\nc2,rust\n", encoding="utf-8")
    csv_jobs = load_campaign_manifest(csv_path, default_url="https://search.example/", goal_template="search {query}")
    assert csv_jobs[0]["goal"] == "search python" and csv_jobs[1]["url"] == "https://search.example/"

    # Real DATR SQLite store + dry-run policy check
    db = tmp_path / "datr.db"
    store = SQLiteStateStore(str(db))
    runner = CampaignRunner(
        store,
        safety_gate=SafetyGate(confirm_irreversible=True),
        dedup_enabled=True,
        max_per_session=2,
        output_dir=tmp_path / "camp_out",
    )
    dry = runner.dry_run_validate("dry_1", jobs)
    assert dry.dry_run is True and dry.paused == 1 and dry.status == "dry_run_warnings"

    # Rotation + challenge pause + resume + duplicate artifact flagging
    art_file = tmp_path / "dup.png"
    art_file.write_bytes(_make_png_bytes(100, 100))

    pages_created: list[int] = []
    pages_closed: list[int] = []
    calls = [0]

    def _mk_page():
        idx = len(pages_created) + 1
        pages_created.append(idx)
        return idx

    def _close_page(pg):
        pages_closed.append(pg)

    def _exec(_pg, row):
        calls[0] += 1
        if row["id"] == "j2" and calls[0] == 2:
            return PlanRunResult(success=False, goal=row["goal"], status="paused_captcha", error="CAPTCHA detected", playbooks=["generic_fallback"])
        return PlanRunResult(
            success=True,
            goal=row["goal"],
            status="completed",
            extracted_data=[{"path": str(art_file)}],
            playbooks=["knowledge_docs"],
        )

    mid = runner.create_or_resume_mission("test_camp", jobs[:3], app_id="universal")
    sum1 = runner.run(mission_id=mid, page_factory=_mk_page, page_closer=_close_page, item_executor=_exec)
    assert sum1.status == "paused_captcha" and sum1.completed == 1 and sum1.paused == 1
    assert store.get_mission(mid) is not None  # visible to `bot.py mission list` / dashboard

    # Resume same mission -> rejects j2 and j3 because both repeat the completed image.
    runner.create_or_resume_mission("test_camp", jobs[:3], mission_id=mid, retry_failed=True)
    sum2 = runner.run(mission_id=mid, page_factory=_mk_page, page_closer=_close_page, item_executor=_exec)
    assert sum2.status == "completed_with_failures" and sum2.completed == 1 and sum2.failed == 2
    assert sum2.skipped_duplicates == 2  # both j2 & j3 match j1's PNG
    store.close()

    # CLI `bot.py campaign --dry-run` smoke test
    parser = build_parser()
    args = parser.parse_args(["campaign", "--manifest", str(jsonl_path), "--dry-run", "--db-path", str(tmp_path / "cli.db")])
    assert cmd_campaign(args) == 0


def test_mcp_inspect_and_do_return_site_profile(tmp_path: Path):
    srv = WebBotMCPServer(datr_db_path=tmp_path / "d.db", trace_path=tmp_path / "t.jsonl")
    fake_prof = profile_page_from_signals("https://example.com/", {"hasTable": True}).to_dict()

    class _FakeBrowser:
        def __init__(self, **_kw):
            pass

        def start(self):
            return type("_Pg", (), {"goto": lambda *a, **kw: None})()

        def close(self):
            return None

    class _FakeSnap:
        url = "https://example.com/"
        title = "Demo"
        elements: tuple = ()
        aria_snapshot = ""
        site_profile = fake_prof

    with (
        patch("core.browser.UniversalBrowser", _FakeBrowser),
        patch("core.autonomous.perception.PagePerceiver.capture", return_value=_FakeSnap()),
    ):
        resp = srv._call_tool("web_inspect", {"url": "https://example.com/"})
    assert resp["success"] is True
    assert resp["site_profile"]["playbooks"] == ["structured_table_db"]

    fake_res = PlanRunResult(
        success=True, goal="extract", status="completed", final_url="https://example.com/",
        site_profile=fake_prof, playbooks=["structured_table_db"],
    )
    with (
        patch("core.browser.UniversalBrowser", _FakeBrowser),
        patch("core.autonomous.planner.AutonomousPlanner.run", return_value=fake_res),
    ):
        resp2 = srv._call_tool("web_do", {"url": "https://example.com/", "goal": "extract"})
    assert resp2["success"] is True
    assert resp2["playbooks"] == ["structured_table_db"]
    assert resp2["site_profile"]["playbooks"] == ["structured_table_db"]
