"""Phase 0 tests: package imports, ProfileLock, secret redaction, TraceRecorder, and DB recovery."""
from __future__ import annotations

import json
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from core.auth.profile_lock import ProfileLock
from core.diagnostics.trace import StepTrace, TraceRecorder
from core.engine.action_chain import ActionChain
from core.runtime.contracts import Mission, StepState, new_mission_id
from core.security.redactor import redact_data, redact_html, redact_text
from core.state.sqlite_store import SQLiteStateStore


def test_chatgpt_package_imports_without_sys_path_hack():
    import chatgpt.engine.controller
    import chatgpt.engine.jobs
    import chatgpt.engine.state  # noqa: F401


def test_profile_lock_blocks_second_holder(tmp_path: Path):
    lock1 = ProfileLock(tmp_path / "prof", timeout_seconds=0.5).acquire()
    try:
        assert lock1.is_held is True
        owner = ProfileLock.read_owner(tmp_path / "prof")
        assert owner and owner["pid"] > 0

        # Cross-process contention check
        probe = subprocess.run(
            [
                sys.executable,
                "-c",
                (
                    "import sys\n"
                    "from core.auth.profile_lock import ProfileLock, ProfileLockError\n"
                    f"l = ProfileLock(r'{tmp_path / 'prof'}', timeout_seconds=0.2)\n"
                    "try:\n"
                    "    l.acquire()\n"
                    "    sys.exit(1)\n"
                    "except ProfileLockError:\n"
                    "    sys.exit(0)\n"
                ),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert probe.returncode == 0, f"Expected lock contention failure: {probe.stdout} {probe.stderr}"
    finally:
        lock1.release()

    assert ProfileLock.is_locked(tmp_path / "prof") is False


def test_redactor_strips_secrets_and_password_values():
    raw = "Authorization: Bearer abcdef1234567890 token=supersecret123 sk-1234567890abcdefghijklmnop"
    cleaned = redact_text(raw)
    assert "abcdef1234567890" not in cleaned
    assert "supersecret123" not in cleaned
    assert "sk-1234567890" not in cleaned

    html = '<form><input type="password" name="pw" value="hunter2"/></form>'
    red_html = redact_html(html)
    assert "hunter2" not in red_html
    assert "[REDACTED]" in red_html

    nested = {"user": "alice", "api_key": "secret", "nested": [{"otp": "999888", "note": "ok"}]}
    red_nested = redact_data(nested)
    assert red_nested["user"] == "alice"
    assert red_nested["api_key"] == "[REDACTED]"
    assert red_nested["nested"][0]["otp"] == "[REDACTED]"


def test_trace_recorder_redacts_and_summarizes_kpis(tmp_path: Path):
    tr = TraceRecorder(tmp_path / "steps.jsonl")
    tr.record(StepTrace(domain="example.com", resolution_tier="tier1_aria", duration_ms=100.0, verified=True))
    tr.record(StepTrace(domain="example.com", resolution_tier="tier2_intent", duration_ms=300.0, verified=False, error_code="VERIFY_FAIL", error="token=mysecret99"))
    rows = tr.read_recent()
    assert len(rows) == 2
    assert "mysecret99" not in json.dumps(rows)
    kpis = tr.summarize_kpis()
    assert kpis["total_steps"] == 2
    assert kpis["verified_success_rate"] == 0.5
    assert kpis["median_duration_ms"] == 200.0
    assert kpis["error_codes"] == {"VERIFY_FAIL": 1}


def test_sqlite_store_persists_workflow_dag_scopes_claims_and_recovers_leases(tmp_path: Path):
    store = SQLiteStateStore(str(tmp_path / "state.db"))
    try:
        wf1 = ActionChain("example").navigate("https://example.com").click("Submit").compile()
        wf2 = ActionChain("other").navigate("https://other.example").compile()
        m1 = Mission(mission_id=new_mission_id(), name="m1", workflow=wf1, inputs=[{"x": 1}])
        m2 = Mission(mission_id=new_mission_id(), name="m2", workflow=wf2, inputs=[{"y": 2}])
        store.create_mission(m1)
        j1 = store.create_job(m1.mission_id, {"x": 1}, 0)
        store.create_mission(m2)
        j2 = store.create_job(m2.mission_id, {"y": 2}, 0)

        # Full workflow DAG round-trip
        loaded = store.load_mission_object(m1.mission_id)
        assert loaded is not None
        assert len(loaded.workflow.steps) == 2
        assert len(loaded.workflow.edges) == 1

        # Scoped claim_job only claims from requested mission
        claimed_m2 = store.claim_job("w2", mission_id=m2.mission_id)
        assert claimed_m2 is not None and claimed_m2.job_id == j2

        # Checkpoint redacts secrets
        store.checkpoint(j2, "nav_001", StepState.RUNNING, {"password": "pw123"})
        cp = store.get_checkpoint(j2)
        assert cp is not None and cp["data"]["password"] == "[REDACTED]"

        # Expired lease reclamation + interrupted mission reconciliation
        store.update_mission_status(m2.mission_id, "running")
        past = (datetime.now(UTC) - timedelta(minutes=10)).isoformat()
        store._conn.execute("UPDATE jobs SET lease_until = ? WHERE job_id = ?", (past, j2))
        store._conn.commit()
        stats = store.reconcile_interrupted_missions(max_age_seconds=0)
        assert stats["recovered_jobs"] == 1
        assert stats["interrupted_missions"] == 1
        assert store.get_job(j2).status == "pending"
        assert store.get_mission(m2.mission_id)["status"] == "interrupted"
        assert store.get_job(j1).status == "pending"
    finally:
        store.close()
