"""Phase 1 adversarial tests: unified perception (shadow DOM, iframes, uniqueness), resolver, and effect verification."""
from __future__ import annotations

import pytest

from core.autonomous.actor import AutonomousActor
from core.autonomous.perception import PagePerceiver
from core.autonomous.resolver import GroundingResult, HierarchicalResolver
from core.locators.fingerprint import ElementFingerprint, FingerprintMatcher


@pytest.fixture(scope="module")
def browser_page(shared_browser):
    ctx = shared_browser.new_context()
    page = ctx.new_page()
    yield page
    ctx.close()


def test_perception_handles_shadow_dom_implicit_roles_and_aria_snapshot(browser_page):
    html = """
    <html>
      <body>
        <main>
          <label for="email-input">Work Email</label>
          <input id="email-input" type="email" placeholder="name@co.com" />
          <div id="host"></div>
          <button type="button" onclick="window.__dup1 = true">Save</button>
          <button type="button" onclick="window.__dup2 = true">Save</button>
        </main>
        <script>
          const host = document.getElementById('host');
          const sr = host.attachShadow({ mode: 'open' });
          const btn = document.createElement('button');
          btn.id = 'shadow-go';
          btn.textContent = 'Shadow Launch';
          sr.appendChild(btn);
        </script>
      </body>
    </html>
    """
    browser_page.set_content(html)
    snap = PagePerceiver.capture(browser_page, include_aria_snapshot=True)

    assert len(snap.elements) >= 4
    email_el = next((e for e in snap.elements if e.name == "Work Email"), None)
    assert email_el is not None
    assert email_el.role == "textbox"
    assert email_el.is_unique_selector is True

    shadow_el = next((e for e in snap.elements if e.name == "Shadow Launch"), None)
    assert shadow_el is not None
    assert shadow_el.in_shadow_dom is True
    assert snap.aria_snapshot  # Playwright 1.58 native ARIA snapshot populated


def test_actor_rejects_silent_no_op_click_and_verifies_real_click(browser_page):
    html = """
    <html>
      <body>
        <button id="dead-btn">No Op Button</button>
        <button id="real-btn" onclick="document.getElementById('status').textContent = 'Updated!'">Real Button</button>
        <div id="status">Idle</div>
      </body>
    </html>
    """
    browser_page.set_content(html)

    # Dead click produces zero DOM/URL/network delta -> verifier MUST return success=False
    dead_res = AutonomousActor.execute_instruction(browser_page, "click No Op Button", verify=True)
    assert dead_res.success is False
    assert "No observable" in (dead_res.error or "")

    # Real click mutates DOM -> verifier MUST return success=True
    real_res = AutonomousActor.execute_instruction(browser_page, "click Real Button", verify=True)
    assert real_res.success is True
    assert "dom_changed" in real_res.data["verification_signals"]


def test_actor_detects_error_banner_after_click(browser_page):
    html = """
    <html>
      <body>
        <main>
          <button id="bad-btn" onclick="const e = document.getElementById('err'); e.textContent='Invalid token'; e.style.display='block';">Apply</button>
          <div id="err" role="alert" style="display:none;"></div>
        </main>
      </body>
    </html>
    """
    browser_page.set_content(html)
    res = AutonomousActor.execute_instruction(browser_page, "click Apply", verify=True)
    assert res.success is False
    assert "New alert/error banner" in (res.error or "")


def test_actor_controlled_input_and_select_and_toggle(browser_page):
    html = """
    <html>
      <body>
        <label for="project-name">Project Name</label>
        <input id="project-name" type="text" />
        <label for="plan-select">Plan</label>
        <select id="plan-select">
          <option value="free">Free</option>
          <option value="pro">Pro</option>
        </select>
        <label><input id="agree-box" type="checkbox" /> Accept Terms</label>
      </body>
    </html>
    """
    browser_page.set_content(html)

    r_type = AutonomousActor.execute_instruction(browser_page, "fill Project Name with Alpha", verify=True)
    assert r_type.success is True
    assert "value_persisted" in r_type.data["verification_signals"]

    r_sel = AutonomousActor.execute_instruction(browser_page, "select Pro from Plan", verify=True)
    assert r_sel.success is True
    assert "selected_value_persisted" in r_sel.data["verification_signals"]

    r_chk = AutonomousActor.execute_instruction(browser_page, "toggle Accept Terms", verify=True)
    assert r_chk.success is True
    assert "checked_state_changed" in r_chk.data["verification_signals"]


def test_fingerprint_matcher_escapes_quotes_and_uses_roles(browser_page):
    html = """
    <html>
      <body>
        <button aria-label='Say "Hello"'>Hi</button>
      </body>
    </html>
    """
    browser_page.set_content(html)
    loc = browser_page.locator("button").first
    fp = ElementFingerprint.capture(loc)
    assert fp is not None
    recovered = FingerprintMatcher.match(browser_page, fp)
    assert recovered is not None
    assert recovered.count() == 1


def test_resolver_invokes_optional_grounding_provider_when_deterministic_fails(browser_page):
    html = '<html><body><button id="mystery-x">🚀</button></body></html>'
    browser_page.set_content(html)

    class StubProvider:
        called = False
        def ground(self, snapshot, instruction, screenshot=None):
            self.called = True
            return GroundingResult(ref="e1", action="click", confidence=0.88, reason="Visual stub")

    stub = StubProvider()
    resolved = HierarchicalResolver.resolve(browser_page, "click launch rocket icon", provider=stub)
    assert stub.called is True
    assert resolved is not None
    assert resolved.resolution_tier == "tier4_grounding"


def test_verifier_narrow_catches_surface_programmer_errors():
    from playwright.sync_api import Error as PlaywrightError

    from core.autonomous.verifier import _dom_snapshot, _read_element_state

    class BuggyPage:
        def evaluate(self, _script):
            raise AttributeError("unexpected attribute bug")

    with pytest.raises(AttributeError):
        _dom_snapshot(BuggyPage())  # type: ignore[arg-type]

    class ClosedPage:
        def evaluate(self, _script):
            raise PlaywrightError("Target closed")

    assert _dom_snapshot(ClosedPage()) == {"count": 0, "text": "", "dialogs": 0, "alerts": []}  # type: ignore[arg-type]

    class BuggyLocator:
        def count(self):
            return 1

        def evaluate(self, _script, timeout=400):
            raise TypeError("unexpected type bug")

    with pytest.raises(TypeError):
        _read_element_state(BuggyLocator())  # type: ignore[arg-type]


def test_verifier_capture_baseline_handles_none_status_and_cleanup_error():
    from core.autonomous.verifier import ActionBaseline, EffectVerifier

    class StubPage:
        url = "https://example.com"

        def __init__(self):
            self.listeners = {}

        def evaluate(self, _script):
            return {"count": 1, "text": "hello", "dialogs": 0, "alerts": []}

        def on(self, event, fn):
            self.listeners[event] = fn

        def remove_listener(self, event, _fn):
            raise RuntimeError("already closed")

        def title(self):
            return "Example"

    page = StubPage()
    baseline = EffectVerifier.capture_baseline(page)  # type: ignore[arg-type]
    assert isinstance(baseline, ActionBaseline)

    class NoneStatusResp:
        status = None
        url = "https://example.com/api"
        request = type("Req", (), {"resource_type": "fetch"})()

    page.listeners["response"](NoneStatusResp())
    assert baseline.network_responses == []

    res = EffectVerifier.verify(page, "click", baseline, timeout_ms=0)  # type: ignore[arg-type]
    assert res.verified is False


def test_providers_narrow_json_parsing_and_strip_reasoning():
    from core.autonomous.providers import _parse_grounding_json, _parse_planner_json

    assert _parse_grounding_json("not json at all") is None
    assert _parse_grounding_json('{"ref": "e1", "confidence": "bad"}') is None

    parsed = _parse_planner_json('<think>plan carefully</think> {\u201cdone\u201d: true, \u201creason\u201d: \u201cok\u201d}')
    assert parsed == {"done": True, "reason": "ok"}
