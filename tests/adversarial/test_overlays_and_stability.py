"""Permanent regression tests for overlay/cookie dismissal, DOM stability, Amazon blank-shell hydration, and diversity scoreboard."""
from __future__ import annotations

from playwright.sync_api import sync_playwright

from core.autonomous.actor import AutonomousActor
from core.autonomous.overlays import dismiss_blocking_overlays
from core.autonomous.perception import PagePerceiver
from core.autonomous.stability import wait_for_dom_stable
from scripts.diversity_benchmark import compute_scoreboard


def test_overlay_dismisser_prefers_reject_and_unblocks_click():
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
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.route("https://cookie-demo.example/", lambda r: r.fulfill(status=200, content_type="text/html", body=html))
        try:
            page.goto("https://cookie-demo.example/")
            res = dismiss_blocking_overlays(page)
            assert res.dismissed is True and res.count == 1
            assert page.evaluate("document.body.dataset.choice") == "reject"
            # Underlying button is now clickable cleanly via AutonomousActor
            act = AutonomousActor.execute_instruction(page, "click Show Specs")
            assert act.success is True
            assert page.evaluate("document.body.dataset.ok") == "1"
        finally:
            browser.close()


def test_overlay_dismisser_never_touches_sensitive_or_captcha_dialogs():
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
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.route("https://safe-ov.example/", lambda r: r.fulfill(status=200, content_type="text/html", body=html))
        try:
            page.goto("https://safe-ov.example/")
            res = dismiss_blocking_overlays(page)
            assert res.dismissed is False
            assert res.skipped_sensitive >= 2
            assert page.evaluate("Boolean(window.__deleted || window.__closed || window.__cap)") is False
        finally:
            browser.close()


def test_blank_splash_shell_hydration_regression_lock():
    """Locks Amazon fix (aa2c593): blank HTTP shell (title='', 0 elements) hydrates after 550ms."""
    shell_html = """<!doctype html><html><head></head><body>
      <script>
        setTimeout(() => {
          document.title = 'Hydrated Shop';
          document.body.innerHTML = '<main><input id="q" type="search" placeholder="Search"><button id="go">Go</button></main>';
        }, 550);
      </script>
    </body></html>"""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.route("https://splash-demo.example/", lambda r: r.fulfill(status=200, content_type="text/html", body=shell_html))
        try:
            page.goto("https://splash-demo.example/", wait_until="domcontentloaded")
            st = wait_for_dom_stable(page, timeout_ms=3500, quiet_ms=300)
            assert st.stable is True
            assert st.title == "Hydrated Shop"
            assert st.interactive_count >= 2

            # Also verify PagePerceiver.capture alone recovers even if called straight on the splash shell
            page.goto("https://splash-demo.example/", wait_until="domcontentloaded")
            snap = PagePerceiver.capture(page)
            assert len(snap.elements) >= 2 and snap.title == "Hydrated Shop"
        finally:
            browser.close()


def test_actor_auto_dismisses_intercepting_overlay_and_retries_click():
    html = """<!doctype html><html><body>
      <button id="target_btn" onclick="document.body.dataset.clicked='yes';this.textContent='Report Open'">Open Report</button>
      <div id="cookie_bar" class="cookie-banner" role="dialog" aria-modal="true"
           style="position:fixed;inset:0;background:rgba(0,0,0,0.5);z-index:999;">
        <button onclick="document.getElementById('cookie_bar').remove()">No thanks</button>
      </div>
    </body></html>"""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.route("https://intercept.example/", lambda r: r.fulfill(status=200, content_type="text/html", body=html))
        try:
            page.goto("https://intercept.example/")
            res = AutonomousActor.execute_instruction(page, "click Open Report")
            assert res.success is True, f"Expected auto-overlay dismissal to succeed: {res}"
            assert page.evaluate("document.body.dataset.clicked") == "yes"
        finally:
            browser.close()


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
