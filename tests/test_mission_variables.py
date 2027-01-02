"""Each sequential job resolves its own inputs against the same defaults."""
from __future__ import annotations

import pytest

from core.engine.mission_runner import MissionRunner
from core.engine.workflow_compiler import WorkflowCompiler
from core.runtime.context import ExecutionContext
from core.runtime.contracts import StepResult, StepState


@pytest.fixture
def runner(tmp_path):
    instance = MissionRunner(db_path=str(tmp_path / "mission.db"))
    try:
        yield instance
    finally:
        instance.close()


def test_batch_omitted_keys_use_template_defaults(runner, fresh_page):
    workflow = WorkflowCompiler.from_dict({
        "variables": {"query": "default"},
        "steps": [{
            "id": "read",
            "navigate": "data:text/html,<h1>Query: {query}</h1>",
            "extract": {"type": "text", "selector": "h1"},
        }],
    })
    mission = runner.create_mission("demo", workflow, inputs=[
        {"query": "first"}, {}, {"query": ""}, {},
    ])
    result = runner.run_mission(mission, ExecutionContext(page=fresh_page))
    assert result["status"] == "completed"
    assert [job["artifacts"][0]["preview"] for job in result["results"]] == [
        "Query: first", "Query: default", "Query:", "Query: default",
    ]


def test_context_overrides_survive_job_failure(runner, monkeypatch):
    workflow = WorkflowCompiler.from_dict({
        "variables": {"query": "template"},
        "steps": [{"id": "read", "action": "wait"}],
    })
    mission = runner.create_mission("demo", workflow, inputs=[{"query": "row", "extra": "one"}, {}])
    overrides = {"query": "context"}
    ctx = ExecutionContext(variables=overrides)
    seen = []

    def execute(step, context):
        seen.append(context.variables.copy())
        if len(seen) == 2:
            raise RuntimeError("interrupted")
        return StepResult(state=StepState.SUCCEEDED)

    monkeypatch.setattr(runner.executor, "execute", execute)
    with pytest.raises(RuntimeError, match="interrupted"):
        runner.run_mission(mission, ctx)
    assert seen == [{"query": "row", "extra": "one"}, {"query": "context"}]
    assert ctx.variables is overrides
    assert overrides == {"query": "context"}
    assert workflow.variables == {"query": "template"}
