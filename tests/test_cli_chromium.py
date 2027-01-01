"""The browser installed in the quickstart is selectable from automation commands."""
from __future__ import annotations

import sys

import pytest

import bot
from core.browser import UniversalBrowser, resolve_launch_kwargs


@pytest.mark.parametrize("command", [
    ["inspect", "about:blank"],
    ["auto", "about:blank", "extract text"],
    ["do", "about:blank", "extract text"],
    ["chain", "offline_demo", "screenshot"],
    ["workflow", "wikipedia_search"],
    ["batch", "wikipedia_search", "--input", "jobs.csv"],
    ["campaign", "--manifest", "jobs.json"],
    ["mission", "resume", "example"],
])
def test_playwright_browser_choice(command):
    parser = bot.build_parser()
    assert (parser.parse_args(command).browser or "chrome") == "chrome"
    args = parser.parse_args([*command, "--browser", "chromium"])
    assert args.browser == "chromium"
    assert resolve_launch_kwargs(args.browser) == {}


def test_quickstart_extracts_inline_heading(monkeypatch, fresh_page, capsys):
    # Exercise the CLI and real DOM extraction using Tier A's isolated page.
    def start(browser):
        assert browser.browser_name == "chromium"
        assert browser.isolated and not browser.shared_profile
        return fresh_page

    monkeypatch.setattr(UniversalBrowser, "start", start)
    monkeypatch.setattr(sys, "argv", [
        "webbot", "chain", "offline_demo", "navigate", "data:text/html,<h1>WebBot ready</h1>",
        "scrape", "h1", "--browser", "chromium", "--headless", "--isolated",
    ])
    assert bot.main() == 0
    assert "Extracted: WebBot ready" in capsys.readouterr().out
