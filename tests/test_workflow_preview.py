"""A workflow preview uses the real CLI and compiler without running a mission."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

import bot


@pytest.mark.parametrize("mode", [[], ["--preview"]], ids=["run", "preview"])
@pytest.mark.parametrize("invalid", ["private-input", "=private-input", "  =private-input"])
def test_invalid_override_stops_before_execution(mode, invalid, monkeypatch, capsys):
    monkeypatch.setattr(
        "cli.commands.workflows.registry.discover_all",
        Mock(side_effect=AssertionError("unexpected adapter discovery")),
    )
    monkeypatch.setattr(
        sys, "argv",
        ["webbot", "workflow", "wikipedia_search", *mode, "--var", "query=private-valid", "--var", invalid],
    )
    assert bot.main() == 1
    captured = capsys.readouterr()
    assert not captured.out
    assert "--var" in captured.err and "key=value" in captured.err
    assert "private" not in captured.err


@pytest.fixture
def preview(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    for target in (
        "cli.commands.workflows.registry.discover_all",
        "core.browser.UniversalBrowser",
        "core.engine.mission_runner.MissionRunner",
    ):
        monkeypatch.setattr(target, Mock(side_effect=AssertionError(target)))

    def run(name, *args):
        monkeypatch.setattr(sys, "argv", ["webbot", "workflow", name, "--preview", *args])
        return bot.main()

    return run


def test_preview_bundled_template_offline(preview, capsys):
    assert preview("wikipedia_search", "--var", "query=private-input") == 0
    out = capsys.readouterr().out
    data = json.loads(out)
    assert data["name"] == "wikipedia_search"
    assert data["app"] == "wikipedia"
    assert data["variable_names"] == ["query"]
    assert [s["action"] for s in data["steps"]] == ["navigate", "type", "click", "wait", "wait"]
    assert data["steps"][-1] == {"id": "extract_intro", "action": "wait", "extract": "text"}
    assert "private-input" not in out
    assert "wikipedia.org" not in out


def test_preview_from_fresh_process_creates_no_local_state(tmp_path):
    # Use a separate working directory since conftest creates a temporary profiles root.
    cwd = tmp_path / "fresh"
    cwd.mkdir()
    result = subprocess.run(
        [sys.executable, str(Path(bot.__file__).resolve()), "workflow", "wikipedia_search", "--preview"],
        cwd=cwd, capture_output=True, text=True, timeout=30, check=True,
    )
    assert json.loads(result.stdout)["app"] == "wikipedia"
    assert not list(cwd.iterdir())


def test_profile_creation_is_deferred_until_resolution(tmp_path):
    from core.auth.session_vault import SessionVault

    root = tmp_path / "new-profiles"
    vault = SessionVault(root)
    assert vault.list_all_apps_with_profiles() == {}
    assert not root.exists()
    profile = vault.resolve_profile_dir("example", isolated=True)
    assert profile == root / "example" / "default"
    assert profile.is_dir()


def test_preview_local_override_hides_values_and_targets(preview, capsys, tmp_path):
    root = tmp_path / "workflows"
    root.mkdir()
    (root / "wikipedia_search.yaml").write_text(
        "name: local\napp: example\nvariables: {query: private-default}\n"
        "steps:\n  - id: fill\n    type: {field: private-selector, text: private-text}\n",
        encoding="utf-8",
    )
    assert preview("wikipedia_search", "--var", "extra=private-override") == 0
    assert json.loads(capsys.readouterr().out) == {
        "name": "local",
        "app": "example",
        "variable_names": ["extra", "query"],
        "steps": [{"id": "fill", "action": "type", "extract": None}],
    }


def test_preview_invalid_yaml_omits_source(preview, capsys, tmp_path):
    root = tmp_path / "workflows"
    root.mkdir()
    (root / "broken.yaml").write_text("steps: [private-source", encoding="utf-8")
    assert preview("broken") == 1
    captured = capsys.readouterr()
    assert not captured.out
    assert "Cannot preview workflow" in captured.err
    assert "private-source" not in captured.err


def test_preview_unknown_workflow(preview, capsys):
    assert preview("missing_template") == 1
    captured = capsys.readouterr()
    assert not captured.out
    assert "not found" in captured.err
