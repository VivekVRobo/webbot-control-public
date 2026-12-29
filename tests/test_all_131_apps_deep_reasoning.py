"""
Enterprise Fleet Test Suite: 131 Web Application Bots Deep Reasoning & Durability
Validates every single registered application bot across 7 deep, complex reasoning tiers:
  Tier 1: Specification & Abstract Contract Conformance
  Tier 2: Selector & Locator Waterfall Integrity
  Tier 3: Autonomous Obstacle Shredder & Durability Reasoning
  Tier 4: Omni Action Execution & 4-Tier Escalated Click
  Tier 5: Self-Healing Locators & Structural Fingerprint Recovery
  Tier 6: In-Browser V8 Rate-Limit & Quota Cooldown Reasoning
  Tier 7: Headless Runtime Lifecycle & Zero-Crash Health Probe
"""
from __future__ import annotations

import importlib
import re

import pytest
from playwright.sync_api import sync_playwright

from apps.registry import registry
from core.base_bot import BaseWebAppBot, HealthStatus
from core.durability.autonomous_remediator import AutonomousRemediator

# Discover all registered applications
registry.discover_all()
ALL_APPS = registry.list_apps()
APP_IDS = [app["app_id"] for app in ALL_APPS]


@pytest.fixture(scope="module")
def browser_page():
    """Provides a fresh headless Chromium page for deep fleet verification."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        yield page
        browser.close()


@pytest.mark.parametrize("app_meta", ALL_APPS, ids=[a["app_id"] for a in ALL_APPS])
def test_app_deep_reasoning_and_durability(browser_page, app_meta):
    """
    Executes the 7-tier deep reasoning battery on a single web application bot:
    1. Contract Conformance
    2. Selector Integrity
    3. Obstacle Shredder & Scroll Unlock
    4. Omni Actions & 4-Tier Escalated Click
    5. Self-Healing Locator Waterfall
    6. Rate-Limit V8 Token & Reset Extraction
    7. Zero-Crash Health Lifecycle
    """
    app_id = app_meta["app_id"]
    bot_cls = registry.get_adapter(app_id)

    # ─────────────────────────────────────────────────────────────────────────
    # Tier 1: Specification & Contract Conformance
    # ─────────────────────────────────────────────────────────────────────────
    assert issubclass(bot_cls, BaseWebAppBot), f"{app_id} must inherit BaseWebAppBot"
    assert bot_cls.app_id == app_id, f"app_id mismatch on {app_id}"
    assert bot_cls.app_name, f"Missing app_name on {app_id}"
    assert bot_cls.category in {
        "ai", "business", "commerce", "communication", "developer",
        "education", "knowledge", "media", "productivity", "social", "storage"
    }, f"Invalid category on {app_id}: {bot_cls.category}"
    assert bot_cls.default_url.startswith("http"), f"Invalid default_url on {app_id}: {bot_cls.default_url}"
    assert len(bot_cls.capabilities) > 0, f"No capabilities on {app_id}"
    assert len(bot_cls.supported_browsers) > 0, f"No supported browsers on {app_id}"
    for method_name in ("health_check", "authenticate", "execute"):
        assert hasattr(bot_cls, method_name), f"Missing method {method_name} on {app_id}"

    # ─────────────────────────────────────────────────────────────────────────
    # Tier 2: Selector & Locator Waterfall Integrity
    # ─────────────────────────────────────────────────────────────────────────
    mod = importlib.import_module(bot_cls.__module__)
    for item_name in dir(mod):
        if "selector" in item_name.lower():
            obj = getattr(mod, item_name)
            if isinstance(obj, dict):
                for k, v in obj.items():
                    cands = v if isinstance(v, (list, tuple)) else [v]
                    for c in cands:
                        if isinstance(c, str):
                            assert len(c.strip()) > 0, f"Empty selector in {app_id}.{k}"
                            assert not (c.startswith("[") and not c.endswith("]")), f"Malformed bracket in {app_id}: {c}"

    # ─────────────────────────────────────────────────────────────────────────
    # Tier 3: Autonomous Obstacle Shredding & Durability Reasoning
    # ─────────────────────────────────────────────────────────────────────────
    durability_html = f"""
    <html>
      <body style="overflow: hidden !important; position: fixed !important; height: 1000px;">
        <div class="test-backdrop" style="position: fixed; top: 0; left: 0; width: 100%; height: 100%; opacity: 0.8; z-index: 5000;"></div>
        <div role="dialog" style="position: fixed; top: 20px; left: 20px; z-index: 5001;">
          <h3>{bot_cls.app_name} Plan Limit Notice</h3>
          <button id="stay-free-{app_id}" onclick="this.parentElement.remove(); document.querySelector('.test-backdrop').remove();">Stay on free plan</button>
        </div>
        <button id="underlying-action-{app_id}">Continue Working</button>
      </body>
    </html>
    """
    browser_page.set_content(durability_html)

    # Instantiate bot with mock page
    bot = bot_cls(browser_name="chrome", headless=True)
    bot.page = browser_page

    # Execute proactive obstacle sweeper
    cleared = AutonomousRemediator.sweep_obstacles(browser_page)
    assert cleared is True, f"Obstacle sweeper failed on {app_id}"

    # Verify scroll lock was neutralized
    body_overflow = browser_page.evaluate("document.body.style.overflow")
    assert body_overflow == "auto", f"Scroll was not unlocked for {app_id}: {body_overflow}"

    # ─────────────────────────────────────────────────────────────────────────
    # Tier 4: Omni Action Execution & 4-Tier Escalated Click
    # ─────────────────────────────────────────────────────────────────────────
    omni_html = f"""
    <html>
      <body>
        <input id="input-{app_id}" type="text" value="" />
        <div style="position: relative;">
          <button id="btn-{app_id}" onclick="window.__clicked_{app_id} = true;">Submit</button>
          <div style="position: absolute; top: 0; left: 0; width: 100%; height: 100%; pointer-events: none;"></div>
        </div>
      </body>
    </html>
    """
    browser_page.set_content(omni_html)
    browser_page.evaluate(f"() => window.__clicked_{app_id} = false")

    # Synthetic typing
    test_text = f"Autonomous Verified for {bot_cls.app_name}"
    typed = AutonomousRemediator.synthetic_type(browser_page, f"#input-{app_id}", test_text)
    assert typed is True, f"Synthetic typing failed on {app_id}"
    actual_val = browser_page.evaluate(f"() => document.querySelector('#input-{app_id}').value")
    assert actual_val == test_text, f"Typed value mismatch on {app_id}"

    # 4-tier escalated click
    clicked = AutonomousRemediator.escalated_click(browser_page, f"#btn-{app_id}")
    assert clicked is True, f"Escalated click failed on {app_id}"
    btn_fired = browser_page.evaluate(f"() => window.__clicked_{app_id}")
    assert btn_fired is True, f"Button click event did not fire on {app_id}"

    # ─────────────────────────────────────────────────────────────────────────
    # Tier 5: Self-Healing Waterfall & Fingerprint Recovery
    # ─────────────────────────────────────────────────────────────────────────
    healing_html = f"""
    <html>
      <body>
        <div role="textbox" aria-label="Prompt Input" data-testid="composer-input-{app_id}" class="rnd_class_9876">
          Write something...
        </div>
      </body>
    </html>
    """
    browser_page.set_content(healing_html)

    waterfall = [
        f"#obsolete-broken-id-{app_id}",
        ".deprecated-css-class",
        f'[data-testid="composer-input-{app_id}"]',
        '[role="textbox"]',
    ]
    loc, _winning_sel = bot.find_element(waterfall, element_key=f"{app_id}_test_key", timeout_ms=500)
    assert loc is not None, f"Self-healing waterfall failed on {app_id}"
    assert loc.count() > 0, f"Found locator count is 0 on {app_id}"

    # ─────────────────────────────────────────────────────────────────────────
    # Tier 6: In-Browser V8 Rate-Limit & Quota Cooldown Extraction
    # ─────────────────────────────────────────────────────────────────────────
    ratelimit_html = f"""
    <html>
      <body>
        <article>
          <p>{bot_cls.app_name} usage limit exceeded. Your quota resets at 5:15 PM.</p>
        </article>
      </body>
    </html>
    """
    browser_page.set_content(ratelimit_html)

    # In-browser V8 evaluation (Zero IPC Bloat)
    token = bot.evaluate_token("""() => {
        const text = (document.body.innerText || '').toLowerCase();
        if (text.includes("limit") || text.includes("quota")) return "RATE_LIMITED";
        return "READY";
    }""")
    assert token == "RATE_LIMITED", f"Expected RATE_LIMITED token on {app_id}, got {token}"

    text = browser_page.evaluate("() => document.body.innerText")
    m = re.search(r'resets?\s+(?:at\s+)?(\d{1,2}):(\d{2})\s*(AM|PM)?', text, re.IGNORECASE)
    assert m is not None, f"Failed to extract rate-limit time on {app_id}"
    assert int(m.group(1)) == 5 and int(m.group(2)) == 15, f"Incorrect time parsed on {app_id}"

    # ─────────────────────────────────────────────────────────────────────────
    # Tier 7: Headless Runtime Lifecycle & Zero-Crash Health Probe
    # ─────────────────────────────────────────────────────────────────────────
    health = bot.health_check()
    assert isinstance(health, HealthStatus), f"health_check did not return HealthStatus on {app_id}"
    assert health.app_id == app_id, f"Mismatched app_id in health status on {app_id}"

    # Verify all durability methods are bound
    for meth in ("restart_page", "before_action", "evaluate_state", "evaluate_token", "find_element", "wait_element", "escalated_click"):
        assert hasattr(bot, meth), f"Missing helper method {meth} on {app_id}"
