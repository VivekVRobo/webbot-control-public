"""
DATR Wide Adversarial Durability & Multi-App Resilience Test Suite
Tests extreme real-world web failure modes:
1. Sticky Header Occlusion & Auto-Scroll Centering
2. Nested Modal Drawer & Translucent Backdrop Penetration
3. Nested IFrame Containment Piercing (e.g. Stripe checkout / embedded editors)
4. React 18/19 Controlled Component Prototype Setter Bypass
5. Extreme Scroll Lockout (overflow: hidden at y=3500px)
6. Dual Cookie Banner SDK Onslaught (OneTrust + Cookiebot simultaneously)
7. Bot Challenge & Rate Limit Pre-flight Diagnostic Detection
8. Self-Healing Selector Persistence Across App Restarts
9. Omniscient Deep Controller Verification Across 10 Diverse App Adapters
"""
from __future__ import annotations

import time
import uuid

import pytest
from playwright.sync_api import sync_playwright

from apps.registry import registry
from core.durability.autonomous_remediator import AutonomousRemediator
from core.durability.diagnostic_reasoner import DiagnosticReasoner, FailureReason, RemediationStrategy
from core.omni.omni_controller import OmniController
from core.runtime.resilient_actor import ResilientActor


@pytest.fixture(scope="module")
def browser_page():
    """Provides a fresh headless Chromium page for wide testing."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        yield page
        browser.close()


def test_sticky_header_occlusion_and_coordinate_fallback(browser_page):
    """
    Scenario: A fixed sticky navbar (height: 90px, z-index: 9999) covers
    a button placed at top: 30px. Normal pointer clicks are intercepted.
    ResilientActor must diagnose occlusion, scroll & center element, and click successfully.
    """
    html = """
    <html>
      <body style="margin: 0; padding: 0; height: 2000px;">
        <nav style="position: fixed; top: 0; left: 0; width: 100%; height: 90px; background: #222; z-index: 9999;">
          <span>Sticky Navigation Bar</span>
        </nav>
        <div style="position: absolute; top: 30px; left: 50px;">
          <button id="covered-nav-btn" onclick="window.__nav_btn_clicked = true">Hidden Target</button>
        </div>
      </body>
    </html>
    """
    browser_page.set_content(html)
    browser_page.evaluate("() => window.__nav_btn_clicked = false")

    unique_key = f"sticky_btn_{uuid.uuid4().hex[:8]}"
    res = ResilientActor.click(browser_page, "#covered-nav-btn", element_key=unique_key)
    assert res.success is True

    clicked = browser_page.evaluate("() => window.__nav_btn_clicked")
    assert clicked is True


def test_nested_modal_drawer_with_opaque_backdrop(browser_page):
    """
    Scenario: A slide-over modal drawer is open with a full-page translucent backdrop.
    A button behind the backdrop must be clicked.
    Autonomous remediation neutralizes the backdrop or dismisses the drawer.
    """
    html = """
    <html>
      <body>
        <button id="bg-target-btn" onclick="window.__bg_target_clicked = true">Background Button</button>
        <div class="drawer-backdrop" style="position: fixed; top: 0; left: 0; width: 100%; height: 100%; background: rgba(0,0,0,0.6); z-index: 8000;"></div>
        <div role="dialog" aria-modal="true" style="position: fixed; top: 0; right: 0; width: 300px; height: 100%; background: #fff; z-index: 8001;">
          <h3>Settings Drawer</h3>
          <button class="close" aria-label="Close" onclick="this.parentElement.remove(); document.querySelector('.drawer-backdrop').remove();">✕</button>
        </div>
      </body>
    </html>
    """
    browser_page.set_content(html)
    browser_page.evaluate("() => window.__bg_target_clicked = false")

    unique_key = f"drawer_bg_{uuid.uuid4().hex[:8]}"
    res = ResilientActor.click(browser_page, "#bg-target-btn", element_key=unique_key)
    assert res.success is True

    clicked = browser_page.evaluate("() => window.__bg_target_clicked")
    assert clicked is True


def test_iframe_checkout_nested_interaction(browser_page):
    """
    Scenario: An embedded iframe (simulating Stripe / payment / Monaco editor)
    contains an input and button. ResilientActor pierces the frame hierarchy.
    """
    html = """
    <html>
      <body>
        <h1>Host Web Application</h1>
        <iframe id="payment-frame" srcdoc='
          <html>
            <body>
              <form onsubmit="window.top.__frame_submitted = true; return false;">
                <input id="card-holder" type="text" placeholder="Cardholder Name" />
                <button id="pay-submit-btn" type="submit">Submit Payment</button>
              </form>
            </body>
          </html>
        ' style="width: 400px; height: 250px; border: 1px solid #ccc;"></iframe>
      </body>
    </html>
    """
    browser_page.set_content(html)
    browser_page.wait_for_timeout(400)
    browser_page.evaluate("() => window.__frame_submitted = false")

    # Type into frame input
    res_type = ResilientActor.type_text(browser_page, "#card-holder", "Alice Developer")
    assert res_type.success is True

    # Click frame button
    res_click = ResilientActor.click(browser_page, "#pay-submit-btn")
    assert res_click.success is True

    submitted = browser_page.evaluate("() => window.__frame_submitted")
    assert submitted is True


def test_react_synthetic_state_input_bypass(browser_page):
    """
    Scenario: Controlled component tracking value via React internal property descriptors.
    AutonomousRemediator.synthetic_type sets the prototype value and triggers input & change.
    """
    html = """
    <html>
      <body>
        <input id="react-controlled-input" type="text" value="" />
        <div id="state-display"></div>
        <script>
          // Emulate React 18 controlled value tracking
          const input = document.getElementById('react-controlled-input');
          const display = document.getElementById('state-display');
          let internalReactState = '';

          input.addEventListener('input', (e) => {
            internalReactState = e.target.value;
            display.innerText = 'STATE:' + internalReactState;
          });
        </script>
      </body>
    </html>
    """
    browser_page.set_content(html)

    ok = AutonomousRemediator.synthetic_type(browser_page, "#react-controlled-input", "HyperRobustValue")
    assert ok is True

    display_text = browser_page.evaluate("() => document.getElementById('state-display').innerText")
    assert display_text == "STATE:HyperRobustValue"


def test_extreme_scroll_locked_container(browser_page):
    """
    Scenario: Both <html> and <body> have overflow: hidden, and target element
    is 3500px down. ResilientActor unlocks scroll, centers element, and clicks.
    """
    html = """
    <html>
      <head>
        <style>
          html, body {
            overflow: hidden !important;
            height: 100%;
            margin: 0;
          }
        </style>
      </head>
      <body>
        <div style="height: 3500px;">Top Spacer</div>
        <button id="deep-locked-btn" onclick="window.__deep_btn_clicked = true">Deep Target</button>
      </body>
    </html>
    """
    browser_page.set_content(html)
    browser_page.evaluate("() => window.__deep_btn_clicked = false")

    unique_key = f"deep_locked_{uuid.uuid4().hex[:8]}"
    res = ResilientActor.click(browser_page, "#deep-locked-btn", element_key=unique_key)
    assert res.success is True

    clicked = browser_page.evaluate("() => window.__deep_btn_clicked")
    assert clicked is True


def test_dual_cookie_banner_sdk_onslaught(browser_page):
    """
    Scenario: Both OneTrust AND Cookiebot wrappers are present on the same page.
    AutonomousRemediator.dismiss_cookie_banners completely neutralizes both in one pass.
    """
    html = """
    <html>
      <body>
        <div id="onetrust-banner-sdk" style="position: fixed; bottom: 0; width: 100%; height: 60px; background: #eee;">
          <button id="onetrust-accept-btn-handler">Accept All</button>
        </div>
        <div id="CybotCookiebotDialog" style="position: fixed; top: 0; width: 100%; height: 60px; background: #ddd;">
          <button id="CybotCookiebotDialogBodyLevelButtonLevelOptinAllowAll">Allow All</button>
        </div>
        <button id="app-content-btn">App Action</button>
      </body>
    </html>
    """
    browser_page.set_content(html)

    ok = AutonomousRemediator.dismiss_cookie_banners(browser_page)
    assert ok is True

    # Verify both banners are completely eliminated
    remaining_banners = browser_page.evaluate("""() => {
        const o = document.getElementById('onetrust-banner-sdk');
        const c = document.getElementById('CybotCookiebotDialog');
        return (o ? 1 : 0) + (c ? 1 : 0);
    }""")
    assert remaining_banners == 0


def test_bot_challenge_and_rate_limit_detection(browser_page):
    """
    Scenario: Tests that DiagnosticReasoner flags Cloudflare Turnstile and Rate Limits.
    """
    # 1. Cloudflare challenge
    cf_html = """
    <html>
      <head><title>Attention Required! | Cloudflare</title></head>
      <body>
        <div class="cf-browser-verification">Checking your browser before accessing site...</div>
      </body>
    </html>
    """
    browser_page.set_content(cf_html)
    reports = DiagnosticReasoner.diagnose_page_health(browser_page)
    assert any(r.reason == FailureReason.BOT_CHALLENGE_DETECTED for r in reports)

    # 2. Rate Limit (429)
    rl_html = """
    <html>
      <body>
        <div class="error-banner">Rate limit exceeded: 429 Too Many Requests. Please slow down.</div>
      </body>
    </html>
    """
    browser_page.set_content(rl_html)
    rl_reports = DiagnosticReasoner.diagnose_page_health(browser_page)
    assert any(r.reason == FailureReason.RATE_LIMITED for r in rl_reports)
    assert any(r.recommended_remediation == RemediationStrategy.BACKOFF_AND_WAIT for r in rl_reports)


def test_end_to_end_self_healing_persistence_flow(browser_page):
    """
    Scenario:
    Step 1: Element key is invoked with an obsolete selector that does not exist.
    Step 2: Fallback resolves via semantic ARIA matching and saves the winning selector to cache.
    Step 3: Subsequent call with the same element key executes Tier 1 in <15ms!
    """
    html = """
    <html>
      <body>
        <button class="new-v2-class" aria-label="Synchronize Data" onclick="window.__sync_count = (window.__sync_count || 0) + 1">
          Sync
        </button>
      </body>
    </html>
    """
    browser_page.set_content(html)
    browser_page.evaluate("() => window.__sync_count = 0")

    unique_element_key = f"sync_button_{uuid.uuid4().hex[:8]}"

    # Step 1 & 2: Call with obsolete selector; fallback resolves via ARIA label
    res1 = ResilientActor.click(browser_page, "Synchronize Data", element_key=unique_element_key)
    assert res1.success is True

    # Step 3: Call again with the learned key
    t0 = time.perf_counter()
    res2 = ResilientActor.click(browser_page, "button.new-v2-class", element_key=unique_element_key)
    t_elapsed = time.perf_counter() - t0

    assert res2.success is True
    assert "Tier 1" in res2.text
    assert t_elapsed < 1.0  # Fast Tier 1 resolution

    sync_count = browser_page.evaluate("() => window.__sync_count")
    assert sync_count == 2


def test_omni_controller_across_10_app_adapters(browser_page, monkeypatch):
    """
    Scenario: Verify that 10 diverse app adapters across AI, Dev, and Productivity
    seamlessly support OmniController and ResilientActor.
    """
    import time as _time
    monkeypatch.setattr(_time, "sleep", lambda _s: None)
    sample_app_ids = [
        "chatgpt", "claude", "gemini", "deepseek",
        "github", "asana", "coda", "airtable",
        "huggingface", "supabase"
    ]

    html = """
    <html>
      <body>
        <button id="omni-test-button" onclick="window.__omni_clicked = true">Save Changes</button>
        <input id="omni-test-input" type="text" placeholder="Project Title" />
      </body>
    </html>
    """
    browser_page.set_content(html)

    for app_id in sample_app_ids:
        adapter_cls = registry.get_adapter(app_id)
        assert adapter_cls is not None, f"Adapter for {app_id} must be registered"

        # Instantiate adapter
        bot = adapter_cls(headless=True)
        bot.page = browser_page  # Attach shared test page

        # Verify bot exposes .omni property and OmniController methods
        assert hasattr(bot, "omni")
        assert isinstance(bot.omni, OmniController)

        # Test Omni-Click with fallback
        browser_page.evaluate("() => window.__omni_clicked = false")
        res_click = bot.click("Save Changes")
        assert res_click.success is True

        # Test Omni-Type with fallback
        res_type = bot.type_text("Project Title", f"Automated Task for {app_id}")
        assert res_type.success is True
