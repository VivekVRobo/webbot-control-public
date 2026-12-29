"""Multi-step desktop planner + SQLite task-plan caching + challenge handoff notifications."""
from __future__ import annotations

import hashlib
import json
import logging
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from core.autonomous.parameterizer import match_template, parameterize_deterministic
from core.autonomous.planner import split_goal_steps
from core.desktop.desktop_actor import DesktopActor
from core.desktop.safety import DesktopSafetyGate
from core.desktop.uia_perceiver import UIAPerceiver
from core.desktop.window_manager import DesktopWindow, WindowManager
from core.notifications.notifier import CompositeNotifier, NotificationEvent
from core.policy.challenge_detector import detect_text_challenge

log = logging.getLogger("core.desktop.planner")


@dataclass
class DesktopPlanRunResult:
    success: bool
    goal: str
    status: str  # "completed" | "paused_passkey" | "paused_2fa" | "paused_auth" | "paused_confirm" | "failed"
    window_title: str = ""
    steps: list[dict[str, Any]] = field(default_factory=list)
    extracted_text: str = ""
    cache_hit: bool = False
    planner_used: bool = False
    challenge_kind: str = ""
    guidance: str = ""
    error: str = ""


class DesktopPlannerProvider(Protocol):
    def next_step(self, goal: str, sanitized_ui_tree: str, history: list[dict[str, Any]]) -> dict[str, Any]: ...


class DesktopPlanCache:
    """SQLite WAL cache for verified multi-step desktop plans with deterministic slot parameterization."""

    def __init__(self, db_path: str | Path = Path("profiles") / "knowledge.db"):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("""
            CREATE TABLE IF NOT EXISTS desktop_plans (
                plan_key TEXT PRIMARY KEY,
                app_title_key TEXT NOT NULL,
                goal_normalized TEXT NOT NULL,
                goal_template TEXT,
                template_regex TEXT,
                slot_names_json TEXT,
                steps_json TEXT NOT NULL,
                hits INTEGER DEFAULT 0,
                misses INTEGER DEFAULT 0,
                last_verified_at TEXT
            )
        """)
        self._conn.commit()

    @staticmethod
    def _app_key(window_title: str) -> str:
        t = re.sub(r"\s+", " ", (window_title or "").lower().strip())
        # Normalize document prefixes like "Untitled - Notepad" -> "notepad"
        return t.split(" - ")[-1].strip() or t[:60]

    @staticmethod
    def _norm_goal(goal: str) -> str:
        return re.sub(r"\s+", " ", (goal or "").lower().strip())

    def _plan_key(self, app_key: str, goal_norm: str) -> str:
        return hashlib.sha256(f"{app_key}|{goal_norm}".encode()).hexdigest()[:16]

    def lookup(self, window_title: str, goal: str) -> tuple[dict[str, Any], dict[str, str]] | None:
        ak = self._app_key(window_title)
        gn = self._norm_goal(goal)
        exact = self._conn.execute(
            "SELECT * FROM desktop_plans WHERE plan_key=? AND misses < 2",
            (self._plan_key(ak, gn),),
        ).fetchone()
        if exact:
            return dict(exact), {}
        rows = self._conn.execute(
            "SELECT * FROM desktop_plans WHERE app_title_key=? AND template_regex IS NOT NULL AND misses < 2 ORDER BY hits DESC LIMIT 20",
            (ak,),
        ).fetchall()
        for r in rows:
            try:
                slots = json.loads(r["slot_names_json"] or "[]")
            except (TypeError, ValueError, json.JSONDecodeError) as _exc:
                log.debug("Skipping item after error: %r", _exc)
                continue
            bound = match_template(goal, r["template_regex"], slots)
            if bound is not None:
                return dict(r), bound
        return None

    def save(self, window_title: str, goal: str, instructions: list[str]) -> str:
        ak = self._app_key(window_title)
        gn = self._norm_goal(goal)
        key = self._plan_key(ak, gn)
        # Parameterize literals deterministically so repeat desktop tasks run with 0 AI calls
        from core.desktop.desktop_actor import parse_desktop_instruction
        step_dicts = []
        for ins in instructions:
            act, tgt, pld = parse_desktop_instruction(ins)
            step_dicts.append({"action": act, "intent": ins, "target": tgt, "payload": pld})
        param_res = parameterize_deterministic(goal, step_dicts)
        gt = param_res.goal_template if param_res else None
        tr = param_res.template_regex if param_res else None
        sn = json.dumps(param_res.slot_names) if param_res else None
        stored_steps = []
        if param_res and param_res.extracted_params:
            for ins in instructions:
                templ = ins
                for sname, val in param_res.extracted_params.items():
                    if val and val in templ:
                        templ = templ.replace(val, "{" + sname + "}")
                stored_steps.append(templ)
        else:
            stored_steps = list(instructions)

        self._conn.execute(
            """INSERT OR REPLACE INTO desktop_plans
               (plan_key, app_title_key, goal_normalized, goal_template, template_regex, slot_names_json,
                steps_json, hits, misses, last_verified_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, 1, 0, ?)""",
            (key, ak, gn, gt, tr, sn, json.dumps(stored_steps), datetime.now(UTC).isoformat()),
        )
        self._conn.commit()
        return key

    def record_outcome(self, plan_key: str, success: bool) -> None:
        col = "hits" if success else "misses"
        self._conn.execute(f"UPDATE desktop_plans SET {col} = {col} + 1 WHERE plan_key=?", (plan_key,))
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()


class DesktopPlanner:
    """Executes multi-step desktop goals with cache replay, challenge detection, and notifications."""

    def __init__(
        self,
        *,
        safety_gate: DesktopSafetyGate | None = None,
        planner_provider: DesktopPlannerProvider | None = None,
        grounding_provider: Any | None = None,
        plan_cache: DesktopPlanCache | None = None,
        notifier: CompositeNotifier | None = None,
        max_steps: int = 10,
        trajectory_store: Any | None = None,
        bandit: Any | None = None,
        policy_runtime: Any | None = None,
    ):
        self.safety_gate = safety_gate or DesktopSafetyGate()
        self.planner_provider = planner_provider
        self.actor = DesktopActor(safety_gate=self.safety_gate, grounding_provider=grounding_provider)
        self.plan_cache = plan_cache
        self.notifier = notifier
        self.max_steps = max_steps
        self.trajectory_store = trajectory_store
        self.bandit = bandit
        if policy_runtime is None and trajectory_store is not None:
            from core.learning.policy_runtime import PolicyRuntime
            policy_runtime = PolicyRuntime(trajectory_store)
        self.policy_runtime = policy_runtime

    def _notify_pause(self, title: str, state: str, kind: str, reason: str, guidance: str) -> None:
        if self.notifier is not None:
            self.notifier.notify(NotificationEvent(
                title=f"Desktop Paused ({state})",
                body=f"[{title}] {reason}",
                level="warning",
                pause_state=state,
                challenge_kind=kind,
                guidance=guidance,
            ))

    def run(
        self,
        window: DesktopWindow | str,
        goal: str,
        *,
        operator_approved: bool = False,
        no_cache: bool = False,
        replan: bool = False,
    ) -> DesktopPlanRunResult:
        win = window if isinstance(window, DesktopWindow) else WindowManager.find_window(window)
        if win is None:
            return DesktopPlanRunResult(success=False, goal=goal, status="failed", error=f"Window not found: {window}")

        # 1. Check desktop plan cache before invoking any planner
        cached_row = None
        bound_vars: dict[str, str] = {}
        if self.plan_cache is not None and not no_cache and not replan:
            hit = self.plan_cache.lookup(win.title, goal)
            if hit is not None:
                cached_row, bound_vars = hit

        queue: list[str] = []
        cache_hit = False
        if cached_row is not None:
            cache_hit = True
            raw_steps = json.loads(cached_row["steps_json"])
            for s in raw_steps:
                for k, v in bound_vars.items():
                    s = s.replace("{" + k + "}", v).replace("{{" + k + "}}", v)
                queue.append(s)
        elif self.planner_provider is None:
            queue = split_goal_steps(goal)

        history: list[dict[str, Any]] = []
        used_instructions: list[str] = []
        extracted = ""
        planner_used = False
        ep_id = ""
        reward_calc = None
        app_key = DesktopPlanCache._app_key(win.title)
        active_pol = (
            self.policy_runtime.resolve(f"desktop://{app_key}", surface="desktop")
            if self.policy_runtime is not None
            else None
        )
        if self.trajectory_store is not None:
            from core.learning.reward import RewardCalculator
            reward_calc = RewardCalculator()
            ep_id = self.trajectory_store.start_episode(domain=f"desktop:{app_key}", route_template="/", goal=goal, surface="desktop")

        def _finish_ep(status: str, safety_blocks: int = 0) -> None:
            if self.trajectory_store is not None and ep_id:
                try:
                    self.trajectory_store.finish_episode(ep_id, status=status, ai_calls=1 if planner_used else 0, safety_blocks=safety_blocks)
                except Exception as _exc:  # noqa: BLE001
                    log.debug("Ignored error: %r", _exc)

        for step_idx in range(1, self.max_steps + 1):
            snap = UIAPerceiver.capture(win, max_elements=60, max_depth=6)
            snap_text = "\n".join(f"{e.name} {e.value}" for e in snap.elements[:40])
            ch = detect_text_challenge(title=snap.window_title, text=snap_text)
            if ch.detected:
                self._notify_pause(win.title, ch.pause_state, ch.kind, ch.reason, ch.guidance)
                return DesktopPlanRunResult(
                    success=False, goal=goal, status=ch.pause_state, window_title=win.title,
                    steps=history, extracted_text=extracted, cache_hit=cache_hit,
                    planner_used=planner_used, challenge_kind=ch.kind, guidance=ch.guidance, error=ch.reason,
                )

            if cache_hit or self.planner_provider is None:
                if not queue:
                    if cached_row is not None and self.plan_cache is not None:
                        self.plan_cache.record_outcome(cached_row["plan_key"], True)
                    elif self.plan_cache is not None and not no_cache and used_instructions:
                        self.plan_cache.save(win.title, goal, used_instructions)
                    _finish_ep("completed" if history else "failed")
                    return DesktopPlanRunResult(
                        success=bool(history), goal=goal, status="completed" if history else "failed",
                        window_title=win.title, steps=history, extracted_text=extracted,
                        cache_hit=cache_hit, planner_used=planner_used,
                    )
                instruction = queue.pop(0)
            else:
                planner_used = True
                prop = self.planner_provider.next_step(goal, snap.to_sanitized_text(), history)
                if prop.get("done"):
                    if self.plan_cache is not None and not no_cache and used_instructions:
                        self.plan_cache.save(win.title, goal, used_instructions)
                    return DesktopPlanRunResult(
                        success=True, goal=goal, status="completed", window_title=win.title,
                        steps=history, extracted_text=extracted, cache_hit=False, planner_used=True,
                    )
                instruction = str(prop.get("instruction") or "").strip()
                if not instruction:
                    return DesktopPlanRunResult(
                        success=False, goal=goal, status="failed", window_title=win.title,
                        steps=history, error=str(prop.get("reason") or "Empty desktop planner instruction"),
                        planner_used=True,
                    )

            res = self.actor.act(win, instruction, operator_approved=operator_approved)
            if not res.success and active_pol is not None and int(active_pol.max_step_retries) > 1 and "not found" in str(res.error or "").lower():
                import time
                time.sleep(min(2.0, active_pol.hydration_retry_ms / 1000.0))
                res = self.actor.act(win, instruction, operator_approved=operator_approved)
            used_instructions.append(instruction)
            if res.extracted_text:
                extracted = (extracted + "\n" + res.extracted_text).strip() if extracted else res.extracted_text
            history.append({
                "step": step_idx,
                "instruction": instruction,
                "action": res.action,
                "ref": res.ref,
                "verified": res.verified,
                "signals": res.signals,
                "error": res.error,
            })
            if res.paused_confirm:
                if self.trajectory_store is not None and reward_calc is not None and ep_id:
                    from core.learning.reward import StepOutcome
                    rb = reward_calc.compute(StepOutcome(safety_blocked=True, error_code="SAFETY_CONFIRM"))
                    self.trajectory_store.record_transition(
                        episode_id=ep_id, step_idx=step_idx, context_key=f"desktop:{app_key}/",
                        action_kind=res.action, intent=instruction, reward=rb.total,
                        reward_breakdown=rb.components, error_code="SAFETY_CONFIRM", error=res.error, done=True,
                    )
                _finish_ep("paused_confirm", safety_blocks=1)
                self._notify_pause(win.title, "paused_confirm", "confirm", res.error, "Approve desktop action explicitly.")
                return DesktopPlanRunResult(
                    success=False, goal=goal, status="paused_confirm", window_title=win.title,
                    steps=history, extracted_text=extracted, cache_hit=cache_hit, planner_used=planner_used, error=res.error,
                )
            if self.trajectory_store is not None and reward_calc is not None and ep_id:
                from core.learning.reward import StepOutcome
                err_code = "" if res.success else "DESKTOP_STEP_FAILED"
                rb = reward_calc.compute(StepOutcome(
                    verified=bool(res.verified),
                    verification_signals=tuple(res.signals or ()),
                    ai_used=planner_used,
                    error_code=err_code,
                ))
                arm_id = res.ref or res.action
                ctx_key = f"desktop:{app_key}/"
                self.trajectory_store.record_transition(
                    episode_id=ep_id, step_idx=step_idx, context_key=ctx_key,
                    action_kind=res.action, intent=instruction, decision_slot="desktop_target",
                    arm_id=arm_id, reward=rb.total, reward_breakdown=rb.components,
                    verified=bool(res.verified), error_code=err_code, error=res.error,
                )
                if self.bandit is not None and arm_id:
                    try:
                        self.bandit.update(ctx_key, "desktop_target", arm_id, rb.reward_01)
                    except Exception as _exc:  # noqa: BLE001
                        log.debug("Ignored error: %r", _exc)
            if not res.success:
                if cached_row is not None and self.plan_cache is not None:
                    self.plan_cache.record_outcome(cached_row["plan_key"], False)
                _finish_ep("failed")
                return DesktopPlanRunResult(
                    success=False, goal=goal, status="failed", window_title=win.title,
                    steps=history, extracted_text=extracted, cache_hit=cache_hit, planner_used=planner_used, error=res.error,
                )

        return DesktopPlanRunResult(
            success=False, goal=goal, status="failed", window_title=win.title,
            steps=history, extracted_text=extracted, cache_hit=cache_hit, planner_used=planner_used,
            error=f"Exceeded max_steps={self.max_steps}",
        )
