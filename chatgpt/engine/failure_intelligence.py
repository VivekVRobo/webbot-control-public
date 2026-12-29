"""
Instagram Posts AI Studio - Failure Intelligence & Reliability Reporter
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from chatgpt.config import EngineConfig


@dataclass
class FailureFingerprint:
    failure_code: str
    component: str
    exception_type: str
    ui_state: str
    worker_id: str
    run_id: str
    job_id: str
    prompt_hash: str
    requested_ratio: str
    actual_ratio: str | None = None
    attempt_number: int = 1
    recovery_action: str = "RETRY"
    timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat())


@dataclass
class ReliabilityMetrics:
    total_jobs: int = 0
    initial_failures: int = 0
    recovered_jobs: int = 0
    terminal_failures: int = 0
    dom_recoveries: int = 0
    ab_extractions: int = 0
    aspect_adaptations: int = 0
    browser_restarts: int = 0
    prompt_healings: int = 0

    @property
    def initial_failure_rate(self) -> float:
        return (self.initial_failures / self.total_jobs * 100) if self.total_jobs > 0 else 0.0

    @property
    def recovery_success_rate(self) -> float:
        return (self.recovered_jobs / self.initial_failures * 100) if self.initial_failures > 0 else 100.0

    @property
    def terminal_failure_rate(self) -> float:
        return (self.terminal_failures / self.total_jobs * 100) if self.total_jobs > 0 else 0.0


class FailureIntelligenceStore:
    """Stores machine-readable failure fingerprints and outputs reliability reports."""

    def __init__(self, config: EngineConfig):
        self.config = config
        self.metrics = ReliabilityMetrics()

    def record_fingerprint(self, fp: FailureFingerprint) -> Path:
        """Saves a machine-readable failure fingerprint JSON file to failed/metadata/."""
        safe_name = f"{fp.job_id}__{fp.timestamp.replace(':', '').replace('-', '')[:15]}.json"
        target = self.config.failed_dir / "metadata" / safe_name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(asdict(fp), indent=2, ensure_ascii=False), encoding="utf-8")
        return target

    def generate_report(self) -> dict[str, Any]:
        """Generates structured Engine Reliability Report."""
        return {
            "timestamp": datetime.now(UTC).isoformat(),
            "metrics": {
                "total_jobs": self.metrics.total_jobs,
                "initial_failures": self.metrics.initial_failures,
                "recovered_jobs": self.metrics.recovered_jobs,
                "terminal_failures": self.metrics.terminal_failures,
                "initial_failure_rate_pct": round(self.metrics.initial_failure_rate, 2),
                "recovery_success_rate_pct": round(self.metrics.recovery_success_rate, 2),
                "terminal_failure_rate_pct": round(self.metrics.terminal_failure_rate, 2),
            },
            "recovery_breakdown": {
                "dom_recoveries": self.metrics.dom_recoveries,
                "ab_extractions": self.metrics.ab_extractions,
                "aspect_adaptations": self.metrics.aspect_adaptations,
                "browser_restarts": self.metrics.browser_restarts,
                "prompt_healings": self.metrics.prompt_healings,
            },
        }
