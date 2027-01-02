"""Automatic learn-once, replay-forever task-plan cache with deterministic-first parameterization."""
from __future__ import annotations

import hashlib
import json
import logging
import re
from pathlib import Path
from typing import Any

import yaml
from playwright.sync_api import Page

from core.autonomous.crystallizer import WorkflowCrystallizer, _slugify
from core.autonomous.parameterizer import (
    match_template,
    parameterize_deterministic,
    parameterize_with_planner,
)
from core.autonomous.planner import PlanRunResult
from core.engine.step_executor import StepExecutor
from core.engine.workflow_compiler import WorkflowCompiler
from core.locators.knowledge_store import KnowledgeStore, normalize_route
from core.policy.safety_gate import RiskLevel, SafetyGate, classify_risk
from core.runtime.context import ExecutionContext
from core.runtime.contracts import StepState

log = logging.getLogger("core.autonomous.plan_cache")


def normalize_goal(goal: str) -> str:
    """Normalizes casing and whitespace while preserving exact literal query values."""
    cleaned = re.sub(r"\s+", " ", (goal or "").strip().lower())
    return cleaned.strip(" .!?;")


def compute_plan_key(url: str, goal: str) -> tuple[str, str]:
    """Returns (plan_key, normalized_goal) keyed by (domain, route_template, normalized_goal)."""
    domain, route = normalize_route(url)
    norm_goal = normalize_goal(goal)
    raw = f"{domain}|{route}|{norm_goal}"
    key = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    return key, norm_goal


def is_safe_to_cache(steps: list[dict[str, Any]]) -> bool:
    """Refuses to auto-cache failed, empty, or irreversible multi-step runs."""
    if not steps:
        return False
    for s in steps:
        if not s.get("verified"):
            return False
        risk = classify_risk(str(s.get("action") or ""), str(s.get("intent") or ""))
        if risk == RiskLevel.IRREVERSIBLE:
            return False
    return True


class PlanCache:
    """Indexes verified exact & parameterized YAML workflows in SQLite with 0-AI replay."""

    def __init__(self, knowledge_store: KnowledgeStore, *, workflows_dir: str | Path | None = None):
        self.knowledge_store = knowledge_store
        self.workflows_dir = Path(workflows_dir) if workflows_dir else Path("workflows") / "learned"
        self.executor = StepExecutor()

    def lookup(self, url: str, goal: str) -> dict[str, Any] | None:
        """Exact hash hit first, then parameterized template match (attaches '_bound_vars' if matched)."""
        plan_key, _ = compute_plan_key(url, goal)
        row = self.knowledge_store.best_task_plan(plan_key)
        if row and Path(row["workflow_path"]).exists():
            row["_bound_vars"] = {}
            return row

        for cand in self.knowledge_store.find_matching_task_plans(url):
            if not Path(cand["workflow_path"]).exists():
                continue
            try:
                slots = json.loads(cand.get("slot_names_json") or "[]")
            except (TypeError, ValueError, json.JSONDecodeError) as _exc:
                log.debug("Skipping item after error: %r", _exc)
                continue
            bound = match_template(goal, cand.get("template_regex") or "", slots)
            if bound is not None:
                cand["_bound_vars"] = bound
                return cand
        return None

    def save(
        self,
        url: str,
        goal: str,
        steps: list[dict[str, Any]],
        *,
        name: str | None = None,
        allow_unsafe: bool = False,
        planner_bot: Any | None = None,
    ) -> Path | None:
        if not allow_unsafe and not is_safe_to_cache(steps):
            log.info("TASK_PLAN_NOT_CACHED reason=unsafe_or_unverified url=%s", url)
            return None

        plan_key, norm_goal = compute_plan_key(url, goal)
        domain, _ = normalize_route(url)

        # Deterministic-first parameterization; optional planner-tab fallback only when ambiguous
        param_res = parameterize_deterministic(goal, steps)
        if param_res is None and planner_bot is not None:
            has_literals = any(s.get("payload") for s in steps)
            if has_literals:
                param_res = parameterize_with_planner(goal, steps, planner_bot)

        steps_to_write = param_res.step_templates if param_res else steps
        slug = _slugify(name or (param_res.goal_template if param_res else norm_goal)[:40])
        domain_dir = self.workflows_dir / _slugify(domain.replace(".", "_") or "generic")
        out_path = WorkflowCrystallizer.save_yaml(
            name=f"{slug}_{plan_key[:8]}" if not name else name,
            start_url=url,
            steps=steps_to_write,
            output_dir=domain_dir,
        )
        self.knowledge_store.save_task_plan(
            plan_key,
            url,
            norm_goal,
            out_path,
            goal_template=param_res.goal_template if param_res else None,
            template_regex=param_res.template_regex if param_res else None,
            slot_names=param_res.slot_names if param_res else None,
        )
        log.info(
            "TASK_PLAN_CACHED key=%s parameterized=%s path=%s",
            plan_key, bool(param_res), out_path,
        )
        return out_path

    def replay(
        self,
        page: Page,
        url: str,
        goal: str,
        plan_row: dict[str, Any],
        *,
        safety_gate: SafetyGate | None = None,
        output_dir: str = "./output",
        bound_vars: dict[str, str] | None = None,
    ) -> PlanRunResult:
        plan_key = str(plan_row["plan_key"])
        wf_path = Path(plan_row["workflow_path"])
        try:
            workflow = WorkflowCompiler.from_yaml(str(wf_path))
        except (OSError, yaml.YAMLError, ValueError, KeyError, TypeError) as exc:
            self.knowledge_store.record_plan_outcome(plan_key, success=False)
            return PlanRunResult(success=False, goal=goal, status="failed", final_url=page.url, error=f"Cache YAML load failed: {exc}")

        vars_map = dict(workflow.variables)
        if url:
            vars_map["start_url"] = url
        effective_bound = bound_vars if bound_vars is not None else (plan_row.get("_bound_vars") or {})
        vars_map.update(effective_bound)

        ctx = ExecutionContext(
            page=page,
            app_id=workflow.app_id,
            output_dir=output_dir,
            variables=vars_map,
            timeout_ms=4000,
            metadata={"safety_gate": safety_gate} if safety_gate is not None else {},
        )

        history: list[dict[str, Any]] = []
        extracted_data: list[dict[str, Any]] = []
        from core.archetypes.playbooks import merge_playbooks
        from core.archetypes.profiler import profile_page

        for idx, step in enumerate(workflow.steps, 1):
            current = profile_page(page, use_cache=False)
            ctx.metadata["confirm_mutating"] = merge_playbooks(current).confirm_mutating
            step_res = self.executor.execute(step, ctx)
            ok = step_res.state == StepState.SUCCEEDED
            entry: dict[str, Any] = {
                "step": idx,
                "step_id": step.step_id,
                "action": step.action.type,
                "intent": ctx.resolve(step.action.target),
                "verified": ok,
                "resolution_tier": "plan_cache_param" if effective_bound else "plan_cache",
                "url_after": page.url,
                "error": step_res.error or "",
            }
            history.append(entry)
            if ok and isinstance(step_res.metadata.get("result"), dict) and step.action.type in ("extract", "scrape", "paginate", "scroll_collect"):
                extracted_data.append(step_res.metadata["result"])
            if not ok:
                is_safety = bool(step_res.metadata.get("safety_blocked"))
                status = (
                    step_res.state.value if step_res.state.value.startswith("paused")
                    else "paused_policy" if is_safety
                    else "failed"
                )
                if status == "failed":
                    self.knowledge_store.record_plan_outcome(plan_key, success=False)
                return PlanRunResult(
                    success=False,
                    goal=goal,
                    status=status, site_profile=current.to_dict(), playbooks=current.playbooks,
                    steps=history,
                    extracted_data=extracted_data,
                    final_url=page.url,
                    error=step_res.error or f"Cached step '{step.step_id}' failed",
                )

        current = profile_page(page)
        self.knowledge_store.record_plan_outcome(plan_key, success=True)
        return PlanRunResult(
            success=True,
            goal=goal,
            status="completed", site_profile=current.to_dict(), playbooks=current.playbooks,
            steps=history,
            extracted_data=extracted_data,
            final_url=page.url,
        )
