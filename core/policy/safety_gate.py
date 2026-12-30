"""Out-of-band SafetyGate enforcing domain policies, risk classification, dry-run, and idempotency."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from enum import StrEnum
from urllib.parse import urlparse

log = logging.getLogger("core.policy.safety_gate")


class RiskLevel(StrEnum):
    READ = "read"
    WRITE_REVERSIBLE = "write_reversible"
    IRREVERSIBLE = "irreversible"


@dataclass
class SafetyDecision:
    allowed: bool
    risk: RiskLevel
    requires_confirmation: bool = False
    reason: str = ""


_IRREVERSIBLE_RE = re.compile(
    r"\b(?:pay|purchase|checkout|charge|wire|transfer\s+money|place\s+order|delete|remove\s+account|"
    r"destroy|drop\s+table|send\s+email|send\s+message|publish|deploy\s+to\s+prod|post\s+tweet|"
    r"grant\s+admin|revoke\s+access|confirm\s+order|unsubscribe)\b",
    re.IGNORECASE,
)
_WRITE_RE = re.compile(
    r"\b(?:create|add|update|edit|save|submit|upload|toggle|check|uncheck|enable|disable|fill|type|select|rename|move)\b",
    re.IGNORECASE,
)


def classify_risk(action: str, intent: str = "") -> RiskLevel:
    blob = f"{action} {intent}".strip()
    if _IRREVERSIBLE_RE.search(blob):
        return RiskLevel.IRREVERSIBLE
    if action in ("type", "fill", "select", "toggle", "check", "upload") or _WRITE_RE.search(blob):
        return RiskLevel.WRITE_REVERSIBLE
    return RiskLevel.READ


class SafetyGate:
    """Enforces domain allow/deny lists, irreversible action confirmation, and dry-run mode."""

    def __init__(
        self,
        *,
        allowed_domains: list[str] | None = None,
        denied_domains: list[str] | None = None,
        confirm_irreversible: bool = True,
        dry_run: bool = False,
    ):
        self.allowed_domains = {d.lower().lstrip(".") for d in (allowed_domains or []) if d}
        self.denied_domains = {d.lower().lstrip(".") for d in (denied_domains or []) if d}
        self.confirm_irreversible = confirm_irreversible
        self.dry_run = dry_run
        self._executed_idempotency_keys: set[str] = set()

    @staticmethod
    def _domain_matches(host: str, pattern: str) -> bool:
        h = host.lower().split(":")[0]
        return h == pattern or h.endswith("." + pattern)

    def check_url(self, url: str) -> SafetyDecision:
        parsed = urlparse(url or "")
        host = parsed.netloc.lower().split(":")[0]
        if parsed.scheme and parsed.scheme not in ("http", "https", "about", "data"):
            return SafetyDecision(allowed=False, risk=RiskLevel.IRREVERSIBLE, reason=f"Blocked scheme '{parsed.scheme}'")
        if host:
            for d in self.denied_domains:
                if self._domain_matches(host, d):
                    return SafetyDecision(allowed=False, risk=RiskLevel.IRREVERSIBLE, reason=f"Domain '{host}' is denied by policy")
            if self.allowed_domains and not any(self._domain_matches(host, a) for a in self.allowed_domains):
                return SafetyDecision(allowed=False, risk=RiskLevel.IRREVERSIBLE, reason=f"Domain '{host}' is outside allowlist")
        return SafetyDecision(allowed=True, risk=RiskLevel.READ, reason="URL permitted")

    def check_action(
        self,
        url: str,
        action: str,
        intent: str = "",
        *,
        idempotency_key: str = "",
        operator_approved: bool = False,
        confirm_mutating: bool = False,
    ) -> SafetyDecision:
        url_dec = self.check_url(url)
        if not url_dec.allowed:
            return url_dec

        if idempotency_key and idempotency_key in self._executed_idempotency_keys:
            return SafetyDecision(allowed=False, risk=RiskLevel.IRREVERSIBLE, reason=f"Duplicate idempotency_key '{idempotency_key}'")

        risk = classify_risk(action, intent)
        # On a sensitive surface, ambiguous clicks and keyboard submits need a decision too.
        guarded = confirm_mutating and (
            risk != RiskLevel.READ or action in {"click", "press", "submit", "drag", "capability"}
            or (action == "auto" and not re.match(r"^(?:extract|scrape|scroll|wait)\b", intent.strip(), re.IGNORECASE))
        )
        if guarded and risk == RiskLevel.READ:
            risk = RiskLevel.WRITE_REVERSIBLE
        if self.dry_run and risk != RiskLevel.READ:
            return SafetyDecision(allowed=False, risk=risk, reason="Dry-run mode blocks mutating actions")

        if guarded and not operator_approved:
            return SafetyDecision(False, risk, requires_confirmation=True, reason="Sensitive page requires confirmation")
        if risk == RiskLevel.IRREVERSIBLE and self.confirm_irreversible and not operator_approved:
            return SafetyDecision(
                allowed=False,
                risk=risk,
                requires_confirmation=True,
                reason=f"Irreversible action '{intent or action}' requires explicit operator confirmation",
            )

        return SafetyDecision(allowed=True, risk=risk, reason="Action permitted")

    def mark_executed(self, idempotency_key: str) -> None:
        if idempotency_key:
            self._executed_idempotency_keys.add(idempotency_key)
