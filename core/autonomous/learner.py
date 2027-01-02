"""
Autonomous Learner & Selector Synthesizer
Learns from successful autonomous sessions, caches working selectors to disk,
and auto-scaffolds fast micro-adapters for frequently used websites.
"""
from __future__ import annotations

import logging
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import Locator, Page

from core.errors import DOM_PROBE_SQLITE_ERRORS
from core.locators.engine import locators
from core.scaffold.generator import BotScaffolder

log = logging.getLogger("core.autonomous.learner")


class AutonomousLearner:
    """Records learned selectors and promotes visited websites to dedicated bots."""

    @classmethod
    def record_success(
        cls,
        page: Page,
        action_name: str,
        selector: str,
        locator: Locator,
    ) -> None:
        """Captures fingerprint and updates self-healing cache for future runs."""
        try:
            domain = urlparse(page.url).netloc.replace(".", "_")
            cache_key = f"{domain}_{action_name}"
            # Use public SelfHealingLocatorEngine API instead of mutating private fields
            locators.record_winner(cache_key, selector, locator)
            log.info("AUTONOMOUS_LEARNER_CACHED key=%s selector=%s", cache_key, selector)
        except DOM_PROBE_SQLITE_ERRORS as exc:
            log.debug("AUTONOMOUS_LEARNER_RECORD_FAILED error=%r", exc)

    @classmethod
    def promote_to_adapter(
        cls,
        app_id: str,
        category: str,
        app_name: str,
        default_url: str,
    ) -> Path:
        """Promotes an autonomous target to a dedicated fast micro-adapter."""
        adapter_path = BotScaffolder.scaffold(
            app_id=app_id,
            category=category,
            app_name=app_name,
            default_url=default_url,
        )
        log.info("PROMOTED_AUTONOMOUS_SITE app=%s path=%s", app_id, adapter_path)
        return adapter_path
