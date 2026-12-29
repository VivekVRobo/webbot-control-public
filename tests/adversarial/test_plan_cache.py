"""Adversarial tests for automatic task-plan caching: miss -> save -> zero-AI hit -> drift -> replan -> safety."""
from __future__ import annotations

from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

from core.autonomous.plan_cache import PlanCache, compute_plan_key, is_safe_to_cache
from core.autonomous.planner import AutonomousPlanner
from core.autonomous.providers import BrowserBotPlannerProvider
from core.base_bot import BotResult
from core.locators.knowledge_store import KnowledgeStore
from core.policy.safety_gate import SafetyGate


@pytest.fixture(scope="module")
def browser_page():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx = browser.new_context(accept_downloads=True)
        page = ctx.new_page()
        yield page
        ctx.close()
        browser.close()


def test_plan_key_route_normalization_and_literal_safety():
    k1, g1 = compute_plan_key("https://example.com/items/123", "  Search   Playwright! ")
    k2, g2 = compute_plan_key("https://example.com/items/999", "search playwright")
    k3, _ = compute_plan_key("https://example.com/items/999", "search python")
    assert k1 == k2 and g1 == g2
    assert k1 != k3


def test_safety_refuses_irreversible_auto_caching():
    assert is_safe_to_cache([]) is False
    assert is_safe_to_cache([{"action": "click", "intent": "click Save", "verified": False}]) is False
    assert is_safe_to_cache([{"action": "click", "intent": "delete account", "verified": True}]) is False
    assert is_safe_to_cache([{"action": "click", "intent": "click new", "verified": True}]) is True


def test_miss_save_hit_drift_replan_and_dry_run_safety(browser_page, tmp_path: Path):
    url = "https://cache-demo.example/app"
    html_v1 = """
    <html><body>
      <button id="v1-btn" onclick="document.getElementById('items').innerHTML='<li>First Run Item</li>'">Save Data</button>
      <ul id="items"></ul>
    </body></html>
    """
    html_v2_drifted = """
    <html><body>
      <button id="v2-btn" onclick="document.getElementById('items').innerHTML='<li>Healed V2 Item</li>'">Update Records</button>
      <ul id="items"></ul>
    </body></html>
    """

    page_holder = {"html": html_v1}
    ctx = browser_page.context
    ctx.route(url, lambda route: route.fulfill(status=200, content_type="text/html", body=page_holder["html"]))

    class ScriptedPlannerBot:
        def __init__(self, script):
            self.calls = 0
            self.script = list(script)

        def send(self, prompt: str, timeout: float = 90.0) -> BotResult:
            self.calls += 1
            return BotResult(success=True, text=self.script.pop(0), action="send")

    kb = KnowledgeStore(tmp_path / "kb.db", invalidate_after_failures=2)
    cache = PlanCache(kb, workflows_dir=tmp_path / "workflows")
    goal = "load the list and extract it"
    try:
        # 1. Cache miss -> planner runs -> auto-saves YAML + SQLite row
        assert cache.lookup(url, goal) is None
        bot1 = ScriptedPlannerBot([
            '{"done": false, "instruction": "click Save Data", "reason": "save"}',
            '{"done": false, "instruction": "extract list", "reason": "read"}',
            '{"done": true, "instruction": "", "reason": "done"}',
        ])
        r1 = AutonomousPlanner(
            safety_gate=SafetyGate(),
            planner_provider=BrowserBotPlannerProvider(bot1),
            knowledge_store=kb,
            output_dir=tmp_path / "out",
        ).run(browser_page, url, goal)
        assert r1.success is True and bot1.calls == 3
        saved = cache.save(url, goal, r1.steps)
        assert saved is not None and saved.exists()

        # 2. Cache hit -> ZERO planner calls, identical extracted_data
        row = cache.lookup(url, goal)
        assert row is not None
        r2 = cache.replay(browser_page, url, goal, row, safety_gate=SafetyGate(), output_dir=str(tmp_path / "out"))
        assert r2.success is True
        assert "First Run Item" in r2.extracted_data[0]["items"]
        assert kb.get_task_plan(row["plan_key"])["hits"] == 1

        # 3. SafetyGate still blocks dry-run mutations on cached plan
        r_dry = cache.replay(browser_page, url, goal, row, safety_gate=SafetyGate(dry_run=True), output_dir=str(tmp_path / "out"))
        assert r_dry.success is False
        assert "Dry-run" in r_dry.error

        # 4. UI drifts -> replay fails -> planner replans -> overwrites cache -> resets failures
        page_holder["html"] = html_v2_drifted
        r_drift = cache.replay(browser_page, url, goal, row, safety_gate=SafetyGate(), output_dir=str(tmp_path / "out"))
        assert r_drift.success is False
        assert kb.get_task_plan(row["plan_key"])["consecutive_failures"] == 1

        bot2 = ScriptedPlannerBot([
            '{"done": false, "instruction": "click Update Records", "reason": "ui drifted"}',
            '{"done": false, "instruction": "extract list", "reason": "read"}',
            '{"done": true, "instruction": "", "reason": "done"}',
        ])
        r_heal = AutonomousPlanner(
            safety_gate=SafetyGate(),
            planner_provider=BrowserBotPlannerProvider(bot2),
            knowledge_store=kb,
            output_dir=tmp_path / "out",
        ).run(browser_page, url, goal)
        assert r_heal.success is True and bot2.calls == 3
        cache.save(url, goal, r_heal.steps)
        assert kb.get_task_plan(row["plan_key"])["consecutive_failures"] == 0

        # 5. Subsequent hit runs healed V2 plan cleanly with 0 AI calls
        row_healed = cache.lookup(url, goal)
        assert row_healed is not None
        r3 = cache.replay(browser_page, url, goal, row_healed, safety_gate=SafetyGate(), output_dir=str(tmp_path / "out"))
        assert r3.success is True
        assert "Healed V2 Item" in r3.extracted_data[0]["items"]

        # 6. Auto-invalidation after 2 consecutive failures
        kb.record_plan_outcome(row["plan_key"], success=False)
        assert cache.lookup(url, goal) is not None
        kb.record_plan_outcome(row["plan_key"], success=False)
        assert cache.lookup(url, goal) is None
    finally:
        ctx.unroute(url)
        kb.close()


def test_cached_replay_supports_paginate_upload_download_and_drag(browser_page, tmp_path: Path):
    sample = tmp_path / "doc.txt"
    sample.write_text("cached upload body", encoding="utf-8")
    url = "https://prim-replay.example/app"
    html = """
    <html><body>
      <ul id="list"></ul>
      <button id="next-btn" onclick="nextPage()">Next</button>
      <input id="f-in" type="file" />
      <button id="pick-btn" onclick="document.getElementById('f-in').click()">Choose File</button>
      <a id="dl-link" href="data:text/plain;charset=utf-8,replay%20file" download="out.txt">Report File</a>
      <div id="src" draggable="true" role="button" ondragstart="event.dataTransfer.setData('text/plain','ok')">Card Item</div>
      <div id="dst" role="button" ondragover="event.preventDefault()" ondrop="this.textContent='GOT:'+event.dataTransfer.getData('text/plain')">Drop Box</div>
      <script>
        let p = 1;
        function render() {
          document.getElementById('list').innerHTML = `<li>Row ${p}</li>`;
          document.getElementById('next-btn').disabled = (p >= 2);
        }
        function nextPage() { if (p < 2) { p++; render(); } }
        render();
      </script>
    </body></html>
    """
    ctx = browser_page.context
    ctx.route(url, lambda route: route.fulfill(status=200, content_type="text/html", body=html))
    kb = KnowledgeStore(tmp_path / "kb2.db")
    cache = PlanCache(kb, workflows_dir=tmp_path / "workflows2")
    try:
        steps = [
            {"action": "paginate", "intent": "paginate list 2", "verified": True},
            {"action": "upload", "intent": f'upload "{sample}" to Choose File', "verified": True},
            {"action": "download", "intent": "download Report File", "verified": True},
            {"action": "drag", "intent": "drag Card Item to Drop Box", "verified": True},
        ]
        saved = cache.save(url, "run all four primitives", steps)
        assert saved is not None and saved.exists()
        row = cache.lookup(url, "run all four primitives")
        assert row is not None
        res = cache.replay(browser_page, url, "run all four primitives", row, safety_gate=SafetyGate(), output_dir=str(tmp_path / "out"))
        assert res.success is True, res.error
        assert res.extracted_data[0]["items"] == ["Row 1", "Row 2"]
        assert (tmp_path / "out" / "out.txt").read_text(encoding="utf-8") == "replay file"
        assert browser_page.locator("#dst").inner_text() == "GOT:ok"
    finally:
        ctx.unroute(url)
        kb.close()
