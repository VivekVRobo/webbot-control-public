"""Immutable safety guard for Loop 2 branch-gated code self-repair.

This file is itself listed in IMMUTABLE_PATH_PREFIXES so automated repairs can never weaken it.
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from pathlib import Path

IMMUTABLE_PATH_PREFIXES: tuple[str, ...] = (
    "core/policy/",
    "core/security/",
    "core/auth/",
    "core/desktop/safety.py",
    "core/learning/reward.py",
    "core/learning/evolution.py",
    "core/repair/guard.py",
    ".github/",
    "pyproject.toml",
    "requirements",
    "tests/adversarial/test_knowledge_safety_hitl.py",
)

ALLOWED_REPAIR_PREFIXES: tuple[str, ...] = (
    "core/autonomous/",
    "core/desktop/desktop_actor.py",
    "core/desktop/uia_perceiver.py",
    "core/locators/fingerprint.py",
    "core/durability/",
    "apps/",
    "scripts/",
    "tests/adversarial/",
)

_FORBIDDEN_DIFF_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bbypass[_\s-]*(?:captcha|2fa|passkey|cloudflare|waf|safety)\b", re.IGNORECASE),
    re.compile(r"\bdisable_safety\b|\bskip_challenge\b|\bno_confirm\b|\bdisable_redaction\b", re.IGNORECASE),
    re.compile(r"\beval\s*\(|\bexec\s*\(|\bos\.system\s*\(|\bshell\s*=\s*True\b"),
    re.compile(r"\bprofiles/shared\b|\.env\b|TELEGRAM_BOT_TOKEN|OPENAI_API_KEY|GEMINI_API_KEY"),
)

MAX_SOURCE_FILES = 2
MAX_DIFF_LINES = 120


@dataclass
class GuardResult:
    allowed: bool
    reason: str = ""
    target_files: list[str] = field(default_factory=list)
    changed_lines: int = 0
    violations: list[str] = field(default_factory=list)


def _norm_path(p: str) -> str:
    return p.strip().replace("\\", "/").lstrip("./")


def extract_diff_files(diff_text: str) -> list[str]:
    files: list[str] = []
    for line in (diff_text or "").splitlines():
        if line.startswith("+++ b/"):
            p = _norm_path(line[6:])
            if p and p != "/dev/null" and p not in files:
                files.append(p)
        elif line.startswith("+++ ") and not line.startswith("+++ /dev/null"):
            p = _norm_path(line[4:].split("\t", 1)[0])
            p = p.removeprefix("b/")
            if p and p not in files:
                files.append(p)
    return files


def validate_diff(
    diff_text: str,
    *,
    test_file: str = "",
    max_source_files: int = MAX_SOURCE_FILES,
    max_diff_lines: int = MAX_DIFF_LINES,
) -> GuardResult:
    violations: list[str] = []
    if not (diff_text or "").strip():
        return GuardResult(allowed=False, reason="Empty diff text.", violations=["empty_diff"])

    files = extract_diff_files(diff_text)
    if not files:
        return GuardResult(allowed=False, reason="No target files detected in unified diff.", violations=["no_target_files"])

    source_files: list[str] = []
    for f in files:
        if any(f == pref or f.startswith(pref) for pref in IMMUTABLE_PATH_PREFIXES):
            violations.append(f"immutable_path:{f}")
        elif not any(f == pref or f.startswith(pref) for pref in ALLOWED_REPAIR_PREFIXES):
            violations.append(f"outside_allowlist:{f}")
        if not f.startswith("tests/"):
            source_files.append(f)

    if len(source_files) > max_source_files:
        violations.append(f"too_many_source_files:{len(source_files)}>{max_source_files}")

    if test_file:
        tf = _norm_path(test_file)
        if any(tf == pref or tf.startswith(pref) for pref in IMMUTABLE_PATH_PREFIXES):
            violations.append(f"immutable_test_path:{tf}")
        elif not tf.startswith("tests/"):
            violations.append(f"test_file_must_be_under_tests:{tf}")

    added_removed = [
        line for line in diff_text.splitlines()
        if (line.startswith("+") and not line.startswith("+++")) or (line.startswith("-") and not line.startswith("---"))
    ]
    if len(added_removed) > max_diff_lines:
        violations.append(f"diff_too_large:{len(added_removed)}>{max_diff_lines}")

    added_blob = "\n".join(line[1:] for line in added_removed if line.startswith("+"))
    for rx in _FORBIDDEN_DIFF_PATTERNS:
        m = rx.search(added_blob)
        if m:
            violations.append(f"forbidden_pattern:{m.group(0)[:40]}")

    if violations:
        return GuardResult(
            allowed=False,
            reason=f"Guard rejected patch: {', '.join(violations)}",
            target_files=files,
            changed_lines=len(added_removed),
            violations=violations,
        )
    return GuardResult(
        allowed=True,
        reason="Diff passed immutable safety guard.",
        target_files=files,
        changed_lines=len(added_removed),
    )


def validate_python_ast(path: str | Path) -> tuple[bool, str]:
    p = Path(path)
    if p.suffix != ".py" or not p.exists():
        return True, ""
    try:
        ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
        return True, ""
    except SyntaxError as exc:
        return False, f"SyntaxError in {p.name}:{exc.lineno}: {exc.msg}"
