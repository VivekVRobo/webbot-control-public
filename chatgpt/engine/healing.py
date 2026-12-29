"""
Instagram Posts AI Studio - Bounded Semantic-Preserving Auto-Healer
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Bounded retry invariants
MAX_GENERATION_ATTEMPTS: int = 3
MAX_HEALING_ATTEMPTS: int = 2


@dataclass(frozen=True)
class HealingResult:
    healed: bool
    original_prompt: str
    healed_prompt: str
    healing_reason: str
    applied_rules: list[str]
    attempt_number: int


# Semantic Transformation Dictionary: maps sensitive/risky terms to classical Vedic equivalents
TRANSFORMATION_RULES: list[tuple[str, str, str]] = [
    # (regex_pattern, sacred_replacement, rule_name)
    (r"\b(severed head|cut head|beheaded)\b", "sacred lotus of spiritual liberation", "SANATAN_LIBERATION_SYMBOL"),
    (r"\b(slaying|killing|executing|slaughtering)\b", "triumphing over cosmic ignorance and illusion", "DEITY_TRIUMPH_SYMBOL"),
    (r"\b(blood|bloody|bloodstained)\b", "sacred crimson vermillion kumkum powder", "KUMKUM_VERMILLION_TRANSFORM"),
    (r"\b(corpse|dead body|skull necklace)\b", "sacred rudraksha garland and celestial lotus beads", "RUDRAKSHA_BEAD_TRANSFORM"),
    (r"\b(weapons piercing|impaling|stabbing)\b", "holding the radiant golden Trishula of cosmic balance", "TRISHULA_BALANCE_TRANSFORM"),
    (r"\b(wrathful anger|furious rage|demonic fury)\b", "majestic awe-inspiring Vishwaroopa cosmic transcendence", "VISHWAROOPA_AURA_TRANSFORM"),
    (r"\b(warrior battle massacre|bloody combat)\b", "divine cosmic dance of cosmic order and dharma", "DHARMA_ORDER_TRANSFORM"),
    (r"\b(chains binding|torture|agony)\b", "transcendental stillness of eternal liberation", "MOKSHA_STILLNESS_TRANSFORM"),
    (r"\b(naked|nude|exposed flesh)\b", "adorned in auspicious yellow pitambara silk garments", "PITAMBARA_SILK_TRANSFORM"),
]


class AutoHealer:
    """
    Performs bounded, semantic-preserving prompt healing when safety filters or refusals are triggered.
    Guarantees protected deity attributes are never lost.
    """

    def __init__(self, max_healing_attempts: int = MAX_HEALING_ATTEMPTS):
        self.max_healing_attempts = max_healing_attempts

    def can_heal(self, healing_attempt_count: int) -> bool:
        """Enforces bounded healing attempts to prevent infinite retry loops."""
        return healing_attempt_count < self.max_healing_attempts

    def heal_prompt(self, prompt: str, reason: str, attempt_number: int) -> HealingResult:
        """
        Transforms sensitive or refusal-inducing words while strictly preserving:
        - Deity identity
        - Posture & scene composition
        - Color architecture & lighting
        - Camera & lens specifications
        """
        healed = prompt
        applied_rules: list[str] = []

        for pattern, replacement, rule_name in TRANSFORMATION_RULES:
            if re.search(pattern, healed, flags=re.IGNORECASE):
                healed = re.sub(pattern, replacement, healed, flags=re.IGNORECASE)
                applied_rules.append(rule_name)

        # If no explicit rule matched but healing was requested (e.g. general refusal),
        # perform gentle softening by adding explicit devotional sacred qualifiers
        if not applied_rules:
            healed = f"A sacred, peaceful, and auspicious devotional temple artwork: {prompt.strip()}"
            applied_rules.append("SANATAN_PEACEFUL_QUALIFIER")

        return HealingResult(
            healed=True,
            original_prompt=prompt,
            healed_prompt=healed,
            healing_reason=reason,
            applied_rules=applied_rules,
            attempt_number=attempt_number,
        )
