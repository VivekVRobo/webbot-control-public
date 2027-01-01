"""Regression tests for modular CLI shim, UX fixes, and adapter status matrix generator."""
from __future__ import annotations

import argparse
import importlib.util
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import bot
from apps.knowledge.wikipedia.adapter import WikipediaBot
from cli.commands import autonomous, workflows
from core.runtime.contracts import Action, Artifact, Mission, StepDefinition, StepState, WorkflowDefinition


def test_bot_shim_exports_and_all_subcommands_parse():
    assert callable(bot.build_parser)
    assert callable(bot.main)
    assert callable(bot.extract_code_blocks)
    parser = bot.build_parser()
    assert parser.parse_args(["list"]).command == "list"
    assert parser.parse_args(["doctor", "--system"]).system is True
    assert parser.parse_args(["do", "https://example.com", "extract text", "--dry-run"]).dry_run is True
    assert parser.parse_args(["workflow", "wikipedia_search", "--var", "query=test"]).name == "wikipedia_search"
    assert parser.parse_args(["desktop", "list"]).desktop_command == "list"
    assert parser.parse_args(["learn", "status"]).learn_command == "status"
    assert parser.parse_args(["repair", "scan"]).repair_command == "scan"
    assert parser.parse_args(["mcp"]).command == "mcp"


def test_wikipedia_disambiguation_returns_intro_and_deduped_bullets(monkeypatch):
    monkeypatch.setattr("apps.knowledge.wikipedia.adapter.time.sleep", lambda _s: None)
    wiki = WikipediaBot(headless=True)
    wiki._is_started = True
    fake_page = MagicMock()
    fake_page.url = "https://en.wikipedia.org/wiki/Python"
    h1 = MagicMock()
    h1.count.return_value = 1
    h1.inner_text.return_value = "Python"
    p_intro = MagicMock()
    p_intro.inner_text.return_value = "Python may refer to:"
    paras_loc = MagicMock()
    paras_loc.all.return_value = [p_intro]
    fake_page.locator.side_effect = lambda sel: SimpleNamespace(first=h1) if "firstHeading" in sel else paras_loc
    fake_page.evaluate.return_value = [
        "Pythonidae, a family of snakes",
        "Python (genus), a genus of snakes",
        "Monty Python, a comedy group",
    ]
    wiki.page = fake_page

    res = wiki._search_article("Python")
    assert res.success is True
    assert res.data["disambiguation"] is True
    assert "Python may refer to:" in res.text
    assert "- Pythonidae, a family of snakes" in res.text
    assert "- Monty Python, a comedy group" in res.text


def test_wikipedia_article_returns_lead_paragraphs(monkeypatch):
    monkeypatch.setattr("apps.knowledge.wikipedia.adapter.time.sleep", lambda _s: None)
    wiki = WikipediaBot(headless=True)
    wiki._is_started = True
    fake_page = MagicMock()
    fake_page.url = "https://en.wikipedia.org/wiki/Python_(programming_language)"
    h1 = MagicMock()
    h1.count.return_value = 1
    h1.inner_text.return_value = "Python (programming language)"
    p1 = MagicMock()
    p1.inner_text.return_value = "Python is a high-level, general-purpose programming language."
    paras_loc = MagicMock()
    paras_loc.all.return_value = [p1]
    fake_page.locator.side_effect = lambda sel: SimpleNamespace(first=h1) if "firstHeading" in sel else paras_loc
    wiki.page = fake_page

    res = wiki._search_article("Python programming language")
    assert res.success is True
    assert res.data["disambiguation"] is False
    assert "general-purpose programming language" in res.text


def test_cmd_workflow_prints_inline_artifact_preview(capsys, monkeypatch):
    fake_wf = WorkflowDefinition(
        workflow_id="wf_1",
        name="demo_wf",
        app_id="unregistered_demo_app",
        variables={"topic": "private-default"},
        steps=[StepDefinition(step_id="s1", action=Action(type="navigate", target="https://example.com"))],
    )
    fake_mission = Mission(mission_id="m_1", name="demo_wf", workflow=fake_wf, inputs=[{}])
    fake_browser = MagicMock()
    fake_browser.start.return_value = MagicMock()
    fake_runner = MagicMock()
    fake_runner.create_mission.return_value = fake_mission
    fake_runner.run_mission.return_value = {
        "status": "completed",
        "completed": 1,
        "total_jobs": 1,
        "results": [
            {
                "artifacts": [
                    {"id": "a1", "type": "text", "path": "(inline)", "preview": "Playwright overview text"},
                ]
            }
        ],
    }

    monkeypatch.setattr("core.engine.workflow_compiler.WorkflowCompiler.discover_workflows", lambda: {"demo_wf": "x.yaml"})
    monkeypatch.setattr("core.engine.workflow_compiler.WorkflowCompiler.from_yaml", lambda _p: fake_wf)
    monkeypatch.setattr("core.browser.UniversalBrowser", lambda **_kw: fake_browser)
    monkeypatch.setattr("core.engine.mission_runner.MissionRunner", lambda: fake_runner)

    args = argparse.Namespace(
        name="demo_wf", var=["query=first", "query=private=a=b", "optional="],
        browser="chrome", isolated=False, profile=None, account="default", headless=True, output="./output",
    )
    rc = workflows.cmd_workflow(args)
    out = capsys.readouterr().out
    assert rc == 0
    assert fake_runner.create_mission.call_args.kwargs["inputs"] == [{"query": "private=a=b", "optional": ""}]
    assert fake_runner.run_mission.call_args.args[1].variables["topic"] == "private-default"
    assert "private" not in out
    assert "Playwright overview text" in out
    assert "(inline)" not in out


def test_cmd_do_dry_run_skips_auto_cache_save(capsys, monkeypatch, tmp_path: Path):
    save_calls: list[dict] = []

    class FakeCache:
        def __init__(self, _kb):
            pass

        def lookup(self, _u, _g):
            return None

        def save(self, *args, **kwargs):
            save_calls.append({"args": args, "kwargs": kwargs})
            return tmp_path / "should_not_exist.yaml"

    class FakePlanner:
        def __init__(self, **_kw):
            pass

        def run(self, _pg, url, _goal):
            return SimpleNamespace(
                success=True,
                status="completed",
                final_url=url,
                steps=[{"step": 1, "action": "search", "verified": True}],
                extracted_data=[],
                error="",
            )

    monkeypatch.setattr("core.browser.UniversalBrowser", lambda **_kw: MagicMock(start=MagicMock(return_value=MagicMock())))
    monkeypatch.setattr("core.locators.knowledge_store.KnowledgeStore", lambda: MagicMock())
    monkeypatch.setattr("core.autonomous.plan_cache.PlanCache", FakeCache)
    monkeypatch.setattr("core.autonomous.planner.AutonomousPlanner", FakePlanner)

    args = argparse.Namespace(
        url="https://en.wikipedia.org",
        goal="search Python",
        dry_run=True,
        no_cache=False,
        replan=False,
        no_learning=True,
        yes=False,
        output=str(tmp_path),
        allow_domain=[],
        browser="chrome",
        headless=True,
        isolated=False,
        profile=None,
        account="default",
        planner="none",
        provider="none",
        planner_account=None,
        save_workflow=None,
    )
    rc = autonomous.cmd_do(args)
    out = capsys.readouterr().out
    assert rc == 0
    assert '"plan_saved_to": null' in out
    assert save_calls == []


def test_mission_runner_includes_inline_preview(tmp_path: Path):
    from core.engine.mission_runner import MissionRunner
    from core.engine.step_executor import StepResult
    from core.runtime.context import ExecutionContext

    runner = MissionRunner(db_path=str(tmp_path / "mr.db"))
    try:
        wf = WorkflowDefinition(
            workflow_id="wf_p",
            name="preview_wf",
            app_id="wikipedia",
            steps=[StepDefinition(step_id="s1", action=Action(type="scrape", target="p"))],
        )
        mission = runner.create_mission("preview_wf", wf, inputs=[{}])
        runner.executor.execute = lambda _step, _ctx: StepResult(
            state=StepState.SUCCEEDED,
            artifact=Artifact(
                artifact_id="art1",
                mission_id=mission.mission_id,
                workflow_id="wf_p",
                step_id="s1",
                attempt_id="att1",
                source_app="wikipedia",
                source_url="https://en.wikipedia.org/wiki/Playwright",
                type="text",
                content="Hello   world\nfrom  preview",
            ),
        )
        res = runner.run_mission(mission, ExecutionContext(app_id="wikipedia"))
        assert res["status"] == "completed"
        art = res["results"][0]["artifacts"][0]
        assert art["path"] == "(inline)"
        assert art["preview"] == "Hello world from preview"
    finally:
        runner.close()


def test_generate_adapter_status_contains_all_131_apps():
    script_path = Path(__file__).resolve().parent.parent / "scripts" / "generate_adapter_status.py"
    spec = importlib.util.spec_from_file_location("generate_adapter_status", script_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    md = mod.build_status_markdown(
        canary_report={"results": [{"app_id": "wikipedia", "status": "ok", "latency_ms": 999.0}]},
        verified_date="2026-12-29",
        verified_env="ubuntu-latest",
    )
    assert "**Total registered adapters:** 131" in md
    assert "| `wikipedia` |" in md and "`ok` (999.0 ms)" in md
    assert "`not checked in this run`" in next(line for line in md.splitlines() if line.startswith("| `stripe` |"))
