"""Structured JSONL flight-recorder for universal web action tracing and KPI aggregation."""
from __future__ import annotations

import json
import logging
import threading
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from core.security.redactor import redact_data

log = logging.getLogger("core.diagnostics.trace")

DEFAULT_TRACE_PATH = Path("data") / "traces" / "steps.jsonl"


@dataclass
class StepTrace:
    """Structured telemetry record for a single perceived/executed browser action."""
    timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    mission_id: str = ""
    job_id: str = ""
    step_id: str = ""
    domain: str = ""
    route_template: str = ""
    action: str = ""
    intent: str = ""
    resolution_tier: str = ""
    locator_used: str = ""
    confidence: float = 0.0
    duration_ms: float = 0.0
    verified: bool = False
    verification_signals: list[str] = field(default_factory=list)
    console_errors: list[str] = field(default_factory=list)
    failed_requests: list[str] = field(default_factory=list)
    error_code: str = ""
    error: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


class TraceRecorder:
    """Thread-safe JSONL step trace writer with automatic secret redaction."""

    def __init__(self, trace_path: str | Path | None = None):
        self.trace_path = Path(trace_path) if trace_path else DEFAULT_TRACE_PATH
        self._lock = threading.Lock()

    def record(self, trace: StepTrace) -> None:
        try:
            payload = redact_data(asdict(trace))
            line = json.dumps(payload, ensure_ascii=False)
            with self._lock:
                self.trace_path.parent.mkdir(parents=True, exist_ok=True)
                with self.trace_path.open("a", encoding="utf-8") as fh:
                    fh.write(line + "\n")
        except (OSError, TypeError, ValueError) as exc:
            log.debug("TRACE_RECORD_FAILED error=%r", exc)

    def read_recent(self, limit: int = 200) -> list[dict[str, Any]]:
        if not self.trace_path.exists():
            return []
        try:
            lines = self.trace_path.read_text(encoding="utf-8").splitlines()
            items: list[dict[str, Any]] = []
            for raw in lines[-limit:]:
                if raw.strip():
                    items.append(json.loads(raw))
            return items
        except (OSError, json.JSONDecodeError, ValueError):
            return []

    def summarize_kpis(self, traces: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        rows = traces if traces is not None else self.read_recent(limit=5000)
        total = len(rows)
        if total == 0:
            return {
                "total_steps": 0,
                "verified_success_rate": 0.0,
                "failure_rate": 0.0,
                "median_duration_ms": 0.0,
                "tier_counts": {},
                "error_codes": {},
            }
        verified = sum(1 for r in rows if r.get("verified"))
        durations = sorted(float(r.get("duration_ms", 0.0)) for r in rows)
        mid = len(durations) // 2
        median_ms = durations[mid] if len(durations) % 2 else (durations[mid - 1] + durations[mid]) / 2.0
        tiers: dict[str, int] = {}
        errors: dict[str, int] = {}
        for r in rows:
            t = r.get("resolution_tier") or "unknown"
            tiers[t] = tiers.get(t, 0) + 1
            ec = r.get("error_code") or ""
            if ec:
                errors[ec] = errors.get(ec, 0) + 1
        return {
            "total_steps": total,
            "verified_success_rate": round(verified / total, 4),
            "failure_rate": round((total - verified) / total, 4),
            "median_duration_ms": round(median_ms, 2),
            "tier_counts": tiers,
            "error_codes": errors,
        }


recorder = TraceRecorder()
