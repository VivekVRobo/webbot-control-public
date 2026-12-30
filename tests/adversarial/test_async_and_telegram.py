"""Part 4 tests: true async overlapping multi-tab Playwright execution and authorized two-way Telegram relay."""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler
from pathlib import Path

import bot as bot_cli
from core.engine.action_chain import ActionChain
from core.engine.async_batch_executor import AsyncBatchExecutor
from core.notifications.notifier import CompositeNotifier, NotificationEvent
from core.notifications.telegram_relay import TelegramRelay
from core.runtime.contracts import Action, Mission, StepDefinition
from core.state.sqlite_store import SQLiteStateStore


class _DelayedHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        # All three requests must arrive before any response can be served.
        if self.path in {"/one", "/two", "/three"}:
            self.server.arrivals.wait(timeout=10)
        body = f"<html><body><h1>Page {self.path}</h1></body></html>".encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def test_async_batch_executor_overlaps_io_across_tabs(tmp_path: Path):
    from http.server import ThreadingHTTPServer

    srv = ThreadingHTTPServer(("127.0.0.1", 0), _DelayedHandler)
    srv.arrivals = threading.Barrier(3)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        db = tmp_path / "async.db"
        store = SQLiteStateStore(str(db))
        wf = ActionChain("async_demo").navigate(f"http://127.0.0.1:{port}/{{slug}}").compile()
        wf.steps.append(
            StepDefinition(
                step_id="extract_h1",
                action=Action(type="extract", target="h1", params={"type": "text", "selector": "h1"}),
            )
        )
        events: list[NotificationEvent] = []

        class _Cap:
            def send(self, ev: NotificationEvent) -> bool:
                events.append(ev)
                return True

        m = Mission(
            mission_id="m_async_1",
            name="Async Overlap",
            workflow=wf,
            inputs=[{"slug": "one"}, {"slug": "two"}, {"slug": "three"}],
            concurrency=3,
        )
        store.create_mission(m)
        for i, inp in enumerate(m.inputs):
            store.create_job(m.mission_id, inp, i)
        store.close()

        # Isolate asyncio.run from any session-scoped sync Playwright loop.
        with ThreadPoolExecutor(max_workers=1) as pool:
            res = pool.submit(
                AsyncBatchExecutor.run, m, db_path=str(db), concurrency=3,
                headless=True, notifier=CompositeNotifier([_Cap()]),
            ).result()
        assert res["mode"] == "async_multi_tab"
        assert res["status"] == "completed"
        assert res["completed"] == 3 and res["failed"] == 0
        texts = sorted(r["extracted"]["extract_h1"] for r in res["results"])
        assert texts == ["Page /one", "Page /three", "Page /two"]
        assert len(events) == 1 and events[0].level == "info"
        assert not srv.arrivals.broken
    finally:
        srv.shutdown()
        srv.server_close()
        t.join(timeout=5)


def test_telegram_relay_auth_and_commands(tmp_path: Path):
    db = tmp_path / "tg.db"
    store = SQLiteStateStore(str(db))
    wf = ActionChain("tg_demo").navigate("https://example.com").compile()
    m = Mission(mission_id="m_tg_1", name="TG Test", workflow=wf)
    store.create_mission(m)
    jid = store.create_job(m.mission_id, {}, 0)
    store._conn.execute("UPDATE jobs SET status='paused_confirm', error='Send?' WHERE job_id=?", (jid,))
    store._conn.commit()
    store.update_mission_status(m.mission_id, "paused_confirm")
    store.close()

    relay = TelegramRelay(bot_token="fake_tok", allowed_chat_id="12345", datr_db_path=db)

    # Foreign chat_id MUST be rejected
    assert relay.handle_update({"update_id": 1, "message": {"chat": {"id": 99999}, "text": "/approve m_tg_1"}}) is None
    assert relay._offset == 2

    # Authorized commands work cleanly
    cid, paused_txt = relay.handle_update({"update_id": 2, "message": {"chat": {"id": 12345}, "text": "/paused"}})
    assert cid == "12345" and "m_tg_1" in paused_txt and "paused_confirm" in paused_txt

    cid, status_txt = relay.handle_update({"update_id": 3, "message": {"chat": {"id": 12345}, "text": "/status"}})
    assert cid == "12345" and "m_tg_1" in status_txt

    cid, appr_txt = relay.handle_update({"update_id": 4, "message": {"chat": {"id": 12345}, "text": "/approve m_tg_1"}})
    assert cid == "12345" and "Approved m_tg_1" in appr_txt and "mission resume m_tg_1" in appr_txt

    cid, abrt_txt = relay.handle_update({"update_id": 5, "message": {"chat": {"id": 12345}, "text": "/abort m_tg_1"}})
    assert cid == "12345" and "Aborted m_tg_1" in abrt_txt

    store = SQLiteStateStore(str(db))
    assert store.get_mission("m_tg_1")["status"] == "aborted"
    store.close()


def test_cli_part4_flags():
    parser = bot_cli.build_parser()
    b_args = parser.parse_args(["batch", "demo", "--input", "x.csv", "--workers", "3", "--async-tabs"])
    assert b_args.async_tabs is True
    tg_args = parser.parse_args(["telegram-relay", "--poll-timeout", "10"])
    assert tg_args.poll_timeout == 10
