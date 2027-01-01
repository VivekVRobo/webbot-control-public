"""A repair awaiting review must refer to a real, verified commit."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from core.learning.trajectory_store import TrajectoryStore
from core.repair import sandbox
from core.repair.proposer import ProposedPatch


@pytest.fixture
def repair(tmp_path):
    repo = tmp_path / "repo"
    (repo / "apps").mkdir(parents=True)
    (repo / "apps" / "sample.py").write_text("value = 1\n", encoding="utf-8")
    for args in (["init"], ["config", "user.name", "Fixture"], ["config", "user.email", "test@example.org"],
                 ["add", "."], ["commit", "-m", "initial"]):
        subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)
    store = TrajectoryStore(tmp_path / "repairs.db")
    patch = ProposedPatch("p_one", "sample", "change value",
                          "--- a/apps/sample.py\n+++ b/apps/sample.py\n@@ -1 +1 @@\n-value = 1\n+value = 2\n")
    try:
        yield sandbox.WorktreeRepairSandbox(repo, store), patch
    finally:
        store.close()


@pytest.mark.parametrize("operation", ["apply", "add", "commit", "noop_commit"])
def test_failed_or_empty_git_step_never_becomes_reviewable(repair, monkeypatch, operation):
    worker, patch = repair
    git = sandbox._git

    def simulate(repo: Path, *args: str, **kwargs):
        if operation == "noop_commit" and args[0] == "commit":
            return subprocess.CompletedProcess(args, 0, "", "")
        if args[0] == operation and "--check" not in args:
            return subprocess.CompletedProcess(args, 1, "", "simulated failure")
        return git(repo, *args, **kwargs)

    monkeypatch.setattr(sandbox, "_git", simulate)
    result = worker.verify_patch(patch, safety_tests=())
    assert result.status == "rejected_verification"
    assert worker.store.get_repair_patch(patch.patch_id)["status"] == result.status
    assert git(worker.repo_root, "show-ref", "--verify", "--quiet", f"refs/heads/{result.branch_name}").returncode == 1
    assert not git(worker.repo_root, "status", "--porcelain").stdout


def test_moved_repair_branch_cannot_be_approved(repair):
    worker, patch = repair
    result = worker.verify_patch(patch, safety_tests=())
    assert result.status == "awaiting_approval"
    git = sandbox._git
    assert git(worker.repo_root, "branch", "-f", result.branch_name, "HEAD").returncode == 0
    with pytest.raises(RuntimeError, match="verified commit"):
        worker.apply_approved_patch(patch.patch_id)
    assert worker.store.get_repair_patch(patch.patch_id)["status"] != "applied"
