"""Tests for hard-web primitives and zero-API-key BrowserBotPlannerProvider / BrowserBotGroundingProvider."""
from __future__ import annotations

from pathlib import Path

import pytest

from core.autonomous.actor import AutonomousActor
from core.autonomous.planner import AutonomousPlanner
from core.autonomous.primitives import (
    click_handling_popup,
    download_via_click,
    drag_and_drop,
    extract_structured,
    paginate_and_extract,
    scroll_page,
    upload_file,
)
from core.autonomous.providers import BrowserBotGroundingProvider, BrowserBotPlannerProvider
from core.base_bot import BotResult
from core.policy.safety_gate import SafetyGate


@pytest.fixture(scope="module")
def browser_context(shared_browser):
    ctx = shared_browser.new_context(accept_downloads=True)
    yield ctx
    ctx.close()


def test_extract_table_links_and_scroll(browser_context, tmp_path: Path):
    page = browser_context.new_page()
    try:
        rows = "".join(f"<tr><td>Item {i}</td><td>${i * 10}</td></tr>" for i in range(1, 5))
        html = f"""
        <html><body style="height:2400px">
          <table><thead><tr><th>Name</th><th>Price</th></tr></thead><tbody>{rows}</tbody></table>
          <a href="https://example.com/a">Link A</a>
        </body></html>
        """
        page.set_content(html)
        out = tmp_path / "extracted.json"
        data = extract_structured(page, kind="auto", output_path=out)
        assert out.exists()
        assert len(data["tables"][0]["rows"]) == 4
        assert data["tables"][0]["rows"][0] == {"Name": "Item 1", "Price": "$10"}
        assert data["links"][0]["href"] == "https://example.com/a"

        sc = scroll_page(page, direction="down", pixels=600)
        assert sc["moved"] is True and sc["scroll_after"] > sc["scroll_before"]
    finally:
        page.close()


def test_paginate_and_extract_across_3_pages(browser_context, tmp_path: Path):
    page = browser_context.new_page()
    try:
        html = """
        <html><body>
          <ul id="list"></ul>
          <button id="next-btn" onclick="nextPage()">Next</button>
          <script>
            let p = 1;
            function render() {
              const ul = document.getElementById('list');
              ul.innerHTML = `<li>Entry ${p}A</li><li>Entry ${p}B</li>`;
              document.getElementById('next-btn').disabled = (p >= 3);
            }
            function nextPage() { if (p < 3) { p++; render(); } }
            render();
          </script>
        </body></html>
        """
        page.set_content(html)
        res = paginate_and_extract(page, kind="list", max_pages=5, output_path=tmp_path / "pages.json")
        assert res["pages_visited"] == 3
        assert res["item_count"] == 6
        assert "Entry 3B" in res["items"]
    finally:
        page.close()


def test_upload_file_direct_and_chooser(browser_context, tmp_path: Path):
    sample = tmp_path / "hello.txt"
    sample.write_text("upload test data", encoding="utf-8")
    page = browser_context.new_page()
    try:
        page.set_content("""
        <html><body>
          <input id="direct-file" type="file" />
          <button id="choose-btn" onclick="document.getElementById('direct-file').click()">Upload File</button>
        </body></html>
        """)
        r1 = upload_file(page, sample, page.locator("#direct-file"))
        assert r1["uploaded"] is True and r1["strategy"] == "direct_input"
        assert r1["file_name"] == "hello.txt"

        r2 = upload_file(page, sample, page.locator("#choose-btn"))
        assert r2["uploaded"] is True and r2["strategy"] == "file_chooser"
    finally:
        page.close()


def test_download_via_click_saves_artifact(browser_context, tmp_path: Path):
    page = browser_context.new_page()
    try:
        page.set_content("""
        <html><body>
          <a id="dl" href="data:text/plain;charset=utf-8,hello%20download" download="report.txt">Download Report</a>
        </body></html>
        """)
        res = download_via_click(page, page.locator("#dl"), output_dir=tmp_path / "downloads")
        assert res["downloaded"] is True
        assert res["file_name"] == "report.txt"
        assert Path(res["path"]).read_text(encoding="utf-8") == "hello download"
    finally:
        page.close()


def test_click_handling_popup_captures_new_tab(browser_context):
    page = browser_context.new_page()
    popup = None
    try:
        browser_context.route("https://popup.example/ready", lambda route: route.fulfill(status=200, content_type="text/html", body="<h1>Popup Ready</h1>"))
        page.set_content("""
        <html><body>
          <button id="open-pop" onclick="window.open('https://popup.example/ready', '_blank')">Open Popup</button>
        </body></html>
        """)
        active, opened = click_handling_popup(page, page.locator("#open-pop"), popup_timeout_ms=2500)
        assert opened is True and active is not page
        popup = active
        assert "Popup Ready" in popup.content()
    finally:
        if popup and popup is not page:
            popup.close()
        browser_context.unroute("https://popup.example/ready")
        page.close()


def test_drag_and_drop_actor_primitive(browser_context):
    page = browser_context.new_page()
    try:
        page.set_content("""
        <html><body>
          <div id="src" draggable="true" ondragstart="event.dataTransfer.setData('text/plain','card1')">Card One</div>
          <div id="dst" ondragover="event.preventDefault()" ondrop="this.textContent='Dropped: '+event.dataTransfer.getData('text/plain')">Drop Zone</div>
        </body></html>
        """)
        drag_and_drop(page.locator("#src"), page.locator("#dst"))
        assert page.locator("#dst").inner_text() == "Dropped: card1"
    finally:
        page.close()


def test_zero_api_browser_bot_planner_and_grounding_provider(browser_context, tmp_path: Path):
    page = browser_context.new_page()
    try:
        page.set_content("""
        <html><body>
          <label for="search-box">Search</label>
          <input id="search-box" type="text" />
          <button id="go-btn" onclick="document.getElementById('items').innerHTML='<li>Alpha Result</li><li>Beta Result</li>'">Go</button>
          <ul id="items"></ul>
        </body></html>
        """)

        class FakeSignedInBot:
            def __init__(self):
                self.prompts = []
                self.replies = [
                    '<think>Fill the search box first.</think>Sure! {"done": false, "instruction": "fill Search with Alpha", "reason": "enter query"}',
                    '{"done": false, "instruction": "click Go", "reason": "submit query"}',
                    '{"done": false, "instruction": "extract list", "reason": "capture results"}',
                    '{"done": true, "instruction": "", "reason": "goal complete"}',
                ]

            def send(self, prompt: str, timeout: float = 90.0) -> BotResult:
                self.prompts.append(prompt)
                reply = self.replies.pop(0)
                return BotResult(success=True, text=reply, action="send")

        fake_bot = FakeSignedInBot()
        planner_provider = BrowserBotPlannerProvider(fake_bot)
        planner = AutonomousPlanner(
            safety_gate=SafetyGate(),
            planner_provider=planner_provider,
            output_dir=tmp_path / "out",
        )
        run_res = planner.run(page, "", "Search Alpha and extract the results")
        assert run_res.success is True
        assert run_res.status == "completed"
        assert len(run_res.steps) == 3
        assert len(run_res.extracted_data) == 1
        assert "Alpha Result" in run_res.extracted_data[0]["items"]
        assert all("<untrusted_page_data>" in p for p in fake_bot.prompts)

        # Verify zero-API grounding provider parses prose-wrapped JSON
        class FakeGroundBot:
            def send(self, prompt: str, timeout: float = 60.0) -> BotResult:
                return BotResult(success=True, text='Here you go: {"ref": "e1", "action": "click", "confidence": 0.9}', action="send")

        from core.autonomous.perception import PagePerceiver
        snap = PagePerceiver.capture(page, include_aria_snapshot=False)
        gr = BrowserBotGroundingProvider(FakeGroundBot()).ground(snap, "click Go")
        assert gr is not None and gr.ref == "e1" and gr.confidence == 0.9

        # Verify AutonomousActor handles extract instruction directly
        ext_res = AutonomousActor.execute_instruction(page, "extract list")
        assert ext_res.success is True
        assert "Beta Result" in ext_res.data["extracted"]["items"]
    finally:
        page.close()


def test_primitives_narrow_catches_surface_programmer_errors(tmp_path: Path):
    import pytest

    from core.autonomous.primitives import upload_file

    sample = tmp_path / "note.txt"
    sample.write_text("ok", encoding="utf-8")

    class BuggyTrigger:
        def evaluate(self, _script):
            raise AttributeError("unexpected attribute bug")

    with pytest.raises(AttributeError):
        upload_file(object(), sample, trigger_locator=BuggyTrigger())  # type: ignore[arg-type]
