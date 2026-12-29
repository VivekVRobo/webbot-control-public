"""
Ultra Adversarial Matrix & Edge-Case Durability Test Suite
Tests complex DOM edge cases, deeply nested web components, rich-text contenteditables,
sticky headers/footers, and rapid hydration re-renders across ResilientActor & AutonomousRemediator.
"""

import pytest
from playwright.sync_api import sync_playwright

from core.durability.autonomous_remediator import AutonomousRemediator
from core.durability.diagnostic_reasoner import DiagnosticReasoner, FailureReason, RemediationStrategy
from core.runtime.resilient_actor import ResilientActor


@pytest.fixture(scope="module")
def browser_context():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context()
        yield context
        context.close()
        browser.close()


@pytest.fixture
def page(browser_context):
    pg = browser_context.new_page()
    yield pg
    pg.close()


def test_deeply_nested_shadow_dom_depth_3(page):
    """
    Scenario: Multi-level nested shadow DOM (Host 1 -> Shadow 1 -> Host 2 -> Shadow 2 -> Host 3 -> Shadow 3 -> Button).
    Standard querySelector cannot reach beyond the first shadow boundary.
    AutonomousRemediator recursively pierces all 3 shadow roots to click the target.
    """
    html = """
    <html>
      <body>
        <div id="host-1"></div>
        <script>
          const h1 = document.getElementById('host-1');
          const s1 = h1.attachShadow({ mode: 'open' });
          const h2 = document.createElement('div');
          h2.id = 'host-2';
          s1.appendChild(h2);

          const s2 = h2.attachShadow({ mode: 'open' });
          const h3 = document.createElement('div');
          h3.id = 'host-3';
          s2.appendChild(h3);

          const s3 = h3.attachShadow({ mode: 'open' });
          const btn = document.createElement('button');
          btn.id = 'deep-shadow-btn';
          btn.innerText = 'Deep Action';
          btn.onclick = () => { window.__deep_shadow_clicked = true; };
          s3.appendChild(btn);
        </script>
      </body>
    </html>
    """
    page.set_content(html)
    page.evaluate("() => window.__deep_shadow_clicked = false")

    report = DiagnosticReasoner.diagnose_action_failure(page, "#deep-shadow-btn")
    assert report.reason == FailureReason.INSIDE_SHADOW_DOM
    assert report.recommended_remediation == RemediationStrategy.PIERCE_SHADOW_DOM

    remediated = AutonomousRemediator.click_inside_any_shadow_root(page, "#deep-shadow-btn")
    assert remediated is True

    clicked = page.evaluate("() => window.__deep_shadow_clicked")
    assert clicked is True


def test_contenteditable_rich_text_editor_typing(page):
    """
    Scenario: Modern rich-text editor (Notion / Slack / Linear style <div contenteditable="true">).
    AutonomousRemediator.synthetic_type must use execCommand/InputEvent rather than attempting
    HTMLInputElement prototype setters which would fail on <div> elements.
    """
    html = """
    <html>
      <body>
        <div id="rich-editor" contenteditable="true" style="border: 1px solid #ccc; min-height: 80px; padding: 10px;">
        </div>
        <script>
          const editor = document.getElementById('rich-editor');
          editor.addEventListener('input', (e) => {
            window.__rich_editor_content = editor.innerText;
          });
        </script>
      </body>
    </html>
    """
    page.set_content(html)
    page.evaluate("() => window.__rich_editor_content = ''")

    test_msg = "Automated high-velocity task execution in contenteditable"
    ok = AutonomousRemediator.synthetic_type(page, "#rich-editor", test_msg)
    assert ok is True

    content = page.evaluate("() => window.__rich_editor_content")
    assert test_msg in content or content == test_msg


def test_sticky_footer_cta_occlusion(page):
    """
    Scenario: Fixed bottom cookie bar or floating CTA footer (position: fixed; bottom: 0; height: 100px; z-index: 9999)
    covers a submit button positioned at the bottom of the form.
    ResilientActor must successfully execute click on the submit button.
    """
    html = """
    <html>
      <body style="margin: 0; padding: 0; min-height: 1500px;">
        <div style="position: absolute; top: 1200px; left: 50px;">
          <button id="bottom-submit-btn" onclick="window.__bottom_submitted = true">Submit Application</button>
        </div>
        <footer style="position: fixed; bottom: 0; left: 0; width: 100%; height: 120px; background: rgba(0,0,0,0.9); z-index: 9999;">
          <span>Fixed Bottom Banner</span>
        </footer>
      </body>
    </html>
    """
    page.set_content(html)
    page.evaluate("() => window.__bottom_submitted = false")

    # Scroll page to 1150px where button is positioned under footer
    page.evaluate("() => window.scrollTo(0, 1150)")

    res = ResilientActor.click(page, "#bottom-submit-btn")
    assert res.success is True

    submitted = page.evaluate("() => window.__bottom_submitted")
    assert submitted is True


def test_mutation_hydration_flicker(page):
    """
    Scenario: React 18 hydration flicker replaces the button DOM node 3 times within 100ms.
    ResilientActor retries smoothly and ensures the final stabilized element receives click.
    """
    html = """
    <html>
      <body>
        <div id="container">
          <button id="flicker-btn" onclick="window.__flicker_clicked = true">Initial Node</button>
        </div>
        <script>
          // Re-render / mutate DOM node 3 times
          let count = 0;
          const interval = setInterval(() => {
            count++;
            const container = document.getElementById('container');
            container.innerHTML = '<button id="flicker-btn" onclick="window.__flicker_clicked = true">Hydrated Node ' + count + '</button>';
            if (count >= 3) clearInterval(interval);
          }, 40);
        </script>
      </body>
    </html>
    """
    page.set_content(html)
    page.evaluate("() => window.__flicker_clicked = false")

    res = ResilientActor.click(page, "#flicker-btn")
    assert res.success is True

    clicked = page.evaluate("() => window.__flicker_clicked")
    assert clicked is True


def test_svg_nested_icon_button(page):
    """
    Scenario: Target is a complex SVG nested inside an interactive button.
    ResilientActor clicks either the button or the inner svg path reliably.
    """
    html = """
    <html>
      <body>
        <button id="icon-action-btn" onclick="window.__icon_btn_clicked = true" style="padding: 10px; background: none; border: none;">
          <svg width="24" height="24" viewBox="0 0 24 24" id="target-svg">
            <path id="target-path" d="M12 2L2 22h20L12 2z" fill="#007bff" />
          </svg>
        </button>
      </body>
    </html>
    """
    page.set_content(html)
    page.evaluate("() => window.__icon_btn_clicked = false")

    res = ResilientActor.click(page, "#target-path")
    assert res.success is True

    clicked = page.evaluate("() => window.__icon_btn_clicked")
    assert clicked is True
