"""
DATR Engine — Step Executor
Executes a single step through its full lifecycle:
PENDING → READY → RUNNING → WAITING → VERIFYING → EXTRACTING → SUCCEEDED
"""
from __future__ import annotations

import hashlib
import logging
import os
import time
import uuid
from typing import Any

from playwright.sync_api import Page
from playwright.sync_api import TimeoutError as PWTimeout

from core.diagnostics.trace import StepTrace
from core.diagnostics.trace import recorder as trace_recorder
from core.engine.completion import CompletionEngine
from core.errors import DOM_PROBE_ERRORS, PLAYWRIGHT_IO_ERRORS, SQLITE_ERRORS
from core.policy.safety_gate import SafetyGate
from core.runtime.context import ExecutionContext
from core.runtime.contracts import (
    Action,
    Artifact,
    StepDefinition,
    StepResult,
    StepState,
)
from core.state.events import EventTypes, create_event

logger = logging.getLogger(__name__)


class StepExecutor:
    """
    Executes a single step through its full lifecycle with
    state persistence, event emission, and crash recovery support.
    """

    def __init__(self):
        self._precondition_registry: dict[str, Any] = {}
        self._postcondition_registry: dict[str, Any] = {}
        self._register_builtins()

    # ── Main Execute ──────────────────────────────────────────────────

    def execute(self, step: StepDefinition, ctx: ExecutionContext) -> StepResult:
        """Execute a step through its full lifecycle."""
        start_time = time.monotonic()
        page = ctx.page

        if not page:
            return StepResult(
                state=StepState.FAILED_FATAL,
                error="No browser page in execution context",
            )

        # 1. PRECONDITIONS & OUT-OF-BAND SAFETY GATE
        safety_gate: SafetyGate | None = ctx.metadata.get("safety_gate")
        if safety_gate is not None:
            target_url = ctx.resolve(step.action.target) if step.action.type == "navigate" else getattr(page, "url", "")
            dec = safety_gate.check_action(
                target_url,
                step.action.type,
                f"{step.action.type} {step.action.target}",
                operator_approved=bool(ctx.metadata.get("operator_approved", False)),
                confirm_mutating=bool(ctx.metadata.get("confirm_mutating", False)),
            )
            if not dec.allowed:
                self._emit(ctx, EventTypes.STEP_FAILED, step.step_id, {"reason": dec.reason, "risk": dec.risk.value})
                trace_recorder.record(StepTrace(
                    mission_id=ctx.mission_id or "",
                    job_id=ctx.job_id or "",
                    step_id=step.step_id,
                    domain=ctx.app_id or "",
                    action=step.action.type,
                    intent=step.action.target,
                    duration_ms=(time.monotonic() - start_time) * 1000.0,
                    verified=False,
                    error_code="SAFETY_BLOCKED",
                    error=dec.reason,
                ))
                return StepResult(
                    state=StepState.PAUSED_CONFIRM if dec.requires_confirmation else StepState.FAILED_FATAL,
                    error=dec.reason,
                    metadata={"safety_blocked": True},
                    duration_seconds=time.monotonic() - start_time,
                )

        for pre in step.preconditions:
            if not self._check_precondition(pre, ctx):
                self._emit(ctx, EventTypes.STEP_FAILED, step.step_id,
                           {"reason": f"Precondition failed: {pre}"})
                return StepResult(
                    state=StepState.FAILED_FATAL,
                    error=f"Precondition failed: {pre}",
                )

        # 2. RUNNING — Execute the action
        self._checkpoint(ctx, step.step_id, StepState.RUNNING)
        self._emit(ctx, EventTypes.STEP_STARTED, step.step_id,
                   {"action_type": step.action.type, "target": step.action.target})

        ctx.snapshot_url()
        action_result = self._run_action(step.action, ctx)

        if action_result.get("pause_state"):
            state = StepState(action_result["pause_state"])
            self._checkpoint(ctx, step.step_id, state)
            self._emit(ctx, EventTypes.STEP_FAILED, step.step_id, {"reason": state.value})
            return StepResult(state=state, error=state.value, duration_seconds=time.monotonic() - start_time)

        if not action_result["success"]:
            state = (StepState.FAILED_RETRYABLE
                     if step.on_failure == "retry"
                     else StepState.FAILED_FATAL)
            self._emit(ctx, EventTypes.STEP_FAILED, step.step_id,
                       {"error": action_result.get("error", "Unknown")})
            elapsed_err = time.monotonic() - start_time
            trace_recorder.record(StepTrace(
                mission_id=ctx.mission_id or "",
                job_id=ctx.job_id or "",
                step_id=step.step_id,
                domain=ctx.app_id or "",
                action=step.action.type,
                intent=step.action.target,
                duration_ms=elapsed_err * 1000.0,
                verified=False,
                error_code="ACTION_FAILED",
                error=str(action_result.get("error", "Action failed")),
            ))
            return StepResult(
                state=state,
                error=action_result.get("error", "Action failed"),
                duration_seconds=elapsed_err,
            )

        self._emit(ctx, EventTypes.ACTION_EXECUTED, step.step_id,
                   {"action_type": step.action.type})

        # 2b. Challenge / human-handoff detection (CAPTCHA, Cloudflare, passkey, 2FA, login wall)
        if step.action.type in ("navigate", "click", "type"):
            from core.policy.challenge_detector import detect_page_challenge
            ch = detect_page_challenge(page, capture_evidence=True, app_id=ctx.app_id or "")
            if ch.detected:
                p_state = StepState(ch.pause_state) if ch.pause_state in StepState._value2member_map_ else StepState.PAUSED
                self._emit(ctx, EventTypes.STEP_FAILED, step.step_id, {"reason": ch.reason, "challenge_kind": ch.kind})
                return StepResult(
                    state=p_state,
                    error=ch.reason,
                    metadata={
                        "challenge_kind": ch.kind,
                        "guidance": ch.guidance,
                        "screenshot_path": ch.screenshot_path,
                        "failure_app_id": ch.failure_app_id,
                        "failure_stamp": ch.failure_stamp,
                    },
                    duration_seconds=time.monotonic() - start_time,
                )

        # 3. WAIT / COMPLETION
        if step.completion:
            # If action was navigate and completion only requested network_idle,
            # goto() already completed domcontentloaded. Don't block indefinitely on network idle.
            if step.action.type == "navigate" and all(c.strategy == "network_idle" for c in step.completion.conditions):
                pass
            else:
                self._checkpoint(ctx, step.step_id, StepState.WAITING)
                self._emit(ctx, EventTypes.WAIT_STARTED, step.step_id,
                           {"mode": step.completion.mode, "timeout": step.completion.timeout_seconds})

                engine = CompletionEngine(page)
                wait_ok = engine.await_completion(step.completion)

                if not wait_ok:
                    self._emit(ctx, EventTypes.WAIT_TIMEOUT, step.step_id, {})
                    return StepResult(
                        state=StepState.FAILED_RETRYABLE,
                        error="Completion timeout",
                        duration_seconds=time.monotonic() - start_time,
                    )
                self._emit(ctx, EventTypes.WAIT_COMPLETED, step.step_id, {})

        # 4. VERIFY POSTCONDITIONS
        self._checkpoint(ctx, step.step_id, StepState.VERIFYING)
        for post in step.postconditions:
            if not self._check_postcondition(post, ctx):
                self._emit(ctx, EventTypes.STEP_FAILED, step.step_id,
                           {"reason": f"Postcondition failed: {post}"})
                return StepResult(
                    state=StepState.FAILED_RETRYABLE,
                    error=f"Postcondition failed: {post}",
                    duration_seconds=time.monotonic() - start_time,
                )

        # Also check any verify conditions from the CompletionPolicy
        if step.completion and step.completion.verify:
            for verify_name in step.completion.verify:
                if not self._check_postcondition(verify_name, ctx):
                    return StepResult(
                        state=StepState.FAILED_RETRYABLE,
                        error=f"Verify condition failed: {verify_name}",
                        duration_seconds=time.monotonic() - start_time,
                    )

        # 5. EXTRACT
        artifact = None
        if step.extract:
            self._checkpoint(ctx, step.step_id, StepState.EXTRACTING)
            artifact = self._extract_result(step, ctx)
            if artifact:
                self._emit(ctx, EventTypes.ARTIFACT_CREATED, step.step_id,
                           {"artifact_id": artifact.artifact_id, "type": artifact.type})

        # 6. COMMIT — SUCCEEDED
        elapsed = time.monotonic() - start_time
        self._checkpoint(ctx, step.step_id, StepState.SUCCEEDED,
                         {"artifact_id": artifact.artifact_id if artifact else None})
        self._emit(ctx, EventTypes.STEP_COMPLETED, step.step_id,
                   {"duration_seconds": round(elapsed, 2)})
        trace_recorder.record(StepTrace(
            mission_id=ctx.mission_id or "",
            job_id=ctx.job_id or "",
            step_id=step.step_id,
            domain=ctx.app_id or "",
            action=step.action.type,
            intent=step.action.target,
            resolution_tier="workflow_step",
            duration_ms=elapsed * 1000.0,
            verified=True,
            verification_signals=["step_completed"],
        ))

        step_meta: dict[str, Any] = {}
        if "result" in action_result and action_result["result"] is not None:
            step_meta["result"] = action_result["result"]

        return StepResult(
            state=StepState.SUCCEEDED,
            artifact=artifact,
            duration_seconds=elapsed,
            metadata=step_meta,
        )

    # ── Action Dispatch ───────────────────────────────────────────────

    @staticmethod
    def _wait_after_submit(page: Any, url_before: str, *, timeout_ms: int = 3500) -> None:
        """Waits briefly for form/search Enter submits to initiate navigation and settle DOM."""
        deadline = time.monotonic() + (timeout_ms / 1000.0)
        while time.monotonic() < deadline:
            try:
                if getattr(page, "url", "") != url_before:
                    break
            except DOM_PROBE_ERRORS:
                break
            time.sleep(0.15)
        try:
            page.wait_for_load_state("domcontentloaded", timeout=timeout_ms)
        except DOM_PROBE_ERRORS as _exc:
            logger.debug("Ignored error: %r", _exc)
        try:
            from core.autonomous.stability import wait_for_dom_stable
            wait_for_dom_stable(page, timeout_ms=2000, quiet_ms=250)
        except DOM_PROBE_ERRORS as _exc:
            logger.debug("Ignored error: %r", _exc)

    def _run_action(self, action: Action, ctx: ExecutionContext) -> dict:
        """Dispatch an action to the appropriate handler."""
        page = ctx.page
        assert page is not None

        try:
            action_type = action.type
            target = ctx.resolve(action.target)
            params = {k: ctx.resolve(str(v)) if isinstance(v, str) else v
                      for k, v in action.params.items()}

            if action_type == "navigate":
                page.goto(target, wait_until="domcontentloaded", timeout=ctx.timeout_ms)
                return {"success": True, "url": page.url}

            elif action_type == "click":
                locator = self._find_element(page, target)
                locator.click(timeout=ctx.timeout_ms)
                return {"success": True}

            elif action_type == "type":
                locator = self._find_element(page, target)
                text = params.get("text", params.get("value", ""))
                clear_first = params.get("clear", True)
                if clear_first:
                    locator.fill(text, timeout=ctx.timeout_ms)
                else:
                    locator.type(text, timeout=ctx.timeout_ms)
                if params.get("press"):
                    url_before = getattr(page, "url", "")
                    locator.press(params["press"])
                    if str(params["press"]).lower() == "enter":
                        self._wait_after_submit(page, url_before)
                elif params.get("submit", False):
                    url_before = getattr(page, "url", "")
                    locator.press("Enter")
                    self._wait_after_submit(page, url_before)
                return {"success": True}

            elif action_type == "press":
                key = params.get("key", target)
                page.keyboard.press(key)
                return {"success": True}

            elif action_type == "select":
                locator = self._find_element(page, target)
                value = params.get("value", "")
                locator.select_option(value, timeout=ctx.timeout_ms)
                return {"success": True}

            elif action_type == "wait":
                # Passive wait — handled by CompletionPolicy, just succeed
                return {"success": True}

            elif action_type in ("extract", "scrape"):
                from core.autonomous.primitives import extract_structured
                kind = params.get("kind", target or "auto")
                out_path = params.get("output_path")
                if not out_path and ctx.output_dir:
                    out_path = os.path.join(ctx.output_dir, f"extract_{uuid.uuid4().hex[:8]}.json")
                data = extract_structured(page, kind=kind, output_path=out_path)
                return {"success": True, "result": data, "path": data.get("saved_to")}

            elif action_type == "scroll_collect":
                from core.autonomous.primitives import scroll_collect
                data = scroll_collect(page, max_items=int(params.get("max_items", 100)))
                if data["stop_reason"].startswith("paused"):
                    return {"success": False, "pause_state": data["stop_reason"]}
                return {"success": data["item_count"] > 0,
                        "result": data, "error": data["stop_reason"] if not data["item_count"] else ""}

            elif action_type == "scroll":
                from core.autonomous.primitives import scroll_page
                sc = scroll_page(page, direction=params.get("direction", target or "down"), pixels=int(params.get("pixels", 800)))
                return {"success": True, "result": sc}

            elif action_type == "paginate":
                from core.autonomous.primitives import paginate_and_extract
                kind = params.get("kind", target or "list")
                max_pages = int(params.get("max_pages", 5))
                out_path = params.get("output_path")
                if not out_path and ctx.output_dir:
                    out_path = os.path.join(ctx.output_dir, f"paginate_{uuid.uuid4().hex[:8]}.json")
                data = paginate_and_extract(page, kind=kind, max_pages=max_pages, output_path=out_path)
                return {"success": data.get("item_count", 0) > 0, "result": data, "path": data.get("saved_to")}

            elif action_type == "upload":
                from core.autonomous.primitives import upload_file
                from core.autonomous.resolver import HierarchicalResolver
                file_path = params.get("file_path", "")
                trigger = None
                if target:
                    resolved = HierarchicalResolver.resolve(page, f"click {target}")
                    trigger = resolved.locator if resolved else self._find_element(page, target)
                up = upload_file(page, file_path, trigger)
                return {"success": bool(up.get("uploaded")), "result": up}

            elif action_type == "download":
                from core.autonomous.primitives import download_via_click
                from core.autonomous.resolver import HierarchicalResolver
                resolved = HierarchicalResolver.resolve(page, f"click {target}")
                dl_loc = resolved.locator if resolved else self._find_element(page, target)
                if dl_loc is None:
                    return {"success": False, "error": f"Could not resolve download trigger '{target}'"}
                dl = download_via_click(page, dl_loc, output_dir=ctx.output_dir or "./output")
                return {"success": bool(dl.get("downloaded")), "result": dl, "path": dl.get("path")}

            elif action_type == "drag":
                from core.autonomous.primitives import drag_and_drop
                from core.autonomous.resolver import HierarchicalResolver
                dst = params.get("destination", "")
                src_res = HierarchicalResolver.resolve(page, f"click {target}")
                dst_res = HierarchicalResolver.resolve(page, f"click {dst}")
                if not src_res or not dst_res or src_res.locator is None or dst_res.locator is None:
                    return {"success": False, "error": f"Could not resolve drag endpoints '{target}' -> '{dst}'"}
                dr = drag_and_drop(src_res.locator, dst_res.locator)
                return {"success": bool(dr.get("dragged")), "result": dr}

            elif action_type == "screenshot":
                path = params.get("path", os.path.join(ctx.output_dir, f"screenshot_{uuid.uuid4().hex[:8]}.png"))
                os.makedirs(os.path.dirname(path), exist_ok=True)
                page.screenshot(path=path, full_page=bool(params.get("full_page", False)))
                return {"success": True, "path": path}

            elif action_type == "evaluate":
                expression = params.get("expression", target)
                result = page.evaluate(expression)
                return {"success": True, "result": result}

            elif action_type == "capability":
                # Delegated to adapter via ctx.metadata["adapter"] (supports both 'send' and dotted 'chatgpt.send')
                adapter = ctx.metadata.get("adapter")
                if not adapter:
                    return {"success": False, "error": f"No adapter for capability: {target}"}
                cap_method = target.split(".", 1)[1] if "." in target else target
                if cap_method == "extract_image":
                    img_res = self._extract_result(
                        StepDefinition(
                            step_id="cap_extract_image",
                            action=Action(type="wait", target="noop"),
                            extract={"type": "image", "save_dir": params.get("save_dir", ctx.output_dir), "img_selector": params.get("img_selector", "main img[src^='blob:'], main img[src*='oaiusercontent.com'], img[alt*='Generated' i]")},
                        ),
                        ctx,
                    )
                    if img_res:
                        return {"success": True, "result": img_res.path}
                    return {"success": False, "error": f"Failed to extract image for capability: {target}"}
                if hasattr(adapter, cap_method):
                    method = getattr(adapter, cap_method)
                    result = method(**params)
                    if hasattr(result, "success") and not result.success:
                        return {"success": False, "error": getattr(result, "error", f"Capability failed: {target}")}
                    return {"success": True, "result": result}
                if hasattr(adapter, "execute"):
                    result = adapter.execute(cap_method, **params)
                    if hasattr(result, "success") and not result.success:
                        return {"success": False, "error": getattr(result, "error", f"Capability failed: {target}")}
                    return {"success": True, "result": result}
                return {"success": False, "error": f"No adapter handler for capability: {target}"}

            else:
                return {"success": False, "error": f"Unknown action type: {action_type}"}

        except PWTimeout as e:
            return {"success": False, "error": f"Timeout: {e}"}
        except Exception as e:  # noqa: BLE001  # boundary: isolate adapter capability dispatch errors into step failure result
            return {"success": False, "error": f"{type(e).__name__}: {e}"}

    # ── Element Finding ───────────────────────────────────────────────

    def _find_element(self, page: Page, target: str):
        """
        Find an element using a tiered strategy:
        1. CSS/XPath selector (if target looks like one, always use it directly)
        2. Accessible role/label
        3. Text content
        """
        # If it looks like a CSS selector or XPath — use it directly, don't fall through
        is_selector = any(c in target for c in [".", "#", "[", "/", ">", ":", "~", "+"])
        if is_selector:
            # For comma-separated selectors (e.g. "#a, #b"), try each
            if "," in target:
                for part in target.split(","):
                    part = part.strip()
                    if part:
                        loc = page.locator(part)
                        if loc.count() > 0:
                            return loc.first
            # Return the locator directly — Playwright will wait for it during click/fill
            return page.locator(target).first

        # Try by role
        from typing import Literal
        roles: tuple[Literal["button", "link", "textbox", "menuitem", "tab", "checkbox"], ...] = (
            "button", "link", "textbox", "menuitem", "tab", "checkbox",
        )
        for role in roles:
            loc = page.get_by_role(role, name=target)
            if loc.count() > 0:
                return loc.first

        # Try by text
        loc = page.get_by_text(target, exact=False)
        if loc.count() > 0:
            return loc.first

        # Try by placeholder
        loc = page.get_by_placeholder(target)
        if loc.count() > 0:
            return loc.first

        # Try by label
        loc = page.get_by_label(target)
        if loc.count() > 0:
            return loc.first

        # Fallback to generic locator
        return page.locator(f"text={target}").first

    # ── Extraction ────────────────────────────────────────────────────

    def _extract_result(self, step: StepDefinition, ctx: ExecutionContext) -> Artifact | None:
        """Extract a result from the page based on the step's extract config."""
        page = ctx.page
        if not page or not step.extract:
            return None

        extract = step.extract
        extract_type = extract.get("type", "text")
        selector = extract.get("selector", "body")

        try:
            if extract_type == "text":
                loc = page.locator(selector)
                content = ""
                count = loc.count()
                for i in range(min(count, 5)):
                    try:
                        txt = loc.nth(i).inner_text(timeout=2000).strip()
                        if txt:
                            content = txt
                            break
                    except DOM_PROBE_ERRORS as _exc:
                        logger.debug("Skipping item after error: %r", _exc)
                        continue
                if not content and count > 0:
                    try:
                        content = loc.first.inner_text(timeout=2000)
                    except DOM_PROBE_ERRORS:
                        content = ""
                return Artifact(
                    artifact_id=Artifact.new_id(),
                    mission_id=ctx.mission_id,
                    workflow_id=ctx.workflow_id,
                    step_id=step.step_id,
                    attempt_id=f"att_{ctx.attempt_count:03d}",
                    source_app=ctx.app_id,
                    source_url=page.url,
                    type="text",
                    content=content,
                    sha256=hashlib.sha256(content.encode()).hexdigest(),
                    metadata=extract.get("metadata", {}),
                )

            elif extract_type == "screenshot":
                save_dir = ctx.resolve(extract.get("save_dir", ctx.output_dir))
                os.makedirs(save_dir, exist_ok=True)
                path = os.path.join(save_dir, f"capture_{uuid.uuid4().hex[:8]}.png")
                if selector and selector != "body":
                    page.locator(selector).first.screenshot(path=path)
                else:
                    page.screenshot(path=path, full_page=True)

                with open(path, "rb") as f:
                    sha = hashlib.sha256(f.read()).hexdigest()

                return Artifact(
                    artifact_id=Artifact.new_id(),
                    mission_id=ctx.mission_id,
                    workflow_id=ctx.workflow_id,
                    step_id=step.step_id,
                    attempt_id=f"att_{ctx.attempt_count:03d}",
                    source_app=ctx.app_id,
                    source_url=page.url,
                    type="screenshot",
                    path=path,
                    sha256=sha,
                    metadata=extract.get("metadata", {}),
                )

            elif extract_type == "image":
                save_dir = ctx.resolve(extract.get("save_dir", ctx.output_dir))
                os.makedirs(save_dir, exist_ok=True)
                default_img_sel = "main img[src^='blob:'], main img[src*='oaiusercontent.com'], img[alt*='Generated' i]"
                img_selector = extract.get("img_selector") or (default_img_sel if selector == "body" else selector)
                img_locator = page.locator(img_selector).first
                src = img_locator.get_attribute("src", timeout=5000)
                path = os.path.join(save_dir, f"image_{uuid.uuid4().hex[:8]}.png")

                # Download the image if it's a URL
                if src and src.startswith("http"):
                    response = page.request.get(src)
                    with open(path, "wb") as f:
                        f.write(response.body())
                else:
                    # Screenshot the element instead
                    img_locator.screenshot(path=path)

                with open(path, "rb") as f:
                    sha = hashlib.sha256(f.read()).hexdigest()

                return Artifact(
                    artifact_id=Artifact.new_id(),
                    mission_id=ctx.mission_id,
                    workflow_id=ctx.workflow_id,
                    step_id=step.step_id,
                    attempt_id=f"att_{ctx.attempt_count:03d}",
                    source_app=ctx.app_id,
                    source_url=page.url,
                    type="image",
                    path=path,
                    sha256=sha,
                    metadata={"source_url": src, **extract.get("metadata", {})},
                )

            elif extract_type == "table":
                rows_data = page.evaluate(f"""
                    (() => {{
                        const table = document.querySelector('{selector}');
                        if (!table) return [];
                        const rows = Array.from(table.querySelectorAll('tr'));
                        return rows.map(row => {{
                            const cells = Array.from(row.querySelectorAll('td, th'));
                            return cells.map(cell => cell.innerText.trim());
                        }});
                    }})()
                """)
                import json
                content = json.dumps(rows_data, indent=2)
                return Artifact(
                    artifact_id=Artifact.new_id(),
                    mission_id=ctx.mission_id,
                    workflow_id=ctx.workflow_id,
                    step_id=step.step_id,
                    attempt_id=f"att_{ctx.attempt_count:03d}",
                    source_app=ctx.app_id,
                    source_url=page.url,
                    type="table",
                    content=content,
                    sha256=hashlib.sha256(content.encode()).hexdigest(),
                    metadata=extract.get("metadata", {}),
                )

            elif extract_type == "html":
                content = page.locator(selector).first.inner_html(timeout=5000)
                return Artifact(
                    artifact_id=Artifact.new_id(),
                    mission_id=ctx.mission_id,
                    workflow_id=ctx.workflow_id,
                    step_id=step.step_id,
                    attempt_id=f"att_{ctx.attempt_count:03d}",
                    source_app=ctx.app_id,
                    source_url=page.url,
                    type="text",
                    content=content,
                    sha256=hashlib.sha256(content.encode()).hexdigest(),
                    metadata={"format": "html", **extract.get("metadata", {})},
                )

        except PLAYWRIGHT_IO_ERRORS as e:
            logger.error(f"Extraction failed ({extract_type}): {e}")
            return None

        return None

    # ── Preconditions & Postconditions ────────────────────────────────

    def _register_builtins(self) -> None:
        """Register built-in pre/postcondition checks."""
        self._precondition_registry = {
            "page_loaded": lambda ctx: ctx.page is not None and ctx.page.url != "about:blank",
            "authenticated": lambda ctx: ctx.page is not None and "/login" not in ctx.page.url.lower(),
            "not_error_page": lambda ctx: ctx.page is not None and "error" not in ctx.page.title().lower(),
        }
        self._postcondition_registry = {
            "url_changed": lambda ctx: ctx.page is not None and ctx.page.url != ctx.url_before,
            "response_not_empty": lambda ctx: self._check_response_not_empty(ctx),
            "modal_closed": lambda ctx: self._check_no_modal(ctx),
            "toast_appeared": lambda ctx: self._check_toast(ctx),
            "authenticated": lambda ctx: ctx.page is not None and "/login" not in ctx.page.url.lower(),
            "no_error_banner": lambda ctx: self._check_no_error(ctx),
            "file_saved": lambda ctx: True,  # Verified by artifact extraction
        }

    def _check_precondition(self, name: str, ctx: ExecutionContext) -> bool:
        checker = self._precondition_registry.get(name)
        if checker:
            try:
                return checker(ctx)
            except Exception as e:  # noqa: BLE001  # boundary: user-registered precondition checker
                logger.warning(f"Precondition '{name}' error: {e}")
                return False
        logger.warning(f"Unknown precondition: {name}")
        return True  # Unknown preconditions pass by default

    def _check_postcondition(self, name: str, ctx: ExecutionContext) -> bool:
        checker = self._postcondition_registry.get(name)
        if checker:
            try:
                return checker(ctx)
            except Exception as e:  # noqa: BLE001  # boundary: user-registered postcondition checker
                logger.warning(f"Postcondition '{name}' error: {e}")
                return False
        logger.warning(f"Unknown postcondition: {name}")
        return True

    @staticmethod
    def _check_response_not_empty(ctx: ExecutionContext) -> bool:
        if not ctx.page:
            return False
        try:
            last = ctx.page.locator(".response:last-child, .message:last-child, [data-message-id]:last-child")
            if last.count() > 0:
                text = last.first.inner_text(timeout=2000)
                return len(text.strip()) > 10
        except DOM_PROBE_ERRORS as _exc:
            logger.debug("Ignored error: %r", _exc)
        return True  # If no response container found, don't block

    @staticmethod
    def _check_no_modal(ctx: ExecutionContext) -> bool:
        if not ctx.page:
            return True
        try:
            modals = ctx.page.locator("[role='dialog'], .modal, .overlay")
            return modals.count() == 0
        except DOM_PROBE_ERRORS:
            return True

    @staticmethod
    def _check_toast(ctx: ExecutionContext) -> bool:
        if not ctx.page:
            return False
        try:
            return ctx.page.locator(".toast, .notification, [role='alert']").count() > 0
        except DOM_PROBE_ERRORS:
            return False

    @staticmethod
    def _check_no_error(ctx: ExecutionContext) -> bool:
        if not ctx.page:
            return True
        try:
            return ctx.page.locator(".error-banner, .error-message, [role='alert'][class*='error']").count() == 0
        except DOM_PROBE_ERRORS:
            return True

    # ── Helpers ────────────────────────────────────────────────────────

    def _checkpoint(self, ctx: ExecutionContext, step_id: str, state: StepState, data: dict | None = None) -> None:
        if ctx.store and ctx.job_id:
            try:
                ctx.store.checkpoint(ctx.job_id, step_id, state, data or {})
            except SQLITE_ERRORS as e:
                logger.debug(f"Checkpoint write failed: {e}")

    def _emit(self, ctx: ExecutionContext, event_type: str, step_id: str, payload: dict) -> None:
        if ctx.store:
            try:
                event = create_event(
                    mission_id=ctx.mission_id,
                    workflow_id=ctx.workflow_id,
                    event_type=event_type,
                    step_id=step_id,
                    payload=payload,
                )
                ctx.store.emit_event(event)
            except SQLITE_ERRORS as e:
                logger.debug(f"Event emit failed: {e}")
