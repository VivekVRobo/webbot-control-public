"""Check scanner errors and advisory reporting without calling any registry."""
import json
import subprocess
from unittest.mock import Mock

import pytest

from scripts import ci_audit


def test_advisory_is_visible_in_actions(tmp_path, monkeypatch, capsys):
    result = {"dependencies": [{"name": "example", "version": "1.0", "vulns": [
        {"id": "TEST-1", "fix_versions": []}, {"id": "TEST-2", "fix_versions": ["1.1"]}]}]}
    scan = subprocess.CompletedProcess([], 1, json.dumps(result))
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setattr(ci_audit.subprocess, "run", Mock(return_value=scan))
    assert ci_audit.main() == 0
    assert "::warning::" in capsys.readouterr().out
    report = summary.read_text(encoding="utf-8")
    assert "TEST-1" in report and "TEST-2" in report and "1.1" in report


@pytest.mark.parametrize(("code", "body"), [(1, ""), (2, "failed"), (0, '{"dependencies": []}'),
                                            (1, '{"dependencies": [{"vulns": []}]}')])
def test_audit_failure_is_not_reported_as_success(monkeypatch, code, body):
    monkeypatch.setattr(ci_audit.subprocess, "run", Mock(return_value=subprocess.CompletedProcess([], code, body)))
    assert ci_audit.main() != 0
