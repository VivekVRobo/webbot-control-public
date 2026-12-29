"""Tier B — Opt-in live public unauthenticated zero-adapter benchmark (`pytest -m live_public`)."""
from __future__ import annotations

import pytest
from playwright.sync_api import sync_playwright

from core.autonomous.perception import PagePerceiver

PUBLIC_TARGETS = [
    ("wikipedia", "https://en.wikipedia.org/wiki/Main_Page"),
    ("hackernews", "https://news.ycombinator.com/"),
    ("arxiv", "https://arxiv.org/"),
]


@pytest.mark.live_public
@pytest.mark.parametrize("name,url", PUBLIC_TARGETS)
def test_live_public_zero_adapter_perception(name: str, url: str):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=20000)
            snap = PagePerceiver.capture(page, include_aria_snapshot=True, include_frames=False)
            assert len(snap.elements) >= 5, f"Too few interactive elements perceived on {name}"
            assert snap.aria_snapshot.strip() != "", f"Empty ARIA snapshot on {name}"
        finally:
            browser.close()
