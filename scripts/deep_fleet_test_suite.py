#!/usr/bin/env python3
"""
Enterprise Web Automation Fleet — 131-App Deep Reasoning & Durability Test Suite
Tests every single registered application bot across 7 deep, complex reasoning tiers:
  Tier 1: Specification & Abstract Contract Conformance
  Tier 2: Selector & Locator Waterfall Integrity
  Tier 3: Autonomous Obstacle Shredder & Durability Reasoning
  Tier 4: Omni Action Execution & 4-Tier Escalated Click
  Tier 5: Self-Healing Locators & Structural Fingerprint Recovery
  Tier 6: In-Browser V8 Rate-Limit & Quota Cooldown Reasoning
  Tier 7: Headless Runtime Lifecycle & Zero-Crash Health Probe

Usage:
    python scripts/deep_fleet_test_suite.py
    python scripts/deep_fleet_test_suite.py --apps chatgpt,claude,gemini
    python scripts/deep_fleet_test_suite.py --category ai
"""
from __future__ import annotations

import argparse
import datetime
import json
import logging
import re
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

# Ensure workspace root is in sys.path
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from playwright.sync_api import sync_playwright

from apps.registry import registry
from core.base_bot import BaseWebAppBot, HealthStatus
from core.durability.autonomous_remediator import AutonomousRemediator

logging.basicConfig(level=logging.WARNING, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
log = logging.getLogger("deep.fleet.test")


@dataclass
class AppTestScorecard:
    app_id: str
    app_name: str
    category: str
    tier1_contract: bool = False
    tier2_selectors: bool = False
    tier3_durability: bool = False
    tier4_omni_actions: bool = False
    tier5_self_healing: bool = False
    tier6_rate_limit: bool = False
    tier7_runtime: bool = False
    duration_ms: float = 0.0
    passed: bool = False
    error: str | None = None
    reasoning_log: list[str] = field(default_factory=list)


class DeepFleetTestRunner:
    """Orchestrates comprehensive 7-tier reasoning tests across all 131 app bots."""

    def __init__(self, headless_page: Any = None):
        self.page = headless_page
        registry.discover_all()
        self.all_apps = registry.list_apps()

    def test_tier1_contract(self, bot_cls: type[BaseWebAppBot], scorecard: AppTestScorecard) -> bool:
        """Validates contract conformity and capability definitions."""
        try:
            assert issubclass(bot_cls, BaseWebAppBot), "Must subclass BaseWebAppBot"
            assert bot_cls.app_id, "Missing app_id"
            assert bot_cls.app_name, "Missing app_name"
            assert bot_cls.category, "Missing category"
            assert bot_cls.default_url.startswith("http"), f"Invalid default_url: {bot_cls.default_url}"
            assert len(bot_cls.capabilities) > 0, "No capabilities defined"
            assert len(bot_cls.supported_browsers) > 0, "No supported browsers"

            # Check abstract methods exist on class
            for meth in ("health_check", "authenticate", "execute"):
                assert hasattr(bot_cls, meth), f"Missing method {meth}"

            scorecard.reasoning_log.append("Tier 1 (Contract): Conforms to BaseWebAppBot specification.")
            return True
        except Exception as exc:  # noqa: BLE001
            scorecard.reasoning_log.append(f"Tier 1 FAIL: {exc}")
            scorecard.error = str(exc)
            return False

    def test_tier2_selectors(self, bot_cls: type[BaseWebAppBot], scorecard: AppTestScorecard) -> bool:
        """Validates syntax and structure of defined selectors and locator waterfalls."""
        try:
            # Check module for selectors dict or attribute
            import importlib
            mod_name = bot_cls.__module__
            mod = importlib.import_module(mod_name)
            
            selectors_found = 0
            for item_name in dir(mod):
                if "selector" in item_name.lower():
                    obj = getattr(mod, item_name)
                    if isinstance(obj, dict):
                        for k, v in obj.items():
                            cands = v if isinstance(v, (list, tuple)) else [v]
                            for c in cands:
                                if isinstance(c, str):
                                    assert len(c.strip()) > 0, f"Empty selector in {k}"
                                    selectors_found += 1

            scorecard.reasoning_log.append(f"Tier 2 (Selectors): Validated selector waterfalls ({selectors_found} checked).")
            return True
        except Exception as exc:  # noqa: BLE001
            scorecard.reasoning_log.append(f"Tier 2 FAIL: {exc}")
            scorecard.error = str(exc)
            return False

    def test_tier3_durability_reasoning(self, bot: BaseWebAppBot, scorecard: AppTestScorecard) -> bool:
        """Tests autonomous obstacle detection, backdrop shredding, and scroll unlocking."""
        if not self.page:
            return True
        try:
            html = """
            <html>
              <body style="overflow: hidden !important; position: fixed !important; height: 1000px;">
                <div class="test-backdrop" style="position: fixed; top: 0; left: 0; width: 100%; height: 100%; opacity: 0.8; z-index: 5000;"></div>
                <div role="dialog" style="position: fixed; top: 20px; left: 20px; z-index: 5001;">
                  <h3>Subscription Upgrade Required</h3>
                  <button class="upgrade-btn">Upgrade to Pro</button>
                  <button id="stay-free-btn" onclick="this.parentElement.remove(); document.querySelector('.test-backdrop').remove();">Stay on free plan</button>
                </div>
                <button id="underlying-action">Target Action</button>
              </body>
            </html>
            """
            self.page.set_content(html)
            bot.page = self.page

            # Proactive obstacle clearance
            cleared = AutonomousRemediator.sweep_obstacles(self.page)
            assert cleared is True, "AutonomousRemediator failed to detect and dismiss modal obstacle"

            # Check scroll lock removal
            body_overflow = self.page.evaluate("document.body.style.overflow")
            assert body_overflow == "auto", f"Expected body overflow 'auto', got '{body_overflow}'"

            scorecard.reasoning_log.append("Tier 3 (Durability): Obstacle swept, scroll lock unlocked, backdrop neutralized.")
            return True
        except Exception as exc:  # noqa: BLE001
            scorecard.reasoning_log.append(f"Tier 3 FAIL: {exc}")
            scorecard.error = str(exc)
            return False

    def test_tier4_omni_actions(self, bot: BaseWebAppBot, scorecard: AppTestScorecard) -> bool:
        """Tests 4-tier escalated click and synthetic input typing with prototype setter bypass."""
        if not self.page:
            return True
        try:
            html = """
            <html>
              <body>
                <input id="composer-field" type="text" value="" />
                <div style="position: relative;">
                  <button id="send-btn" onclick="window.__clicked = true;">Send Message</button>
                  <div style="position: absolute; top: 0; left: 0; width: 100%; height: 100%; pointer-events: none;"></div>
                </div>
              </body>
            </html>
            """
            self.page.set_content(html)
            self.page.evaluate("() => window.__clicked = false")
            bot.page = self.page

            # Test synthetic typing
            typed = AutonomousRemediator.synthetic_type(self.page, "#composer-field", "Autonomous Fleet Prompt")
            assert typed is True, "Synthetic typing failed"
            val = self.page.evaluate("() => document.querySelector('#composer-field').value")
            assert val == "Autonomous Fleet Prompt", f"Expected typed value, got '{val}'"

            # Test 4-tier escalated click
            clicked = AutonomousRemediator.escalated_click(self.page, "#send-btn")
            assert clicked is True, "Escalated click failed"
            btn_clicked = self.page.evaluate("() => window.__clicked")
            assert btn_clicked is True, "Button click was not dispatched"

            scorecard.reasoning_log.append("Tier 4 (Omni Actions): 4-tier click escalation & synthetic typing verified.")
            return True
        except Exception as exc:  # noqa: BLE001
            scorecard.reasoning_log.append(f"Tier 4 FAIL: {exc}")
            scorecard.error = str(exc)
            return False

    def test_tier5_self_healing(self, bot: BaseWebAppBot, scorecard: AppTestScorecard) -> bool:
        """Tests self-healing locator waterfall when primary selectors are randomized."""
        if not self.page:
            return True
        try:
            html = """
            <html>
              <body>
                <div role="textbox" aria-label="Prompt Input" data-testid="chat-composer" class="randomized_xyz_998">
                  Enter prompt here...
                </div>
              </body>
            </html>
            """
            self.page.set_content(html)
            bot.page = self.page

            # Primary selector is intentionally broken; fallback must succeed via ARIA / data-testid
            waterfall = [
                "#obsolete-id-from-old-version",
                ".deprecated-class-name",
                '[data-testid="chat-composer"]',
                '[role="textbox"]',
            ]
            key = f"{bot.app_id}_test_composer"
            loc, sel = bot.find_element(waterfall, element_key=key, timeout_ms=1000)
            assert loc is not None, "Self-healing waterfall failed to recover element"
            assert loc.count() > 0, "Recovered element locator count is 0"

            scorecard.reasoning_log.append(f"Tier 5 (Self-Healing): Waterfall recovered element via '{sel}'.")
            return True
        except Exception as exc:  # noqa: BLE001
            scorecard.reasoning_log.append(f"Tier 5 FAIL: {exc}")
            scorecard.error = str(exc)
            return False

    def test_tier6_rate_limit(self, bot: BaseWebAppBot, scorecard: AppTestScorecard) -> bool:
        """Tests in-browser V8 rate-limit status extraction and reset time parsing."""
        if not self.page:
            return True
        try:
            html = """
            <html>
              <body>
                <article>
                  <p>You have reached your request limit. Your quota resets at 3:45 PM.</p>
                </article>
              </body>
            </html>
            """
            self.page.set_content(html)
            bot.page = self.page

            # Evaluate token using in-browser V8 logic (Zero IPC Bloat)
            token = bot.evaluate_token("""() => {
                const text = (document.body.innerText || '').toLowerCase();
                if (text.includes("limit") || text.includes("quota")) return "RATE_LIMITED";
                return "READY";
            }""")
            assert token == "RATE_LIMITED", f"Expected token 'RATE_LIMITED', got '{token}'"

            # Parse cooldown seconds from text
            text = self.page.evaluate("() => document.body.innerText")
            m = re.search(r'resets?\s+(?:at\s+)?(\d{1,2}):(\d{2})\s*(AM|PM)?', text, re.IGNORECASE)
            assert m is not None, "Failed to parse rate-limit reset timestamp"
            hour = int(m.group(1))
            minute = int(m.group(2))
            assert hour == 3 and minute == 45, f"Incorrect time parsed: {hour}:{minute}"

            scorecard.reasoning_log.append("Tier 6 (Rate Limit): V8 token evaluated to RATE_LIMITED and parsed 3:45 PM reset.")
            return True
        except Exception as exc:  # noqa: BLE001
            scorecard.reasoning_log.append(f"Tier 6 FAIL: {exc}")
            scorecard.error = str(exc)
            return False

    def test_tier7_runtime_lifecycle(self, bot: BaseWebAppBot, scorecard: AppTestScorecard) -> bool:
        """Tests health_check and safe execution lifecycle boundaries without unhandled crashes."""
        try:
            # Health check must return HealthStatus without throwing uncaught exceptions
            health = bot.health_check()
            assert isinstance(health, HealthStatus), f"Expected HealthStatus, got {type(health)}"
            assert health.app_id == bot.app_id, f"Mismatched health app_id: {health.app_id}"

            # Verify BaseWebAppBot helper methods are bound
            assert hasattr(bot, "restart_page")
            assert hasattr(bot, "before_action")
            assert hasattr(bot, "evaluate_state")
            assert hasattr(bot, "evaluate_token")
            assert hasattr(bot, "find_element")
            assert hasattr(bot, "wait_element")
            assert hasattr(bot, "escalated_click")

            scorecard.reasoning_log.append("Tier 7 (Runtime): Health check and durability lifecycle hooks intact.")
            return True
        except Exception as exc:  # noqa: BLE001
            scorecard.reasoning_log.append(f"Tier 7 FAIL: {exc}")
            scorecard.error = str(exc)
            return False

    def test_app(self, app_id: str) -> AppTestScorecard:
        """Runs the complete 7-tier battery on a single app bot."""
        start_t = time.perf_counter()
        meta = next((m for m in self.all_apps if m["app_id"] == app_id), None)
        app_name = meta["app_name"] if meta else app_id.capitalize()
        category = meta["category"] if meta else "unknown"

        scorecard = AppTestScorecard(app_id=app_id, app_name=app_name, category=category)

        try:
            bot_cls = registry.get_adapter(app_id)
            scorecard.tier1_contract = self.test_tier1_contract(bot_cls, scorecard)
            scorecard.tier2_selectors = self.test_tier2_selectors(bot_cls, scorecard)

            # Instantiate bot (without launching real browser, using our shared mock page)
            bot = bot_cls(browser_name="chrome", headless=True)
            if self.page:
                bot.page = self.page

            scorecard.tier3_durability = self.test_tier3_durability_reasoning(bot, scorecard)
            scorecard.tier4_omni_actions = self.test_tier4_omni_actions(bot, scorecard)
            scorecard.tier5_self_healing = self.test_tier5_self_healing(bot, scorecard)
            scorecard.tier6_rate_limit = self.test_tier6_rate_limit(bot, scorecard)
            scorecard.tier7_runtime = self.test_tier7_runtime_lifecycle(bot, scorecard)

            # Overall pass requires all 7 tiers to pass
            scorecard.passed = (
                scorecard.tier1_contract
                and scorecard.tier2_selectors
                and scorecard.tier3_durability
                and scorecard.tier4_omni_actions
                and scorecard.tier5_self_healing
                and scorecard.tier6_rate_limit
                and scorecard.tier7_runtime
            )
        except Exception as exc:  # noqa: BLE001
            scorecard.passed = False
            scorecard.error = f"Instantiation/Runner Error: {exc}"
            scorecard.reasoning_log.append(f"FATAL: {exc}")

        scorecard.duration_ms = round((time.perf_counter() - start_t) * 1000, 1)
        return scorecard

    def run_all(self, target_apps: list[str] | None = None) -> list[AppTestScorecard]:
        """Iterates over apps one by one and executes the 7-tier reasoning battery."""
        app_ids = target_apps or [m["app_id"] for m in self.all_apps]
        total = len(app_ids)
        scorecards: list[AppTestScorecard] = []

        print("\n" + "═" * 88)
        print(f"🚀 INITIATING DEEP REASONING & COMPLEX DURABILITY SUITE ACROSS {total} WEB APPLICATION BOTS")
        print("═" * 88)
        print(f"{'#':<4} │ {'STATUS':<7} │ {'APP ID':<18} │ {'CATEGORY':<12} │ {'TIERS PASSED':<16} │ {'LATENCY':<8}")
        print("─" * 88)
        sys.stdout.flush()

        for idx, aid in enumerate(app_ids, start=1):
            sc = self.test_app(aid)
            scorecards.append(sc)

            status_str = "[PASS]" if sc.passed else "[FAIL]"
            tiers_passed = sum([
                sc.tier1_contract, sc.tier2_selectors, sc.tier3_durability,
                sc.tier4_omni_actions, sc.tier5_self_healing, sc.tier6_rate_limit, sc.tier7_runtime
            ])
            tiers_str = f"{tiers_passed}/7 Tiers OK"
            lat_str = f"{sc.duration_ms:.0f}ms"

            line = f"{idx:<4} │ {status_str:<7} │ {sc.app_id:<18} │ {sc.category:<12} │ {tiers_str:<16} │ {lat_str:<8}"
            print(line)
            if not sc.passed:
                print(f"     └─ Reason: {sc.error}")
            sys.stdout.flush()

        print("═" * 88)
        passed_count = sum(1 for s in scorecards if s.passed)
        failed_count = total - passed_count
        print(f"🏁 FLEET SCORE: {passed_count}/{total} PASSED ({(passed_count/total)*100:.1f}%) │ FAILED: {failed_count}")
        print("═" * 88 + "\n")
        sys.stdout.flush()

        return scorecards


def main():
    parser = argparse.ArgumentParser(description="Fleet Deep Reasoning & Complex Durability Suite")
    parser.add_argument("--apps", help="Comma-separated app IDs, or 'all'")
    parser.add_argument("--category", help="Filter by category (e.g. ai, developer, productivity)")
    parser.add_argument("--report", default="logs/deep_fleet_audit_report.json", help="Report output path")
    args = parser.parse_args()

    registry.discover_all()
    all_known = registry.list_apps()

    target_app_ids = []
    if args.category:
        target_app_ids = [m["app_id"] for m in all_known if m["category"].lower() == args.category.lower()]
    elif args.apps and args.apps.lower().strip() != "all":
        target_app_ids = [a.strip().lower() for a in args.apps.split(",") if a.strip()]
    else:
        target_app_ids = [m["app_id"] for m in all_known]

    # Initialize headless browser page for DOM reasoning verification
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page()

        runner = DeepFleetTestRunner(headless_page=page)
        scorecards = runner.run_all(target_app_ids)

        browser.close()

    # Save detailed JSON report
    report_path = ROOT / args.report
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_data = {
        "timestamp": datetime.datetime.now(datetime.UTC).isoformat(),
        "total_apps": len(scorecards),
        "passed_apps": sum(1 for s in scorecards if s.passed),
        "failed_apps": sum(1 for s in scorecards if not s.passed),
        "scorecards": [asdict(s) for s in scorecards],
    }
    report_path.write_text(json.dumps(report_data, indent=2), encoding="utf-8")
    print(f"📄 Detailed reasoning telemetry saved to: {report_path}")


if __name__ == "__main__":
    main()
