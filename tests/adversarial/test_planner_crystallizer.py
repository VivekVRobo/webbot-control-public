"""Phase 3 tests: bounded AutonomousPlanner, SafetyGate enforcement, and YAML WorkflowCrystallizer."""
from __future__ import annotations

from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

from core.autonomous.crystallizer import WorkflowCrystallizer
from core.autonomous.planner import AutonomousPlanner
from core.engine.workflow_compiler import WorkflowCompiler
from core.locators.knowledge_store import KnowledgeStore
from core.policy.safety_gate import SafetyGate


@pytest.fixture(scope="module")
def browser_page():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        yield page
        browser.close()


def test_planner_multi_step_and_crystallizer_yaml(browser_page, tmp_path: Path):
    html = """
    <html>
      <body>
        <label for="q">Topic</label>
        <input id="q" type="text" />
        <button id="go" onclick="document.getElementById('out').textContent = 'Result: ' + document.getElementById('q').value;">Run</button>
        <div id="out"></div>
      </body>
    </html>
    """
    browser_page.set_content(html)
    kb = KnowledgeStore(tmp_path / "kb.db")
    try:
        planner = AutonomousPlanner(safety_gate=SafetyGate(), knowledge_store=kb)
        result = planner.run(browser_page, "", "fill Topic with Quantum; then click Run")
        assert result.success is True
        assert result.status == "completed"
        assert len(result.steps) == 2
        assert browser_page.locator("#out").inner_text() == "Result: Quantum"

        # Crystallize verified trace into reusable YAML compatible with WorkflowCompiler
        yaml_path = WorkflowCrystallizer.save_yaml(
            name="demo_topic_lookup",
            start_url="https://example.com/search",
            steps=result.steps,
            output_dir=tmp_path / "workflows",
        )
        assert yaml_path.exists()
        compiled = WorkflowCompiler.from_yaml(str(yaml_path))
        assert len(compiled.steps) == 3  # nav_start + 2 verified steps
        assert compiled.steps[1].action.params.get("text") == "Quantum"
        assert len(kb.list_bindings()) >= 2
    finally:
        kb.close()


def test_planner_stops_on_irreversible_action_without_confirmation(browser_page):
    html = '<html><body><button onclick="window.__deleted=true">Delete Account</button></body></html>'
    browser_page.set_content(html)
    browser_page.evaluate("() => window.__deleted = false")

    planner = AutonomousPlanner(safety_gate=SafetyGate(confirm_irreversible=True))
    res = planner.run(browser_page, "", "click Delete Account")
    assert res.success is False
    assert res.status == "paused_confirm"
    assert browser_page.evaluate("() => window.__deleted") is False
