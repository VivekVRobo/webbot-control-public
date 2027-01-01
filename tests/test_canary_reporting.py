"""Offline checks for public canary outcomes and alert deduplication."""
from __future__ import annotations

import json
import sys
from unittest.mock import Mock

import pytest

from core.base_bot import HealthStatus
from scripts import canary_batch_audit as audit


def test_unavailable_adapters_still_write_report_and_fail(tmp_path, monkeypatch):
    report = tmp_path / "canary.json"
    monkeypatch.setattr(sys, "argv", ["audit", "--public-only", "--limit", "0", "--output", str(report)])
    monkeypatch.setattr(audit.registry, "get_bot", Mock(side_effect=RuntimeError("offline")))
    code = audit.main()
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["summary"] == {"error": data["total"]}
    assert data["total"] > 0
    assert code != 0


@pytest.mark.parametrize(("statuses", "expected"), [
    (["ok"], 0), (["ok", "cloudflare_blocked"], 0), (["cloudflare_blocked"], 1),
    (["ok", "error"], 1), (["ok", "selector_drift"], 1), (["needs_login"], 1),
])
def test_exit_status_reflects_actual_health(tmp_path, monkeypatch, statuses, expected):
    report = tmp_path / "out.json"
    monkeypatch.setattr(sys, "argv", ["audit", "--timeout", "0", "--output", str(report)])
    monkeypatch.setattr(audit, "select_apps", lambda **kw: list(statuses))

    def create_bot(status, **kwargs):
        if status == "error":
            raise RuntimeError("simulated")
        health = HealthStatus(ok=status == "ok", authenticated=False, browser_alive=True, app_id="fixture",
                              details={"is_cloudflare": status == "cloudflare_blocked", "is_login_page": status == "needs_login"})
        bot = Mock()
        bot.health_check.return_value = health
        return bot

    monkeypatch.setattr(audit.registry, "get_bot", create_bot)
    assert audit.main() == expected
    assert [r["status"] for r in json.loads(report.read_text(encoding="utf-8"))["results"]] == statuses


def test_explicit_apps_respect_public_filter():
    assert audit.select_apps(apps="wikipedia,gmail", public_only=True) == ["wikipedia"]


def test_drift_issue_ignores_blocks_and_deduplicates_without_labels(monkeypatch):
    from scripts import report_public_canary as alerts

    existing = []
    send = Mock()
    monkeypatch.setattr(alerts.subprocess, "check_output", lambda *a, **kw: json.dumps(existing))
    monkeypatch.setattr(alerts.subprocess, "run", send)
    report = {"results": [{"app_id": "one", "status": "cloudflare_blocked"}]}
    alerts.update_drift_issue(report)
    send.assert_not_called()
    report["results"].append({"app_id": "two", "status": "selector_drift", "active_url": "PRIVATE"})
    alerts.update_drift_issue(report)
    argv = send.call_args.args[0]
    assert argv[:3] == ["gh", "issue", "create"] and "--label" not in argv
    text = argv[argv.index("--body") + 1]
    assert "two" in text and "PRIVATE" not in text
    existing.append({"number": 8, "author": {"login": "github-actions[bot]"}, "title": alerts.TITLE, "body": text})
    alerts.update_drift_issue(report)
    assert send.call_count == 1
    report["results"].append({"app_id": "three", "status": "selector_drift"})
    alerts.update_drift_issue(report)
    assert send.call_count == 2 and send.call_args.args[0][:4] == ["gh", "issue", "edit", "8"]
