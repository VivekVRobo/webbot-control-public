"""
DATR Engine — Workflow Compiler
Compiles YAML/dict definitions into executable step graphs and runs them.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import yaml

from core.runtime.contracts import (
    Action,
    CompletionCondition,
    CompletionPolicy,
    StepDefinition,
    WorkflowDefinition,
    new_workflow_id,
)

logger = logging.getLogger(__name__)


class WorkflowCompiler:
    """
    Compiles workflow definitions from YAML files or dictionaries
    into WorkflowDefinition objects.
    """

    @staticmethod
    def from_yaml(path: str) -> WorkflowDefinition:
        """Load and compile a workflow from a YAML file."""
        with open(path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        return WorkflowCompiler.from_dict(data)

    @staticmethod
    def from_dict(data: dict[str, Any]) -> WorkflowDefinition:
        """Compile a workflow from a dictionary definition."""
        if not isinstance(data, dict):
            raise TypeError(f"Workflow YAML must be a mapping, got {type(data).__name__}")
        steps: list[StepDefinition] = []
        step_ids: list[str] = []

        for step_data in data.get("steps", []):
            step = WorkflowCompiler._compile_step(step_data)
            steps.append(step)
            step_ids.append(step.step_id)

        # If no explicit edges, create a linear chain
        edges_raw = data.get("edges", [])
        if edges_raw:
            edges = [(e["from"], e["to"], e.get("condition")) for e in edges_raw]
        else:
            edges = [(step_ids[i], step_ids[i + 1], None)
                     for i in range(len(step_ids) - 1)]

        return WorkflowDefinition(
            workflow_id=data.get("workflow_id", new_workflow_id()),
            name=data.get("name", "unnamed_workflow"),
            app_id=data.get("app", "unknown"),
            steps=steps,
            edges=edges,
            variables=data.get("variables", {}),
        )

    @staticmethod
    def _compile_step(data: dict[str, Any]) -> StepDefinition:
        """Compile a single step from a dictionary."""
        # Parse action
        if "capability" in data:
            action = Action(
                type="capability",
                target=data["capability"],
                params=data.get("params", {}),
                idempotency=data.get("idempotency", "safe"),
            )
        elif "navigate" in data:
            action = Action(type="navigate", target=data["navigate"])
        elif "click" in data:
            action = Action(type="click", target=data["click"])
        elif "type" in data:
            type_cfg = data["type"] if isinstance(data["type"], dict) else {"text": str(data["type"])}
            params = {k: v for k, v in type_cfg.items() if k != "field"}
            action = Action(
                type="type",
                target=type_cfg.get("field", ""),
                params=params,
            )
        elif "press" in data:
            action = Action(
                type="press",
                target=data["press"],
                params={"key": data["press"]},
            )
        else:
            action = Action(
                type=data.get("action", "wait"),
                target=data.get("target", ""),
                params=data.get("params", {}),
                idempotency=data.get("idempotency", "safe"),
            )

        # Parse completion policy
        completion = None
        comp_data = data.get("completion")
        if comp_data:
            conditions = [
                CompletionCondition(
                    strategy=c.get("strategy", "network_idle"),
                    params={k: v for k, v in c.items() if k != "strategy"},
                )
                for c in comp_data.get("conditions", [])
            ]
            completion = CompletionPolicy(
                conditions=conditions,
                mode=comp_data.get("mode", "any"),
                timeout_seconds=comp_data.get("timeout", 30),
                verify=comp_data.get("verify", []),
            )

        # Parse extract config
        extract = data.get("extract")

        return StepDefinition(
            step_id=data.get("id", f"step_{id(data)}"),
            action=action,
            preconditions=data.get("preconditions", []),
            completion=completion,
            postconditions=data.get("postconditions", []),
            extract=extract,
            on_failure=data.get("on_failure", "retry"),
            max_retries=data.get("max_retries", 3),
        )

    @staticmethod
    def discover_workflows(base_dir: str | None = None) -> dict[str, str]:
        """Discover bundled examples, then local overrides. Explicit roots stay isolated."""
        if base_dir is None:
            roots = [Path(__file__).resolve().parents[2] / "workflows", Path.cwd() / "workflows"]
        else:
            roots = [Path(base_dir)]

        found: dict[str, str] = {}
        for root in dict.fromkeys(roots):
            if root.is_dir():
                for path in sorted(root.rglob("*")):
                    if path.suffix in {".yaml", ".yml"} and path.is_file():
                        found[path.stem] = str(path)

        logger.info("Discovered %d workflow templates", len(found))
        return found
