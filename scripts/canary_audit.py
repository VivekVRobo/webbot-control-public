#!/usr/bin/env python3
"""
Enterprise Web Automation Fleet — Daily Canary & Health Audit Matrix
Probes registered web applications for authentication state, DOM stability,
composer readiness, and obstacle clearance in rapid 15-30s intervals.

Usage:
    python scripts/canary_audit.py --apps chatgpt,claude,gemini
    python scripts/canary_audit.py --apps all --headless
    python scripts/canary_audit.py --apps chatgpt --browser chrome
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

# Ensure workspace root is in python path
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from apps.registry import registry
from core.durability.autonomous_remediator import AutonomousRemediator

logging.basicConfig(level=logging.WARNING, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
log = logging.getLogger("canary.audit")


@dataclass
class CanaryProbeResult:
    app_id: str
    app_name: str
    category: str
    status: str            # "PASS" | "WARN" | "FAIL" | "AUTH_REQUIRED"
    authenticated: bool
    composer_ready: bool
    obstacles_cleared: bool
    latency_ms: float
    active_url: str
    error: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


class FleetCanaryAuditor:
    """Automated canary health tester across registered web applications."""

    def __init__(self, browser_name: str = "chrome", headless: bool = False, timeout_per_app: int = 30):
        self.browser_name = browser_name
        self.headless = headless
        self.timeout_per_app = timeout_per_app
        registry.discover_all()

    def audit_app(self, app_id: str) -> CanaryProbeResult:
        """Executes non-destructive health probe on a single application."""
        start_t = time.perf_counter()
        meta = next((m for m in registry.list_apps() if m["app_id"] == app_id), None)
        app_name = meta["app_name"] if meta else app_id.capitalize()
        category = meta["category"] if meta else "unknown"

        bot = None
        try:
            bot = registry.get_bot(
                app_id=app_id,
                browser_name=self.browser_name,
                headless=self.headless,
                shared_profile=True,
            )
            # Launch and navigate
            page = bot.start()
            latency_ms = round((time.perf_counter() - start_t) * 1000, 1)

            # Proactive obstacle clearance
            obstacles_cleared = AutonomousRemediator.sweep_obstacles(page)

            # Execute bot's health check
            health = bot.health_check()
            composer_ready = health.details.get("composer_available", False) or health.ok

            status = "PASS"
            if not health.authenticated:
                status = "AUTH_REQUIRED"
            elif not composer_ready:
                status = "WARN"

            return CanaryProbeResult(
                app_id=app_id,
                app_name=app_name,
                category=category,
                status=status,
                authenticated=health.authenticated,
                composer_ready=composer_ready,
                obstacles_cleared=obstacles_cleared,
                latency_ms=latency_ms,
                active_url=health.active_url or (page.url if page else ""),
                error=None,
                details=health.details,
            )
        except Exception as exc:  # noqa: BLE001
            elapsed_ms = round((time.perf_counter() - start_t) * 1000, 1)
            log.warning("CANARY_PROBE_ERROR app=%s error=%r", app_id, exc)
            return CanaryProbeResult(
                app_id=app_id,
                app_name=app_name,
                category=category,
                status="FAIL",
                authenticated=False,
                composer_ready=False,
                obstacles_cleared=False,
                latency_ms=elapsed_ms,
                active_url="",
                error=f"{type(exc).__name__}: {exc}",
            )
        finally:
            if bot:
                try:
                    bot.close()
                except Exception as _exc:  # noqa: BLE001
                    log.debug("Ignored error: %r", _exc)

    def run_suite(self, app_ids: list[str]) -> list[CanaryProbeResult]:
        """Runs canary audit across the requested list of applications."""
        results: list[CanaryProbeResult] = []
        for aid in app_ids:
            clean_id = aid.strip().lower()
            if not registry.is_registered(clean_id):
                print(f"⚠️  Skipping unknown app: '{clean_id}'")
                continue
            res = self.audit_app(clean_id)
            results.append(res)
        return results

    @staticmethod
    def print_matrix(results: list[CanaryProbeResult]) -> None:
        """Renders stunning terminal scorecard matrix."""
        print("\n" + "═" * 80)
        print("🌐 WEB AUTOMATION FLEET HEALTH MATRIX (CANARY AUDIT)")
        print("═" * 80)
        header = f"{'STATUS':<8} │ {'APPLICATION':<16} │ {'CATEGORY':<10} │ {'AUTH':<8} │ {'COMPOSER':<12} │ {'LATENCY':<8}"
        print(header)
        print("─" * 80)

        pass_count = 0
        warn_count = 0
        fail_count = 0
        auth_count = 0

        for r in results:
            tag = f"[{r.status}]"
            auth_str = "OK" if r.authenticated else "EXPIRED"
            comp_str = "READY" if r.composer_ready else "NOT_FOUND"
            lat_str = f"{r.latency_ms:.0f}ms"

            if r.status == "PASS":
                pass_count += 1
            elif r.status == "WARN":
                warn_count += 1
            elif r.status == "AUTH_REQUIRED":
                auth_count += 1
            else:
                fail_count += 1

            line = f"{tag:<8} │ {r.app_name:<16} │ {r.category:<10} │ {auth_str:<8} │ {comp_str:<12} │ {lat_str:<8}"
            print(line)
            if r.error:
                print(f"         └─ Error: {r.error[:65]}")

        print("═" * 80)
        total = len(results)
        print(f"📊 SUMMARY: Total: {total} │ PASS: {pass_count} │ WARN: {warn_count} │ AUTH REQ: {auth_count} │ FAIL: {fail_count}")
        print("═" * 80 + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Fleet Canary & Health Audit Matrix")
    parser.add_argument("--apps", default="chatgpt", help="Comma-separated app IDs or 'all'")
    parser.add_argument("--browser", default="chrome", choices=["chrome", "brave", "edge"], help="Target browser")
    parser.add_argument("--headless", action="store_true", help="Run browser in headless mode")
    parser.add_argument("--report", default="logs/canary_matrix.json", help="Path to save JSON scorecard")
    args = parser.parse_args()

    registry.discover_all()
    all_known = [m["app_id"] for m in registry.list_apps()]

    if args.apps.lower().strip() == "all":
        target_apps = all_known
    else:
        target_apps = [a.strip().lower() for a in args.apps.split(",") if a.strip()]

    print(f"🔍 Starting Fleet Canary Probe across {len(target_apps)} application(s) using {args.browser.upper()}...")
    auditor = FleetCanaryAuditor(browser_name=args.browser, headless=args.headless)
    results = auditor.run_suite(target_apps)

    auditor.print_matrix(results)

    # Save JSON Report
    report_file = ROOT / args.report
    report_file.parent.mkdir(parents=True, exist_ok=True)
    report_data = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "browser": args.browser,
        "headless": args.headless,
        "results": [asdict(r) for r in results],
    }
    report_file.write_text(json.dumps(report_data, indent=2), encoding="utf-8")
    print(f"📄 Full diagnostic report saved to: {report_file}")


if __name__ == "__main__":
    main()
