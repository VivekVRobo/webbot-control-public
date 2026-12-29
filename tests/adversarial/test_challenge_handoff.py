"""v5 tests: challenge detection (CAPTCHA, Cloudflare, passkey, 2FA, auth), handoff evidence, dashboard/Telegram enrichment."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright

from core.autonomous.planner import AutonomousPlanner
from core.engine.action_chain import ActionChain
from core.notifications.notifier import NotificationEvent, TelegramNotifier
from core.notifications.telegram_relay import TelegramRelay
from core.policy.challenge_detector import capture_handoff_evidence, detect_text_challenge
from core.runtime.contracts import Mission
from core.server.dashboard import create_app
from core.state.sqlite_store import SQLiteStateStore


def test_detect_text_challenge_all_classes():
    assert detect_text_challenge(url="https://example.com/?__cf_chl_rt_tk=abc").kind == "cloudflare"
    assert detect_text_challenge(title="Just a moment...", text="Checking your browser before accessing").pause_state == "paused_captcha"
    assert detect_text_challenge(frame_urls=["https://www.google.com/recaptcha/api2/anchor"]).kind == "captcha"
    assert detect_text_challenge(text="Please use your passkey or touch your security key to continue").pause_state == "paused_passkey"
    assert detect_text_challenge(text="Enter the 6-digit verification code from your authenticator app").pause_state == "paused_2fa"
    assert detect_text_challenge(url="https://app.example.com/login", title="Sign in", has_password_input=True).pause_state == "paused_auth"
    assert detect_text_challenge(url="https://www.amazon.com/", response_headers={"x-amzn-waf-action": "challenge"}).kind == "waf"
    assert detect_text_challenge(url="https://www.amazon.com/checkpoint/continue?token=v1.abc").pause_state == "paused_captcha"
    assert detect_text_challenge(url="https://www.amazon.com/errors/validateCaptcha").kind == "waf"
    assert detect_text_challenge(url="https://www.metmuseum.org/", response_headers={"x-vercel-mitigated": "challenge"}).kind == "waf"
    assert detect_text_challenge(url="https://www.metmuseum.org/", title="Vercel Security Checkpoint").pause_state == "paused_captcha"
    assert detect_text_challenge(url="https://www.khanacademy.org/search", title="Client Challenge").kind == "waf"
    assert detect_text_challenge(url="https://docs.example.com/oauth", title="OAuth Guide", text="The client challenge parameter protects PKCE.").detected is False
    assert detect_text_challenge(url="https://example.com/", response_headers={"cf-mitigated": "challenge"}).kind == "cloudflare"
    assert detect_text_challenge(url="https://en.wikipedia.org/wiki/Python", title="Python", text="Programming language").detected is False


def test_planner_pauses_on_passkey_and_captures_masked_evidence(tmp_path: Path):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.route(
            "https://passkey-demo.example/",
            lambda r: r.fulfill(
                status=200,
                content_type="text/html",
                body="<h2>Sign in with a passkey</h2><p>Use Windows Hello to verify</p><input type='password' value='pw123'>",
            ),
        )
        try:
            res = AutonomousPlanner().run(page, "https://passkey-demo.example/", "click Continue")
            assert res.success is False
            assert res.status == "paused_passkey"
            assert res.challenge_kind == "passkey"
            assert "Windows Hello" in res.guidance
            # Verify capture_handoff_evidence writes masked PNG + diagnostics JSON to tmp failed_dir
            det = capture_handoff_evidence(page, "passkey_demo", detect_text_challenge(text="Windows Hello"), failed_dir=tmp_path)
            assert Path(det.screenshot_path).exists()
            diag = json.loads((Path(det.screenshot_path).parent / "diagnostics.json").read_text(encoding="utf-8"))
            assert diag["challenge_kind"] == "passkey"
        finally:
            browser.close()
            # Clean up any evidence created under real failed/ by AutonomousPlanner
            import shutil
            fp = Path("failed") / "passkey-demo_example"
            if fp.exists():
                shutil.rmtree(fp, ignore_errors=True)


def test_dashboard_paused_inbox_enriches_challenge_and_telegram_supports_sendphoto(tmp_path: Path, monkeypatch):
    failed_dir = tmp_path / "failed"
    bundle = failed_dir / "demo_site" / "20261228_120000_00000"
    bundle.mkdir(parents=True)
    ss = bundle / "screenshot.png"
    ss.write_bytes(b"\x89PNG\r\n\x1a\n")
    (bundle / "diagnostics.json").write_text(json.dumps({
        "error_type": "paused_captcha",
        "challenge_kind": "cloudflare",
        "guidance": "Solve Turnstile manually.",
    }), encoding="utf-8")

    db = tmp_path / "d.db"
    store = SQLiteStateStore(str(db))
    m = Mission(mission_id="m_cf_1", name="CF", workflow=ActionChain("cf").navigate("https://example.com").compile())
    store.create_mission(m)
    jid = store.create_job(m.mission_id, {}, 0)
    store._conn.execute("UPDATE jobs SET status='paused_captcha', error='Cloudflare detected' WHERE job_id=?", (jid,))
    store._conn.commit()
    store.update_mission_status(m.mission_id, "paused_captcha")
    store.close()

    client = TestClient(create_app(datr_db_path=db, knowledge_db_path=tmp_path / "k.db", trace_path=tmp_path / "t.jsonl", failed_dir=failed_dir))
    paused = client.get("/api/paused").json()["paused"]
    assert len(paused) == 1
    assert paused[0]["challenge_kind"] == "cloudflare"
    assert paused[0]["screenshot_url"] == "/api/failures/demo_site/20261228_120000_00000/screenshot"

    # Telegram relay /paused includes challenge tag and reply hint
    relay = TelegramRelay(bot_token="x", allowed_chat_id="1", datr_db_path=db)
    _, txt = relay.handle_update({"update_id": 1, "message": {"chat": {"id": 1}, "text": "/paused"}})
    assert "[CAPTCHA]" in txt and "/approve m_cf_1" in txt

    # TelegramNotifier uses sendPhoto when screenshot_path exists
    called: list[str] = []
    import httpx

    class _Resp:
        status_code = 200

    monkeypatch.setattr(httpx, "post", lambda url, **kw: called.append(url) or _Resp())
    ok = TelegramNotifier(bot_token="tok", chat_id="123").send(
        NotificationEvent(title="CAPTCHA", body="Blocked", challenge_kind="cloudflare", guidance="Solve", screenshot_path=str(ss))
    )
    assert ok is True and called and called[0].endswith("/sendPhoto")
