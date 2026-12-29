"""
ChatGPT Automation Engine — Tier 2 Quality Data Models

Shared dataclasses for prompt analysis and visual quality scores.
Kept in models/ so engine/tier2/ and jobs.py can import without circular deps.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

# ---------------------------------------------------------------------------
# Prompt Quality
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class PromptIssue:
    """A single detected issue in a prompt."""
    code: str           # e.g. MISSING_DEITY_IDENTITY, LIGHTING_CONFLICT
    severity: Literal["WARN", "ERROR"]
    detail: str         # Human-readable explanation


@dataclass(frozen=True)
class PromptQualityReport:
    """Result of PromptQualityAnalyzer.analyze()."""
    status: Literal["PROMPT_VALID", "PROMPT_WARN", "PROMPT_INVALID"]
    issues: list[PromptIssue]
    word_count: int
    has_subject_identity: bool = True
    has_negative_constraints: bool = True
    has_format_spec: bool = True

    @property
    def has_deity_identity(self) -> bool:
        """Backwards compatibility alias for has_subject_identity."""
        return self.has_subject_identity

    @property
    def is_submittable(self) -> bool:
        """PROMPT_INVALID blocks submission; WARN and VALID proceed."""
        return self.status != "PROMPT_INVALID"


# ---------------------------------------------------------------------------
# Visual Quality
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class QualityReport:
    """Result of VisualQualityEvaluator.evaluate()."""
    job_id: str
    artifact_path: str
    technical_score: float      # 0.0–1.0
    resolution_score: float     # 0.0–1.0
    sharpness_score: float      # 0.0–1.0
    brightness_score: float     # 0.0–1.0
    contrast_score: float       # 0.0–1.0
    format_score: float         # 0.0–1.0
    overall_score: float        # weighted mean of above
    flags: list[str]            # e.g. ["LOW_SHARPNESS", "UNDEREXPOSED"]
    evaluated_at: str           # ISO-8601 UTC

    @property
    def is_acceptable(self) -> bool:
        return len(self.flags) == 0
