"""Batch input errors must stop before any workflow or browser starts."""
from __future__ import annotations

from unittest.mock import Mock

import pytest

from cli.commands import workflows
from cli.parser import build_parser


@pytest.fixture(autouse=True)
def block_execution(monkeypatch):
    for target in ("core.engine.mission_runner.MissionRunner", "cli.commands.workflows.registry.discover_all"):
        monkeypatch.setattr(target, Mock(side_effect=AssertionError(target)))


@pytest.mark.parametrize("options", [[], ["--workers", "2", "--async-tabs"], ["--workers", "2", "--isolated"]])
@pytest.mark.parametrize(("filename", "content"), [("jobs.csv", "query\n"), ("jobs.json", "[]")])
def test_empty_batch_never_creates_a_default_job(tmp_path, capsys, options, filename, content):
    path = tmp_path / filename
    path.write_text(content, encoding="utf-8")
    args = build_parser().parse_args(["batch", "wikipedia_search", "--input", str(path), *options])
    assert workflows.cmd_batch(args) == 1
    captured = capsys.readouterr()
    assert "no jobs" in captured.err
    assert not captured.out


@pytest.mark.parametrize(
    ("filename", "content", "reason"),
    [
        ("jobs.json", b'[{"query": "private"}, null]', "item 2"),
        ("jobs.json", b'"private"', "item 1"),
        ("jobs.json", b'[{"query":"private"}', "JSON"),
        ("jobs.csv", b"query,query\nprivate,2", "duplicate"),
        ("jobs.csv", b"query,\nprivate,2", "blank"),
        ("jobs.csv", b"query\nok\nprivate,2", "line 3"),
        ("jobs.csv", b"query,tag\nprivate", "line 2"),
        ("jobs.csv", b'query\n"private', "CSV"),
        ("jobs.csv", b"query\nprivate\xff", "UTF-8"),
    ],
)
def test_bad_batch_reports_location_without_row_values(tmp_path, capsys, filename, content, reason):
    path = tmp_path / filename
    path.write_bytes(content)
    args = build_parser().parse_args(["batch", "wikipedia_search", "--input", str(path)])
    assert workflows.cmd_batch(args) == 1
    captured = capsys.readouterr()
    assert reason in captured.err
    assert "private" not in captured.err
    assert not captured.out


def test_missing_input_reports_a_cli_error(tmp_path, capsys):
    args = build_parser().parse_args(["batch", "wikipedia_search", "--input", str(tmp_path / "missing.csv")])
    assert workflows.cmd_batch(args) == 1
    assert "Cannot read batch input" in capsys.readouterr().err


def test_csv_bom_quoted_newlines_and_empty_fields(tmp_path):
    path = tmp_path / "jobs.CSV"
    path.write_bytes('query,tag\r\n"one,\r\ntwo",\r\n\r\nthree,four\r\n'.encode("utf-8-sig"))
    assert workflows._load_batch_inputs(path) == [
        {"query": "one,\r\ntwo", "tag": ""},
        {"query": "three", "tag": "four"},
    ]


@pytest.mark.parametrize(("content", "expected"), [
    ("{}", [{}]),
    ('{"query": "one"}', [{"query": "one"}]),
    ('[{"query":"one"}, {"count":2}]', [{"query": "one"}, {"count": 2}]),
])
def test_explicit_json_jobs_are_preserved(tmp_path, content, expected):
    path = tmp_path / "jobs.json"
    path.write_text(content, encoding="utf-8-sig")
    assert workflows._load_batch_inputs(path) == expected
