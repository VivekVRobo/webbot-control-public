"""Tests for multi-tab BatchExecutor, fault-isolated CompositeNotifier, and interactive dashboard endpoints."""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright

from core.engine.action_chain import ActionChain
from core.engine.batch_executor import BatchExecutor
from core.engine.mission_runner import MissionRunner
from core.notifications.notifier import CompositeNotifier, NotificationEvent
from core.runtime.contracts import Mission, StepState, new_mission_id
from core.server.dashboard import create_app
from core.state.sqlite_store import SQLiteStateStore


def test_multi_tab_batch_executor_completes_all_jobs(tmp_path: Path):
    store = SQLiteStateStore(str(tmp_path / "batch.db"))
    runner = MissionRunner(store=store)
    url = "https://batch-demo.example/"
    wf = ActionChain("batch_demo").navigate(url).compile()
    mission = runner.create_mission("m_batch", wf, inputs=[{"i": 1}, {"i": 2}, {"i": 3}], concurrency=2)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context()
        ctx.route(url, lambda route: route.fulfill(status=200, content_type="text/html", body="<h1>Batch OK</h1>"))
        try:
            res = BatchExecutor.run_multi_tab(mission, ctx, runner, num_tabs=2, output_dir=str(tmp_path / "out"))
            assert res["status"] == "completed"
            assert res["mode"] == "multi_tab"
            assert res["tabs_used"] == 2
            assert res["completed"] == 3 and res["failed"] == 0
        finally:
            ctx.close()
            browser.close()
            runner.close()


def test_composite_notifier_isolates_channel_failures():
    seen: list[str] = []

    class BoomChannel:
        def send(self, event: NotificationEvent) -> bool:
            raise RuntimeError("boom")

    class GoodChannel:
        def send(self, event: NotificationEvent) -> bool:
            seen.append(event.title)
            return True

    cn = CompositeNotifier(channels=[BoomChannel(), GoodChannel()])
    out = cn.notify(NotificationEvent(title="Paused Auth", body="Login needed", pause_state="paused_auth"))
    assert out["BoomChannel"] is False
    assert out["GoodChannel"] is True
    assert seen == ["Paused Auth"]


def test_interactive_dashboard_paused_inbox_approve_abort_and_traversal_guard(tmp_path: Path):
    db_path = tmp_path / "datr.db"
    failed_dir = tmp_path / "failed"
    bundle = failed_dir / "demo_app" / "20261228_120000"
    bundle.mkdir(parents=True)
    (bundle / "screenshot.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (bundle / "diagnostics.json").write_text('{"error_type": "TimeoutError"}', encoding="utf-8")

    store = SQLiteStateStore(str(db_path))
    wf = ActionChain("demo").navigate("https://example.com").compile()
    m = Mission(mission_id=new_mission_id(), name="paused_demo", workflow=wf, inputs=[{}])
    store.create_mission(m)
    jid = store.create_job(m.mission_id, {}, 0)
    store.pause_job(jid, "Need operator confirmation", StepState.PAUSED_CONFIRM.value)
    store.update_mission_status(m.mission_id, StepState.PAUSED_CONFIRM.value)
    store.close()

    client = TestClient(create_app(datr_db_path=db_path, knowledge_db_path=tmp_path / "kb.db", trace_path=tmp_path / "t.jsonl", failed_dir=failed_dir))
    assert "Paused Inbox" in client.get("/").text
    paused = client.get("/api/paused").json()["paused"]
    assert len(paused) == 1 and paused[0]["mission_id"] == m.mission_id

    failures = client.get("/api/failures").json()["failures"]
    assert len(failures) == 1 and failures[0]["has_screenshot"] is True
    assert client.get("/api/failures/demo_app/20261228_120000/screenshot").status_code == 200
    # Path traversal blocked
    assert client.get("/api/failures/..%2F../secret/screenshot").status_code in (400, 404)

    approve = client.post(f"/api/missions/{m.mission_id}/approve").json()
    assert approve["approved"] is True and approve["released_jobs"] == 1
    assert client.post(f"/api/missions/{m.mission_id}/abort").json()["aborted"] is True
