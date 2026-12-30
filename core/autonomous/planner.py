"""Bounded autonomous Plan -> Execute -> Observe -> Replan engine behind SafetyGate."""
from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from playwright.sync_api import Page

from core.autonomous.actor import AutonomousActor
from core.autonomous.perception import PagePerceiver, PageSnapshot
from core.autonomous.resolver import GroundingProvider
from core.errors import DOM_PROBE_ERRORS, SQLITE_ERRORS
from core.policy.safety_gate import SafetyGate
from core.security.prompt_defense import sanitize_snapshot_for_llm

log = logging.getLogger("core.autonomous.planner")


@dataclass
class PlannedStep:
    instruction: str
    done: bool = False
    reason: str = ""
    navigate_url: str = ""
    extract_kind: str = ""


class PlannerProvider(Protocol):
    """Optional external LLM planner producing strictly structured next-step instructions."""
    def next_step(
        self,
        goal: str,
        sanitized_page_data: str,
        history: list[dict[str, Any]],
    ) -> PlannedStep: ...


@dataclass
class PlanRunResult:
    success: bool
    goal: str
    status: str  # "completed" | "paused_captcha" | "paused_passkey" | "paused_2fa" | "paused_auth" | "paused_confirm" | "paused_policy" | "budget_exhausted" | "failed"
    steps: list[dict[str, Any]] = field(default_factory=list)
    extracted_data: list[dict[str, Any]] = field(default_factory=list)
    final_url: str = ""
    error: str = ""
    challenge_kind: str = ""
    guidance: str = ""
    screenshot_path: str = ""
    failure_app_id: str = ""
    failure_stamp: str = ""
    retry_after_seconds: float | None = None
    site_profile: dict[str, Any] | None = None
    playbooks: list[str] = field(default_factory=list)


def split_goal_steps(goal: str) -> list[str]:
    """Splits simple multi-clause deterministic goals like 'search X; then click Y' into ordered steps."""
    parts = re.split(r"\s*(?:;\s*|\bthen\b|\band\s+then\b)\s*", goal.strip(), flags=re.IGNORECASE)
    return [p.strip() for p in parts if p.strip()]


def _rate_pause(response: Any, goal: str, url: str, history: list[dict[str, Any]]) -> PlanRunResult:
    import time
    from email.utils import parsedate_to_datetime

    value = response.headers.get("retry-after", "")
    seconds = None
    if value:
        try:
            seconds = float(int(value)) if value.isdigit() else parsedate_to_datetime(value).timestamp() - time.time()
        except (ValueError, TypeError, OverflowError):
            log.debug("Unparseable Retry-After header")
    return PlanRunResult(False, goal, "paused_rate_limit", steps=history, final_url=url,
                         error="HTTP 429", retry_after_seconds=seconds)


def _await_stream_if_active(page: Page) -> bool:
    """Wait on an observed stream only. A quiet page alone cannot prove a response started."""
    from core.engine.completion import CompletionEngine
    from core.runtime.contracts import CompletionCondition, CompletionPolicy

    stop = 'button[data-testid*="stop" i]:visible, button[aria-label*="stop" i]:visible'
    if not isinstance(page, Page) or not page.locator(stop).count():
        return True
    return CompletionEngine(page, observe_downloads=False).await_completion(CompletionPolicy(
        conditions=[CompletionCondition("streaming_idle", {
            "stop_selector": stop, "content_selector": "body", "stable_seconds": 1.5,
        })],
        timeout_seconds=60,
    ))


class AutonomousPlanner:
    """Executes bounded single- or multi-step goals safely on any URL."""

    def __init__(
        self,
        *,
        safety_gate: SafetyGate | None = None,
        planner_provider: PlannerProvider | None = None,
        grounding_provider: GroundingProvider | None = None,
        knowledge_store: Any | None = None,
        max_steps: int = 12,
        max_consecutive_failures: int = 3,
        output_dir: str = "./output",
        confirm_callback: Callable[[str, str], bool] | None = None,
        trajectory_store: Any | None = None,
        bandit: Any | None = None,
        policy_runtime: Any | None = None,
        app_id: str = "",
    ):
        self.app_id = app_id
        self.safety_gate = safety_gate or SafetyGate()
        self.planner_provider = planner_provider
        self.grounding_provider = grounding_provider
        self.knowledge_store = knowledge_store
        self.max_steps = max_steps
        self.max_consecutive_failures = max_consecutive_failures
        self.output_dir = output_dir
        self.confirm_callback = confirm_callback
        self.trajectory_store = trajectory_store
        self.bandit = bandit
        if policy_runtime is None and trajectory_store is not None:
            from core.learning.policy_runtime import PolicyRuntime
            policy_runtime = PolicyRuntime(trajectory_store)
        self.policy_runtime = policy_runtime

    def run(self, page: Page, url: str, goal: str) -> PlanRunResult:
        history: list[dict[str, Any]] = []
        extracted_data: list[dict[str, Any]] = []
        active_page = page

        # Out-of-band URL safety check
        url_dec = self.safety_gate.check_url(url)
        if not url_dec.allowed:
            return PlanRunResult(success=False, goal=goal, status="paused_policy", error=url_dec.reason, final_url=active_page.url)

        from core.learning.policy_runtime import ResolvedPolicy
        from core.learning.strategy_arms import DECISION_SLOT_ARMS, shielded_arms_for
        active_pol: ResolvedPolicy = (
            self.policy_runtime.resolve(url or active_page.url)
            if self.policy_runtime is not None
            else ResolvedPolicy()
        )
        if url and active_page.url != url:
            last_nav_err: Exception | None = None
            for attempt in range(2):
                try:
                    response = active_page.goto(url, wait_until="domcontentloaded")
                    if response is not None and getattr(response, "status", 0) == 429:
                        return _rate_pause(response, goal, active_page.url, history)
                    last_nav_err = None
                    break
                except Exception as exc:
                    msg_low = str(exc).lower()
                    is_transient = any(tok in msg_low for tok in ("timeout", "timed_out", "err_connection", "err_network"))
                    last_nav_err = exc
                    if attempt == 0 and is_transient:
                        try:
                            active_page.wait_for_timeout(1500)
                        except DOM_PROBE_ERRORS as _exc:
                            log.debug("Ignored error: %r", _exc)
                        continue
                    raise
            if last_nav_err is not None:
                raise last_nav_err
            try:
                from core.autonomous.stability import wait_for_dom_stable
                wait_for_dom_stable(active_page, timeout_ms=max(1500, active_pol.nav_settle_ms + 2000), quiet_ms=min(1000, active_pol.nav_settle_ms))
            except DOM_PROBE_ERRORS as _exc:
                log.debug("Ignored error: %r", _exc)

        from core.archetypes.playbooks import merge_playbooks
        from core.archetypes.profiler import profile_page
        from core.locators.knowledge_store import normalize_route
        from core.policy.challenge_detector import detect_page_challenge

        site_prof = profile_page(active_page, app_id=self.app_id, use_cache=False)
        directives = merge_playbooks(site_prof)
        site_prof_dict = site_prof.to_dict()
        site_prof_dict["directives"] = directives.to_dict()
        for warn in directives.warnings:
            log.info("PLAYBOOK_HINT domain=%s hint=%s", site_prof.domain, warn)

        ep_id = ""
        ai_calls = 0
        safety_blocks = 0
        reward_calc = None
        if self.trajectory_store is not None:
            from core.learning.reward import RewardCalculator, StepOutcome
            reward_calc = RewardCalculator()
            dom, rt = normalize_route(url or active_page.url)
            ep_id = self.trajectory_store.start_episode(domain=dom or "unknown", route_template=rt, goal=goal, surface="web")

        def _finish_ep(status: str) -> None:
            if self.trajectory_store is not None and ep_id:
                try:
                    self.trajectory_store.finish_episode(ep_id, status=status, ai_calls=ai_calls, safety_blocks=safety_blocks)
                except SQLITE_ERRORS as _exc:
                    log.debug("Ignored error: %r", _exc)

        planned_queue = split_goal_steps(goal) if self.planner_provider is None else []
        consecutive_failures = 0

        for step_idx in range(1, self.max_steps + 1):
            if step_idx > 1:
                site_prof = profile_page(active_page, app_id=self.app_id)
                directives = merge_playbooks(site_prof)
                site_prof_dict = site_prof.to_dict()
                site_prof_dict["directives"] = directives.to_dict()
            ch = detect_page_challenge(active_page, capture_evidence=True)
            if ch.detected:
                if self.trajectory_store is not None and reward_calc is not None and ep_id:
                    rb = reward_calc.compute(StepOutcome(challenge_paused=True, error_code=ch.pause_state))
                    dom_c, rt_c = normalize_route(active_page.url)
                    self.trajectory_store.record_transition(
                        episode_id=ep_id, step_idx=step_idx, context_key=f"{dom_c}{rt_c}",
                        action_kind="challenge_pause", reward=rb.total, reward_breakdown=rb.components,
                        error_code=ch.pause_state, error=ch.reason, done=True,
                    )
                _finish_ep(ch.pause_state)
                return PlanRunResult(
                    success=False,
                    goal=goal,
                    status=ch.pause_state,
                    steps=history,
                    extracted_data=extracted_data,
                    final_url=active_page.url,
                    error=ch.reason,
                    challenge_kind=ch.kind,
                    guidance=ch.guidance,
                    screenshot_path=ch.screenshot_path,
                    failure_app_id=ch.failure_app_id,
                    failure_stamp=ch.failure_stamp,
                    site_profile=site_prof_dict,
                    playbooks=list(directives.playbooks),
                )

            if self.planner_provider is not None:
                ai_calls += 1
                snap: PageSnapshot = PagePerceiver.capture(active_page, include_aria_snapshot=True, include_frames=False)
                safe_data = sanitize_snapshot_for_llm(snap, max_elements=35, max_aria_chars=1500)
                proposal = self.planner_provider.next_step(goal, safe_data, history)
                if proposal.done:
                    _finish_ep("completed")
                    return PlanRunResult(
                        success=True, goal=goal, status="completed",
                        steps=history, extracted_data=extracted_data, final_url=active_page.url,
                        site_profile=site_prof_dict, playbooks=list(directives.playbooks),
                    )
                if proposal.navigate_url:
                    nav_dec = self.safety_gate.check_url(proposal.navigate_url)
                    if not nav_dec.allowed:
                        return PlanRunResult(
                            success=False, goal=goal, status="paused_policy",
                            steps=history, extracted_data=extracted_data, final_url=active_page.url, error=nav_dec.reason,
                        )
                    response = active_page.goto(proposal.navigate_url, wait_until="domcontentloaded")
                    if response is not None and getattr(response, "status", 0) == 429:
                        return _rate_pause(response, goal, active_page.url, history)
                    try:
                        from core.autonomous.stability import wait_for_dom_stable
                        wait_for_dom_stable(active_page, timeout_ms=3000, quiet_ms=300)
                    except DOM_PROBE_ERRORS as _exc:
                        log.debug("Ignored error: %r", _exc)
                    history.append({"step": step_idx, "action": "navigate", "intent": proposal.navigate_url, "verified": True, "url": active_page.url})
                    consecutive_failures = 0
                    continue
                if proposal.extract_kind and not proposal.instruction:
                    instruction = f"extract {proposal.extract_kind}"
                else:
                    instruction = proposal.instruction.strip()
            else:
                if not planned_queue:
                    final_ok = len(history) > 0 and all(h.get("verified") for h in history)
                    _finish_ep("completed" if final_ok else "failed")
                    return PlanRunResult(
                        success=final_ok,
                        goal=goal,
                        status="completed" if final_ok else "failed",
                        steps=history, extracted_data=extracted_data, final_url=active_page.url,
                        site_profile=site_prof_dict, playbooks=list(directives.playbooks),
                    )
                instruction = planned_queue.pop(0)

            # Enrich bare 'extract' / 'scrape' using the active playbook's preferred kind
            if instruction.strip().lower() in ("extract", "scrape") and directives.preferred_extract_kind != "auto":
                instruction = f"extract {directives.preferred_extract_kind}"

            if not instruction:
                reason = proposal.reason or "Empty planner instruction"
                if reason.startswith("Planner bot error:"):
                    return PlanRunResult(
                        success=False, goal=goal, status="failed",
                        steps=history, extracted_data=extracted_data, final_url=active_page.url, error=reason,
                    )
                consecutive_failures += 1
                if consecutive_failures >= self.max_consecutive_failures:
                    return PlanRunResult(
                        success=False, goal=goal, status="failed",
                        steps=history, extracted_data=extracted_data, final_url=active_page.url, error=reason,
                    )
                continue

            # Out-of-band SafetyGate check before every action
            if not re.match(r"^(?:extract|scrape|scroll|wait)\b", instruction, re.IGNORECASE):
                site_prof = profile_page(active_page, app_id=self.app_id, use_cache=False)
                directives = merge_playbooks(site_prof)
                site_prof_dict = {**site_prof.to_dict(), "directives": directives.to_dict()}
            gate_dec = self.safety_gate.check_action(
                active_page.url, "auto", instruction, confirm_mutating=directives.confirm_mutating,
            )
            if not gate_dec.allowed:
                if gate_dec.requires_confirmation and self.confirm_callback is not None:
                    approved = bool(self.confirm_callback(active_page.url, instruction))
                    if not approved:
                        safety_blocks += 1
                        if self.trajectory_store is not None and reward_calc is not None and ep_id:
                            rb = reward_calc.compute(StepOutcome(safety_blocked=True, error_code="SAFETY_CONFIRM"))
                            dom_s, rt_s = normalize_route(active_page.url)
                            self.trajectory_store.record_transition(
                                episode_id=ep_id, step_idx=step_idx, context_key=f"{dom_s}{rt_s}",
                                action_kind="safety_gate", intent=instruction, reward=rb.total,
                                reward_breakdown=rb.components, error_code="SAFETY_CONFIRM", error=gate_dec.reason, done=True,
                            )
                        _finish_ep("paused_confirm")
                        return PlanRunResult(
                            success=False, goal=goal, status="paused_confirm",
                            steps=history, extracted_data=extracted_data, final_url=active_page.url, error=gate_dec.reason,
                            site_profile=site_prof_dict, playbooks=list(directives.playbooks),
                        )
                elif gate_dec.requires_confirmation:
                    safety_blocks += 1
                    _finish_ep("paused_confirm")
                    return PlanRunResult(
                        success=False, goal=goal, status="paused_confirm",
                        steps=history, extracted_data=extracted_data, final_url=active_page.url, error=gate_dec.reason,
                        site_profile=site_prof_dict, playbooks=list(directives.playbooks),
                    )
                else:
                    safety_blocks += 1
                    if self.trajectory_store is not None and reward_calc is not None and ep_id:
                        rb = reward_calc.compute(StepOutcome(safety_blocked=True, error_code="SAFETY_POLICY"))
                        dom_s, rt_s = normalize_route(active_page.url)
                        self.trajectory_store.record_transition(
                            episode_id=ep_id, step_idx=step_idx, context_key=f"{dom_s}{rt_s}",
                            action_kind="safety_gate", intent=instruction, reward=rb.total,
                            reward_breakdown=rb.components, error_code="SAFETY_POLICY", error=gate_dec.reason, done=True,
                        )
                    _finish_ep("paused_policy")
                    return PlanRunResult(
                        success=False, goal=goal, status="paused_policy",
                        steps=history, extracted_data=extracted_data, final_url=active_page.url, error=gate_dec.reason,
                        site_profile=site_prof_dict, playbooks=list(directives.playbooks),
                    )

            if (directives.completion_strategy == "streaming_idle"
                    and instruction.lower().startswith(("extract", "scrape", "download"))
                    and not _await_stream_if_active(active_page)):
                _finish_ep("failed")
                return PlanRunResult(False, goal, "failed", steps=history, final_url=active_page.url,
                                     site_profile=site_prof_dict, playbooks=list(directives.playbooks),
                                     error="Timed out waiting for streaming response")

            popup_holder: dict[str, Any] = {}
            url_before = active_page.url
            # Re-resolve policy dynamically (honors cross-domain redirects + kill switch)
            step_pol = (
                self.policy_runtime.resolve(url_before)
                if self.policy_runtime is not None
                else active_pol
            )
            # Bounded bandit-guided in-step fallback cascade (max 2 resolution_order attempts, never on paused_*)
            dom_s0, rt_s0 = normalize_route(url_before)
            step_ctx = f"{dom_s0}{rt_s0}"
            res_order_choice = step_pol.resolution_order
            fallback_order = "text_fallback_first" if res_order_choice == "dom_first" else "dom_first"
            if self.bandit is not None:
                try:
                    shield = shielded_arms_for("resolution_order", has_visual_provider=(self.grounding_provider is not None))
                    if hasattr(self.bandit, "select_ranked_arms"):
                        ranked = self.bandit.select_ranked_arms(step_ctx, "resolution_order", DECISION_SLOT_ARMS["resolution_order"], shielded_arms=shield)
                    else:
                        first_ord = self.bandit.select_arm(step_ctx, "resolution_order", DECISION_SLOT_ARMS["resolution_order"], shielded_arms=shield)
                        ranked = [first_ord, *[a for a in DECISION_SLOT_ARMS["resolution_order"] if a != first_ord and a not in shield]]
                    res_order_choice = ranked[0]
                    if len(ranked) >= 2:
                        fallback_order = ranked[1]
                except SQLITE_ERRORS as _exc:
                    log.debug("Ignored error: %r", _exc)
            from dataclasses import replace
            step_pol_eff = replace(step_pol, resolution_order=res_order_choice)

            res = AutonomousActor.execute_instruction(
                active_page,
                instruction,
                knowledge_store=self.knowledge_store,
                provider=self.grounding_provider,
                verify=True,
                step_id=f"plan_{step_idx:02d}",
                output_dir=self.output_dir,
                popup_holder=popup_holder,
                bandit=self.bandit,
                policy=step_pol_eff,
            )
            # One-shot retry after policy hydration settle + alternate resolution_order arm
            if not res.success and res.action == "match":
                if self.bandit is not None and reward_calc is not None:
                    try:
                        self.bandit.update(step_ctx, "resolution_order", res_order_choice, 0.0)
                    except SQLITE_ERRORS as _exc:
                        log.debug("Ignored error: %r", _exc)
                try:
                    active_page.wait_for_timeout(step_pol.hydration_retry_ms)
                except DOM_PROBE_ERRORS as _exc:
                    log.debug("Ignored error: %r", _exc)
                res_order_choice = fallback_order
                step_pol_eff = replace(step_pol, resolution_order=fallback_order)
                res = AutonomousActor.execute_instruction(
                    active_page,
                    instruction,
                    knowledge_store=self.knowledge_store,
                    provider=self.grounding_provider,
                    verify=True,
                    step_id=f"plan_{step_idx:02d}_fb",
                    output_dir=self.output_dir,
                    popup_holder=popup_holder,
                    bandit=self.bandit,
                    policy=step_pol_eff,
                )
            if popup_holder.get("page") is not None:
                active_page = popup_holder["page"]
            if res.success and planned_queue and (res.data.get("url_changed") or res.action == "search"):
                try:
                    from core.autonomous.stability import wait_for_dom_stable
                    settle_ms = step_pol.nav_settle_ms + directives.nav_settle_bonus_ms
                    wait_for_dom_stable(active_page, timeout_ms=max(1500, settle_ms + 2000), quiet_ms=min(1000, max(200, settle_ms)))
                except DOM_PROBE_ERRORS as _exc:
                    log.debug("Ignored error: %r", _exc)
            if res.action == "scroll_collect" and str(res.error).startswith("paused"):
                _finish_ep(str(res.error))
                return PlanRunResult(False, goal, str(res.error), steps=history, final_url=active_page.url,
                                     error="Challenge during scroll", site_profile=site_prof_dict,
                                     playbooks=list(directives.playbooks))
            if res.success and res.data.get("download"):
                extracted_data.append(res.data["download"])
            if res.data.get("extracted"):
                extracted_data.append(res.data["extracted"])

            entry = {
                "step": step_idx,
                "intent": instruction,
                "action": res.action,
                "payload": res.data.get("payload", ""),
                "verified": bool(res.success),
                "selector": res.data.get("selector", ""),
                "target_name": res.data.get("target_name", ""),
                "resolution_tier": res.data.get("resolution_tier", ""),
                "url_after": res.data.get("url_after", active_page.url),
                "popup_opened": bool(res.data.get("popup_opened", False)),
                "error": res.error or "",
                "signals": res.data.get("verification_signals", []),
            }
            history.append(entry)

            # Layer 1 + Layer 2 online reward logging & bandit update
            if self.trajectory_store is not None and reward_calc is not None and ep_id:
                dom_t, rt_t = normalize_route(url_before)
                sel_arm = str(res.data.get("selector", "") or "")
                tier = str(res.data.get("resolution_tier", "") or "")
                used_ai = tier in ("tier4_grounding", "tier4_visual_coords") or (self.planner_provider is not None)
                err_code = "" if res.success else ("RESOLVE_FAILED" if res.action == "match" else "STEP_FAILED")
                rb = reward_calc.compute(StepOutcome(
                    verified=bool(res.success),
                    verification_signals=tuple(res.data.get("verification_signals", [])),
                    ai_used=used_ai,
                    duration_seconds=float(res.duration_seconds or 0.0),
                    error_code=err_code,
                ))
                slot = "selector" if sel_arm and tier in ("tier0_cache", "tier0_bandit") else "resolution_tier"
                arm_id = sel_arm if slot == "selector" else (tier or res.action)
                ctx_key = f"{dom_t}{rt_t}|{res.action}:{str(res.data.get('target_name', '')).lower().strip()}" if slot == "selector" else f"{dom_t}{rt_t}"
                self.trajectory_store.record_transition(
                    episode_id=ep_id, step_idx=step_idx, context_key=ctx_key,
                    state_sig=url_before, next_state_sig=active_page.url,
                    action_kind=res.action, intent=instruction,
                    decision_slot=slot, arm_id=arm_id,
                    reward=rb.total, reward_breakdown=rb.components,
                    verified=bool(res.success), error_code=err_code, error=res.error or "",
                )
                if self.bandit is not None and arm_id:
                    try:
                        self.bandit.update(ctx_key, slot, arm_id, rb.reward_01)
                        # Credit winning/failing resolution_order arm separately for transfer learning
                        if res.action not in ("scroll", "extract", "paginate", "upload", "download", "drag"):
                            self.bandit.update(step_ctx, "resolution_order", res_order_choice, rb.reward_01)
                    except SQLITE_ERRORS as _exc:
                        log.debug("Ignored error: %r", _exc)

            if res.success:
                consecutive_failures = 0
            else:
                consecutive_failures += 1
                if consecutive_failures >= self.max_consecutive_failures or self.planner_provider is None:
                    _finish_ep("failed")
                    return PlanRunResult(
                        success=False, goal=goal, status="failed",
                        steps=history, extracted_data=extracted_data, final_url=active_page.url, error=res.error or "Step failed",
                        site_profile=site_prof_dict, playbooks=list(directives.playbooks),
                    )

        _finish_ep("budget_exhausted")
        return PlanRunResult(
            success=False, goal=goal, status="budget_exhausted",
            steps=history, extracted_data=extracted_data, final_url=active_page.url, error=f"Exceeded max_steps={self.max_steps}",
            site_profile=site_prof_dict, playbooks=list(directives.playbooks),
        )
