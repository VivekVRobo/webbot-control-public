"""Exercise the contributor scaffold against temporary packages and synthetic pages."""
from __future__ import annotations

import importlib
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

import apps
from cli.commands.apps import cmd_scaffold
from cli.parser import build_parser
from core.locators import locators
from core.scaffold import generator


@pytest.fixture
def app_root(tmp_path, monkeypatch):
    root = tmp_path / "apps"
    monkeypatch.setattr(generator, "APPS_ROOT", root)
    monkeypatch.setattr(apps, "__path__", [*apps.__path__, str(root)])
    yield root
    for key in list(sys.modules):
        if key == "apps.sample_category" or key.startswith("apps.sample_category."):
            sys.modules.pop(key)
    vars(apps).pop("sample_category", None)


def test_rerunning_scaffold_preserves_contributor_edits(app_root, capsys):
    args = build_parser().parse_args(["scaffold", "--app", "demo", "--category", "sample_category"])
    assert cmd_scaffold(args) == 0
    folder = app_root / "sample_category" / "demo"
    (folder / "selectors.py").write_text("# hand edited\n", encoding="utf-8")
    original = {p.name: p.read_bytes() for p in folder.iterdir()}
    capsys.readouterr()
    assert cmd_scaffold(args) == 1
    assert "already exists" in capsys.readouterr().err
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == original


def test_generated_health_check_is_offline(app_root, monkeypatch):
    name = 'Demo "Tools"'
    url = 'https://example.com/?name="demo"'
    out = generator.BotScaffolder.scaffold("demo", "sample_category", name, url)
    config = Path(__file__).resolve().parents[1] / "pyproject.toml"
    subprocess.run([sys.executable, "-m", "ruff", "check", "--config", str(config), str(out)], check=True)
    module = importlib.import_module("apps.sample_category.demo")
    bot = module.DemoBot()
    assert (bot.app_name, bot.default_url) == (name, url)
    bot._is_started = True
    bot.page = Mock(url="https://example.com")
    bot.page.is_closed.return_value = False
    monkeypatch.setattr(locators, "find", Mock(return_value=(None, None)))
    health = bot.health_check()
    assert health.browser_alive and not health.authenticated
    assert health.details["has_account_menu"] is False
    assert health.details["composer_available"] is False


def test_duplicate_app_id_in_another_category_is_rejected(app_root):
    generator.BotScaffolder.scaffold("demo", "sample_category")
    with pytest.raises(FileExistsError):
        generator.BotScaffolder.scaffold("Demo", "other")
    assert not (app_root / "other").exists()


def test_unfinished_package_is_preserved(app_root):
    folder = app_root / "sample_category" / "demo"
    folder.mkdir(parents=True)
    selectors = folder / "selectors.py"
    selectors.write_text("# in progress", encoding="utf-8")
    with pytest.raises(FileExistsError):
        generator.BotScaffolder.scaffold("demo", "sample_category")
    assert list(folder.iterdir()) == [selectors]
    assert selectors.read_text(encoding="utf-8") == "# in progress"


@pytest.mark.parametrize(("app_id", "category"), [
    ("demo", "invalid.category"),
    ("demo", "class"),
    ("9demo", "sample_category"),
    ("demo-app", "sample_category"),
])
def test_invalid_package_names_fail_before_writing(app_root, app_id, category, capsys):
    args = build_parser().parse_args(["scaffold", "--app", app_id, "--category", category])
    assert cmd_scaffold(args) == 1
    assert "valid Python package name" in capsys.readouterr().err
    assert not app_root.exists()
