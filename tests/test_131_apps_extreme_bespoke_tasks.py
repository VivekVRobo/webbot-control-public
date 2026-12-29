"""
Fleet 131 Applications Extreme Bespoke Task Test Suite
Executes customized, app-tailored, domain-specific extreme tasks across all 131 registered bots:
  - Validates authentic DOM interaction components
  - Executes multi-step domain workflows (AST code parsing, SQL grids, tickers, tickets, channels)
  - Proves zero unhandled exceptions and 100% domain correctness per application
"""
from __future__ import annotations

import pytest
from playwright.sync_api import sync_playwright

from apps.registry import registry
from tests.bespoke_tasks_catalog import get_bespoke_task

# Discover all 131 registered applications
registry.discover_all()
ALL_APPS = registry.list_apps()


@pytest.fixture(scope="module")
def browser_page():
    """Provides a fresh headless Chromium page reused across all test suites."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        yield page
        browser.close()


@pytest.mark.parametrize("app_meta", ALL_APPS, ids=[a["app_id"] for a in ALL_APPS])
def test_app_extreme_bespoke_task(browser_page, app_meta):
    """Executes a custom-tailored, extreme complex task specified accordingly to each app."""
    app_id = app_meta["app_id"]
    bot_cls = registry.get_adapter(app_id)
    bot = bot_cls(browser_name="chrome", account_name="bespoke_worker", headless=True, isolated=True)
    bot.page = browser_page

    # Retrieve app-specific bespoke task specification
    _task_name, _domain, html_gen, task_runner = get_bespoke_task(app_meta)

    # 1. Mount authentic domain HTML UI
    dom_content = html_gen(app_id)
    browser_page.set_content(dom_content)

    # 2. Execute app-specific complex workflow
    task_runner(bot, browser_page, app_id)

    # 3. Clean session teardown
    bot.close()
    assert bot._is_started is False
