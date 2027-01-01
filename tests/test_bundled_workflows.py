"""Default templates stay available away from a checkout."""
from __future__ import annotations

import tomllib
from pathlib import Path

from core.engine.workflow_compiler import WorkflowCompiler


def test_bundled_workflows_resolve_outside_checkout(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[1]
    monkeypatch.chdir(tmp_path)
    templates = WorkflowCompiler.discover_workflows()
    assert "wikipedia_search" in templates
    metadata = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    bundled = metadata["tool"]["setuptools"]["package-data"]["workflows"]
    assert len(bundled) == 23
    for path in bundled:
        src = Path(templates[Path(path).stem])
        assert src.resolve() == (root / "workflows" / path).resolve()
        assert WorkflowCompiler.from_yaml(str(src)).steps


def test_local_override_and_explicit_search_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    local = tmp_path / "workflows"
    local.mkdir()
    custom = local / "wikipedia_search.yml"
    custom.write_text("name: local\nsteps: []\n", encoding="utf-8")
    templates = WorkflowCompiler.discover_workflows()
    assert Path(templates["wikipedia_search"]).resolve() == custom
    assert "google_search" in templates
    assert set(WorkflowCompiler.discover_workflows(str(local))) == {"wikipedia_search"}
    assert WorkflowCompiler.discover_workflows(str(tmp_path / "missing")) == {}
