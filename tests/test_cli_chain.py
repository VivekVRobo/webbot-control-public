"""Offline checks for sequential execution of CLI action chains."""
from __future__ import annotations

import sys
from unittest.mock import Mock

import pytest

import bot
from core.policy.challenge_detector import ChallengeDetection
from core.runtime.contracts import StepResult, StepState


@pytest.fixture
def browser(monkeypatch):
    monkeypatch.setattr("cli.commands.workflows.registry.discover_all", Mock())
    monkeypatch.setattr("cli.commands.workflows.registry.is_registered", lambda app: False)
    instance = Mock()
    instance.start.return_value.url = "about:blank"
    monkeypatch.setattr("core.browser.UniversalBrowser", Mock(return_value=instance))
    return instance


def run_chain(monkeypatch, *tokens):
    monkeypatch.setattr(sys, "argv", ["webbot", "chain", "example", *tokens])
    return bot.main()


@pytest.mark.parametrize("tail", [["typo", "private-input"], ["click"], ["type", "private-input"]])
def test_invalid_chain_never_starts_browser(browser, monkeypatch, capsys, tail):
    assert run_chain(monkeypatch, "screenshot", *tail) == 1
    browser.start.assert_not_called()
    captured = capsys.readouterr()
    assert "token 2" in captured.err
    assert "private-input" not in captured.err + captured.out


def test_chain_stops_at_human_handoff(browser, monkeypatch, capsys):
    challenge = ChallengeDetection(detected=True, kind="2fa", pause_state="paused_2fa", reason="Verification required")
    monkeypatch.setattr("core.policy.challenge_detector.detect_page_challenge", Mock(return_value=challenge))
    status = run_chain(monkeypatch, "navigate", "https://example.org", "navigate", "https://example.org/next")
    browser.start.return_value.goto.assert_called_once()
    browser.close.assert_called_once()
    assert status == 1
    captured = capsys.readouterr()
    assert "paused_2fa" in captured.err
    assert "completed successfully" not in captured.out


@pytest.mark.parametrize("state", [StepState.FAILED_RETRYABLE, StepState.PAUSED_CONFIRM, StepState.CANCELLED])
def test_chain_stops_on_incomplete_step(browser, monkeypatch, capsys, state):
    execute = Mock(return_value=StepResult(state=state))
    monkeypatch.setattr("core.engine.step_executor.StepExecutor.execute", execute)
    assert run_chain(monkeypatch, "wait", "navigation", "screenshot") == 1
    execute.assert_called_once()
    browser.close.assert_called_once()
    assert state.value in capsys.readouterr().err


def test_successful_chain_runs_in_order(browser, monkeypatch, capsys):
    execute = Mock(return_value=StepResult(state=StepState.SUCCEEDED))
    monkeypatch.setattr("core.engine.step_executor.StepExecutor.execute", execute)
    assert run_chain(monkeypatch, "TYPE", "#field", "click", "screenshot") == 0
    actions = [call.args[0].action for call in execute.call_args_list]
    assert [action.type for action in actions] == ["type", "screenshot"]
    assert actions[0].params["text"] == "click"
    browser.close.assert_called_once()
    assert "completed successfully" in capsys.readouterr().out
