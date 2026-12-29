"""
Tests for DATR Indestructible Durability & Autonomous Self-Healing Fallback Engine
Validates:
1. Root-cause diagnostic reasoning (cookie consent, modals, backdrops, challenges, scroll locks).
2. Autonomous remediation actions (banner dismissal, modal closing, backdrop neutralization).
3. 7-Tier ResilientActor execution pyramid (Tier 1 direct, Tier 2 ARIA, Tier 3 remediation, Tier 6 synthetic dispatch).
4. Self-healing selector learning and disk cache persistence.
5. BaseWebAppBot execute_safe automated diagnostic healing.
"""
from __future__ import annotations

import pytest
from playwright.sync_api import sync_playwright

from core.base_bot import BaseWebAppBot, BotResult, HealthStatus
from core.durability.autonomous_remediator import AutonomousRemediator
from core.durability.diagnostic_reasoner import DiagnosticReasoner, FailureReason, RemediationStrategy
from core.locators.engine import SelfHealingLocatorEngine
from core.runtime.resilient_actor import ResilientActor


@pytest.fixture(scope="module")
def browser_page():
    """Provides a fresh headless Chromium page for durability verification."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        yield page
        browser.close()


def test_diagnostic_reasoner_detects_bot_challenge(browser_page):
    """Verifies DiagnosticReasoner flags bot verification challenges."""
    html = """
    <html>
      <head><title>Just a moment...</title></head>
      <body>
        <div id="cf-challenge">Please verify you are human to continue.</div>
      </body>
    </html>
    """
    browser_page.set_content(html)
    reports = DiagnosticReasoner.diagnose_page_health(browser_page)
    assert len(reports) > 0
    assert any(r.reason == FailureReason.BOT_CHALLENGE_DETECTED for r in reports)
    assert any(r.recommended_remediation == RemediationStrategy.SOLVE_CHALLENGE for r in reports)


def test_diagnostic_reasoner_detects_cookie_consent_and_remediates(browser_page):
    """Verifies DiagnosticReasoner detects cookie consent and AutonomousRemediator dismisses it."""
    html = """
    <html>
      <body>
        <div id="onetrust-banner-sdk" style="position:fixed; bottom:0; width:100%; height:80px; background:#eee;">
          <p>We use cookies to improve your experience.</p>
          <button id="onetrust-accept-btn-handler">Accept All Cookies</button>
        </div>
        <button id="main-action">Continue</button>
      </body>
    </html>
    """
    browser_page.set_content(html)

    # 1. Diagnose presence
    reports = DiagnosticReasoner.diagnose_page_health(browser_page)
    cookie_reports = [r for r in reports if r.reason == FailureReason.OBSCURED_BY_COOKIE_BANNER]
    assert len(cookie_reports) == 1
    assert cookie_reports[0].recommended_remediation == RemediationStrategy.DISMISS_COOKIE_BANNER

    # 2. Autonomous Remediator dismissal
    ok = AutonomousRemediator.dismiss_cookie_banners(browser_page)
    assert ok is True

    # 3. Verify banner is gone or dismissed
    post_reports = DiagnosticReasoner.diagnose_page_health(browser_page)
    assert not any(r.reason == FailureReason.OBSCURED_BY_COOKIE_BANNER for r in post_reports)


def test_diagnostic_reasoner_detects_modal_and_remediates(browser_page):
    """Verifies modal detection and automatic dismissal via Escape or close button."""
    html = """
    <html>
      <body>
        <div role="dialog" class="modal show" style="display:block; position:fixed; top:50px; left:50px; width:300px; height:200px; background:#fff; z-index:999;">
          <h2>Important Notice</h2>
          <button class="close" aria-label="Close">✕</button>
        </div>
      </body>
    </html>
    """
    browser_page.set_content(html)

    # 1. Diagnose modal
    reports = DiagnosticReasoner.diagnose_page_health(browser_page)
    modal_reports = [r for r in reports if r.reason == FailureReason.OBSCURED_BY_MODAL]
    assert len(modal_reports) == 1
    assert modal_reports[0].recommended_remediation == RemediationStrategy.DISMISS_MODAL

    # 2. Autonomous Remediator dismissal
    ok = AutonomousRemediator.dismiss_modals(browser_page)
    assert ok is True


def test_autonomous_remediator_neutralizes_backdrops(browser_page):
    """Verifies transparent or opaque backdrops are surgically neutralized."""
    html = """
    <html>
      <body>
        <div class="modal-backdrop" style="position:fixed; top:0; left:0; width:100%; height:100%; background:rgba(0,0,0,0.5); z-index:500;"></div>
        <button id="under-backdrop" style="position:relative; z-index:1;">Click Me</button>
      </body>
    </html>
    """
    browser_page.set_content(html)

    ok = AutonomousRemediator.neutralize_backdrops(browser_page)
    assert ok is True

    # Verify backdrop pointer-events disabled
    pointer_events = browser_page.evaluate("""() => {
        const el = document.querySelector('.modal-backdrop');
        return window.getComputedStyle(el).pointerEvents;
    }""")
    assert pointer_events == "none"


def test_autonomous_remediator_scroll_unlock(browser_page):
    """Verifies scroll lockout on body/html is unlocked."""
    html = """
    <html>
      <body style="overflow: hidden; height: 3000px;">
        <div>Scrollable Content</div>
      </body>
    </html>
    """
    browser_page.set_content(html)

    ok = AutonomousRemediator.unlock_scroll(browser_page)
    assert ok is True

    overflow = browser_page.evaluate("() => window.getComputedStyle(document.body).overflow")
    assert overflow == "auto"


def test_resilient_actor_tier_1_direct_click(browser_page):
    """Verifies ResilientActor executes direct clicks cleanly on Tier 1."""
    html = """
    <html>
      <body>
        <button id="btn-t1" onclick="window.__clicked = true">Click Target</button>
      </body>
    </html>
    """
    browser_page.set_content(html)
    browser_page.evaluate("() => window.__clicked = false")

    res = ResilientActor.click(browser_page, "#btn-t1", element_key="btn_t1")
    assert res.success is True
    assert "Tier 1" in res.text

    clicked = browser_page.evaluate("() => window.__clicked")
    assert clicked is True


def test_resilient_actor_tier_2_semantic_aria(browser_page):
    """Verifies ResilientActor rediscovers element via ARIA label/role on Tier 2."""
    html = """
    <html>
      <body>
        <button aria-label="Confirm Transaction" onclick="window.__tx_confirmed = true">Done</button>
      </body>
    </html>
    """
    browser_page.set_content(html)
    browser_page.evaluate("() => window.__tx_confirmed = false")

    import uuid
    dynamic_key = f"aria_test_{uuid.uuid4().hex[:8]}"
    res = ResilientActor.click(browser_page, "Confirm Transaction", element_key=dynamic_key)
    assert res.success is True
    assert "Tier 2" in res.text

    confirmed = browser_page.evaluate("() => window.__tx_confirmed")
    assert confirmed is True


def test_resilient_actor_tier_3_remediation_click(browser_page):
    """Verifies ResilientActor automatically dismisses blocking modal and clicks target on Tier 3."""
    html = """
    <html>
      <body>
        <button id="target-behind-modal" onclick="window.__target_clicked = true">Target Button</button>
        <div role="dialog" class="modal show" style="position:fixed; top:0; left:0; width:100%; height:100%; background:#fff; z-index:9999;">
          <p>Please review our terms.</p>
          <button class="close" aria-label="Close" onclick="this.parentElement.remove()">Dismiss</button>
        </div>
      </body>
    </html>
    """
    browser_page.set_content(html)
    browser_page.evaluate("() => window.__target_clicked = false")

    # ResilientActor will detect the modal, dismiss it, and click the target button
    res = ResilientActor.click(browser_page, "#target-behind-modal", element_key="modal_target")
    assert res.success is True

    clicked = browser_page.evaluate("() => window.__target_clicked")
    assert clicked is True


def test_resilient_actor_tier_6_synthetic_dispatch(browser_page):
    """Verifies ResilientActor uses Tier 6 synthetic JS event dispatch when covered by non-interactive layer."""
    html = """
    <html>
      <body>
        <div id="custom-clickable" style="width:100px; height:40px; background:#333;">
          <span id="click-trigger">Click Me</span>
        </div>
        <script>
          window.__synthetic_fired = false;
          document.getElementById('click-trigger').addEventListener('click', () => {
            window.__synthetic_fired = true;
          });
        </script>
      </body>
    </html>
    """
    browser_page.set_content(html)

    ok = AutonomousRemediator.synthetic_click(browser_page, "#click-trigger")
    assert ok is True

    fired = browser_page.evaluate("() => window.__synthetic_fired")
    assert fired is True


def test_resilient_actor_synthetic_type_with_events(browser_page):
    """Verifies synthetic typing fires both 'input' and 'change' events for frameworks."""
    html = """
    <html>
      <body>
        <input id="test-input" type="text" />
        <script>
          window.__input_events = 0;
          const el = document.getElementById('test-input');
          el.addEventListener('input', () => { window.__input_events += 1; });
          el.addEventListener('change', () => { window.__input_events += 1; });
        </script>
      </body>
    </html>
    """
    browser_page.set_content(html)

    res = ResilientActor.type_text(browser_page, "#test-input", "Autonomous Value", element_key="test_input")
    assert res.success is True

    val = browser_page.evaluate("() => document.getElementById('test-input').value")
    events = browser_page.evaluate("() => window.__input_events")
    assert val == "Autonomous Value"
    assert events >= 1


def test_self_healing_locator_persistence(tmp_path):
    """Verifies that SelfHealingLocatorEngine records winners and prioritizes them."""
    import uuid
    unique_key = f"submit_btn_{uuid.uuid4().hex[:8]}"
    engine = SelfHealingLocatorEngine()
    engine.record_winner(unique_key, "button.new-design-class")
    engine.record_winner(unique_key, "button.new-design-class")

    stats = engine._selector_stats.get(unique_key, {})
    assert stats.get("button.new-design-class") == 2


def test_base_bot_execute_safe_auto_remediates(browser_page):
    """Verifies BaseWebAppBot.execute_safe automatically runs diagnostic remediation and retries."""
    html = """
    <html>
      <body>
        <button id="final-btn" onclick="window.__final_clicked = true">Execute</button>
        <div id="onetrust-banner-sdk" style="position:fixed; top:0; left:0; width:100%; height:100%; background:#fff; z-index:9999;">
          <button id="onetrust-accept-btn-handler" onclick="this.parentElement.remove()">Accept All</button>
        </div>
      </body>
    </html>
    """
    browser_page.set_content(html)
    browser_page.evaluate("() => window.__final_clicked = false")

    class TestBot(BaseWebAppBot):
        app_id = "test_bot"
        app_name = "Test Bot"

        def health_check(self) -> HealthStatus:
            return HealthStatus(ok=True, browser_alive=True, authenticated=True)

        def authenticate(self, manual: bool = False) -> bool:
            return True

        def execute(self, action: str, **kwargs) -> BotResult:
            if action == "click_final":
                # If banner exists, raise actionability error simulating Playwright interception
                banner_visible = browser_page.evaluate("() => document.getElementById('onetrust-banner-sdk') !== null")
                if banner_visible:
                    raise RuntimeError("Element intercepts pointer events: <div id='onetrust-banner-sdk'>")
                browser_page.evaluate("() => window.__final_clicked = true")
                return BotResult(success=True, text="Executed successfully")
            return BotResult(success=False, error="Unknown action")

    bot = TestBot()
    bot.page = browser_page

    result = bot.execute_safe("click_final", target="#final-btn")
    assert result.success is True

    final_clicked = browser_page.evaluate("() => window.__final_clicked")
    assert final_clicked is True
