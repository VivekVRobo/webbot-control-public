"""Unit tests for the offline `bot.py site-pack` CLI subcommands."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from cli.main import main as cli_main
from cli.parser import build_parser


def _run_cli(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], argv: list[str]) -> tuple[int, dict]:
    monkeypatch.setattr("sys.argv", ["bot.py", *argv])
    code = cli_main()
    out = capsys.readouterr().out
    return code, json.loads(out)


def test_site_pack_cli_export_list_validate_roundtrip(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    code, exp = _run_cli(
        monkeypatch,
        capsys,
        [
            "site-pack", "export",
            "--domain", "docs.example.org",
            "--flow-id", "quick_search",
            "--action", "search",
            "--instruction", "search python",
            "--route", "/search",
            "--status", "verified",
            "--dir", str(tmp_path),
        ],
    )
    assert code == 0
    assert exp["ok"] is True
    saved_path = Path(exp["saved_to"])
    assert saved_path.exists()

    code, lst = _run_cli(monkeypatch, capsys, ["site-pack", "list", "--dir", str(tmp_path)])
    assert code == 0
    assert lst["count"] == 1
    assert lst["packs"][0]["flow_id"] == "quick_search"
    assert lst["packs"][0]["status"] == "verified"

    code, val = _run_cli(monkeypatch, capsys, ["site-pack", "validate", str(saved_path)])
    assert code == 0
    assert val["ok"] is True
    assert val["domain"] == "docs.example.org"
    assert val["schema_version"] == "1.0"


def test_site_pack_cli_errors_cleanly(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    code, missing = _run_cli(monkeypatch, capsys, ["site-pack", "validate", str(tmp_path / "missing.yaml")])
    assert code == 1
    assert missing["ok"] is False

    bad_yaml = tmp_path / "bad.yaml"
    bad_yaml.write_text("domain: https://bad/url\nflow_id: ok\nsteps: []\n", encoding="utf-8")
    code, bad_list = _run_cli(monkeypatch, capsys, ["site-pack", "list", "--dir", str(tmp_path)])
    assert code == 1
    assert bad_list["ok"] is False

    code, bad_exp = _run_cli(
        monkeypatch,
        capsys,
        [
            "site-pack", "export",
            "--domain", "https://bad.example/",
            "--flow-id", "x",
            "--action", "click",
            "--dir", str(tmp_path),
        ],
    )
    assert code == 1
    assert bad_exp["ok"] is False

    code, no_sub = _run_cli(monkeypatch, capsys, ["site-pack"])
    assert code == 1
    assert no_sub["ok"] is False


def test_parser_recognizes_site_pack():
    args = build_parser().parse_args(["site-pack", "list", "--dir", "workflows/site_packs"])
    assert args.command == "site-pack"
    assert args.site_pack_command == "list"
