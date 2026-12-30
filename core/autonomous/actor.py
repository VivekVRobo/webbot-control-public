"""
Autonomous Stealth Actor
Unified Sense -> Resolve -> Act -> Verify -> Learn -> Trace pipeline for arbitrary websites.
"""
from __future__ import annotations

import logging
import re
import time
from typing import Any
from urllib.parse import urlparse

from playwright.sync_api import Locator, Page

from core.autonomous.perception import PagePerceiver
from core.autonomous.primitives import (
    click_handling_popup,
    download_via_click,
    drag_and_drop,
    extract_structured,
    paginate_and_extract,
    scroll_collect,
    scroll_page,
    upload_file,
)
from core.autonomous.resolver import GroundingProvider, HierarchicalResolver
from core.autonomous.verifier import EffectVerifier
from core.base_bot import BotResult
from core.diagnostics.trace import StepTrace
from core.diagnostics.trace import recorder as trace_recorder
from core.errors import (
    DOM_PROBE_ERRORS,
    DOM_PROBE_RUNTIME_ERRORS,
    DOM_PROBE_SQLITE_ERRORS,
    PLAYWRIGHT_IO_ERRORS,
    SQLITE_ERRORS,
)
from core.stealth.human_input import HumanMovement

log = logging.getLogger("core.autonomous.actor")


def _controlled_fill(page: Page, locator: Locator, text: str) -> None:
    """Writes text reliably into standard inputs, React/Vue controlled fields, and contenteditable editors."""
    meta = locator.evaluate("""el => ({
        tag: el.tagName.toLowerCase(),
        ce: el.getAttribute('contenteditable') === 'true' || Boolean(el.isContentEditable),
    })""")
    locator.scroll_into_view_if_needed(timeout=2000)
    if meta.get("ce"):
        locator.click(timeout=2000)
        page.keyboard.press("Control+A")
        page.keyboard.press("Backspace")
        page.keyboard.insert_text(text)
        return

    try:
        HumanMovement.human_click(page, locator, timeout=2000)
    except DOM_PROBE_ERRORS:
        locator.click(timeout=2000)
    try:
        locator.fill(text, timeout=2500)
    except DOM_PROBE_ERRORS:
        page.keyboard.press("Control+A")
        page.keyboard.press("Backspace")
        HumanMovement.type_text(locator, text)

    # Ensure React/Vue value tracking sees the mutation if fill didn't stick
    try:
        current = locator.input_value(timeout=500)
        if text not in current:
            locator.evaluate(
                """(el, val) => {
                    const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
                    const setter = Object.getOwnPropertyDescriptor(proto, 'value')?.set;
                    if (setter) setter.call(el, val);
                    else el.value = val;
                    el.dispatchEvent(new Event('input', { bubbles: true }));
                    el.dispatchEvent(new Event('change', { bubbles: true }));
                }""",
                text,
            )
    except DOM_PROBE_ERRORS as _exc:
        log.debug("Ignored error: %r", _exc)


class AutonomousActor:
    """Executes verified actions on arbitrary web pages with self-healing and trace recording."""

    @classmethod
    def execute_instruction(
        cls,
        page: Page,
        instruction: str,
        timeout: float = 30.0,
        *,
        knowledge_store: Any | None = None,
        provider: GroundingProvider | None = None,
        verify: bool = True,
        mission_id: str = "",
        job_id: str = "",
        step_id: str = "",
        output_dir: str = "./output",
        popup_holder: dict[str, Any] | None = None,
        bandit: Any | None = None,
        policy: Any | None = None,
    ) -> BotResult:
        """Perceives the page, resolves target hierarchically, dispatches action, verifies effect, and learns."""
        start_time = time.perf_counter()
        initial_url = page.url
        domain = urlparse(initial_url).netloc.lower()
        clean_instr = instruction.strip()

        # First-class page-level primitives (extract, scroll, paginate, upload, download, drag)
        prim_res = cls._try_primitive_instruction(
            page,
            clean_instr,
            output_dir=output_dir,
            knowledge_store=knowledge_store,
            provider=provider,
            policy=policy,
            start_time=start_time,
        )
        if prim_res is not None:
            trace_recorder.record(StepTrace(
                mission_id=mission_id, job_id=job_id, step_id=step_id,
                domain=domain, action=prim_res.action, intent=clean_instr,
                resolution_tier="primitive", duration_ms=prim_res.duration_seconds * 1000.0,
                verified=prim_res.success,
                error_code="" if prim_res.success else "PRIMITIVE_FAILED",
                error=prim_res.error or "",
            ))
            return prim_res

        snapshot = PagePerceiver.capture(page, include_aria_snapshot=True, include_frames=True)
        if not snapshot.elements:
            trace_recorder.record(StepTrace(
                mission_id=mission_id, job_id=job_id, step_id=step_id,
                domain=domain, action="inspect", intent=instruction,
                duration_ms=(time.perf_counter() - start_time) * 1000.0,
                verified=False, error_code="NO_ELEMENTS", error=f"No interactive elements on {initial_url}",
            ))
            return BotResult(
                success=False,
                error=f"No interactive elements found on {initial_url}",
                action="inspect",
                duration_seconds=round(time.perf_counter() - start_time, 2),
            )

        resolved = HierarchicalResolver.resolve(
            page,
            instruction,
            snapshot=snapshot,
            knowledge_store=knowledge_store,
            provider=provider,
            bandit=bandit,
            policy=policy,
        )
        if not resolved:
            inventory = PagePerceiver.format_inventory(snapshot.elements, limit=15)
            trace_recorder.record(StepTrace(
                mission_id=mission_id, job_id=job_id, step_id=step_id,
                domain=domain, action="match", intent=instruction,
                duration_ms=(time.perf_counter() - start_time) * 1000.0,
                verified=False, error_code="RESOLVE_FAILED", error=instruction,
            ))
            return BotResult(
                success=False,
                error=f"Could not resolve target for instruction: '{instruction}'.\nTop visible elements:\n{inventory}",
                action="match",
                duration_seconds=round(time.perf_counter() - start_time, 2),
            )

        intent_key = f"{resolved.action}:{resolved.target_query.lower().strip()}"
        locator = resolved.locator
        baseline = EffectVerifier.capture_baseline(page, locator=locator)
        action_summary = ""
        dispatch_err: Exception | None = None
        popup_opened_flag = False
        active_target_page = page

        click_timeout_ms = int(getattr(policy, "click_timeout_ms", 2500) or 2500)
        click_strategy = str(getattr(policy, "click_strategy", "playwright_click") or "playwright_click")
        try:
            if resolved.click_coordinates is not None:
                cx, cy = resolved.click_coordinates
                page.mouse.click(cx, cy)
                try:
                    page.wait_for_load_state("domcontentloaded", timeout=2500)
                except DOM_PROBE_ERRORS as _exc:
                    log.debug("Ignored error: %r", _exc)
                action_summary = f"Visual coordinate click at ({int(cx)}, {int(cy)}) via {resolved.resolution_tier}"
            else:
                assert locator is not None
                locator.scroll_into_view_if_needed(timeout=2000)
                if resolved.action in ("type", "search"):
                    _controlled_fill(page, locator, resolved.payload)
                    if resolved.action == "search":
                        try:
                            locator.press("Enter", timeout=1500)
                        except DOM_PROBE_ERRORS:
                            page.keyboard.press("Enter")
                        try:
                            page.wait_for_load_state("domcontentloaded", timeout=4000)
                        except DOM_PROBE_ERRORS as _exc:
                            log.debug("Ignored error: %r", _exc)
                    action_summary = f"Typed '{resolved.payload}' via {resolved.resolution_tier} ({resolved.selector})"

                elif resolved.action == "select":
                    try:
                        locator.select_option(label=resolved.payload, timeout=click_timeout_ms)
                    except DOM_PROBE_ERRORS:
                        locator.select_option(value=resolved.payload, timeout=click_timeout_ms)
                    action_summary = f"Selected '{resolved.payload}' via {resolved.resolution_tier} ({resolved.selector})"

                elif resolved.action in ("toggle", "check"):
                    locator.click(timeout=click_timeout_ms)
                    action_summary = f"Toggled element via {resolved.resolution_tier} ({resolved.selector})"

                else:
                    if click_strategy == "overlay_then_click":
                        try:
                            from core.autonomous.overlays import dismiss_blocking_overlays
                            dismiss_blocking_overlays(page)
                        except DOM_PROBE_ERRORS as _exc:
                            log.debug("Ignored error: %r", _exc)
                    elif click_strategy == "human_click":
                        try:
                            HumanMovement.human_click(page, locator, timeout=click_timeout_ms)
                            action_summary = f"Clicked (human) via {resolved.resolution_tier} ({resolved.selector})"
                            new_page, popup_opened = page, False
                        except DOM_PROBE_ERRORS:
                            new_page, popup_opened = click_handling_popup(page, locator, popup_timeout_ms=1000, click_timeout_ms=click_timeout_ms)
                    elif click_strategy == "js_click_last_resort":
                        locator.evaluate("el => el.click()")
                        new_page, popup_opened = page, False
                    if click_strategy in ("playwright_click", "overlay_then_click"):
                        new_page, popup_opened = click_handling_popup(page, locator, popup_timeout_ms=1000, click_timeout_ms=click_timeout_ms)
                    if popup_opened:
                        popup_opened_flag = True
                        active_target_page = new_page
                        if popup_holder is not None:
                            popup_holder["page"] = new_page
                            popup_holder["popup_opened"] = True
                    try:
                        new_page.wait_for_load_state("domcontentloaded", timeout=3000)
                    except DOM_PROBE_ERRORS as _exc:
                        log.debug("Ignored error: %r", _exc)
                    if not action_summary:
                        action_summary = (
                            f"Clicked (opened new tab/popup) via {resolved.resolution_tier} ({resolved.selector})"
                            if popup_opened
                            else f"Clicked via {resolved.resolution_tier} ({resolved.selector})"
                        )

        except DOM_PROBE_RUNTIME_ERRORS as exc:
            dispatch_err = exc
            log.warning("AUTONOMOUS_DISPATCH_FAILED instruction=%r error=%r, checking overlays / escalating", instruction, exc)
            # First: safely dismiss blocking cookie/consent/promo overlays and retry once if intercepted
            if resolved.action == "click" and locator is not None:
                err_low = str(exc).lower()
                if any(k in err_low for k in ("intercepts pointer events", "timeout", "not visible", "obscured", "overlay")):
                    try:
                        from core.autonomous.overlays import dismiss_blocking_overlays
                        ov = dismiss_blocking_overlays(page)
                        if ov.dismissed:
                            log.info("OVERLAY_DISMISSED actions=%s retrying click", ov.actions)
                            locator.click(timeout=2500)
                            dispatch_err = None
                            action_summary = f"Dismissed overlay ({', '.join(ov.actions)}) and clicked {resolved.selector}"
                    except DOM_PROBE_ERRORS as ov_err:
                        log.debug("OVERLAY_RETRY_FAILED error=%r", ov_err)
            if dispatch_err is not None:
                try:
                    from core.runtime.resilient_actor import ResilientActor
                    if resolved.action in ("type", "search"):
                        res = ResilientActor.type_text(page, resolved.selector, resolved.payload, element_key=intent_key)
                        if res.success:
                            if resolved.action == "search":
                                page.keyboard.press("Enter")
                            dispatch_err = None
                            action_summary = res.text
                    elif resolved.action == "click":
                        res = ResilientActor.click(page, resolved.selector, element_key=intent_key)
                        if res.success:
                            dispatch_err = None
                            action_summary = res.text
                except DOM_PROBE_ERRORS as esc_err:
                    log.debug("RESILIENT_ESCALATION_FAILED error=%r", esc_err)

        if dispatch_err is not None:
            if knowledge_store is not None and resolved.resolution_tier in ("tier0_cache", "tier0_bandit"):
                try:
                    knowledge_store.record_outcome(initial_url, intent_key, resolved.selector, success=False)
                except SQLITE_ERRORS as _exc:
                    log.debug("Ignored error: %r", _exc)
            dur_s = round(time.perf_counter() - start_time, 3)
            trace_recorder.record(StepTrace(
                mission_id=mission_id, job_id=job_id, step_id=step_id,
                domain=domain, action=resolved.action, intent=instruction,
                resolution_tier=resolved.resolution_tier, locator_used=resolved.selector,
                confidence=resolved.confidence, duration_ms=dur_s * 1000.0,
                verified=False, error_code="DISPATCH_FAILED", error=str(dispatch_err),
            ))
            return BotResult(
                success=False,
                error=f"Autonomous action failed: {dispatch_err}",
                action=resolved.action,
                duration_seconds=dur_s,
            )

        # Post-action effect verification (opening a new tab/popup is itself a verified navigation effect)
        if popup_opened_flag:
            verified_ok = True
            signals = ["popup_opened"]
            v_errors = []
            url_changed = True
            failed_reqs = []
        elif verify:
            vr = EffectVerifier.verify(
                page,
                resolved.action,
                baseline,
                expected_value=resolved.payload,
                locator=locator,
                timeout_ms=min(int(timeout * 1000), 2500),
            )
            verified_ok = vr.verified
            signals = vr.signals
            v_errors = vr.errors
            url_changed = vr.url_changed
            failed_reqs = vr.failed_requests
        else:
            verified_ok = True
            signals = ["verify_skipped"]
            v_errors = []
            url_changed = page.url != initial_url
            failed_reqs = []

        # Persist ONLY verified outcomes into KnowledgeStore / AutonomousLearner
        if knowledge_store is not None:
            try:
                knowledge_store.record_outcome(
                    initial_url,
                    intent_key,
                    resolved.selector,
                    success=verified_ok,
                    locator=locator if verified_ok else None,
                    role=resolved.element.role if resolved.element else "",
                    accessible_name=resolved.element.name if resolved.element else resolved.target_query,
                )
            except DOM_PROBE_SQLITE_ERRORS as exc:
                log.debug("KNOWLEDGE_RECORD_ERR error=%r", exc)

        dur_s = round(time.perf_counter() - start_time, 3)
        trace_recorder.record(StepTrace(
            mission_id=mission_id, job_id=job_id, step_id=step_id,
            domain=domain, action=resolved.action, intent=instruction,
            resolution_tier=resolved.resolution_tier, locator_used=resolved.selector,
            confidence=resolved.confidence, duration_ms=dur_s * 1000.0,
            verified=verified_ok, verification_signals=signals,
            failed_requests=failed_reqs,
            error_code="" if verified_ok else "VERIFY_FAILED",
            error="; ".join(v_errors),
        ))

        return BotResult(
            success=verified_ok,
            text=action_summary if verified_ok else "",
            error=None if verified_ok else "; ".join(v_errors),
            data={
                "element_ref": resolved.element.ref if resolved.element else "",
                "element_index": resolved.element.index if resolved.element else 0,
                "target_name": resolved.element.name if resolved.element else resolved.target_query,
                "selector": resolved.selector,
                "action": resolved.action,
                "payload": resolved.payload,
                "resolution_tier": resolved.resolution_tier,
                "policy_version": str(getattr(policy, "version_id", "v1")),
                "click_strategy": click_strategy,
                "url_before": initial_url,
                "url_after": active_target_page.url,
                "url_changed": url_changed,
                "popup_opened": bool(popup_opened_flag or (popup_holder and popup_holder.get("popup_opened"))),
                "confidence": resolved.confidence,
                "verification_signals": signals,
                "verification_errors": v_errors,
            },
            action=resolved.action,
            duration_seconds=dur_s,
        )

    @classmethod
    def _try_primitive_instruction(
        cls,
        page: Page,
        instr: str,
        *,
        output_dir: str = "./output",
        knowledge_store: Any | None = None,
        provider: GroundingProvider | None = None,
        policy: Any | None = None,
        start_time: float,
    ) -> BotResult | None:
        lower = instr.lower()
        ext_strategy = str(getattr(policy, "extract_strategy", "auto") or "auto")
        list_mode = ext_strategy if ext_strategy in ("standard_list", "card_grid") else "auto"

        if lower in ("extract api_json", "scrape api_json"):
            try:
                data = extract_structured(page, kind="api_json")
            except ValueError as exc:
                return BotResult(success=False, error=str(exc), action="extract")
            return BotResult(success=True, action="extract", text="Observed JSON response",
                             data={"extracted": data, "verification_signals": ["api_json_received"]})

        collect = re.fullmatch(r"scroll[ _]collect(?:\s+(\d+))?", lower)
        if collect:
            try:
                data = scroll_collect(page, max_items=int(collect.group(1) or 100))
            except PLAYWRIGHT_IO_ERRORS as exc:
                return BotResult(success=False, action="scroll_collect", error=str(exc))
            blocked = data["stop_reason"].startswith("paused")
            ok = data["item_count"] > 0 and not blocked
            return BotResult(success=ok, action="scroll_collect",
                             data={"extracted": data, "verification_signals": ["collected"] if ok else []},
                             error=None if ok else data["stop_reason"])

        # 1. Scroll
        scroll_m = re.fullmatch(r"scroll(?:\s+(down|up|top|bottom))?(?:\s+(\d+)\s*(?:px)?)?", lower)
        if scroll_m:
            direction = scroll_m.group(1) or "down"
            pixels = int(scroll_m.group(2) or 800)
            sc = scroll_page(page, direction=direction, pixels=pixels)
            return BotResult(
                success=True,
                text=f"Scrolled {direction} ({sc['scroll_before']} -> {sc['scroll_after']})",
                data={"scroll": sc, "url_after": page.url, "verification_signals": ["scrolled"]},
                action="scroll",
                duration_seconds=round(time.perf_counter() - start_time, 3),
            )

        # 2. Extract / scrape (with 1-shot backoff retry on transient rate-limit/throttle shells)
        ext_m = re.fullmatch(r"(?:extract|scrape)(?:\s+(table|tables|links|list|text|auto))?", lower)
        if ext_m:
            raw_kind = ext_m.group(1) or ("table" if ext_strategy == "table_first" else "auto")
            kind = "table" if raw_kind == "tables" else raw_kind
            extracted = extract_structured(page, kind=kind, list_mode=list_mode)
            if kind == "links" and len(extracted.get("links") or []) <= 3:
                try:
                    body_low = str(page.evaluate("() => (document.body ? document.body.innerText : '').slice(0, 600)") or "").lower()
                    if any(tok in body_low for tok in ("not able to serve your requests", "too many requests", "rate limit", "try again in a few moments")):
                        page.wait_for_timeout(1500)
                        page.reload(wait_until="domcontentloaded", timeout=10000)
                        extracted = extract_structured(page, kind=kind, list_mode=list_mode)
                except DOM_PROBE_ERRORS as _exc:
                    log.debug("Ignored error: %r", _exc)
            return BotResult(
                success=True,
                text=f"Extracted ({kind}) data from {page.url}",
                data={"extracted": extracted, "url_after": page.url, "verification_signals": ["extracted"]},
                action="extract",
                duration_seconds=round(time.perf_counter() - start_time, 3),
            )

        # 3. Paginate
        pag_m = re.match(r"paginate(?:\s+(table|list|links|auto))?(?:\s+(\d+))?", lower)
        if pag_m:
            kind = pag_m.group(1) or "list"
            max_pages = int(pag_m.group(2) or 5)
            extracted = paginate_and_extract(page, kind=kind, max_pages=max_pages, list_mode=list_mode)
            return BotResult(
                success=extracted["item_count"] > 0,
                text=f"Paginated {extracted['pages_visited']} page(s), collected {extracted['item_count']} item(s)",
                data={"extracted": extracted, "url_after": page.url, "verification_signals": ["paginated"]},
                action="paginate",
                duration_seconds=round(time.perf_counter() - start_time, 3),
            )

        # 4. Upload file
        up_m = re.match(r"upload\s+(.+?)(?:\s+(?:to|into)\s+(.+))?$", instr, re.IGNORECASE)
        if up_m:
            file_path = up_m.group(1).strip().strip('"').strip("'")
            target_label = (up_m.group(2) or "").strip()
            trigger = None
            if target_label:
                resolved = HierarchicalResolver.resolve(page, f"click {target_label}", knowledge_store=knowledge_store, provider=provider)
                trigger = resolved.locator if resolved else None
            try:
                up = upload_file(page, file_path, trigger)
                return BotResult(
                    success=up["uploaded"],
                    text=f"Uploaded {up['file_name']} via {up['strategy']}",
                    data={"upload": up, "url_after": page.url, "verification_signals": ["file_uploaded"]},
                    action="upload",
                    duration_seconds=round(time.perf_counter() - start_time, 3),
                )
            except PLAYWRIGHT_IO_ERRORS as exc:
                return BotResult(success=False, error=str(exc), action="upload", duration_seconds=round(time.perf_counter() - start_time, 3))

        # 5. Download via click
        dl_m = re.match(r"download\s+(.+)", instr, re.IGNORECASE)
        if dl_m:
            target_label = dl_m.group(1).strip()
            resolved = HierarchicalResolver.resolve(page, f"click {target_label}", knowledge_store=knowledge_store, provider=provider)
            if not resolved or resolved.locator is None:
                return BotResult(success=False, error=f"Could not find download target '{target_label}'", action="download", duration_seconds=round(time.perf_counter() - start_time, 3))
            try:
                dl = download_via_click(page, resolved.locator, output_dir=output_dir)
                return BotResult(
                    success=dl["downloaded"],
                    text=f"Downloaded {dl['file_name']} ({dl['size_bytes']} B) to {dl['path']}",
                    data={"download": dl, "url_after": page.url, "verification_signals": ["file_downloaded"]},
                    action="download",
                    duration_seconds=round(time.perf_counter() - start_time, 3),
                )
            except PLAYWRIGHT_IO_ERRORS as exc:
                return BotResult(success=False, error=str(exc), action="download", duration_seconds=round(time.perf_counter() - start_time, 3))

        # 6. Drag and drop
        drag_m = re.match(r"drag\s+(.+?)\s+(?:to|onto|into)\s+(.+)", instr, re.IGNORECASE)
        if drag_m:
            src_label, dst_label = drag_m.group(1).strip(), drag_m.group(2).strip()
            src_res = HierarchicalResolver.resolve(page, f"click {src_label}", knowledge_store=knowledge_store, provider=provider)
            dst_res = HierarchicalResolver.resolve(page, f"click {dst_label}", knowledge_store=knowledge_store, provider=provider)
            if not src_res or not dst_res or src_res.locator is None or dst_res.locator is None:
                return BotResult(success=False, error=f"Could not resolve drag endpoints '{src_label}' -> '{dst_label}'", action="drag", duration_seconds=round(time.perf_counter() - start_time, 3))
            try:
                dr = drag_and_drop(src_res.locator, dst_res.locator)
                return BotResult(
                    success=dr["dragged"],
                    text=f"Dragged '{src_label}' onto '{dst_label}'",
                    data={"drag": dr, "url_after": page.url, "verification_signals": ["dragged"]},
                    action="drag",
                    duration_seconds=round(time.perf_counter() - start_time, 3),
                )
            except PLAYWRIGHT_IO_ERRORS as exc:
                return BotResult(success=False, error=str(exc), action="drag", duration_seconds=round(time.perf_counter() - start_time, 3))

        return None
