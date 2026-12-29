"""Part 1 hardening tests: SoM password masking, terminal/aborted mission runner notifications, real download listener, dashboard token auth, CLI args, and vault isolation."""
from __future__ import annotations

import io
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image
from playwright.sync_api import sync_playwright

import bot as bot_cli
from core.auth import session_vault
from core.autonomous.som_annotator import annotate_bytes
from core.engine.action_chain import ActionChain
from core.engine.completion import CompletionEngine
from core.engine.mission_runner import MissionRunner
from core.notifications.notifier import CompositeNotifier, NotificationEvent
from core.runtime.contracts import CompletionCondition, StepResult, StepState
from core.server.dashboard import create_app
from core.state.sqlite_store import SQLiteStateStore


def test_som_annotator_redacts_password_boxes():
    buf = io.BytesIO()
    Image.new("RGB", (300, 200), (255, 255, 255)).save(buf, format="PNG")
    out = annotate_bytes(
        buf.getvalue(),
        [],
        mask_boxes=[{"x": 40, "y": 50, "width": 120, "height": 30}],
    )
    try:
        img = Image.open(out.png_path).convert("RGB")
        # Pixel inside masked region must no longer be bright white
        r, g, b = img.getpixel((100, 65))
        assert r < 60 and g < 60 and b < 80
        # Pixel outside masked region stays untouched white
        assert img.getpixel((10, 10)) == (255, 255, 255)
    finally:
        out.png_path.unlink(missing_ok=True)


def test_mission_runner_preserves_aborted_and_notifies_terminal(tmp_path: Path):
    events: list[NotificationEvent] = []

    class CaptureNotifier:
        def send(self, event: NotificationEvent) -> bool:
            events.append(event)
            return True

    store = SQLiteStateStore(str(tmp_path / "m.db"))
    runner = MissionRunner(store=store, notifier=CompositeNotifier([CaptureNotifier()]))
    wf = ActionChain("abort_demo").navigate("https://example.com").compile()
    mission = runner.create_mission("abort_demo", wf, inputs=[{"i": 1}, {"i": 2}], failure_budget=1)

    class AlwaysFailExecutor:
        def execute(self, step, ctx):
            return StepResult(state=StepState.FAILED_FATAL, error="boom")

    runner.executor = AlwaysFailExecutor()
    from core.runtime.context import ExecutionContext
    summary = runner.run_mission(mission, ExecutionContext(page=None, app_id="demo"))
    assert summary["status"] == "aborted"
    assert store.get_mission(mission.mission_id)["status"] == "aborted"
    assert len(events) == 1
    assert events[0].level == "error"
    assert "Aborted" in events[0].title

    # Completed path notifies info
    mission2 = runner.create_mission("ok_demo", wf, inputs=[{"i": 1}])

    class AlwaysOkExecutor:
        def execute(self, step, ctx):
            return StepResult(state=StepState.SUCCEEDED)

    runner.executor = AlwaysOkExecutor()
    summary2 = runner.run_mission(mission2, ExecutionContext(page=None, app_id="demo"))
    assert summary2["status"] == "completed"
    assert events[-1].level == "info"
    assert "Completed" in events[-1].title
    runner.close()


def test_completion_engine_real_download_listener():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(accept_downloads=True)
        page = ctx.new_page()
        page.route(
            "https://dl-check.example/",
            lambda r: r.fulfill(status=200, content_type="text/html", body='<a id="dl" href="/file.txt">Download</a>'),
        )
        page.route(
            "https://dl-check.example/file.txt",
            lambda r: r.fulfill(
                status=200,
                headers={"Content-Disposition": 'attachment; filename="file.txt"'},
                content_type="text/plain",
                body="hello",
            ),
        )
        try:
            page.goto("https://dl-check.example/")
            eng = CompletionEngine(page)
            cond = CompletionCondition(strategy="download_started")
            assert eng._check_condition(cond) is False
            with page.expect_download():
                page.click("#dl")
            assert eng._check_condition(cond) is True
        finally:
            ctx.close()
            browser.close()


def test_dashboard_optional_token_auth_and_resume_command(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WEBBOT_DASHBOARD_TOKEN", "s3cr3t-tok")
    store = SQLiteStateStore(str(tmp_path / "d.db"))
    wf = ActionChain("d").navigate("https://example.com").compile()
    from core.runtime.contracts import Mission
    m = Mission(mission_id="m_tok", name="Tok", workflow=wf)
    store.create_mission(m)
    jid = store.create_job(m.mission_id, {}, 0)
    store._conn.execute("UPDATE jobs SET status='paused_confirm', error='confirm?' WHERE job_id=?", (jid,))
    store._conn.commit()
    store.update_mission_status(m.mission_id, "paused_confirm")
    store.close()

    app = create_app(datr_db_path=tmp_path / "d.db", knowledge_db_path=tmp_path / "k.db", trace_path=tmp_path / "t.jsonl")
    client = TestClient(app)
    assert client.get("/health").status_code == 200
    assert client.get("/api/paused").status_code == 401
    assert client.get("/api/paused?token=wrong").status_code == 401
    assert client.get("/api/paused", headers={"Authorization": "Bearer s3cr3t-tok"}).status_code == 200
    resp = client.post("/api/missions/m_tok/approve?token=s3cr3t-tok")
    assert resp.status_code == 200
    assert resp.json()["resume_command"] == "python bot.py mission resume m_tok"


def test_cli_batch_headed_and_mission_resume_flags():
    parser = bot_cli.build_parser()
    b_args = parser.parse_args(["batch", "demo_wf", "--input", "in.csv", "--headed"])
    assert b_args.headed is True
    r_args = parser.parse_args(["mission", "resume", "m_1", "--account", "v", "--browser", "edge", "--headless", "--isolated"])
    assert r_args.account == "v"
    assert r_args.browser == "edge"
    assert r_args.headless is True
    assert r_args.isolated is True


def test_session_vault_is_isolated_by_conftest():
    real_profiles = (Path.cwd() / "profiles").resolve()
    assert session_vault.vault.root_dir.resolve() != real_profiles
    p = session_vault.vault.resolve_profile_dir("demo_isolated_app", account_name="test_account", isolated=True)
    assert str(p).startswith(str(session_vault.vault.root_dir))
    assert not (real_profiles / "demo_isolated_app" / "test_account").exists()
