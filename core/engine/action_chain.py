"""
DATR Engine — ActionChain Builder
Linear chain builder that compiles down to a WorkflowDefinition DAG.
Syntactic sugar for the common case of sequential steps.
"""
from __future__ import annotations

from typing import Any

from core.runtime.contracts import (
    Action,
    CompletionCondition,
    CompletionPolicy,
    StepDefinition,
    WorkflowDefinition,
    new_workflow_id,
)


class ActionChain:
    """
    Linear chain builder. Compiles to a WorkflowDefinition (linear DAG).

    Usage:
        chain = (ActionChain("github")
            .navigate("https://github.com")
            .click("Pricing")
            .wait("navigation")
            .scrape("#main h1"))

        workflow = chain.compile()
    """

    def __init__(self, app_id: str, name: str | None = None):
        self.app_id = app_id
        self.name = name or f"{app_id}_chain"
        self._steps: list[StepDefinition] = []
        self._variables: dict[str, str] = {}
        self._step_counter = 0

    def _next_id(self, prefix: str = "step") -> str:
        self._step_counter += 1
        return f"{prefix}_{self._step_counter:03d}"

    # ── Action Builders ───────────────────────────────────────────────

    def navigate(self, url: str) -> ActionChain:
        """Navigate to a URL."""
        self._steps.append(StepDefinition(
            step_id=self._next_id("nav"),
            action=Action(type="navigate", target=url),
            completion=CompletionPolicy(
                conditions=[CompletionCondition("network_idle")],
                timeout_seconds=30,
            ),
        ))
        return self

    def click(self, target: str, wait: str | None = "navigation", timeout: float = 30) -> ActionChain:
        """Click an element, optionally waiting for a result."""
        completion = None
        if wait:
            if wait == "navigation":
                completion = CompletionPolicy(
                    conditions=[CompletionCondition("navigation")],
                    timeout_seconds=timeout,
                )
            elif wait == "network_idle":
                completion = CompletionPolicy(
                    conditions=[CompletionCondition("network_idle")],
                    timeout_seconds=timeout,
                )
            elif wait == "none":
                completion = None
            else:
                completion = CompletionPolicy(
                    conditions=[CompletionCondition(wait)],
                    timeout_seconds=timeout,
                )

        self._steps.append(StepDefinition(
            step_id=self._next_id("click"),
            action=Action(type="click", target=target),
            completion=completion,
        ))
        return self

    def type(self, target: str, text: str, submit: bool = False) -> ActionChain:
        """Type text into an input field."""
        self._steps.append(StepDefinition(
            step_id=self._next_id("type"),
            action=Action(type="type", target=target, params={"text": text}),
        ))
        if submit:
            self._steps.append(StepDefinition(
                step_id=self._next_id("submit"),
                action=Action(type="click", target=target, params={"key": "Enter"}),
            ))
        return self

    def wait(self, strategy: str = "navigation", timeout: float = 30, **params) -> ActionChain:
        """Wait for a specific condition."""
        self._steps.append(StepDefinition(
            step_id=self._next_id("wait"),
            action=Action(type="wait", target=strategy),
            completion=CompletionPolicy(
                conditions=[CompletionCondition(strategy, params)],
                timeout_seconds=timeout,
            ),
        ))
        return self

    def wait_streaming(self, timeout: float = 180, stable_seconds: float = 4) -> ActionChain:
        """Wait for AI streaming response to complete."""
        self._steps.append(StepDefinition(
            step_id=self._next_id("stream"),
            action=Action(type="wait", target="streaming"),
            completion=CompletionPolicy(
                mode="any",
                conditions=[
                    CompletionCondition("element_disappear", {"selector": "[data-testid='stop-button']"}),
                    CompletionCondition("content_stable", {"selector": ".message:last-child", "stable_seconds": stable_seconds}),
                ],
                timeout_seconds=timeout,
                verify=["response_not_empty"],
            ),
        ))
        return self

    def scrape(self, selector: str, save_as: str = "text") -> ActionChain:
        """Extract content from the page."""
        self._steps.append(StepDefinition(
            step_id=self._next_id("scrape"),
            action=Action(type="wait", target="noop"),
            extract={"type": save_as, "selector": selector},
        ))
        return self

    def screenshot(self, path: str | None = None, full_page: bool = True) -> ActionChain:
        """Take a screenshot."""
        params: dict[str, Any] = {"full_page": full_page}
        if path:
            params["path"] = path
        self._steps.append(StepDefinition(
            step_id=self._next_id("screenshot"),
            action=Action(type="screenshot", target="page", params=params),
        ))
        return self

    def evaluate(self, expression: str) -> ActionChain:
        """Evaluate JavaScript on the page."""
        self._steps.append(StepDefinition(
            step_id=self._next_id("eval"),
            action=Action(type="evaluate", target=expression),
        ))
        return self

    def capability(self, name: str, **kwargs) -> ActionChain:
        """Call a semantic app capability (e.g., 'chatgpt.send')."""
        self._steps.append(StepDefinition(
            step_id=self._next_id("cap"),
            action=Action(type="capability", target=name, params=kwargs),
        ))
        return self

    def select(self, target: str, value: str) -> ActionChain:
        """Select an option from a dropdown."""
        self._steps.append(StepDefinition(
            step_id=self._next_id("select"),
            action=Action(type="select", target=target, params={"value": value}),
        ))
        return self

    # ── Configuration ─────────────────────────────────────────────────

    def set_variable(self, key: str, value: str) -> ActionChain:
        """Set a workflow variable for template resolution."""
        self._variables[key] = value
        return self

    def set_on_failure(self, policy: str) -> ActionChain:
        """Set default failure policy for subsequent steps."""
        if self._steps:
            self._steps[-1].on_failure = policy
        return self

    def set_max_retries(self, n: int) -> ActionChain:
        """Set max retries for the last added step."""
        if self._steps:
            self._steps[-1].max_retries = n
        return self

    # ── Compile ───────────────────────────────────────────────────────

    def compile(self) -> WorkflowDefinition:
        """Produces a linear DAG (A → B → C) from the chain."""
        edges: list[tuple[str, str, str | None]] = []
        for i in range(len(self._steps) - 1):
            edges.append((self._steps[i].step_id, self._steps[i + 1].step_id, None))

        return WorkflowDefinition(
            workflow_id=new_workflow_id(),
            name=self.name,
            app_id=self.app_id,
            steps=list(self._steps),
            edges=edges,
            variables=dict(self._variables),
        )

    def __len__(self) -> int:
        return len(self._steps)

    def __repr__(self) -> str:
        step_names = [f"{s.step_id}({s.action.type}:{s.action.target})" for s in self._steps]
        return f"ActionChain({self.app_id})[{' → '.join(step_names)}]"
