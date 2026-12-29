"""Tier C — Opt-in live authenticated canary suite reading config/canaries.yaml (`pytest -m live_canary`)."""
from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path
from typing import Any

import pytest
import yaml

from apps.registry import registry

log = logging.getLogger(__name__)

CANARY_CONFIG = Path("config") / "canaries.yaml"
REPORT_PATH = Path("data") / "canary_report.json"


def _load_canaries(config_path: Path = CANARY_CONFIG) -> list[dict[str, Any]]:
    if not config_path.exists():
        return []
    raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    return [c for c in raw.get("canaries", []) if c.get("enabled", True)]


def _notify_failures(failed_items: list[dict[str, Any]]) -> None:
    if not failed_items or os.getenv("WEBBOT_CANARY_NOTIFY", "").strip() not in ("1", "true", "yes"):
        return
    try:
        from core.notifications.notifier import CompositeNotifier, NotificationEvent
        names = ", ".join(r["app_id"] for r in failed_items)
        CompositeNotifier().notify(NotificationEvent(
            title=f"Canary Drift Alert ({len(failed_items)} failed)",
            body=f"Failed canary checks: {names}. See {REPORT_PATH}.",
            level="error",
        ))
    except Exception as _exc:  # noqa: BLE001
        log.debug("Ignored error: %r", _exc)


def run_canary_entry(entry: dict[str, Any], bot_factory: Any = None) -> dict[str, Any]:
    """Runs health_check() plus optional read-only `actions` for one canary entry."""
    app_id = entry["app_id"]
    account = entry.get("account", "v")
    headless = bool(entry.get("headless", False))
    wait_s = float(entry.get("wait_seconds", 25.0))
    actions = list(entry.get("actions") or [])
    t0 = time.perf_counter()

    if bot_factory is not None:
        bot = bot_factory(entry)
    else:
        registry.discover_all()
        bot = registry.get_bot(app_id, account_name=account, headless=headless)

    action_results: list[dict[str, Any]] = []
    try:
        bot.start()
        deadline = time.monotonic() + wait_s
        health = bot.health_check()
        while (
            not health.ok
            and not health.details.get("is_cloudflare")
            and not health.details.get("is_login_page")
            and time.monotonic() < deadline
        ):
            time.sleep(1.5)
            health = bot.health_check()

        actions_ok = True
        if health.ok and actions:
            for spec in actions:
                act_name = str(spec.get("action", "")).strip()
                act_kwargs = dict(spec.get("kwargs") or {})
                try:
                    res = bot.execute(act_name, **act_kwargs)
                    ok = bool(getattr(res, "success", False))
                    err = str(getattr(res, "error", "") or "")
                except Exception as exc:  # noqa: BLE001
                    ok = False
                    err = f"{type(exc).__name__}: {exc}"
                action_results.append({"action": act_name, "ok": ok, "error": err})
                if not ok:
                    actions_ok = False

        overall_ok = bool(health.ok and actions_ok)
        return {
            "app_id": app_id,
            "account": account,
            "ok": overall_ok,
            "authenticated": health.authenticated,
            "active_url": health.active_url,
            "details": health.details,
            "actions": action_results,
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        }
    finally:
        bot.close()


@pytest.mark.live_canary
def test_live_authenticated_canaries():
    canaries = _load_canaries()
    if not canaries:
        pytest.skip("config/canaries.yaml missing or has no enabled canaries")

    registry.discover_all()
    results = [run_canary_entry(entry) for entry in canaries]

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps({"canaries": results}, indent=2), encoding="utf-8")

    failed = [r for r in results if not r["ok"]]
    _notify_failures(failed)
    failed_ids = [r["app_id"] for r in failed]
    assert not failed_ids, f"Canary check(s) failed: {failed_ids} (see {REPORT_PATH})"
