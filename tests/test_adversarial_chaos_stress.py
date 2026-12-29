"""
Adversarial Chaos & UI Fragility Stress Test Battery
Tests the most extreme, adversarial, and fragile web UI edge cases:
  1. Ghost / Vanishing Element Race Condition (Detached DOM node)
  2. Zero-Width / Collapsed Hitbox with Coordinate Escalation
  3. Deeply Nested Open Shadow DOM Piercing
  4. Double Scroll Lock (overflow: hidden on both html AND body)
  5. Cascading Triple Translucent Backdrops
  6. Sudden HTTP 404 Not Found Page Error Injection
  7. Sudden HTTP 500 Internal Server Error Screen Injection
  8. Cloudflare Turnstile Verification Screen Mid-Workflow
  9. Platform Rate-Limit 429 Quota Exhaustion Screen
  10. Extreme Massive Unicode Payload & Boundary Stress (10,000+ chars)
"""
from __future__ import annotations

import pytest
from playwright.sync_api import sync_playwright

from apps.registry import registry
from core.base_bot import BotResult
from core.durability.autonomous_remediator import AutonomousRemediator
from core.durability.diagnostic_reasoner import DiagnosticReasoner, FailureReason, RemediationStrategy
from core.runtime.resilient_actor import ResilientActor

registry.discover_all()


@pytest.fixture(scope="module")
def browser_page():
    """Provides a fresh headless Chromium page reused across stress tests."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        yield page
        browser.close()


def test_chaos_1_vanishing_element_race_condition(browser_page):
    """Simulates an element that detaches from the DOM while an action is attempting to click it."""
    html = """
    <html>
      <body>
        <div id="container">
          <button id="ephemeral-btn" onclick="window.__clicked = true;">Click Me</button>
        </div>
      </body>
    </html>
    """
    browser_page.set_content(html)
    # Remove element after tiny delay to simulate React re-render unmounting
    browser_page.evaluate("""() => {
        setTimeout(() => {
            const btn = document.querySelector('#ephemeral-btn');
            if (btn) btn.remove();
        }, 10);
    }""")
    # ResilientActor should not crash with unhandled exception
    res = ResilientActor.click(browser_page, "#ephemeral-btn", timeout_ms=300)
    assert isinstance(res, BotResult)
    # Result must report failure cleanly without crashing process
    assert res.success is False


def test_chaos_2_collapsed_zero_sized_hitbox(browser_page):
    """Simulates an element with 0x0 bounding box that requires synthetic JS dispatch."""
    html = """
    <html>
      <body>
        <button id="zero-box-btn" style="width:0px; height:0px; padding:0; border:none; opacity:0.01;" onclick="window.__zero_clicked = true;">Hidden</button>
      </body>
    </html>
    """
    browser_page.set_content(html)
    browser_page.evaluate("() => window.__zero_clicked = false")
    # Synthetic dispatch bypasses 0-pixel bounding box
    assert AutonomousRemediator.synthetic_click(browser_page, "#zero-box-btn") is True
    assert browser_page.evaluate("() => window.__zero_clicked") is True


def test_chaos_3_nested_open_shadow_dom(browser_page):
    """Simulates modern Web Components with nested Shadow DOM boundaries."""
    html = """
    <html>
      <body>
        <div id="host-element"></div>
        <script>
          const host = document.querySelector('#host-element');
          const root = host.attachShadow({ mode: 'open' });
          root.innerHTML = '<button id="inner-shadow-btn" onclick="window.__shadow_clicked = true;">Shadow Action</button>';
        </script>
      </body>
    </html>
    """
    browser_page.set_content(html)
    browser_page.evaluate("() => window.__shadow_clicked = false")
    # Diagnose target inside shadow root
    report = DiagnosticReasoner.diagnose_action_failure(browser_page, "#inner-shadow-btn", action="click")
    assert report.reason == FailureReason.INSIDE_SHADOW_DOM
    assert report.recommended_remediation == RemediationStrategy.PIERCE_SHADOW_DOM
    # Pierce shadow DOM and click
    assert AutonomousRemediator.pierce_shadow_dom_and_click(browser_page, "#host-element", "#inner-shadow-btn") is True
    assert browser_page.evaluate("() => window.__shadow_clicked") is True


def test_chaos_4_double_scroll_lock(browser_page):
    """Simulates double scroll locks where both html AND body have overflow: hidden !important."""
    html = """
    <html>
      <head>
        <style>
          html { overflow: hidden !important; }
          body { overflow: hidden !important; height: 3000px; }
        </style>
      </head>
      <body><div>Locked Page</div></body>
    </html>
    """
    browser_page.set_content(html)
    assert AutonomousRemediator.unlock_scroll(browser_page) is True
    assert browser_page.evaluate("() => document.body.style.overflow") == "auto"
    assert browser_page.evaluate("() => document.documentElement.style.overflow") == "auto"


def test_chaos_5_cascading_triple_backdrops(browser_page):
    """Simulates 3 stacked translucent backdrops intercepting clicks simultaneously."""
    html = """
    <html>
      <body>
        <div class="backdrop-1" style="position:fixed; top:0; left:0; width:100%; height:100%; z-index:1000; pointer-events:auto;"></div>
        <div class="backdrop-2" style="position:fixed; top:0; left:0; width:100%; height:100%; z-index:2000; pointer-events:auto;"></div>
        <div class="backdrop-3" style="position:fixed; top:0; left:0; width:100%; height:100%; z-index:3000; pointer-events:auto;"></div>
        <button id="deep-btn" onclick="window.__deep_clicked = true;">Target</button>
      </body>
    </html>
    """
    browser_page.set_content(html)
    browser_page.evaluate("() => window.__deep_clicked = false")
    assert AutonomousRemediator.neutralize_backdrops(browser_page) is True
    assert AutonomousRemediator.synthetic_click(browser_page, "#deep-btn") is True
    assert browser_page.evaluate("() => window.__deep_clicked") is True


def test_chaos_6_http_404_page_detection(browser_page):
    """Verifies DiagnosticReasoner detects 404 Page Not Found error screens."""
    html = """
    <html>
      <head><title>404 Not Found</title></head>
      <body>
        <h1>404 - Page Not Found</h1>
        <p>The requested URL was not found on this server.</p>
      </body>
    </html>
    """
    browser_page.set_content(html)
    reports = DiagnosticReasoner.diagnose_page_health(browser_page)
    err_reports = [r for r in reports if r.reason == FailureReason.ERROR_PAGE_DETECTED]
    assert len(err_reports) >= 1
    assert "404" in err_reports[0].details.get("error_keyword_matched", "")


def test_chaos_7_http_500_server_error_detection(browser_page):
    """Verifies DiagnosticReasoner detects 500 Internal Server Error screens."""
    html = """
    <html>
      <head><title>500 Internal Server Error</title></head>
      <body>
        <h1>500 Internal Server Error</h1>
        <p>The server encountered an unexpected condition.</p>
      </body>
    </html>
    """
    browser_page.set_content(html)
    reports = DiagnosticReasoner.diagnose_page_health(browser_page)
    err_reports = [r for r in reports if r.reason == FailureReason.ERROR_PAGE_DETECTED]
    assert len(err_reports) >= 1


def test_chaos_8_cloudflare_turnstile_detection(browser_page):
    """Verifies DiagnosticReasoner detects live Cloudflare bot protection screens."""
    html = """
    <html>
      <head><title>Just a moment...</title></head>
      <body>
        <div class="cf-turnstile-wrapper">
          <p>Please verify you are human to proceed.</p>
          <div id="cf-challenge">challenges.cloudflare.com</div>
        </div>
      </body>
    </html>
    """
    browser_page.set_content(html)
    reports = DiagnosticReasoner.diagnose_page_health(browser_page)
    assert any(r.reason == FailureReason.BOT_CHALLENGE_DETECTED for r in reports)


def test_chaos_9_rate_limit_quota_exhaustion_detection(browser_page):
    """Verifies DiagnosticReasoner detects 429 rate limit quota banners."""
    html = """
    <html>
      <body>
        <div class="alert-error">
          <p>Rate limit exceeded: 429 Too many requests. Try again in 15 minutes.</p>
        </div>
      </body>
    </html>
    """
    browser_page.set_content(html)
    reports = DiagnosticReasoner.diagnose_page_health(browser_page)
    assert any(r.reason == FailureReason.RATE_LIMITED for r in reports)


def test_chaos_10_extreme_unicode_massive_payload(browser_page):
    """Tests injecting a massive 15,000-character payload with complex emojis and special characters."""
    html = """
    <html>
      <body>
        <textarea id="massive-ta"></textarea>
      </body>
    </html>
    """
    browser_page.set_content(html)
    complex_chars = "🚀🔥💻🤖📊🌐✨🎯🔍🛡️\u200b\ufeff\n\t"
    massive_text = (complex_chars * 1000)[:12000]
    assert AutonomousRemediator.synthetic_type(browser_page, "#massive-ta", massive_text) is True
    val = browser_page.evaluate("() => document.querySelector('#massive-ta').value")
    assert len(val) == 12000
    assert "🚀" in val
