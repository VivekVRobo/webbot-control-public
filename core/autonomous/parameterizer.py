"""Deterministic-first task-plan parameterization with optional zero-API planner fallback."""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any

log = logging.getLogger("core.autonomous.parameterizer")

_SMART_QUOTES = str.maketrans({
    "\u201c": '"',
    "\u201d": '"',
    "\u2018": "'",
    "\u2019": "'",
})


@dataclass
class ParameterizationResult:
    """Parameterized template and regex compiled from a verified concrete run."""
    goal_template: str
    template_regex: str
    slot_names: list[str] = field(default_factory=list)
    extracted_params: dict[str, str] = field(default_factory=dict)
    step_templates: list[dict[str, Any]] = field(default_factory=list)


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip()).strip(" .!?;")


def _extract_step_literal(step: dict[str, Any]) -> tuple[str, str] | None:
    """Returns (slot_kind, literal_value) for parameterizable actions."""
    action = str(step.get("action") or "").lower()
    intent = str(step.get("intent") or "").strip()
    payload = str(step.get("payload") or "").strip()

    if action == "search":
        if payload:
            return "query", payload
        m = re.match(r"search(?:\s+for)?\s+(.+)", intent, re.IGNORECASE)
        if m:
            return "query", m.group(1).strip()
    elif action in ("type", "fill"):
        if payload:
            return "value", payload
        m = re.match(r"(?:fill|enter|input)\s+.+?\s+with\s+(.+)", intent, re.IGNORECASE)
        if m:
            return "value", m.group(1).strip()
        m2 = re.match(r"(?:type|write|put)\s+(.+?)\s+(?:in|into)\s+.+", intent, re.IGNORECASE)
        if m2:
            return "value", m2.group(1).strip()
    elif action == "select":
        if payload:
            return "option", payload
        m = re.match(r"(?:select|choose|pick)\s+(.+?)\s+(?:from|in|into)\s+.+", intent, re.IGNORECASE)
        if m:
            return "option", m.group(1).strip()
    elif action == "upload":
        m = re.match(r"upload\s+(.+?)(?:\s+(?:to|into)\s+.+)?$", intent, re.IGNORECASE)
        if m:
            return "file", m.group(1).strip().strip('"').strip("'")
    return None


def _build_template_regex(goal_template: str, slot_names: list[str]) -> str:
    """Compiles an anchored case-insensitive regex matching goal templates with {slot} placeholders."""
    pattern = re.escape(goal_template.lower())
    for name in slot_names:
        token = re.escape("{" + name + "}")
        pattern = pattern.replace(token, rf"(?P<{name}>.+?)")
    return rf"^{pattern}$"


def parameterize_deterministic(
    goal: str,
    steps: list[dict[str, Any]],
    *,
    var_wrap: tuple[str, str] = ("{", "}"),
) -> ParameterizationResult | None:
    """Extracts reusable {slot} parameters deterministically (0 AI calls)."""
    norm_goal = _normalize_text(goal)
    if not norm_goal or not steps:
        return None

    slot_names: list[str] = []
    extracted_params: dict[str, str] = {}
    goal_template = norm_goal
    step_templates = [dict(s) for s in steps]
    open_w, close_w = var_wrap

    for idx, step in enumerate(step_templates):
        lit_info = _extract_step_literal(step)
        if not lit_info:
            continue
        kind, value = lit_info
        if len(value) < 2:
            continue
        # Only parameterize values that genuinely appear in the user's goal string
        match = re.search(re.escape(value), goal_template, re.IGNORECASE)
        if not match:
            continue
        slot_name = f"{kind}_{len(slot_names)}"
        slot_names.append(slot_name)
        extracted_params[slot_name] = value
        goal_template = (
            goal_template[:match.start()]
            + "{" + slot_name + "}"
            + goal_template[match.end():]
        )
        # Replace literal inside step payload / intent with template variable token
        var_token = f"{open_w}{slot_name}{close_w}"
        if step.get("payload"):
            step["payload"] = var_token
        elif step.get("action") == "upload":
            step["intent"] = re.sub(re.escape(value), var_token, str(step.get("intent") or ""), count=1, flags=re.IGNORECASE)

    if not slot_names:
        return None

    regex = _build_template_regex(goal_template.lower(), slot_names)
    return ParameterizationResult(
        goal_template=goal_template,
        template_regex=regex,
        slot_names=slot_names,
        extracted_params=extracted_params,
        step_templates=step_templates,
    )


def parameterize_with_planner(
    goal: str,
    steps: list[dict[str, Any]],
    planner_bot: Any,
    *,
    timeout: float = 60.0,
    var_wrap: tuple[str, str] = ("{", "}"),
) -> ParameterizationResult | None:
    """Ambiguity fallback: asks signed-in planner tab to propose parameter slots (0 API keys)."""
    prompt = (
        "Identify reusable variable input values in this web task goal that match step payloads.\n"
        'Return ONLY JSON: {"goal_template": "search {query_0} and extract text", "params": {"query_0": "original value"}}\n'
        "If there are no safe parameterizable values, return {\"goal_template\": \"\", \"params\": {}}.\n\n"
        f"Goal: {goal}\n"
        f"Steps: {json.dumps(steps[:8], ensure_ascii=False)}"
    )
    try:
        res = planner_bot.send(prompt, timeout=timeout)
        if not getattr(res, "success", False):
            return None
        raw = (getattr(res, "text", "") or "").translate(_SMART_QUOTES)
        start = raw.find("{")
        if start == -1:
            return None
        data, _ = json.JSONDecoder().raw_decode(raw, start)
        tpl = _normalize_text(str(data.get("goal_template") or ""))
        params = data.get("params") or {}
        if not tpl or not isinstance(params, dict) or not params:
            return None
        slot_names = [k for k in params if re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*", str(k)) and "{" + k + "}" in tpl]
        if not slot_names:
            return None
        open_w, close_w = var_wrap
        step_templates = [dict(s) for s in steps]
        for s_name in slot_names:
            orig_val = str(params[s_name])
            var_token = f"{open_w}{s_name}{close_w}"
            for st in step_templates:
                if orig_val and orig_val == str(st.get("payload") or ""):
                    st["payload"] = var_token
        return ParameterizationResult(
            goal_template=tpl,
            template_regex=_build_template_regex(tpl.lower(), slot_names),
            slot_names=slot_names,
            extracted_params={k: str(params[k]) for k in slot_names},
            step_templates=step_templates,
        )
    except (re.error, ValueError, KeyError, IndexError, TypeError) as exc:
        log.debug("PLANNER_PARAMETERIZE_FAILED error=%r", exc)
        return None


def match_template(
    goal: str,
    template_regex: str,
    slot_names: list[str],
) -> dict[str, str] | None:
    """Matches a new concrete goal against a stored template regex and returns bound slot values."""
    if not template_regex or not slot_names:
        return None
    norm = _normalize_text(goal).lower()
    try:
        m = re.match(template_regex, norm, re.IGNORECASE)
        if not m:
            return None
        bound: dict[str, str] = {}
        # Recover original-case values from original trimmed goal using the same regex
        m_orig = re.match(template_regex, _normalize_text(goal), re.IGNORECASE)
        src = m_orig or m
        for name in slot_names:
            val = (src.group(name) or "").strip()
            if not val:
                return None
            bound[name] = val
        return bound
    except (re.error, ValueError, IndexError, TypeError) as exc:
        log.debug("TEMPLATE_MATCH_FAILED error=%r", exc)
        return None
