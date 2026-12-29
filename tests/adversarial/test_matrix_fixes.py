"""Regression tests locking bugs uncovered by the 41-task Easy->Chaos live matrix."""
from __future__ import annotations

from playwright.sync_api import sync_playwright

from core.autonomous.inspector import InteractiveElement
from core.autonomous.matcher import IntentMatcher
from core.autonomous.planner import AutonomousPlanner
from core.autonomous.primitives import extract_structured


def test_matcher_scores_select_toggle_and_searchbox_semantically():
    sel_el = InteractiveElement(index=1, tag="select", role="combobox", element_type="", name="", placeholder="", selector="#dropdown")
    m_sel = IntentMatcher.match([sel_el], "select Option 2 from dropdown")
    assert m_sel is not None and m_sel.action == "select" and m_sel.payload == "Option 2"

    chk_el = InteractiveElement(index=2, tag="input", role="checkbox", element_type="checkbox", name="", placeholder="", selector="#cb1")
    m_chk = IntentMatcher.match([chk_el], "toggle checkbox")
    assert m_chk is not None and m_chk.action == "toggle"

    srch_el = InteractiveElement(index=3, tag="input", role="searchbox", element_type="search", name="Filter by name", placeholder="Filter by name", selector="input[placeholder='Filter by name']")
    m_srch = IntentMatcher.match([srch_el], "search whisper")
    assert m_srch is not None and m_srch.action == "search" and m_srch.payload == "whisper"

    # Negative guard: bare icon button still must NOT match unrelated click intent
    btn_el = InteractiveElement(index=4, tag="button", role="button", element_type="button", name="🚀", placeholder="", selector="#rocket")
    assert IntentMatcher.match([btn_el], "click launch rocket icon") is None


def test_extract_list_skips_pager_chrome_and_extracts_card_grids():
    html = """
    <html><body>
      <div class="quote"><span class="text">Quote one</span></div>
      <div class="quote"><span class="text">Quote two</span></div>
      <div class="quote"><span class="text">Quote three</span></div>
      <nav><ul class="pager"><li class="previous">Prev</li><li class="next">Next</li></ul></nav>
    </body></html>
    """
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        page = b.new_page()
        page.set_content(html)
        try:
            ext = extract_structured(page, kind="list")
            items = ext["items"]
            assert len(items) == 3
            assert all("Prev" not in x and "Next" not in x for x in items)
            assert "Quote one" in items[0]
        finally:
            b.close()


def test_popup_tab_verification_succeeds_and_switches_active_page():
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        ctx = b.new_context()
        page = ctx.new_page()
        ctx.route("https://popup-test.example/", lambda r: r.fulfill(
            status=200, content_type="text/html",
            body='<a href="https://popup-test.example/new" target="_blank">Click Here</a>',
        ))
        ctx.route("https://popup-test.example/new", lambda r: r.fulfill(
            status=200, content_type="text/html",
            body='<h1>New Window Opened</h1>',
        ))
        try:
            res = AutonomousPlanner().run(page, "https://popup-test.example/", "click Click Here; then extract text")
            assert res.success is True, res.error
            assert res.final_url == "https://popup-test.example/new"
            assert res.steps[0]["popup_opened"] is True
            assert "popup_opened" in res.steps[0]["signals"]
            assert "New Window Opened" in str(res.extracted_data)
        finally:
            b.close()


def test_delayed_non_semantic_modal_close_click():
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        page = b.new_page()
        page.route("https://modal-test.example/", lambda r: r.fulfill(
            status=200, content_type="text/html",
            body="""
            <div id="modal" style="display:none"><div class="modal"><div class="modal-footer"><p id="c" onclick="document.getElementById('modal').style.display='none';document.getElementById('s').textContent='CLOSED'">Close</p></div></div></div>
            <div id="s">OPEN</div>
            <script>setTimeout(() => { document.getElementById('modal').style.display = 'block'; }, 550);</script>
            """,
        ))
        try:
            res = AutonomousPlanner().run(page, "https://modal-test.example/", "click Close; then extract text")
            assert res.success is True, res.error
            assert "CLOSED" in str(res.extracted_data)
        finally:
            b.close()


def test_select_verifier_accepts_option_label_when_value_differs():
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        page = b.new_page()
        page.set_content('<select id="dropdown"><option value="">Pick</option><option value="1">Option 1</option><option value="2">Option 2</option></select>')
        try:
            res = AutonomousPlanner().run(page, "", "select Option 2 from dropdown")
            assert res.success is True, res.error
            assert "selected_value_persisted" in res.steps[0]["signals"]
        finally:
            b.close()


def test_click_handling_popup_does_not_raise_after_click_action_done():
    from core.autonomous.primitives import click_handling_popup

    class _FakeCtx:
        def expect_page(self, timeout=0):
            raise TimeoutError("Locator.click: Timeout 2500ms exceeded.\n  - click action done\n  - waiting for scheduled navigations to finish")

    class _FakePage:
        context = _FakeCtx()

    class _FakeLoc:
        def click(self, timeout=0):
            pass

    pg = _FakePage()
    out_page, opened = click_handling_popup(pg, _FakeLoc())
    assert out_page is pg and opened is False


def test_planner_retries_transient_goto_timeout_once():
    class _FlakyPage:
        def __init__(self):
            self.url = "about:blank"
            self.calls = 0

        def goto(self, url, wait_until="domcontentloaded"):
            self.calls += 1
            if self.calls == 1:
                raise TimeoutError("Page.goto: Timeout 20000ms exceeded.")
            self.url = url

        def wait_for_timeout(self, ms):
            pass

        def evaluate(self, script):
            return {"text": "", "hasPw": False}

        def title(self):
            return "Loaded"

    pg = _FlakyPage()
    pl = AutonomousPlanner()
    res = pl.run(pg, "https://retry-demo.example/", "")
    assert pg.calls == 2
    assert res.final_url == "https://retry-demo.example/"


def test_step_executor_waits_after_enter_submit():
    import threading

    from core.engine.step_executor import StepExecutor

    class _DelayedNavPage:
        def __init__(self):
            self.url = "https://wiki.example/Main_Page"

        def wait_for_load_state(self, state, timeout=0):
            pass

        def evaluate(self, script):
            return 10

    pg = _DelayedNavPage()

    def _flip():
        import time
        time.sleep(0.2)
        pg.url = "https://wiki.example/Rosalind_Franklin"

    t = threading.Thread(target=_flip)
    t.start()
    StepExecutor._wait_after_submit(pg, "https://wiki.example/Main_Page", timeout_ms=2000)
    t.join()
    assert pg.url == "https://wiki.example/Rosalind_Franklin"
