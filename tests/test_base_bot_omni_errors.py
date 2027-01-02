"""Regression tests confirming narrowed exception boundaries in base_bot & omni_controller."""
from __future__ import annotations

import pytest
from playwright.sync_api import Error as PlaywrightError

from core.base_bot import BaseWebAppBot
from core.omni.omni_controller import OmniController


class _DummyBot(BaseWebAppBot):
    app_id = "dummy"
    app_name = "Dummy"
    category = "test"
    default_url = "about:blank"

    def health_check(self):
        raise NotImplementedError

    def authenticate(self, manual: bool = True) -> bool:
        return True

    def execute(self, action: str, **kwargs):
        raise NotImplementedError


def test_base_bot_evaluate_state_handles_playwright_error_and_surfaces_attribute_error():
    bot = _DummyBot()

    class ClosedPage:
        def is_closed(self) -> bool:
            return False

        def evaluate(self, _script, *_args):
            raise PlaywrightError("Target closed")

    bot.page = ClosedPage()  # type: ignore[assignment]
    assert bot.evaluate_state("() => 1") is None

    class BuggyPage:
        def is_closed(self) -> bool:
            return False

        def evaluate(self, _script, *_args):
            raise AttributeError("unexpected attribute bug")

    bot.page = BuggyPage()  # type: ignore[assignment]
    with pytest.raises(AttributeError):
        bot.evaluate_state("() => 1")


def test_omni_controller_click_surfaces_attribute_error_from_get_by_role():
    class BuggyPage:
        url = "https://example.com"
        frames: tuple = ()

        def is_closed(self) -> bool:
            return False

        def locator(self, _sel):
            class _EmptyLoc:
                @property
                def first(self):
                    return self

                def count(self):
                    return 0

                def is_visible(self, timeout=0):
                    return False

            return _EmptyLoc()

        def get_by_role(self, *_args, **_kwargs):
            raise AttributeError("unexpected bug in get_by_role")

    omni = OmniController(BuggyPage())  # type: ignore[arg-type]
    with pytest.raises(AttributeError):
        omni.click("Save")
