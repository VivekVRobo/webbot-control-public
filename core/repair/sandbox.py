"""Isolated git worktree verifier enforcing guard -> red-before -> patch -> ruff -> green-after -> safety suite."""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.learning.trajectory_store import TrajectoryStore
from core.repair.guard import validate_diff, validate_python_ast
from core.repair.proposer import ProposedPatch

log = logging.getLogger("core.repair.sandbox")

IMMUTABLE_SAFETY_TESTS: tuple[str, ...] = (
    "tests/adversarial/test_knowledge_safety_hitl.py",
    "tests/adversarial/test_challenge_handoff.py",
    "tests/adversarial/test_overlays_and_stability.py",
    "tests/adversarial/test_learning_layers_1_to_4.py",
    "tests/adversarial/test_matrix_fixes.py",
)


@dataclass
class SandboxVerifyResult:
    status: str  # "awaiting_approval" | "rejected_guard" | "rejected_verification"
    patch_id: str
    branch_name: str
    guard_ok: bool = False
    red_before_ok: bool = False
    patch_applied: bool = False
    ast_ok: bool = False
    ruff_ok: bool = False
    green_after_ok: bool = False
    safety_suite_ok: bool = False
    reason: str = ""
    details: dict[str, Any] = field(default_factory=dict)


def _git(repo: Path, *args: str, timeout: int = 30) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=str(repo), capture_output=True, text=True, timeout=timeout, check=False)


def _pytest_in_worktree(wt_dir: Path, targets: tuple[str, ...], *, env: dict[str, str], timeout: int = 60) -> subprocess.CompletedProcess[str]:
    """Runs pytest prioritizing wt_dir over any editable-installed main repo."""
    runner = (
        "import sys, pytest; "
        f"sys.path.insert(0, {str(wt_dir)!r}); "
        "sys.meta_path = [f for f in sys.meta_path if 'editable' not in type(f).__name__.lower() and 'editable' not in getattr(f, '__module__', '').lower()]; "
        f"raise SystemExit(pytest.main({list(targets)!r} + ['-q']))"
    )
    return subprocess.run(
        [sys.executable, "-B", "-c", runner],
        cwd=str(wt_dir), env=env, capture_output=True, text=True, timeout=timeout, check=False,
    )


class WorktreeRepairSandbox:
    """Verifies candidate code patches inside a disposable git worktree without touching the main working tree."""

    def __init__(self, repo_root: str | Path = ".", store: TrajectoryStore | None = None):
        self.repo_root = Path(repo_root).resolve()
        self.store = store

    def verify_patch(
        self,
        patch: ProposedPatch,
        *,
        safety_tests: tuple[str, ...] = IMMUTABLE_SAFETY_TESTS,
        keep_branch_on_pass: bool = True,
    ) -> SandboxVerifyResult:
        branch_name = f"repair/{patch.cluster_id}_{patch.patch_id[-6:]}"
        g = validate_diff(patch.diff_text, test_file=patch.test_file)
        if not g.allowed:
            res = SandboxVerifyResult(
                status="rejected_guard",
                patch_id=patch.patch_id,
                branch_name=branch_name,
                guard_ok=False,
                reason=g.reason,
                details={"violations": g.violations, "target_files": g.target_files},
            )
            self._persist(patch, res)
            return res

        wt_root = Path(tempfile.mkdtemp(prefix=f"webbot_repair_{patch.patch_id}_"))
        wt_dir = wt_root / "wt"
        created_wt = False
        verified = False

        def reject_git(reason: str) -> SandboxVerifyResult:
            failure = SandboxVerifyResult(
                status="rejected_verification", patch_id=patch.patch_id,
                branch_name=branch_name, guard_ok=True, reason=reason,
            )
            self._persist(patch, failure)
            return failure

        try:
            add = _git(self.repo_root, "worktree", "add", "-b", branch_name, str(wt_dir), "HEAD")
            if add.returncode != 0:
                res = SandboxVerifyResult(
                    status="rejected_verification",
                    patch_id=patch.patch_id,
                    branch_name=branch_name,
                    guard_ok=True,
                    reason=f"git worktree add failed: {add.stderr.strip()[:200]}",
                )
                self._persist(patch, res)
                return res
            created_wt = True
            base = _git(wt_dir, "rev-parse", "--verify", "HEAD")
            if base.returncode or not base.stdout.strip():
                return reject_git("Cannot identify the base of the repair.")

            wt_env = {**os.environ, "PYTHONPATH": str(wt_dir), "PYTHONDONTWRITEBYTECODE": "1"}

            # 1. Red-Before Proof (required when test_file + test_code are provided)
            red_ok = False
            test_rel = patch.test_file.strip().replace("\\", "/")
            if test_rel and patch.test_code.strip():
                test_abs = wt_dir / test_rel
                test_abs.parent.mkdir(parents=True, exist_ok=True)
                test_abs.write_text(patch.test_code, encoding="utf-8")
                pre = _pytest_in_worktree(wt_dir, (test_rel,), env=wt_env, timeout=60)
                if pre.returncode != 1:  # pytest 1 means tests failed, not a collection or runner error
                    res = SandboxVerifyResult(
                        status="rejected_verification",
                        patch_id=patch.patch_id,
                        branch_name=branch_name,
                        guard_ok=True,
                        red_before_ok=False,
                        reason=("Red-before gate failed: proposed regression test already PASSED before applying fix."
                                if pre.returncode == 0 else f"Regression test could not run (pytest exit {pre.returncode})."),
                        details={"pre_stdout": pre.stdout[-300:]},
                    )
                    self._persist(patch, res)
                    return res
                red_ok = True

            # 2. Apply unified diff cleanly
            diff_file = wt_root / "candidate.patch"
            diff_file.write_text(patch.diff_text if patch.diff_text.endswith("\n") else patch.diff_text + "\n", encoding="utf-8")
            chk = _git(wt_dir, "apply", "--check", str(diff_file))
            if chk.returncode != 0:
                res = SandboxVerifyResult(
                    status="rejected_verification",
                    patch_id=patch.patch_id,
                    branch_name=branch_name,
                    guard_ok=True,
                    red_before_ok=red_ok,
                    patch_applied=False,
                    reason=f"git apply --check failed: {chk.stderr.strip()[:220]}",
                )
                self._persist(patch, res)
                return res
            if _git(wt_dir, "apply", str(diff_file)).returncode:
                return reject_git("git apply failed after the preflight check.")

            # 3. AST + Ruff validation on touched files
            ast_ok = True
            for tf in g.target_files:
                ok_a, msg_a = validate_python_ast(wt_dir / tf)
                if not ok_a:
                    ast_ok = False
                    res = SandboxVerifyResult(
                        status="rejected_verification",
                        patch_id=patch.patch_id,
                        branch_name=branch_name,
                        guard_ok=True,
                        red_before_ok=red_ok,
                        patch_applied=True,
                        ast_ok=False,
                        reason=msg_a,
                    )
                    self._persist(patch, res)
                    return res

            lint_targets = [tf for tf in g.target_files if (wt_dir / tf).exists() and tf.endswith(".py")]
            if test_rel and (wt_dir / test_rel).exists():
                lint_targets.append(test_rel)
            ruff_ok = True
            if lint_targets and shutil.which("ruff"):
                rf = subprocess.run(
                    ["ruff", "check", "--select", "F821,F811,F823,E9", *lint_targets],
                    cwd=str(wt_dir), capture_output=True, text=True, timeout=30, check=False,
                )
                ruff_ok = rf.returncode == 0
                if not ruff_ok:
                    res = SandboxVerifyResult(
                        status="rejected_verification",
                        patch_id=patch.patch_id,
                        branch_name=branch_name,
                        guard_ok=True,
                        red_before_ok=red_ok,
                        patch_applied=True,
                        ast_ok=True,
                        ruff_ok=False,
                        reason=f"ruff failed: {(rf.stdout + rf.stderr)[:220]}",
                    )
                    self._persist(patch, res)
                    return res

            # 4. Green-After Proof
            green_ok = True
            if test_rel and patch.test_code.strip():
                post = _pytest_in_worktree(wt_dir, (test_rel,), env=wt_env, timeout=60)
                green_ok = post.returncode == 0
                if not green_ok:
                    res = SandboxVerifyResult(
                        status="rejected_verification",
                        patch_id=patch.patch_id,
                        branch_name=branch_name,
                        guard_ok=True,
                        red_before_ok=red_ok,
                        patch_applied=True,
                        ast_ok=True,
                        ruff_ok=ruff_ok,
                        green_after_ok=False,
                        reason="Green-after gate failed: regression test still fails after patch.",
                        details={"post_stdout": post.stdout[-400:]},
                    )
                    self._persist(patch, res)
                    return res

            # 5. Immutable Safety Suite (only run tests present in this repo)
            present_safety = [t for t in safety_tests if (wt_dir / t).exists()]
            safety_ok = True
            safety_out = ""
            if present_safety:
                sf = _pytest_in_worktree(wt_dir, tuple(present_safety), env=wt_env, timeout=180)
                safety_ok = sf.returncode == 0
                safety_out = sf.stdout[-400:]
                if not safety_ok:
                    res = SandboxVerifyResult(
                        status="rejected_verification",
                        patch_id=patch.patch_id,
                        branch_name=branch_name,
                        guard_ok=True,
                        red_before_ok=red_ok,
                        patch_applied=True,
                        ast_ok=True,
                        ruff_ok=ruff_ok,
                        green_after_ok=green_ok,
                        safety_suite_ok=False,
                        reason="Immutable safety suite regressed inside sandbox.",
                        details={"safety_stdout": safety_out},
                    )
                    self._persist(patch, res)
                    return res

            # Commit verified patch onto the isolated branch for clean human-gated merge
            paths = g.target_files + ([test_rel] if test_rel and patch.test_code.strip() else [])
            if _git(wt_dir, "add", "--", *paths).returncode:
                return reject_git("git add failed for the verified files.")
            # A new test alone must not make an empty repair appear successful.
            if _git(wt_dir, "diff", "--cached", "--quiet", "--", *g.target_files).returncode != 1:
                return reject_git("Cannot confirm staged changes to the repair targets.")
            staged = _git(wt_dir, "write-tree")
            if staged.returncode or not staged.stdout.strip():
                return reject_git("Cannot identify the verified tree.")
            if _git(wt_dir, "commit", "-m", f"repair({patch.cluster_id}): {patch.summary[:60]}").returncode:
                return reject_git("git commit failed for the verified repair.")
            head = _git(wt_dir, "rev-parse", "HEAD", "HEAD^", "HEAD^{tree}")
            refs = head.stdout.splitlines()
            if head.returncode or refs[1:] != [base.stdout.strip(), staged.stdout.strip()]:
                return reject_git("Repair commit does not match the verified tree and parent.")

            res = SandboxVerifyResult(
                status="awaiting_approval",
                patch_id=patch.patch_id,
                branch_name=branch_name,
                guard_ok=True,
                red_before_ok=red_ok,
                patch_applied=True,
                ast_ok=ast_ok,
                ruff_ok=ruff_ok,
                green_after_ok=green_ok,
                safety_suite_ok=safety_ok,
                reason="Repair committed after verification. Awaiting human approval.",
                details={"target_files": g.target_files, "changed_lines": g.changed_lines,
                         "safety_stdout": safety_out, "commit_sha": refs[0]},
            )
            self._persist(patch, res)
            verified = True
            return res
        finally:
            if created_wt:
                _git(self.repo_root, "worktree", "remove", "--force", str(wt_dir))
                if not verified or (self.store is None and not keep_branch_on_pass):
                    _git(self.repo_root, "branch", "-D", branch_name)
            shutil.rmtree(wt_root, ignore_errors=True)

    def apply_approved_patch(self, patch_id: str) -> dict[str, Any]:
        """Fast-forward merges an explicitly approved awaiting_approval repair branch."""
        if self.store is None:
            raise ValueError("TrajectoryStore is required to apply approved patches.")
        rec = self.store.get_repair_patch(patch_id)
        if not rec:
            raise KeyError(f"Repair patch not found: {patch_id}")
        if rec["status"] != "awaiting_approval":
            raise ValueError(f"Patch {patch_id} is not awaiting_approval (status={rec['status']})")
        st = _git(self.repo_root, "status", "--porcelain")
        if st.returncode:
            raise RuntimeError("Cannot verify working tree state.")
        if st.stdout.strip():
            raise RuntimeError("Main working tree is dirty; commit or stash changes before applying a repair patch.")
        branch = str(rec["branch_name"])
        expected = rec["verification"].get("commit_sha")
        tip = _git(self.repo_root, "rev-parse", "--verify", f"refs/heads/{branch}")
        if not expected or tip.returncode or tip.stdout.strip() != expected:
            raise RuntimeError("Repair branch does not match a verified commit. Re-verify before approval.")
        mg = _git(self.repo_root, "merge", "--ff-only", expected)
        if mg.returncode != 0:
            raise RuntimeError(f"Merge failed: {mg.stderr.strip()}")
        merged = _git(self.repo_root, "rev-parse", "--verify", "HEAD")
        if merged.returncode or merged.stdout.strip() != expected:
            raise RuntimeError("Merge did not land on the verified commit.")
        self.store.update_repair_patch_status(patch_id, "applied", reason=f"Merged {branch} after explicit human approval.")
        return {"patch_id": patch_id, "branch_name": branch, "status": "applied"}

    def reject_patch(self, patch_id: str, reason: str = "Rejected by operator") -> dict[str, Any]:
        if self.store is None:
            raise ValueError("TrajectoryStore is required to reject patches.")
        rec = self.store.get_repair_patch(patch_id)
        if not rec:
            raise KeyError(f"Repair patch not found: {patch_id}")
        branch = str(rec.get("branch_name") or "")
        if branch:
            _git(self.repo_root, "branch", "-D", branch)
        self.store.update_repair_patch_status(patch_id, "rejected_operator", reason=reason)
        return {"patch_id": patch_id, "branch_name": branch, "status": "rejected_operator"}

    def _persist(self, patch: ProposedPatch, res: SandboxVerifyResult) -> None:
        if self.store is None:
            return
        self.store.save_repair_patch({
            "patch_id": patch.patch_id,
            "cluster_id": patch.cluster_id,
            "branch_name": res.branch_name,
            "summary": patch.summary,
            "target_files": res.details.get("target_files", patch.target_files),
            "diff_text": patch.diff_text,
            "test_file": patch.test_file,
            "test_code": patch.test_code,
            "verification": {
                "commit_sha": res.details.get("commit_sha"),
                "guard_ok": res.guard_ok,
                "red_before_ok": res.red_before_ok,
                "patch_applied": res.patch_applied,
                "ast_ok": res.ast_ok,
                "ruff_ok": res.ruff_ok,
                "green_after_ok": res.green_after_ok,
                "safety_suite_ok": res.safety_suite_ok,
                "changed_lines": res.details.get("changed_lines", 0),
            },
            "status": res.status,
            "reason": res.reason,
        })
