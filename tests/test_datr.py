"""Quick integration test for DATR runtime."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.durability.recovery import RecoveryEngine
from core.engine.action_chain import ActionChain
from core.engine.workflow_compiler import WorkflowCompiler
from core.policy.rate_limiter import SERVICE_POLICIES
from core.runtime.capabilities import APP_CAPABILITIES
from core.runtime.context import ExecutionContext
from core.runtime.contracts import Action, Mission, StepDefinition, StepState, new_mission_id
from core.state.events import EventTypes, create_event
from core.state.sqlite_store import SQLiteStateStore


def test_datr_integration(tmp_path: Path) -> None:
    """Verify DATR contracts, state store, recovery engine, registries, and workflow compiler."""
    db_path = tmp_path / "datr_test.db"

    # 1. ActionChain
    chain = (
        ActionChain("wikipedia")
        .navigate("https://en.wikipedia.org")
        .type("#searchInput", "Quantum Computing")
        .click("#searchButton")
        .wait("navigation")
        .scrape("#firstHeading")
    )
    wf = chain.compile()
    assert len(wf.steps) == 5
    assert len(wf.edges) == 4

    # 2. SQLite StateStore
    store = SQLiteStateStore(str(db_path))
    try:
        mission = Mission(
            mission_id=new_mission_id(),
            name="test_search",
            workflow=wf,
            inputs=[{"query": "Quantum"}, {"query": "Relativity"}],
        )
        store.create_mission(mission)
        store.create_job(mission.mission_id, mission.inputs[0], 0)
        store.create_job(mission.mission_id, mission.inputs[1], 1)

        # 3. Job claiming
        job = store.claim_job("test_worker")
        assert job is not None
        assert job.index == 0

        # 4. Checkpointing
        store.checkpoint(job.job_id, "nav_001", StepState.RUNNING, {})
        store.checkpoint(job.job_id, "nav_001", StepState.SUCCEEDED, {"url": "https://en.wikipedia.org"})
        cp = store.get_checkpoint(job.job_id)
        assert cp is not None
        assert cp["step_id"] == "nav_001"
        assert cp["state"] == StepState.SUCCEEDED.value

        # 5. Events
        evt = create_event(mission.mission_id, wf.workflow_id, EventTypes.MISSION_CREATED, payload={"test": True})
        store.emit_event(evt)
        events = store.get_events(mission.mission_id)
        assert len(events) >= 1

        # 6. Mission summary
        summary = store.get_mission_summary(mission.mission_id)
        assert summary["pending"] == 1
        assert summary["running"] == 1
    finally:
        store.close()

    # 7. Recovery engine
    recovery = RecoveryEngine()
    step = StepDefinition(step_id="test", action=Action(type="click", target="btn"))
    ctx = ExecutionContext(attempt_count=0)
    d1 = recovery.decide("Timeout error", step, ctx)
    d2 = recovery.decide("401 unauthorized", step, ctx)
    assert d1 is not None
    assert d2 is not None

    # 8. Rate limiter & Capabilities
    assert len(SERVICE_POLICIES) > 0
    assert "chatgpt" in APP_CAPABILITIES
    caps = APP_CAPABILITIES["chatgpt"]
    assert caps.streaming is True
    assert caps.batchable is True

    # 9. Workflow compiler
    templates = WorkflowCompiler.discover_workflows()
    assert len(templates) > 0


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as td:
        test_datr_integration(Path(td))
    print("ALL TESTS PASSED")
