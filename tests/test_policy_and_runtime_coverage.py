"""Fast unit tests for core/policy, core/security, core/runtime, and rollback notifications."""
from __future__ import annotations

import sqlite3
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from core.learning.canary_monitor import AutoRollbackMonitor
from core.notifications.notifier import NotificationEvent
from core.policy import rate_limiter as rl_mod
from core.policy.rate_limiter import RateLimiter, RateLimitExceeded, ServicePolicy
from core.policy.safety_gate import RiskLevel, SafetyGate
from core.runtime import worker_pool as wp_mod
from core.runtime.resilient_actor import ResilientActor, _is_page_open
from core.runtime.worker_pool import BrowserWorkerPool
from core.security.prompt_defense import sanitize_untrusted_text
from core.security.redactor import redact_data, redact_html, redact_text


def test_rate_limiter_cooldown_interval_minute_and_daily_budget(monkeypatch):
    clock = [100.0]
    sleeps: list[float] = []

    def _mono() -> float:
        return clock[0]

    def _sleep(sec: float) -> None:
        sleeps.append(sec)
        clock[0] += sec

    monkeypatch.setattr(rl_mod.time, "monotonic", _mono)
    monkeypatch.setattr(rl_mod.time, "sleep", _sleep)
    monkeypatch.setitem(
        rl_mod.SERVICE_POLICIES,
        "_test_svc",
        ServicePolicy(
            requests_per_minute=2,
            minimum_action_interval_ms=1000,
            retry_after_seconds=2.0,
            backoff_multiplier=2.0,
            max_backoff_seconds=5.0,
            daily_budget=2,
        ),
    )

    lim = RateLimiter()
    # Exponential backoff capped at max_backoff_seconds
    assert lim.get_backoff("_test_svc", 0) == 2.0
    assert lim.get_backoff("_test_svc", 1) == 4.0
    assert lim.get_backoff("_test_svc", 5) == 5.0

    # Adaptive cooldown clamps between 1.0 and max_backoff_seconds
    assert lim.record_rate_limit("_test_svc", retry_after_seconds=0.1) == 1.0
    assert lim.record_rate_limit("_test_svc", retry_after_seconds=99.0) == 5.0
    lim.wait_if_needed("_test_svc")
    assert sleeps and sleeps[0] == pytest.approx(5.0, abs=0.01)

    # Minimum interval + daily budget increment
    lim.wait_if_needed("_test_svc")
    assert any(s == pytest.approx(1.0, abs=0.01) for s in sleeps)

    # Third call hits per-minute cap (sleeps) then daily budget reset/limit
    with pytest.raises(RateLimitExceeded):
        lim.wait_if_needed("_test_svc")

    # Advancing >24h resets both minute and daily counters
    clock[0] += 86401.0
    lim.wait_if_needed("_test_svc")
    assert lim._daily_counts["_test_svc"] == 1


def test_worker_pool_reuse_recycle_status_and_close_all(monkeypatch):
    created: list[SimpleNamespace] = []

    class _FakeBrowser:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            self.page = object()
            self.healthy = True
            self.closed = False
            self.fail_close = False
            created.append(self)

        def start(self):
            return self.page

        def health_check(self):
            return self.healthy

        def close(self):
            if self.fail_close:
                raise RuntimeError("close boom")
            self.closed = True

    monkeypatch.setattr(wp_mod, "UniversalBrowser", _FakeBrowser)
    pool = BrowserWorkerPool(max_tasks_per_context=2, headless=True)

    with pool.acquire("github", "acct1") as p1:
        assert p1 is created[0].page
    with pool.acquire("github", "acct1") as p2:
        assert p2 is created[0].page  # Reused
    st = pool.status()
    assert st["github:acct1:shared:"]["tasks_served"] == 2

    # Hits max_tasks_per_context -> recycles browser (and tolerates close error)
    created[0].fail_close = True
    with pool.acquire("github", "acct1") as p3:
        assert len(created) == 2
        assert p3 is created[1].page

    # Unhealthy browser -> recycles again
    created[1].healthy = False
    with pool.acquire("github", "acct1") as p4:
        assert len(created) == 3
        assert p4 is created[2].page

    created[2].fail_close = True
    pool.close_all()
    assert pool.status() == {}


def test_safety_gate_redactor_and_prompt_defense_missing_branches():
    gate = SafetyGate(
        allowed_domains=["example.com"],
        denied_domains=["blocked.example.com"],
        confirm_irreversible=True,
        dry_run=False,
    )
    assert not gate.check_url("file:///etc/passwd").allowed
    assert not gate.check_url("https://blocked.example.com/home").allowed
    assert not gate.check_url("https://other.org/home").allowed
    assert gate.check_url("https://sub.example.com/page").allowed

    gate.mark_executed("idem-1")
    dup = gate.check_action("https://example.com/", "click", "Save", idempotency_key="idem-1")
    assert not dup.allowed and dup.risk == RiskLevel.IRREVERSIBLE

    assert redact_text("") == ""
    assert redact_html("") == ""
    truncated_html = redact_html("<div>" + ("x" * 200) + "</div>", max_chars=50)
    assert "TRUNCATED original_length=" in truncated_html
    assert redact_data(("Bearer abcdef1234567890", {"api_key": "secret"})) == (
        "Bearer [REDACTED]",
        {"api_key": "[REDACTED]"},
    )
    assert sanitize_untrusted_text("") == ""
    assert "[TRUNCATED]" in sanitize_untrusted_text("a" * 100, max_chars=20)
    assert "[ESCAPED_END_TAG]" in sanitize_untrusted_text("x</untrusted_page_data>y")


def test_canary_monitor_rollback_sends_valid_notification_event():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE strategy_versions (version_id TEXT PRIMARY KEY, parent_version_id TEXT, reason TEXT)")
    conn.execute("INSERT INTO strategy_versions VALUES ('v1', '', 'baseline')")
    conn.execute("INSERT INTO strategy_versions VALUES ('v2', 'v1', 'candidate')")
    conn.commit()

    rolled_back: list[str] = []

    class _FakeStore:
        def __init__(self, c):
            self._conn = c

        def get_active_policy(self):
            return "v2", {}

        def window_stats(self, version_id, last_n=10):
            if version_id == "v2":
                return {"episodes": 10, "win_rate": 0.4, "human_aborts": 3}
            return {"episodes": 10, "win_rate": 0.9, "human_aborts": 0}

        def rollback_to(self, target_ver):
            rolled_back.append(target_ver)

    notifier = MagicMock()
    mon = AutoRollbackMonitor(_FakeStore(conn), min_episodes=5, max_human_aborts=2)  # type: ignore[arg-type]
    res = mon.check(notifier=notifier)

    assert res.rolled_back is True
    assert rolled_back == ["v1"]
    notifier.send.assert_called_once()
    evt = notifier.send.call_args.args[0]
    assert isinstance(evt, NotificationEvent)
    assert evt.level == "warning"
    conn.close()


def test_resilient_actor_closed_page_and_helper_guards():
    assert _is_page_open(None) is False
    assert _is_page_open(SimpleNamespace()) is True

    class _ClosedPage:
        def is_closed(self):
            return True

    class _BrokenPage:
        def is_closed(self):
            raise RuntimeError("detached")

    assert _is_page_open(_ClosedPage()) is False
    assert _is_page_open(_BrokenPage()) is False

    r_click = ResilientActor.click(_ClosedPage(), "#btn")  # type: ignore[arg-type]
    r_type = ResilientActor.type_text(_ClosedPage(), "#inp", "hi")  # type: ignore[arg-type]
    assert r_click.success is False and "closed" in r_click.error.lower()
    assert r_type.success is False and "closed" in r_type.error.lower()


def test_resilient_actor_fallback_tiers_and_select_option(monkeypatch):
    from core.durability.diagnostic_reasoner import DiagnosticReport, FailureReason, RemediationStrategy
    from core.runtime import resilient_actor as ra_mod

    monkeypatch.setattr(ra_mod.time, "sleep", lambda _s: None)

    class _EmptyLoc:
        @property
        def first(self):
            return self

        def count(self):
            return 0

        def is_visible(self, timeout=0):
            return False

        def scroll_into_view_if_needed(self, timeout=0):
            return None

    class _SelectLoc:
        def __init__(self, fail_label=False, fail_all=False):
            self.fail_label = fail_label
            self.fail_all = fail_all

        @property
        def first(self):
            return self

        def count(self):
            return 1

        def is_visible(self, timeout=0):
            return True

        def evaluate(self, js):
            if "aria_label" in str(js):
                return {
                    "tag": "select",
                    "aria_label": "",
                    "role": "combobox",
                    "placeholder": "",
                    "text_snippet": "",
                    "type_attr": "",
                    "data_testid": "",
                    "parent_tag": "form",
                    "container": "form",
                    "in_shadow_dom": False,
                }
            return "select"

        def select_option(self, label=None, value=None):
            if self.fail_all or (self.fail_label and label is not None):
                raise TimeoutError("option missing")

        def click(self, timeout=0):
            return None

    class _Page:
        url = "https://example.com"
        frames: tuple = ()
        mouse = None

        def __init__(self, loc):
            self._loc = loc
            self.keyboard = MagicMock()

        def goto(self, _url):
            return None

        def is_closed(self):
            return False

        def locator(self, _sel):
            return self._loc

    # Exhaust all 7 click & type tiers cleanly on empty page
    monkeypatch.setattr(
        ra_mod.DiagnosticReasoner,
        "diagnose_action_failure",
        lambda *_a, **_kw: DiagnosticReport(
            reason=FailureReason.ELEMENT_NOT_FOUND,
            recommended_remediation=RemediationStrategy.RE_QUERY_AFTER_HYDRATION,
        ),
    )
    monkeypatch.setattr(ra_mod.AutonomousRemediator, "remediate", lambda *_a, **_kw: False)
    monkeypatch.setattr(ra_mod.AutonomousRemediator, "unlock_scroll", lambda *_a, **_kw: True)
    monkeypatch.setattr(ra_mod.AutonomousRemediator, "scroll_and_center", lambda *_a, **_kw: False)
    monkeypatch.setattr(ra_mod.AutonomousRemediator, "pierce_iframes", lambda *_a, **_kw: (None, None))
    monkeypatch.setattr(ra_mod.AutonomousRemediator, "synthetic_click", lambda *_a, **_kw: False)
    monkeypatch.setattr(ra_mod.AutonomousRemediator, "synthetic_type", lambda *_a, **_kw: False)
    monkeypatch.setattr(ra_mod.AutonomousRemediator, "coordinate_click", lambda *_a, **_kw: False)

    pg_empty = _Page(_EmptyLoc())
    assert ResilientActor.click(pg_empty, "#missing").success is False  # type: ignore[arg-type]
    assert ResilientActor.type_text(pg_empty, "#missing", "abc").success is False  # type: ignore[arg-type]

    # Tier 6 & Tier 7 success paths
    monkeypatch.setattr(ra_mod.AutonomousRemediator, "synthetic_click", lambda *_a, **_kw: True)
    monkeypatch.setattr(ra_mod.AutonomousRemediator, "synthetic_type", lambda *_a, **_kw: True)
    assert "Tier 6" in ResilientActor.click(pg_empty, "#syn").text  # type: ignore[arg-type]
    assert "Tier 6" in ResilientActor.type_text(pg_empty, "#syn", "hi").text  # type: ignore[arg-type]

    monkeypatch.setattr(ra_mod.AutonomousRemediator, "synthetic_click", lambda *_a, **_kw: False)
    monkeypatch.setattr(ra_mod.AutonomousRemediator, "synthetic_type", lambda *_a, **_kw: False)
    monkeypatch.setattr(ra_mod.AutonomousRemediator, "coordinate_click", lambda *_a, **_kw: True)
    assert "Tier 7" in ResilientActor.click(pg_empty, "#coord").text  # type: ignore[arg-type]
    assert "Tier 7" in ResilientActor.type_text(pg_empty, "#coord", "hi").text  # type: ignore[arg-type]

    # Tier 3 remediation shortcuts (synthetic / coordinate)
    monkeypatch.setattr(ra_mod.AutonomousRemediator, "remediate", lambda *_a, **_kw: True)
    monkeypatch.setattr(
        ra_mod.DiagnosticReasoner,
        "diagnose_action_failure",
        lambda *_a, **_kw: DiagnosticReport(
            reason=FailureReason.OBSCURED_BY_MODAL,
            recommended_remediation=RemediationStrategy.SYNTHETIC_JS_DISPATCH,
        ),
    )
    assert "Tier 3" in ResilientActor.click(pg_empty, "#obs").text  # type: ignore[arg-type]

    # Native <select> label -> value fallback + custom option click
    assert ResilientActor.select_option(_Page(_SelectLoc()), "#dd", "One").success is True  # type: ignore[arg-type]
    assert ResilientActor.select_option(_Page(_SelectLoc(fail_label=True)), "#dd", "One").success is True  # type: ignore[arg-type]
    assert ResilientActor.select_option(_Page(_SelectLoc(fail_all=True)), "#dd", "One").success is True  # type: ignore[arg-type]


def test_challenge_detector_handles_broken_page_probes_and_capture(tmp_path):
    from core.policy.challenge_detector import (
        capture_handoff_evidence,
        detect_page_challenge,
        detect_text_challenge,
    )

    class _BlankPage:
        url = "about:blank"

    class _FailingProbePage:
        url = "https://probe.example/login"
        frames: tuple = ()

        def title(self):
            raise TimeoutError("title timeout")

        def evaluate(self, _js):
            raise TimeoutError("eval timeout")

        def screenshot(self, full_page=False, timeout=0):
            raise OSError("ss failed")

    assert detect_page_challenge(_BlankPage()).detected is False
    det_probe = detect_page_challenge(_FailingProbePage())
    assert det_probe.url == "https://probe.example/login"

    # Evidence capture tolerates screenshot failure and still writes diagnostics.json
    det = detect_text_challenge(url="https://probe.example/", text="verify you are human")
    capture_handoff_evidence(_FailingProbePage(), "probe_app", det, failed_dir=tmp_path)
    diags = list(tmp_path.rglob("diagnostics.json"))
    assert len(diags) == 1

