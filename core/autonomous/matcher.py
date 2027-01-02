"""
Semantic Intent Matcher
Translates natural language user instructions into specific interactive DOM targets and actions.
"""
from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass

from core.autonomous.inspector import InteractiveElement

log = logging.getLogger("core.autonomous.matcher")


@dataclass
class MatchResult:
    """The resolved element target and action plan."""
    element: InteractiveElement
    action: str          # 'click', 'type', 'press_enter', 'select'
    payload: str = ""    # Text to type or option to select
    confidence: float = 0.0
    reason: str = ""


class IntentMatcher:
    """Matches user natural language instructions to interactive page elements."""

    @classmethod
    def match(cls, elements: Sequence[InteractiveElement], instruction: str) -> MatchResult | None:
        """Evaluates all candidate elements against the user instruction and returns the best match."""
        if not elements or not instruction:
            return None

        clean_instr = instruction.strip()

        # 1. Direct index target check: e.g. "click 4", "type 2 hello", "[5]"
        # Use fullmatch so phrases like "search python 3" or "type 123 into box" are NOT treated as indices.
        idx_match = re.fullmatch(
            r'(?:(?:click|select|focus|tap|type)\s+)?(?:\[(\d+)\]|(\d+))(?:\s+(.*))?',
            clean_instr,
            re.IGNORECASE,
        )
        if idx_match:
            try:
                target_idx = int(idx_match.group(1) or idx_match.group(2))
                payload = (idx_match.group(3) or "").strip()
                if not re.match(r"^(?:in|into|with|times?)\b", payload, re.IGNORECASE):
                    for el in elements:
                        if el.index == target_idx:
                            action = "type" if payload or el.role in ("textbox", "searchbox", "input") else "click"
                            return MatchResult(
                                element=el,
                                action=action,
                                payload=payload,
                                confidence=1.0,
                                reason=f"Direct element index [{target_idx}] selected",
                            )
            except (ValueError, IndexError) as _exc:
                log.debug("Ignored invalid direct element index: %r", _exc)

        # 2. Determine intended action and payload
        action, target_query, payload = cls._parse_instruction(clean_instr)

        best_element: InteractiveElement | None = None
        best_score = -1.0
        best_reason = ""
        best_has_semantic = False

        for el in elements:
            score, reason = cls._score_element(el, action, target_query, payload)
            has_semantic = any(
                tag in reason
                for tag in (
                    "Exact name match",
                    "Substring in name",
                    "Keyword overlap",
                    "Placeholder matches",
                    "Query matches selector",
                    "Searchbox role/type",
                    "Select control matches",
                    "Toggle control matches",
                )
            )
            if score > best_score:
                best_score = score
                best_element = el
                best_reason = reason
                best_has_semantic = has_semantic

        # Require real semantic evidence (name/placeholder/selector overlap), never a bare role bonus
        if best_element and best_score >= 20.0 and (not target_query or best_has_semantic):
            confidence = min(round(best_score / 100.0, 2), 1.0)
            return MatchResult(
                element=best_element,
                action=action,
                payload=payload,
                confidence=confidence,
                reason=best_reason,
            )

        return None

    @classmethod
    def _parse_instruction(cls, instr: str) -> tuple[str, str, str]:
        """Extracts (action, target_query, payload) from instruction."""

        # Select dropdown patterns: "select <value> from/in <field>"
        select_match = re.match(r'(?:select|choose|pick)\s+(.+?)\s+(?:from|in|into)\s+([a-zA-Z0-9_\-\s]+)', instr, re.IGNORECASE)
        if select_match:
            return "select", select_match.group(2).strip(), select_match.group(1).strip()

        # Toggle/Check patterns: "check <label>", "toggle <label>", "uncheck <label>"
        toggle_match = re.match(r'(?:toggle|check|uncheck|enable|disable)\s+(?:the\s+)?(.+)', instr, re.IGNORECASE)
        if toggle_match:
            return "toggle", toggle_match.group(1).strip(), ""

        # Type / Fill patterns: "type <text> into <field>" or "fill <field> with <text>"
        fill_match = re.match(r'(?:fill|enter|input)\s+([a-zA-Z0-9_\-\s]+?)\s+with\s+(.+)', instr, re.IGNORECASE)
        if fill_match:
            return "type", fill_match.group(1).strip(), fill_match.group(2).strip()

        type_match = re.match(r'(?:type|write|put)\s+(.+?)\s+(?:in|into)\s+([a-zA-Z0-9_\-\s]+)', instr, re.IGNORECASE)
        if type_match:
            return "type", type_match.group(2).strip(), type_match.group(1).strip()

        # Search patterns: "search for <query>" or "search <query>"
        search_match = re.match(r'search(?:\s+for)?\s+(.+)', instr, re.IGNORECASE)
        if search_match:
            return "search", "search", search_match.group(1).strip()

        # Click patterns: "click <target>" or "press <target>"
        click_match = re.match(r'(?:click|tap|press|open|select)\s+(?:on\s+)?(?:the\s+)?(.+)', instr, re.IGNORECASE)
        if click_match:
            return "click", click_match.group(1).strip(), ""

        # Default fallback: treat entire string as target search or click query
        return "click", clean_instr if (clean_instr := instr.strip()) else "", ""

    @classmethod
    def _score_element(cls, el: InteractiveElement, action: str, target_query: str, payload: str) -> tuple[float, str]:
        """Calculates a heuristic match score between target element and query."""
        score = 0.0
        reasons = []

        q_lower = target_query.lower()
        el_name_lower = el.name.lower()
        el_ph_lower = el.placeholder.lower()

        # Action compatibility bonus
        if action in ("type", "search"):
            if el.role in ("textbox", "searchbox", "combobox") or el.tag in ("input", "textarea") or el.element_type in ("text", "search", "email", "password"):
                score += 35.0
                reasons.append("Input element matches typing action")
            elif el.role in ("button", "link"):
                score -= 30.0  # Penalize buttons when trying to type
            if action == "search" and (el.role == "searchbox" or el.element_type == "search"):
                score += 30.0
                reasons.append("Searchbox role/type matches search")
        elif action == "select":
            if el.role in ("combobox", "listbox") or el.tag == "select":
                score += 35.0
                reasons.append("Select control matches select action")
            elif el.role in ("button", "link"):
                score -= 20.0
        elif action == "toggle":
            if el.role in ("checkbox", "radio", "switch") or el.element_type in ("checkbox", "radio"):
                score += 35.0
                reasons.append("Toggle control matches toggle action")
            elif el.role in ("button", "link"):
                score -= 15.0
        elif action == "click" and (el.role in ("button", "link", "tab", "menuitem") or el.tag in ("button", "a")):
            score += 25.0
            reasons.append("Clickable element matches click action")

        # Name / Label matching
        if q_lower:
            if q_lower == el_name_lower:
                score += 60.0
                reasons.append(f"Exact name match '{el.name}'")
            elif q_lower in el_name_lower:
                score += 40.0
                reasons.append(f"Substring in name '{el.name}'")
            elif any(word in el_name_lower for word in q_lower.split() if len(word) > 2):
                score += 20.0
                reasons.append("Keyword overlap in name")

            # Placeholder matching
            if el_ph_lower and q_lower in el_ph_lower:
                score += 35.0
                reasons.append(f"Placeholder matches '{el.placeholder}'")

            # ID / Name attribute matching
            if q_lower in el.selector.lower():
                score += 15.0
                reasons.append("Query matches selector attributes")

        return score, " | ".join(reasons)
