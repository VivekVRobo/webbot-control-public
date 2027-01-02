"""Regression tests confirming narrowed exception boundaries in fingerprint & diagnostic_reasoner."""
from __future__ import annotations

import pytest
from playwright.sync_api import Error as PlaywrightError

from core.durability.diagnostic_reasoner import _is_page_open
from core.locators.fingerprint import ElementFingerprint, FingerprintMatcher


def test_fingerprint_exists_handles_playwright_error_and_surfaces_attribute_error():
    class ClosedLoc:
        def count(self):
            raise PlaywrightError("Target closed")

    assert FingerprintMatcher._exists(ClosedLoc()) is False  # type: ignore[arg-type]

    class BuggyLoc:
        def count(self):
            raise AttributeError("unexpected bug")

    with pytest.raises(AttributeError):
        FingerprintMatcher._exists(BuggyLoc())  # type: ignore[arg-type]


def test_fingerprint_capture_surfaces_key_error_on_bad_shape():
    class BadLoc:
        def evaluate(self, _script):
            return {"tag": "button"}

    with pytest.raises(KeyError):
        ElementFingerprint.capture(BadLoc())  # type: ignore[arg-type]


def test_is_page_open_handles_lifecycle_error_and_surfaces_type_error():
    class ClosedPage:
        def is_closed(self):
            raise RuntimeError("browser disconnected")

    assert _is_page_open(ClosedPage()) is False

    class BuggyPage:
        def is_closed(self):
            raise TypeError("unexpected signature mismatch")

    with pytest.raises(TypeError):
        _is_page_open(BuggyPage())
