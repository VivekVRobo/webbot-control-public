"""Tests for deterministic-first task-plan parameterization and template replay with new inputs."""
from __future__ import annotations

from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

from core.autonomous.parameterizer import match_template, parameterize_deterministic, parameterize_with_planner
from core.autonomous.plan_cache import PlanCache
from core.autonomous.planner import AutonomousPlanner
from core.autonomous.providers import BrowserBotPlannerProvider
from core.base_bot import BotResult
from core.locators.knowledge_store import KnowledgeStore
from core.policy.safety_gate import SafetyGate


@pytest.fixture(scope="module")
def browser_page():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        yield page
        browser.close()


def test_deterministic_parameterizer_and_matching():
    goal = "Search for Playwright software and extract text"
    steps = [
        {"action": "search", "intent": "search Playwright software", "payload": "Playwright software", "selector": "#searchInput", "verified": True},
        {"action": "extract", "intent": "extract text", "verified": True},
    ]
    res = parameterize_deterministic(goal, steps)
    assert res is not None
    assert res.slot_names == ["query_0"]
    assert res.step_templates[0]["payload"] == "{query_0}"

    bound = match_template("Search for Selenium WebDriver and extract text", res.template_regex, res.slot_names)
    assert bound == {"query_0": "Selenium WebDriver"}
    assert match_template("Unrelated goal completely", res.template_regex, res.slot_names) is None


def test_planner_parameterization_fallback_normalizes_smart_quotes():
    class FakeBot:
        def send(self, prompt: str, timeout: float = 60.0) -> BotResult:
            return BotResult(success=True, text='{“goal_template”: “lookup {item_0} details”, “params”: {“item_0”: “Acme”}}')

    res = parameterize_with_planner("lookup Acme details", [{"action": "click", "intent": "open", "payload": "Acme"}], FakeBot())
    assert res is not None
    assert res.slot_names == ["item_0"]
    assert res.step_templates[0]["payload"] == "{item_0}"


def test_parameterized_cache_replay_with_brand_new_value_zero_ai_calls(browser_page, tmp_path: Path):
    url = "https://param-demo.example/search"
    html = """
    <html><body>
      <label for="q">Search Box</label>
      <input id="q" type="text" onkeydown="if(event.key==='Enter'){document.getElementById('out').textContent='RESULTS:' + this.value;}" />
      <div id="out">Idle</div>
    </body></html>
    """
    ctx = browser_page.context
    ctx.route(url, lambda route: route.fulfill(status=200, content_type="text/html", body=html))

    class ScriptedBot:
        def __init__(self):
            self.replies = [
                '{"done": false, "instruction": "search Playwright", "reason": "search"}',
                '{"done": false, "instruction": "extract text", "reason": "read"}',
                '{"done": true, "instruction": "", "reason": "done"}',
            ]
        def send(self, prompt: str, timeout: float = 90.0) -> BotResult:
            return BotResult(success=True, text=self.replies.pop(0))

    kb = KnowledgeStore(tmp_path / "kb.db")
    cache = PlanCache(kb, workflows_dir=tmp_path / "wf")
    try:
        r1 = AutonomousPlanner(
            safety_gate=SafetyGate(),
            planner_provider=BrowserBotPlannerProvider(ScriptedBot()),
            knowledge_store=kb,
            output_dir=tmp_path / "out",
        ).run(browser_page, url, "search for Playwright and extract text")
        assert r1.success is True
        saved = cache.save(url, "search for Playwright and extract text", r1.steps)
        assert saved is not None

        # Brand new query value hits parameterized template with 0 AI calls!
        row = cache.lookup(url, "search for Selenium and extract text")
        assert row is not None
        assert row["_bound_vars"] == {"query_0": "Selenium"}
        r2 = cache.replay(browser_page, url, "search for Selenium and extract text", row, safety_gate=SafetyGate(), output_dir=str(tmp_path / "out"))
        assert r2.success is True
        assert "RESULTS:Selenium" in r2.extracted_data[0]["text"]
    finally:
        ctx.unroute(url)
        kb.close()
