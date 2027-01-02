"""Regression tests for async_batch_executor click_handling_popup double-click & leak safety."""
from __future__ import annotations

import asyncio

from playwright.sync_api import Error as PlaywrightError

from core.engine.async_batch_executor import _run_async_step
from core.runtime.contracts import Action, StepDefinition


class _PopupPage:
    def __init__(self, url: str, *, load_error: Exception | None = None):
        self.url = url
        self._load_error = load_error
        self.closed = False

    async def wait_for_load_state(self, _state: str, timeout: int = 0) -> None:
        if self._load_error:
            raise self._load_error

    async def close(self) -> None:
        self.closed = True


class _PopupInfo:
    def __init__(self, popup: _PopupPage):
        self._popup = popup

    @property
    async def value(self) -> _PopupPage:
        return self._popup


class _FakeExpectPage:
    def __init__(self, *, popup: _PopupPage | None = None, exit_error: Exception | None = None):
        self._popup = popup
        self._exit_error = exit_error
        self.info = _PopupInfo(popup) if popup is not None else None

    async def __aenter__(self):
        return self.info

    async def __aexit__(self, exc_type, exc, tb):
        if exc is not None:
            return False
        if self._exit_error is not None:
            raise self._exit_error
        return False


class _FakeContext:
    def __init__(self, expect_cm: _FakeExpectPage):
        self._expect_cm = expect_cm

    def expect_page(self, timeout: int = 2500) -> _FakeExpectPage:
        return self._expect_cm


class _FakeLocator:
    def __init__(self, clicks: list[str], *, fail_first: Exception | None = None):
        self._clicks = clicks
        self._fail_first = fail_first

    @property
    def first(self) -> _FakeLocator:
        return self

    async def click(self, timeout: int = 0) -> None:
        self._clicks.append("click")
        if self._fail_first is not None and len(self._clicks) == 1:
            raise self._fail_first


class _FakePage:
    url = "https://example.com"

    def __init__(self, expect_cm: _FakeExpectPage, *, fail_first: Exception | None = None):
        self.context = _FakeContext(expect_cm)
        self.clicks: list[str] = []
        self._loc = _FakeLocator(self.clicks, fail_first=fail_first)

    def locator(self, _sel: str) -> _FakeLocator:
        return self._loc


def _step() -> StepDefinition:
    return StepDefinition(step_id="s1", action=Action(type="click_handling_popup", target="#go"))


def test_async_popup_does_not_double_click_when_expect_page_times_out_after_click():
    page = _FakePage(_FakeExpectPage(exit_error=PlaywrightError("Timeout 2500ms exceeded")))
    res = asyncio.run(_run_async_step(page, _step(), {}))
    assert res["success"] is True
    assert len(page.clicks) == 1


def test_async_popup_closes_tab_and_preserves_url_when_load_times_out():
    popup = _PopupPage("https://example.com/opened", load_error=PlaywrightError("load timeout"))
    page = _FakePage(_FakeExpectPage(popup=popup))
    res = asyncio.run(_run_async_step(page, _step(), {}))
    assert res["success"] is True
    assert len(page.clicks) == 1
    assert popup.closed is True
    assert res["extracted"] == {"popup_url": "https://example.com/opened"}


def test_async_popup_retries_click_only_when_click_never_completed():
    page = _FakePage(
        _FakeExpectPage(),
        fail_first=PlaywrightError("waiting for element to be visible"),
    )
    res = asyncio.run(_run_async_step(page, _step(), {}))
    assert res["success"] is True
    assert len(page.clicks) == 2
