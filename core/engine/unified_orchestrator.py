"""Unified Web + Desktop workflow orchestrator chaining Playwright and Windows UIA steps with shared variables."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from core.autonomous.planner import AutonomousPlanner
from core.desktop.desktop_planner import DesktopPlanCache, DesktopPlanner
from core.desktop.safety import DesktopSafetyGate
from core.desktop.window_manager import WindowManager
from core.notifications.notifier import CompositeNotifier, NotificationEvent
from core.policy.safety_gate import SafetyGate

log = logging.getLogger("core.engine.unified_orchestrator")


def _sub_vars(val: str, variables: dict[str, Any]) -> str:
    out = str(val or "")
    for k, v in variables.items():
        s = str(v)
        out = out.replace("{{" + k + "}}", s).replace("{" + k + "}", s)
    return out


@dataclass
class UnifiedRunResult:
    success: bool
    name: str
    status: str  # "completed" | "paused_*" | "failed"
    steps: list[dict[str, Any]] = field(default_factory=list)
    variables: dict[str, Any] = field(default_factory=dict)
    challenge_kind: str = ""
    guidance: str = ""
    error: str = ""


class UnifiedOrchestrator:
    """Runs mixed `web` + `desktop` step specs sharing variables (e.g. download path, extracted text)."""

    def __init__(
        self,
        *,
        web_safety_gate: SafetyGate | None = None,
        desktop_safety_gate: DesktopSafetyGate | None = None,
        notifier: CompositeNotifier | None = None,
        output_dir: str = "./output",
        desktop_cache: DesktopPlanCache | None = None,
        operator_approved: bool = False,
    ):
        self.web_gate = web_safety_gate or SafetyGate(confirm_irreversible=True)
        self.desktop_gate = desktop_safety_gate or DesktopSafetyGate(confirm_irreversible=True)
        self.notifier = notifier
        self.output_dir = output_dir
        self.desktop_cache = desktop_cache
        self.operator_approved = operator_approved

    @classmethod
    def from_yaml(cls, path: str | Path) -> dict[str, Any]:
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        if not isinstance(raw, dict):
            raise TypeError(f"Invalid unified workflow YAML: {path}")
        return raw

    def _notify_pause(self, name: str, status: str, kind: str, reason: str, guidance: str, ss_path: str = "") -> None:
        if self.notifier is not None:
            self.notifier.notify(NotificationEvent(
                title=f"Unified Workflow Paused ({status})",
                body=f"[{name}] {reason}",
                level="warning",
                pause_state=status,
                challenge_kind=kind,
                guidance=guidance,
                screenshot_path=ss_path,
            ))

    def run(self, spec: dict[str, Any], *, page: Any | None = None) -> UnifiedRunResult:
        name = str(spec.get("name") or "unified_workflow")
        variables: dict[str, Any] = dict(spec.get("variables") or {})
        steps = list(spec.get("steps") or [])
        history: list[dict[str, Any]] = []

        web_planner = AutonomousPlanner(safety_gate=self.web_gate, output_dir=self.output_dir)
        desk_planner = DesktopPlanner(
            safety_gate=self.desktop_gate,
            plan_cache=self.desktop_cache,
            notifier=self.notifier,
        )

        for idx, raw_step in enumerate(steps, 1):
            kind = str(raw_step.get("kind") or ("desktop" if "window" in raw_step else "web")).lower().strip()
            goal = _sub_vars(str(raw_step.get("goal") or ""), variables)
            save_as = str(raw_step.get("save_as") or "").strip()

            if kind == "web":
                if page is None:
                    return UnifiedRunResult(
                        success=False, name=name, status="failed", steps=history, variables=variables,
                        error=f"Step {idx} requires a Playwright page for kind='web'",
                    )
                url = _sub_vars(str(raw_step.get("url") or page.url or ""), variables)
                res = web_planner.run(page, url, goal)
                history.append({
                    "step": idx, "kind": "web", "url": url, "goal": goal,
                    "status": res.status, "success": res.success, "error": res.error,
                })
                if res.extracted_data:
                    last_ext = res.extracted_data[-1]
                    val = last_ext.get("path") or last_ext.get("text") or last_ext.get("items") or str(last_ext)
                    if last_ext.get("path"):
                        variables["last_artifact_path"] = str(last_ext["path"])
                    variables["last_text"] = str(val)
                    if save_as:
                        variables[save_as] = val
                # Also capture download artifact paths recorded inside step metadata
                for s in reversed(res.steps):
                    if s.get("action") == "download" and s.get("payload"):
                        variables["last_artifact_path"] = str(s["payload"])
                        if save_as and save_as not in variables:
                            variables[save_as] = str(s["payload"])
                        break
                if not res.success:
                    if str(res.status).startswith("paused"):
                        self._notify_pause(name, res.status, res.challenge_kind, res.error, res.guidance, res.screenshot_path)
                    return UnifiedRunResult(
                        success=False, name=name, status=res.status, steps=history, variables=variables,
                        challenge_kind=res.challenge_kind, guidance=res.guidance, error=res.error,
                    )

            elif kind == "desktop":
                win_query = _sub_vars(str(raw_step.get("window") or ""), variables)
                launch_exe = _sub_vars(str(raw_step.get("launch") or ""), variables)
                win = WindowManager.find_window(win_query) if win_query else None
                if win is None and launch_exe:
                    _, win = WindowManager.launch(
                        launch_exe,
                        wait_title=win_query,
                        safety_gate=self.desktop_gate,
                        operator_approved=self.operator_approved,
                    )
                if win is None:
                    return UnifiedRunResult(
                        success=False, name=name, status="failed", steps=history, variables=variables,
                        error=f"Desktop window not found for step {idx}: {win_query!r}",
                    )
                desk_res = desk_planner.run(win, goal, operator_approved=self.operator_approved)
                history.append({
                    "step": idx, "kind": "desktop", "window": win.title, "goal": goal,
                    "status": desk_res.status, "success": desk_res.success, "error": desk_res.error,
                })
                if desk_res.extracted_text:
                    variables["last_text"] = desk_res.extracted_text
                    if save_as:
                        variables[save_as] = desk_res.extracted_text
                if not desk_res.success:
                    if str(desk_res.status).startswith("paused"):
                        self._notify_pause(name, desk_res.status, desk_res.challenge_kind, desk_res.error, desk_res.guidance)
                    return UnifiedRunResult(
                        success=False, name=name, status=desk_res.status, steps=history, variables=variables,
                        challenge_kind=desk_res.challenge_kind, guidance=desk_res.guidance, error=desk_res.error,
                    )
            else:
                return UnifiedRunResult(
                    success=False, name=name, status="failed", steps=history, variables=variables,
                    error=f"Unsupported unified step kind: {kind!r}",
                )

        return UnifiedRunResult(success=True, name=name, status="completed", steps=history, variables=variables)
