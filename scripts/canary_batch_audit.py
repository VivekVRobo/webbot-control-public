"""Read-only prioritized adapter fleet drift auditor (public or user-selected apps).

Usage:
    python scripts/canary_batch_audit.py --public-only --limit 5 --headless
    python scripts/canary_batch_audit.py --apps arxiv,wikipedia,github --account default
    python scripts/canary_batch_audit.py --category ai --limit 4 --account default
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from apps.registry import registry
from core.runtime.capabilities import APP_CAPABILITIES


def classify_health(health: Any, error: str = "") -> str:
    """Maps a HealthStatus (or startup error) into a normalized drift bucket."""
    if error:
        return "error"
    active_url = str(getattr(health, "active_url", "") or "")
    details = getattr(health, "details", None) or {}
    if details.get("is_cloudflare") or details.get("captcha") or "__cf_chl" in active_url or "/checkpoint/continue" in active_url:
        return "cloudflare_blocked"
    if not getattr(health, "ok", False) and active_url:
        try:
            from core.policy.challenge_detector import detect_text_challenge
            ch = detect_text_challenge(url=active_url, title=str(details.get("title") or ""))
            if ch.detected and ch.kind in ("cloudflare", "waf", "captcha"):
                return "cloudflare_blocked"
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)
    if getattr(health, "ok", False):
        return "ok"
    if details.get("is_login_page") or (not getattr(health, "authenticated", False) and details.get("is_guest_mode")):
        return "needs_login"
    return "selector_drift"


def select_apps(*, apps: str = "", category: str = "", public_only: bool = False, limit: int = 0) -> list[str]:
    registry.discover_all()
    if apps:
        chosen = [a.strip() for a in apps.split(",") if a.strip() and registry.is_registered(a.strip())]
    else:
        meta_list = registry.list_apps()
        if category:
            meta_list = [m for m in meta_list if m.get("category") == category]
        chosen = sorted(m["app_id"] for m in meta_list)
    if public_only:
        chosen = [a for a in chosen if a in APP_CAPABILITIES and not APP_CAPABILITIES[a].authentication_required]
    return chosen[:limit] if limit and limit > 0 else chosen


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only adapter fleet drift auditor")
    parser.add_argument("--apps", default="", help="Comma-separated app IDs")
    parser.add_argument("--category", default="", help="Filter by adapter category")
    parser.add_argument("--public-only", action="store_true", help="Audit only apps marked authentication_required=False")
    parser.add_argument("--account", default="default", help="Account profile name (default: default)")
    parser.add_argument("--headless", action="store_true", help="Run browser headless")
    parser.add_argument("--timeout", type=float, default=20.0, help="Per-app readiness wait seconds")
    parser.add_argument("--limit", type=int, default=10, help="Max apps to audit (default: 10; 0=all)")
    parser.add_argument("--output", default="data/canary_audit_report.json", help="Output JSON report path")
    args = parser.parse_args()

    targets = select_apps(apps=args.apps, category=args.category, public_only=args.public_only, limit=args.limit)
    if not targets:
        print("No matching registered apps found.", file=sys.stderr)
        return 1

    results: list[dict[str, Any]] = []
    for app_id in targets:
        t0 = time.perf_counter()
        err = ""
        health = None
        bot = None
        try:
            bot = registry.get_bot(app_id, account_name=args.account, headless=args.headless)
            bot.start()
            deadline = time.monotonic() + args.timeout
            health = bot.health_check()
            while (
                not health.ok
                and not health.details.get("is_cloudflare")
                and not health.details.get("is_login_page")
                and time.monotonic() < deadline
            ):
                time.sleep(1.0)
                health = bot.health_check()
        except Exception as exc:  # noqa: BLE001
            err = f"{type(exc).__name__}: {exc}"
        finally:
            if bot is not None:
                try:
                    bot.close()
                except Exception as _exc:  # noqa: BLE001
                    log.debug("Ignored error: %r", _exc)

        bucket = classify_health(health, err)
        results.append({
            "app_id": app_id,
            "status": bucket,
            "ok": bucket == "ok",
            "active_url": getattr(health, "active_url", "") if health else "",
            "details": getattr(health, "details", {}) if health else {},
            "error": err,
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        })
        print(f"  [{bucket:<18}] {app_id} ({results[-1]['latency_ms']} ms)")

    counts = dict(Counter(r["status"] for r in results))
    report = {"summary": counts, "total": len(results), "results": results}
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Audit summary: {counts} -> {out_path}")
    # Keep the evidence even on failure. A challenge is inconclusive, never a pass.
    if not counts.get("ok") or counts.keys() - {"ok", "cloudflare_blocked"}:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
