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
