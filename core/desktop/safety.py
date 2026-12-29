"""Desktop SafetyGate reusing core.policy.safety_gate.SafetyDecision and RiskLevel."""
from __future__ import annotations

import re
from pathlib import Path

from core.policy.safety_gate import RiskLevel, SafetyDecision, classify_risk

_RISKY_APP_RE = re.compile(
    r"\b(?:regedit|diskpart|format|bcdedit|powershell|pwsh|cmd|wt|terminal|taskmgr|mmc|gpedit|services\.msc)\b",
    re.IGNORECASE,
)
_RISKY_HOTKEY_RE = re.compile(
    r"(?:\bwin\+r\b|\bctrl\+shift\+del\b|\bshift\+del(?:ete)?\b|\balt\+f4\b|\bdelete\b|\brm\s+-rf\b|\bdel\s+/f\b)",
    re.IGNORECASE,
)
_DESTRUCTIVE_DESKTOP_RE = re.compile(
    r"\b(?:delete|remove|uninstall|format|shutdown|restart|logoff|empty\s+recycle|overwrite|send|publish|pay|purchase)\b",
    re.IGNORECASE,
)


class DesktopSafetyGate:
    """Enforces app allow/deny lists, dry-run mode, and confirmation for destructive OS/UI actions."""

    def __init__(
        self,
        *,
        allowed_apps: list[str] | None = None,
        denied_apps: list[str] | None = None,
        confirm_irreversible: bool = True,
        dry_run: bool = False,
    ):
        self.allowed_apps = {a.lower().strip() for a in (allowed_apps or []) if a.strip()}
        self.denied_apps = {a.lower().strip() for a in (denied_apps or []) if a.strip()}
        self.confirm_irreversible = confirm_irreversible
        self.dry_run = dry_run

    def check_launch(self, app_or_exe: str, *, operator_approved: bool = False) -> SafetyDecision:
        name = Path(app_or_exe or "").name.lower()
        stem = Path(app_or_exe or "").stem.lower()
        if name in self.denied_apps or stem in self.denied_apps:
            return SafetyDecision(allowed=False, risk=RiskLevel.IRREVERSIBLE, reason=f"App '{name}' is denied by policy")
        if self.allowed_apps and not ({name, stem} & self.allowed_apps):
            return SafetyDecision(allowed=False, risk=RiskLevel.IRREVERSIBLE, reason=f"App '{name}' is outside allowlist")
        if self.dry_run:
            return SafetyDecision(allowed=False, risk=RiskLevel.WRITE_REVERSIBLE, reason="Dry-run mode blocks launching apps")
        if _RISKY_APP_RE.search(app_or_exe or "") and self.confirm_irreversible and not operator_approved:
            return SafetyDecision(
                allowed=False,
                risk=RiskLevel.IRREVERSIBLE,
                requires_confirmation=True,
                reason=f"Launching privileged/shell app '{app_or_exe}' requires explicit confirmation",
            )
        return SafetyDecision(allowed=True, risk=RiskLevel.WRITE_REVERSIBLE, reason="Launch permitted")

    def check_action(
        self,
        window_title: str,
        action: str,
        target: str = "",
        *,
        operator_approved: bool = False,
    ) -> SafetyDecision:
        blob = f"{action} {target}".strip()
        risk = classify_risk(action, target)
        if _RISKY_HOTKEY_RE.search(blob) or _DESTRUCTIVE_DESKTOP_RE.search(blob):
            risk = RiskLevel.IRREVERSIBLE

        if self.dry_run and risk != RiskLevel.READ:
            return SafetyDecision(allowed=False, risk=risk, reason="Dry-run mode blocks mutating desktop actions")

        if risk == RiskLevel.IRREVERSIBLE and self.confirm_irreversible and not operator_approved:
            return SafetyDecision(
                allowed=False,
                risk=risk,
                requires_confirmation=True,
                reason=f"Irreversible desktop action '{blob}' on '{window_title}' requires explicit confirmation",
            )
        return SafetyDecision(allowed=True, risk=risk, reason="Desktop action permitted")
