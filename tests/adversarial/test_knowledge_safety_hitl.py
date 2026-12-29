"""Phase 2 tests: KnowledgeStore migration/invalidation, RecoveryEngine accuracy, SafetyGate, and adaptive rate limiting."""
from __future__ import annotations

import json
from pathlib import Path

from core.durability.recovery import RecoveryEngine
from core.locators.knowledge_store import KnowledgeStore, normalize_route
from core.policy.rate_limiter import RateLimiter
from core.policy.safety_gate import RiskLevel, SafetyGate
from core.runtime.context import ExecutionContext
from core.runtime.contracts import Action, RecoveryAction, StepDefinition


def test_route_normalization_and_auto_invalidation(tmp_path: Path):
    domain, route = normalize_route("https://Example.COM/items/12345/details/550e8400-e29b-41d4-a716-446655440000")
    assert domain == "example.com"
    assert route == "/items/:id/details/:uuid"

    kb = KnowledgeStore(tmp_path / "kb.db", invalidate_after_failures=2)
    try:
        kb.record_outcome("https://example.com/items/1", "click:save", "#save-btn", success=True, role="button", accessible_name="Save")
        b = kb.best_binding("https://example.com/items/999", "click:save")
        assert b is not None and b["selector"] == "#save-btn"

        # Two consecutive failures automatically invalidate the binding
        kb.record_outcome("https://example.com/items/2", "click:save", "#save-btn", success=False)
        assert kb.best_binding("https://example.com/items/3", "click:save") is not None
        kb.record_outcome("https://example.com/items/4", "click:save", "#save-btn", success=False)
        assert kb.best_binding("https://example.com/items/5", "click:save") is None
    finally:
        kb.close()


def test_legacy_json_import(tmp_path: Path):
    legacy = tmp_path / "locators_cache.json"
    legacy.write_text(json.dumps({
        "stats": {"github_com_type": {"#login_field": 3}},
        "fingerprints": {"github_com_type": {"tag": "input", "aria_label": "", "role": "textbox"}},
    }), encoding="utf-8")
    kb = KnowledgeStore(tmp_path / "kb.db")
    try:
        count = kb.import_legacy_json(legacy)
        assert count == 1
        assert len(kb.list_bindings()) == 1
    finally:
        kb.close()


def test_recovery_engine_word_boundaries_hitl_and_verify_predicate():
    rec = RecoveryEngine()
    ctx = ExecutionContext(attempt_count=0)
    safe_step = StepDefinition(step_id="s1", action=Action(type="click", target="btn"))

    # Must NOT false-positive on harmless substrings like 'author' or '1403'
    assert rec.decide("Missing author metadata on item 1403", safe_step, ctx) == RecoveryAction.RETRY_STEP
    assert rec.decide("HTTP 401 unauthorized", safe_step, ctx) == RecoveryAction.REAUTHENTICATE
    assert rec.decide("Please enter verification code (2FA)", safe_step, ctx) == RecoveryAction.PAUSE_FOR_2FA
    assert rec.decide("Cloudflare Turnstile CAPTCHA detected", safe_step, ctx) == RecoveryAction.PAUSE_FOR_CAPTCHA

    # Unsafe action pauses for explicit confirmation
    unsafe_step = StepDefinition(step_id="s2", action=Action(type="capability", target="gmail.send"))
    assert rec.decide("transient error", unsafe_step, ctx) == RecoveryAction.PAUSE_FOR_CONFIRM

    # VERIFY_BEFORE_RETRY honors predicate
    create_step = StepDefinition(step_id="s3", action=Action(type="capability", target="github.create_issue"))
    assert rec.decide("socket drop", create_step, ctx, verify_predicate=lambda: True) == RecoveryAction.RESUME_CHECKPOINT
    assert rec.decide("socket drop", create_step, ctx, verify_predicate=lambda: False) == RecoveryAction.PAUSE_FOR_OPERATOR


def test_safety_gate_and_adaptive_rate_limiter():
    gate = SafetyGate(allowed_domains=["example.com"], confirm_irreversible=True, dry_run=False)
    assert gate.check_url("https://sub.example.com/app").allowed is True
    assert gate.check_url("https://evil.org/phish").allowed is False

    d_irrev = gate.check_action("https://example.com/pay", "click", "delete account")
    assert d_irrev.allowed is False and d_irrev.requires_confirmation is True and d_irrev.risk == RiskLevel.IRREVERSIBLE

    d_ok = gate.check_action("https://example.com/pay", "click", "delete account", operator_approved=True, idempotency_key="k1")
    assert d_ok.allowed is True
    gate.mark_executed("k1")
    assert gate.check_action("https://example.com/pay", "click", "delete account", operator_approved=True, idempotency_key="k1").allowed is False

    dry_gate = SafetyGate(dry_run=True)
    assert dry_gate.check_action("https://example.com", "type", "fill form").allowed is False
    assert dry_gate.check_action("https://example.com", "click", "open help").allowed is True

    limiter = RateLimiter()
    delay = limiter.record_rate_limit("unknown-site.example", retry_after_seconds=2.5)
    assert delay == 2.5
