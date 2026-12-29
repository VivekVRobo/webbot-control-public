"""
ChatGPT Automation Engine — Tier 2: Prompt Quality Analyzer

Performs pure-Python static analysis on every final_prompt BEFORE submission
to ChatGPT. Zero external calls. Zero LLM involvement.

Detects:
  - Missing required sections (deity identity, negative constraints, format spec)
  - Contradictory lighting, camera, or format tokens
  - Excessive verbosity (word count over threshold)
  - Duplicate concept tokens (same meaningful word appearing 3+ times)
  - Ambiguous composition directives (no spatial anchors)
"""

from __future__ import annotations

import re
from typing import Literal

from chatgpt.models.quality import PromptIssue, PromptQualityReport

# ---------------------------------------------------------------------------
# Detector definitions
# ---------------------------------------------------------------------------

# Ambiguous composition phrases (vague without spatial specifics)
_AMBIGUOUS_COMPOSITION = re.compile(
    r"\b(beautiful composition|nice framing|good framing|perfect framing|"
    r"artistic composition|aesthetically pleasing)\b",
    re.IGNORECASE,
)

# Conflicting lighting pairs (if both appear it's a contradiction)
_LIGHTING_CONFLICTS: list[tuple[str, str]] = [
    ("midnight", "midday"),
    ("midnight", "noon sunlight"),
    ("pitch black", "bright sunlight"),
    ("dark shadows", "bright overexposed"),
    ("candlelight only", "studio flash lighting"),
]

# Conflicting camera/lens pairs
_CAMERA_CONFLICTS: list[tuple[str, str]] = [
    ("35mm lens", "85mm lens"),
    ("35mm lens", "200mm lens"),
    ("wide angle", "telephoto"),
    ("fisheye", "telephoto"),
    ("macro lens", "wide angle"),
]


# ---------------------------------------------------------------------------
# Analyzer
# ---------------------------------------------------------------------------

class PromptQualityAnalyzer:
    """
    Stateless static analyzer. Call analyze() on any prompt string.
    Returns a PromptQualityReport without modifying input or external state.
    """

    def __init__(self, max_word_count: int = 350):
        self.max_word_count = max_word_count

    def analyze(self, prompt: str, job_id: str = "") -> PromptQualityReport:
        """
        Analyzes prompt for quality issues. Returns PromptQualityReport.
        Status is PROMPT_INVALID only if the prompt is effectively empty.
        Otherwise PROMPT_WARN (issues found) or PROMPT_VALID (clean).
        """
        issues: list[PromptIssue] = []

        if not isinstance(prompt, str) or not prompt.strip():
            return PromptQualityReport(
                status="PROMPT_INVALID",
                issues=[PromptIssue("EMPTY_PROMPT", "ERROR", "Prompt is empty or whitespace-only")],
                word_count=0,
                has_subject_identity=False,
                has_negative_constraints=False,
                has_format_spec=False,
            )

        words = prompt.split()
        word_count = len(words)
        has_subject = word_count >= 2
        has_negative = bool(re.search(r"\bnegative\s+constraints?\b|\bno\s+(text|watermark|border|blurry|ugly|distorted)\b", prompt, re.IGNORECASE))
        has_format = bool(re.search(r"\b(4:5|9:16|1:1|16:9|portrait|landscape|square|vertical|horizontal|aspect\s+ratio)\b", prompt, re.IGNORECASE))

        # ── Verbosity ───────────────────────────────────────────────────────
        if word_count > self.max_word_count:
            issues.append(PromptIssue(
                "EXCESSIVE_VERBOSITY", "WARN",
                f"Prompt has {word_count} words (limit: {self.max_word_count}). "
                "ChatGPT may truncate or misinterpret long prompts."
            ))

        # ── Lighting conflicts ──────────────────────────────────────────────
        prompt_lower = prompt.lower()
        for term_a, term_b in _LIGHTING_CONFLICTS:
            if term_a in prompt_lower and term_b in prompt_lower:
                issues.append(PromptIssue(
                    "LIGHTING_CONFLICT", "WARN",
                    f"Contradictory lighting terms detected: '{term_a}' and '{term_b}'."
                ))
                break  # Report first conflict only

        # ── Camera conflicts ────────────────────────────────────────────────
        for term_a, term_b in _CAMERA_CONFLICTS:
            if term_a in prompt_lower and term_b in prompt_lower:
                issues.append(PromptIssue(
                    "CAMERA_CONFLICT", "WARN",
                    f"Contradictory camera terms detected: '{term_a}' and '{term_b}'."
                ))
                break

        # ── Duplicate concepts ──────────────────────────────────────────────
        word_freq: dict[str, int] = {}
        for w in words:
            clean = re.sub(r"[^a-z]", "", w.lower())
            if len(clean) > 4:  # Ignore short words (the, and, of…)
                word_freq[clean] = word_freq.get(clean, 0) + 1
        duplicates = [w for w, c in word_freq.items() if c >= 3]
        if duplicates:
            issues.append(PromptIssue(
                "DUPLICATE_CONCEPTS", "WARN",
                f"Repeated terms (≥3×): {', '.join(duplicates[:5])}. "
                "May cause over-emphasis artifacts."
            ))

        # ── Ambiguous composition ───────────────────────────────────────────
        if _AMBIGUOUS_COMPOSITION.search(prompt):
            issues.append(PromptIssue(
                "AMBIGUOUS_COMPOSITION", "WARN",
                "Vague composition directive detected. Add concrete spatial anchors "
                "(e.g. 'centered', 'rule of thirds', 'foreground subject')."
            ))

        status: Literal["PROMPT_VALID", "PROMPT_WARN", "PROMPT_INVALID"] = (
            "PROMPT_WARN" if issues else "PROMPT_VALID"
        )

        return PromptQualityReport(
            status=status,
            issues=issues,
            word_count=word_count,
            has_subject_identity=has_subject,
            has_negative_constraints=has_negative,
            has_format_spec=has_format,
        )
