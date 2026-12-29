"""Part 3 tests: canary optional read-only actions, failure notifier gate, and fleet drift classification."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from core.base_bot import BotResult, HealthStatus
from scripts.canary_batch_audit import classify_health
from tests.benchmarks import live_canary_suite


@dataclass
class _FakeBot:
    health: HealthStatus
    action_ok: bool = True
    closed: bool = False
    ran: list[tuple[str, dict[str, Any]]] = field(default_factory=list)

    def start(self):
        return None

    def health_check(self) -> HealthStatus:
        return self.health

    def execute(self, action: str, **kwargs) -> BotResult:
        self.ran.append((action, kwargs))
        return BotResult(success=self.action_ok, error="" if self.action_ok else "bad_action", action=action)

    def close(self):
        self.closed = True


def test_canary_entry_runs_optional_read_only_actions():
    bot = _FakeBot(health=HealthStatus(ok=True, authenticated=True, browser_alive=True, app_id="demo"))
    res = live_canary_suite.run_canary_entry(
        {"app_id": "demo", "actions": [{"action": "list_files"}]},
        bot_factory=lambda _e: bot,
    )
    assert res["ok"] is True
    assert res["actions"] == [{"action": "list_files", "ok": True, "error": ""}]
    assert bot.ran == [("list_files", {})]
    assert bot.closed is True

    bot_fail = _FakeBot(health=HealthStatus(ok=True, authenticated=True, browser_alive=True, app_id="demo"), action_ok=False)
    res_fail = live_canary_suite.run_canary_entry(
        {"app_id": "demo", "actions": [{"action": "list_files"}]},
        bot_factory=lambda _e: bot_fail,
    )
    assert res_fail["ok"] is False
    assert res_fail["actions"][0]["error"] == "bad_action"


def test_canary_notify_failures_respects_env_gate(monkeypatch):
    sent: list[Any] = []
    import core.notifications.notifier as notif_mod
    monkeypatch.setattr(notif_mod.CompositeNotifier, "notify", lambda self, ev: sent.append(ev) or {})

    monkeypatch.delenv("WEBBOT_CANARY_NOTIFY", raising=False)
    live_canary_suite._notify_failures([{"app_id": "google_drive"}])
    assert sent == []

    monkeypatch.setenv("WEBBOT_CANARY_NOTIFY", "1")
    live_canary_suite._notify_failures([{"app_id": "google_drive"}])
    assert len(sent) == 1
    assert "google_drive" in sent[0].body


def test_canary_batch_audit_classification():
    assert classify_health(HealthStatus(ok=True, authenticated=True, browser_alive=True, app_id="a")) == "ok"
    assert classify_health(HealthStatus(ok=False, authenticated=False, browser_alive=True, app_id="a", details={"is_cloudflare": True})) == "cloudflare_blocked"
    assert classify_health(HealthStatus(ok=True, authenticated=False, browser_alive=True, app_id="a", active_url="https://artstation.com/?__cf_chl_rt_tk=abc")) == "cloudflare_blocked"
    assert classify_health(HealthStatus(ok=False, authenticated=False, browser_alive=True, app_id="a", details={"is_login_page": True})) == "needs_login"
    assert classify_health(HealthStatus(ok=False, authenticated=False, browser_alive=True, app_id="a", details={"has_account": False})) == "selector_drift"
    assert classify_health(None, "TimeoutError: boom") == "error"
