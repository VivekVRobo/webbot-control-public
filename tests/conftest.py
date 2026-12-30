"""Global pytest fixtures preventing tests from mutating live runtime caches or traces."""
from __future__ import annotations

import logging

import pytest

from core.diagnostics import trace as trace_mod
from core.locators import engine as locator_engine

log = logging.getLogger(__name__)


@pytest.fixture(autouse=True, scope="session")
def _isolate_locator_cache(tmp_path_factory):
    """Redirect SelfHealingLocatorEngine disk cache and TraceRecorder JSONL to a temp dir."""
    orig_cache_dir = locator_engine.CACHE_DIR
    orig_cache_file = locator_engine.CACHE_FILE
    orig_stats = dict(locator_engine.locators._selector_stats)
    orig_fps = dict(locator_engine.locators._fingerprint_vault)
    orig_trace_path = trace_mod.recorder.trace_path

    temp_dir = tmp_path_factory.mktemp("locators_cache")
    locator_engine.CACHE_DIR = temp_dir
    locator_engine.CACHE_FILE = temp_dir / "locators_cache.json"
    locator_engine.locators._selector_stats = {}
    locator_engine.locators._fingerprint_vault = {}
    trace_mod.recorder.trace_path = temp_dir / "steps.jsonl"
    try:
        yield temp_dir
    finally:
        if locator_engine.locators._knowledge_store is not None:
            try:
                locator_engine.locators._knowledge_store.close()
            except Exception as _exc:  # noqa: BLE001
                log.debug("Ignored error: %r", _exc)
            locator_engine.locators._knowledge_store = None
            locator_engine.locators._knowledge_db_path = None
        locator_engine.CACHE_DIR = orig_cache_dir
        locator_engine.CACHE_FILE = orig_cache_file
        locator_engine.locators._selector_stats = orig_stats
        locator_engine.locators._fingerprint_vault = orig_fps
        trace_mod.recorder.trace_path = orig_trace_path


@pytest.fixture(autouse=True)
def _isolate_session_vault(request, tmp_path):
    """Redirect SessionVault.root_dir to temp storage for non-live_canary tests."""
    if request.node.get_closest_marker("live_canary") is not None:
        yield
        return
    from core.auth import session_vault
    orig_root = session_vault.vault.root_dir
    temp_profiles = tmp_path / "profiles"
    temp_profiles.mkdir(parents=True, exist_ok=True)
    session_vault.vault.root_dir = temp_profiles
    try:
        yield temp_profiles
    finally:
        session_vault.vault.root_dir = orig_root


@pytest.fixture(autouse=True)
def _isolate_learning_db(tmp_path, monkeypatch):
    """Redirect default TrajectoryStore DB path to temp storage during pytest."""
    from core.learning import trajectory_store as ts_mod
    monkeypatch.setattr(ts_mod, "DEFAULT_LEARNING_DB", tmp_path / "learning.db")


@pytest.fixture(autouse=True)
def _isolate_dashboard_token(monkeypatch):
    """Ensure host WEBBOT_DASHBOARD_TOKEN does not break dashboard auth tests."""
    monkeypatch.delenv("WEBBOT_DASHBOARD_TOKEN", raising=False)


@pytest.fixture(scope="session")
def shared_browser():
    """Single headless Chromium instance reused across Tier A sync tests."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            yield browser
        finally:
            browser.close()


@pytest.fixture()
def fresh_context(shared_browser):
    """Isolated BrowserContext per test (clean cookies, storage, and routes)."""
    ctx = shared_browser.new_context()
    try:
        yield ctx
    finally:
        ctx.close()


@pytest.fixture()
def fresh_page(fresh_context):
    """Fresh isolated Page backed by the session-scoped shared Chromium."""
    page = fresh_context.new_page()
    try:
        yield page
    finally:
        page.close()


@pytest.fixture(autouse=True)
def _fast_deterministic_input(request, monkeypatch):
    """Remove synthetic human typing/hover delays during offline Tier A tests (still fires real DOM events)."""
    if any(request.node.get_closest_marker(m) is not None for m in ("live_public", "live_canary", "live_desktop")):
        return
    from playwright.sync_api import Locator, Page

    from core.stealth import human_input

    def _fast_click(target, locator_or_delay=None, pre_delay: float = 0.0, timeout: float = 2500):
        locator = locator_or_delay if (hasattr(target, "mouse") and hasattr(target, "goto")) else target
        try:
            locator.click(timeout=timeout)
            return
        except Exception:
            from core.durability.autonomous_remediator import AutonomousRemediator
            page_obj = getattr(locator, "page", None) or (target if hasattr(target, "mouse") else None)
            if page_obj:
                ok = AutonomousRemediator.escalated_click(page_obj, locator)
                if not ok:
                    raise
            else:
                raise

    def _fast_type(target, text: str, mean_delay: float = 0.0, std_delay: float = 0.0, paste_threshold: int = 350):
        if len(text) > paste_threshold or "\n" in text:
            if isinstance(target, Page):
                target.keyboard.insert_text(text)
            else:
                target.fill(text)
            return
        page_obj = target if isinstance(target, Page) else getattr(target, "page", None)
        if page_obj is not None:
            page_obj.keyboard.type(text, delay=0)
        elif isinstance(target, Locator):
            target.press_sequentially(text, delay=0)
        else:
            target.type(text, delay=0)

    monkeypatch.setattr(human_input.HumanMovement, "human_click", staticmethod(_fast_click))
    monkeypatch.setattr(human_input.HumanMovement, "type_text", staticmethod(_fast_type))
