"""
Instagram Posts AI Studio — Tier 2: Adaptive Healer

Extends the Tier 1 AutoHealer with failure-evidence-driven strategy selection.
Maps each classified failure code to a specific, bounded prompt transformation.

Strategy table:
  REFUSAL              → semantic_healing (existing Vedic transformation rules)
  TEXT_ONLY_RESPONSE   → strengthen_devotional_qualifier
  COMPOSITION_FAILURE  → simplify_composition (strip secondary scene clutter)
  MISSING_SUBJECT      → strengthen_subject_anchoring (deity to front)
  FORMAT_ISSUE         → strengthen_framing_tokens
  EXCESSIVE_VERBOSITY  → truncate_to_core_elements
  (default)            → semantic_healing

All adaptations are bounded (max_healing_attempts), versioned, and logged.
Delegates to the existing AutoHealer for Vedic semantic transformations.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum

from chatgpt.engine.healing import AutoHealer


class AdaptiveStrategy(StrEnum):
    SEMANTIC_HEALING          = "SEMANTIC_HEALING"
    STRENGTHEN_DEVOTIONAL     = "STRENGTHEN_DEVOTIONAL"
    SIMPLIFY_COMPOSITION      = "SIMPLIFY_COMPOSITION"
    STRENGTHEN_SUBJECT        = "STRENGTHEN_SUBJECT"
    STRENGTHEN_FRAMING        = "STRENGTHEN_FRAMING"
    TRUNCATE_TO_CORE          = "TRUNCATE_TO_CORE"


# Map failure codes → strategies
_FAILURE_CODE_STRATEGY: dict[str, AdaptiveStrategy] = {
    "REFUSAL":              AdaptiveStrategy.SEMANTIC_HEALING,
    "CONTENT_POLICY":       AdaptiveStrategy.SEMANTIC_HEALING,
    "TEXT_ONLY_RESPONSE":   AdaptiveStrategy.STRENGTHEN_DEVOTIONAL,
    "COMPOSITION_FAILURE":  AdaptiveStrategy.SIMPLIFY_COMPOSITION,
    "MISSING_SUBJECT":      AdaptiveStrategy.STRENGTHEN_SUBJECT,
    "FORMAT_ISSUE":         AdaptiveStrategy.STRENGTHEN_FRAMING,
    "ASPECT_RATIO_MISMATCH":AdaptiveStrategy.STRENGTHEN_FRAMING,
    "EXCESSIVE_VERBOSITY":  AdaptiveStrategy.TRUNCATE_TO_CORE,
    "LOW_OVERALL_QUALITY":  AdaptiveStrategy.SIMPLIFY_COMPOSITION,
}

# Framing tokens to inject when strengthening format
_FORMAT_FRAMING_TOKENS = (
    "centered sacred devotional composition, "
    "vertical portrait framing, balanced focal point, "
    "Instagram devotional feed aspect ratio 4:5"
)

# Maximum words to keep when truncating
_TRUNCATE_MAX_WORDS = 200


@dataclass(frozen=True)
class AdaptiveHealingResult:
    healed: bool
    original_prompt: str
    healed_prompt: str
    strategy: AdaptiveStrategy
    healing_reason: str
    applied_rules: list[str]
    attempt_number: int


class AdaptiveHealer:
    """
    Selects and applies the most appropriate healing strategy for a given
    failure code. Delegates Vedic semantic transformations to AutoHealer.
    Bounded by max_healing_attempts (default: 2).
    """

    def __init__(self, max_healing_attempts: int = 2):
        self.max_healing_attempts = max_healing_attempts
        self._base_healer = AutoHealer(max_healing_attempts)

    def can_heal(self, healing_attempt_count: int) -> bool:
        return healing_attempt_count < self.max_healing_attempts

    def adapt_prompt(
        self,
        prompt: str,
        failure_code: str,
        attempt_number: int,
        framing_tokens: str = "",
    ) -> AdaptiveHealingResult:
        """
        Select strategy from failure_code and apply bounded transformation.
        """
        strategy = _FAILURE_CODE_STRATEGY.get(
            failure_code.upper(), AdaptiveStrategy.SEMANTIC_HEALING
        )

        healed, applied_rules = self._apply_strategy(
            prompt, strategy, framing_tokens or _FORMAT_FRAMING_TOKENS
        )

        return AdaptiveHealingResult(
            healed=healed != prompt,
            original_prompt=prompt,
            healed_prompt=healed,
            strategy=strategy,
            healing_reason=failure_code,
            applied_rules=applied_rules,
            attempt_number=attempt_number,
        )

    def _apply_strategy(
        self, prompt: str, strategy: AdaptiveStrategy, framing_tokens: str
    ) -> tuple[str, list[str]]:
        """Returns (healed_prompt, applied_rules_list)."""

        if strategy == AdaptiveStrategy.SEMANTIC_HEALING:
            result = self._base_healer.heal_prompt(prompt, "REFUSAL", 1)
            return result.healed_prompt, result.applied_rules

        if strategy == AdaptiveStrategy.STRENGTHEN_DEVOTIONAL:
            qualifier = (
                "A sacred, auspicious, divinely radiant devotional temple artwork: "
            )
            if not prompt.startswith(qualifier):
                return qualifier + prompt.strip(), ["DEVOTIONAL_QUALIFIER_PREPENDED"]
            return prompt, ["DEVOTIONAL_QUALIFIER_ALREADY_PRESENT"]

        if strategy == AdaptiveStrategy.SIMPLIFY_COMPOSITION:
            # Remove secondary scene descriptors (parenthetical and after-comma clauses)
            simplified = re.sub(r"\([^)]{20,}\)", "", prompt)
            simplified = re.sub(r",\s*[^,]{40,}(?=,|$)", "", simplified)
            simplified = re.sub(r"\s{2,}", " ", simplified).strip()
            return simplified, ["SECONDARY_SCENE_DETAILS_REMOVED"]

        if strategy == AdaptiveStrategy.STRENGTHEN_SUBJECT:
            # Move first deity mention to very front of prompt
            deity_pattern = re.compile(
                r"\b(lord|goddess|devi|deva|shiva|vishnu|krishna|durga|kali|"
                r"ganesha|lakshmi|saraswati|rama|hanuman|brahma|parvati|radha)\b",
                re.IGNORECASE,
            )
            match = deity_pattern.search(prompt)
            if match:
                deity = match.group(0)
                prefix = f"SUBJECT: {deity.title()} — prominent, centered, fully visible. "
                return prefix + prompt, ["DEITY_SUBJECT_ANCHORED_FRONT"]
            return prompt, ["NO_DEITY_FOUND_FOR_ANCHORING"]

        if strategy == AdaptiveStrategy.STRENGTHEN_FRAMING:
            if framing_tokens not in prompt:
                return prompt.rstrip(".") + f"\n\n{framing_tokens}.", ["FRAMING_TOKENS_APPENDED"]
            return prompt, ["FRAMING_TOKENS_ALREADY_PRESENT"]

        if strategy == AdaptiveStrategy.TRUNCATE_TO_CORE:
            words = prompt.split()
            if len(words) > _TRUNCATE_MAX_WORDS:
                truncated = " ".join(words[:_TRUNCATE_MAX_WORDS])
                return truncated + " [condensed]", ["PROMPT_TRUNCATED_TO_CORE"]
            return prompt, ["TRUNCATION_NOT_NEEDED"]

        # Fallback
        result = self._base_healer.heal_prompt(prompt, "GENERIC", 1)
        return result.healed_prompt, result.applied_rules
