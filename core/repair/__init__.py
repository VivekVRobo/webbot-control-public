"""Branch-gated Code Self-Repair Workbench (Loop 2) — strict guard, triage, redacted bundles, worktree red->green verifier."""
from core.repair.bundle import build_repair_bundle
from core.repair.guard import (
    ALLOWED_REPAIR_PREFIXES,
    IMMUTABLE_PATH_PREFIXES,
    GuardResult,
    validate_diff,
    validate_python_ast,
)
from core.repair.proposer import BrowserTabPatchProposer, FileImportPatchProposer, PatchProposer, ProposedPatch
from core.repair.sandbox import IMMUTABLE_SAFETY_TESTS, SandboxVerifyResult, WorktreeRepairSandbox
from core.repair.triage import triage_failures

__all__ = [
    "ALLOWED_REPAIR_PREFIXES",
    "IMMUTABLE_PATH_PREFIXES",
    "IMMUTABLE_SAFETY_TESTS",
    "BrowserTabPatchProposer",
    "FileImportPatchProposer",
    "GuardResult",
    "PatchProposer",
    "ProposedPatch",
    "SandboxVerifyResult",
    "WorktreeRepairSandbox",
    "build_repair_bundle",
    "triage_failures",
    "validate_diff",
    "validate_python_ast",
]
