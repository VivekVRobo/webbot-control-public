"""Regression tests confirming narrowed exception boundaries in core/autonomous/."""
from __future__ import annotations

from pathlib import Path

import pytest
from playwright.sync_api import Error as PlaywrightError

from core.autonomous.parameterizer import match_template
from core.autonomous.som_annotator import _load_font
from core.autonomous.stability import wait_for_dom_stable
from core.engine.workflow_compiler import WorkflowCompiler


def test_workflow_compiler_rejects_non_mapping_yaml(tmp_path: Path):
    empty_yaml = tmp_path / "empty.yaml"
    empty_yaml.write_text("", encoding="utf-8")
    with pytest.raises(TypeError, match="mapping"):
        WorkflowCompiler.from_yaml(str(empty_yaml))


def test_match_template_returns_none_on_invalid_regex():
    assert match_template("hello", "[unclosed", ["q"]) is None


def test_som_load_font_falls_back_on_oserror(monkeypatch: pytest.MonkeyPatch):
    sentinel = object()
    monkeypatch.setattr(
        "core.autonomous.som_annotator.ImageFont.truetype",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("missing font")),
    )
    monkeypatch.setattr("core.autonomous.som_annotator.ImageFont.load_default", lambda: sentinel)
    assert _load_font(12) is sentinel


def test_wait_for_dom_stable_retries_playwright_error_but_surfaces_attribute_error():
    class BuggyPage:
        url = "https://example.com"

        def evaluate(self, _script):
            raise AttributeError("unexpected bug")

    with pytest.raises(AttributeError):
        wait_for_dom_stable(BuggyPage(), timeout_ms=200, quiet_ms=50, poll_ms=50)  # type: ignore[arg-type]

    class FlakyPage:
        url = "https://example.com"

        def __init__(self):
            self.calls = 0

        def evaluate(self, _script):
            self.calls += 1
            if self.calls == 1:
                raise PlaywrightError("Execution context was destroyed")
            return {"rs": "complete", "el": 5, "inter": 2, "txtLen": 100, "title": "OK"}

    res = wait_for_dom_stable(FlakyPage(), timeout_ms=800, quiet_ms=30, poll_ms=50)  # type: ignore[arg-type]
    assert res.stable is True
    assert res.title == "OK"
