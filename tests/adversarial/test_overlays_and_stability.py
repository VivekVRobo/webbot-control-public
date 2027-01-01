"""Permanent regression tests for overlay/cookie dismissal, DOM stability, Amazon blank-shell hydration, and diversity scoreboard."""
from __future__ import annotations

import pytest
from playwright.sync_api import Locator
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from core.autonomous.actor import AutonomousActor
from core.autonomous.overlays import dismiss_blocking_overlays
from core.autonomous.perception import PagePerceiver
from core.autonomous.stability import wait_for_dom_stable
from scripts.diversity_benchmark import compute_scoreboard


def test_overlay_dismisser_prefers_reject_and_unblocks_click(fresh_page):
    html = """<!doctype html><html><body>
      <button id="real_btn" onclick="document.body.dataset.ok='1';this.textContent='Specs Open'">Show Specs</button>
      <div id="onetrust-banner-sdk" role="dialog" aria-modal="true"
           style="position:fixed;inset:0;background:rgba(0,0,0,0.6);z-index:999;display:flex;align-items:center;justify-content:center;">
        <div style="background:#fff;padding:24px;">
          <p>We use cookies for analytics.</p>
          <button onclick="document.body.dataset.choice='accept';document.getElementById('onetrust-banner-sdk').remove()">Accept All Cookies</button>
          <button onclick="document.body.dataset.choice='reject';document.getElementById('onetrust-banner-sdk').remove()">Reject All</button>
        </div>
      </div>
    </body></html>"""
    fresh_page.route("https://cookie-demo.example/", lambda r: r.fulfill(status=200, content_type="text/html", body=html))
    fresh_page.goto("https://cookie-demo.example/")
    res = dismiss_blocking_overlays(fresh_page)
    assert res.dismissed is True and res.count == 1
    assert fresh_page.evaluate("document.body.dataset.choice") == "reject"
    # Underlying button is now clickable cleanly via AutonomousActor
    act = AutonomousActor.execute_instruction(fresh_page, "click Show Specs")
    assert act.success is True
    assert fresh_page.evaluate("document.body.dataset.ok") == "1"


@pytest.mark.parametrize("timeouts, expected", [(1, ["Reject All"]), (2, [])])
def test_overlay_never_falls_back_to_accept_on_unreadable_choice(fresh_page, monkeypatch, timeouts, expected):
    fresh_page.set_content("""
        <div role="dialog" aria-modal="true" onclick="window.choices.push(event.target.innerText)">
          <button>Accept All Cookies</button>
          <button>Reject All</button>
        </div>
        <script>window.choices = []</script>
    """)
    read_text = Locator.inner_text
    reads = 0

    def read_choice(locator, **kwargs):
        nonlocal reads
        text = read_text(locator, **kwargs)
        if text == "Reject All":
            reads += 1
            if reads <= timeouts:
                raise PlaywrightTimeoutError("Synthetic label timeout")
        return text

    monkeypatch.setattr(Locator, "inner_text", read_choice)
    result = dismiss_blocking_overlays(fresh_page, max_attempts=2)
    assert fresh_page.evaluate("window.choices") == expected
    assert reads == 2
    assert result.count == len(expected)


def test_overlay_stops_when_frame_check_fails(fresh_page, monkeypatch):
    fresh_page.set_content("""
        <div role="dialog" aria-modal="true">
          <button onclick="window.closedDialog = true">Close</button>
        </div>
    """)
    locate = Locator.locator

    def fail_frame_check(locator, selector, **kwargs):
        if selector.startswith("iframe"):
            raise RuntimeError("Synthetic frame inspection failure")
        return locate(locator, selector, **kwargs)

    monkeypatch.setattr(Locator, "locator", fail_frame_check)
    assert not dismiss_blocking_overlays(fresh_page).dismissed
    assert not fresh_page.evaluate("Boolean(window.closedDialog)")


def test_overlay_does_not_retry_uncertain_click(fresh_page, monkeypatch):
    fresh_page.set_content('<div role="dialog" aria-modal="true"><button>Close</button></div>')
    attempts = []

    def uncertain_click(locator, **kwargs):
        attempts.append(locator)
        raise PlaywrightTimeoutError("Synthetic click timeout")

    monkeypatch.setattr(Locator, "click", uncertain_click)
    assert not dismiss_blocking_overlays(fresh_page).dismissed
    assert len(attempts) == 1


def test_overlay_dismisser_never_touches_sensitive_or_captcha_dialogs(fresh_page):
    html = """<!doctype html><html><body>
      <div role="dialog" aria-modal="true" id="danger_dlg">
        <p>Confirm delete account permanently?</p>
        <button onclick="window.__deleted=true">Delete</button>
        <button onclick="window.__closed=true">Close</button>
      </div>
      <div role="dialog" aria-modal="true" id="cap_dlg">
        <iframe src="https://challenges.cloudflare.com/turnstile/v0/api"></iframe>
        <button onclick="window.__cap=true">Dismiss</button>
      </div>
    </body></html>"""
    fresh_page.route("https://safe-ov.example/", lambda r: r.fulfill(status=200, content_type="text/html", body=html))
    fresh_page.goto("https://safe-ov.example/")
    res = dismiss_blocking_overlays(fresh_page)
    assert res.dismissed is False
    assert res.skipped_sensitive >= 2
    assert fresh_page.evaluate("Boolean(window.__deleted || window.__closed || window.__cap)") is False


def test_blank_splash_shell_hydration_regression_lock(fresh_page):
    """Locks Amazon fix (aa2c593): blank HTTP shell (title='', 0 elements) hydrates after 550ms."""
    shell_html = """<!doctype html><html><head></head><body>
      <script>
        setTimeout(() => {
          document.title = 'Hydrated Shop';
          document.body.innerHTML = '<main><input id="q" type="search" placeholder="Search"><button id="go">Go</button></main>';
        }, 550);
      </script>
    </body></html>"""
    fresh_page.route("https://splash-demo.example/", lambda r: r.fulfill(status=200, content_type="text/html", body=shell_html))
    fresh_page.goto("https://splash-demo.example/", wait_until="domcontentloaded")
    st = wait_for_dom_stable(fresh_page, timeout_ms=3500, quiet_ms=300)
    assert st.stable is True
    assert st.title == "Hydrated Shop"
    assert st.interactive_count >= 2

    # Also verify PagePerceiver.capture alone recovers even if called straight on the splash shell
    fresh_page.goto("https://splash-demo.example/", wait_until="domcontentloaded")
    snap = PagePerceiver.capture(fresh_page)
    assert len(snap.elements) >= 2 and snap.title == "Hydrated Shop"


def test_actor_auto_dismisses_intercepting_overlay_and_retries_click(fresh_page):
    html = """<!doctype html><html><body>
      <button id="target_btn" onclick="document.body.dataset.clicked='yes';this.textContent='Report Open'">Open Report</button>
      <div id="cookie_bar" class="cookie-banner" role="dialog" aria-modal="true"
           style="position:fixed;inset:0;background:rgba(0,0,0,0.5);z-index:999;">
        <button onclick="document.getElementById('cookie_bar').remove()">No thanks</button>
      </div>
    </body></html>"""
    fresh_page.route("https://intercept.example/", lambda r: r.fulfill(status=200, content_type="text/html", body=html))
    fresh_page.goto("https://intercept.example/")
    res = AutonomousActor.execute_instruction(fresh_page, "click Open Report")
    assert res.success is True, f"Expected auto-overlay dismissal to succeed: {res}"
    assert fresh_page.evaluate("document.body.dataset.clicked") == "yes"


def test_diversity_scoreboard_computation():
    board = compute_scoreboard([
        {"bucket": "docs", "outcome": "passed", "elapsed_s": 2.0, "status": "completed"},
        {"bucket": "docs", "outcome": "failed", "elapsed_s": 6.0, "status": "failed"},
        {"bucket": "cf", "outcome": "paused_expected", "elapsed_s": 4.0, "status": "paused_captcha"},
    ])
    assert board["total"] == 3
    assert board["passed"] == 1
    assert board["paused_expected"] == 1
    assert board["failed"] == 1
    assert board["effective_ok_rate"] == round(2 / 3, 4)
    assert board["error_buckets"] == {"failed": 1}
