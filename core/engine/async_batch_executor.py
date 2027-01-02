"""Async playwright.async_api overlapping multi-tab batch executor for true single-context concurrency."""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from core.errors import DOM_PROBE_SQLITE_ERRORS, PLAYWRIGHT_ERRORS, PLAYWRIGHT_LIFECYCLE_ERRORS
from core.notifications.notifier import CompositeNotifier, NotificationEvent
from core.policy.safety_gate import SafetyGate
from core.runtime.contracts import Mission, StepDefinition, WorkflowDefinition, new_worker_id
from core.state.sqlite_store import SQLiteStateStore

log = logging.getLogger("core.engine.async_batch_executor")


def _resolve_vars(text: str, variables: dict[str, Any]) -> str:
    out = str(text or "")
    for k, v in variables.items():
        val = str(v)
        out = out.replace("{{" + k + "}}", val).replace("{" + k + "}", val)
    return out


async def _run_async_step(
    page: Any,
    step: StepDefinition,
    variables: dict[str, Any],
    *,
    safety_gate: SafetyGate | None = None,
    timeout_ms: int = 15000,
    output_dir: str = "./output",
) -> dict[str, Any]:
    """Executes one WorkflowDefinition step asynchronously against an async Playwright Page."""
    from pathlib import Path

    from core.policy.challenge_detector import detect_async_page_challenge

    action = step.action
    act_type = (action.type or "").lower().strip()
    target = _resolve_vars(action.target, variables)
    params = {
        k: _resolve_vars(str(v), variables) if isinstance(v, str) else v
        for k, v in (action.params or {}).items()
    }

    if safety_gate is not None:
        check_url = target if act_type == "navigate" else str(getattr(page, "url", "") or "")
        dec = safety_gate.check_action(check_url, act_type, f"{act_type} {target}")
        if not dec.allowed:
            return {
                "success": False,
                "paused": dec.requires_confirmation,
                "pause_state": "paused_confirm" if dec.requires_confirmation else "",
                "error": dec.reason,
            }

    extra_data: Any = None
    if act_type == "navigate":
        try:
            await page.goto(target, wait_until="domcontentloaded", timeout=timeout_ms)
        except Exception as nav_exc:
            msg_low = str(nav_exc).lower()
            if "timeout" in msg_low or "err_connection" in msg_low or "err_timed_out" in msg_low:
                log.info("ASYNC_GOTO_RETRY url=%s err=%s", target[:80], str(nav_exc)[:80])
                await asyncio.sleep(1.5)
                await page.goto(target, wait_until="domcontentloaded", timeout=timeout_ms)
            else:
                raise
    elif act_type == "click":
        await page.locator(target).first.click(timeout=timeout_ms)
    elif act_type == "click_handling_popup":
        ctx = page.context
        clicked = False
        popup_page = None
        try:
            async with ctx.expect_page(timeout=2500) as popup_info:
                await page.locator(target).first.click(timeout=timeout_ms)
                clicked = True
            popup_page = await popup_info.value
            extra_data = {"popup_url": popup_page.url}
            await popup_page.wait_for_load_state("domcontentloaded", timeout=timeout_ms)
            extra_data = {"popup_url": popup_page.url}
        except PLAYWRIGHT_ERRORS as exc:
            msg_low = str(exc).lower()
            if clicked or "click action done" in msg_low or "waiting for scheduled navigations to finish" in msg_low:
                log.debug("ASYNC_POPUP_NO_RETRY target=%s error=%r", target, exc)
            else:
                await page.locator(target).first.click(timeout=timeout_ms)
        finally:
            if popup_page is not None:
                try:
                    await popup_page.close()
                except PLAYWRIGHT_LIFECYCLE_ERRORS as close_exc:
                    log.debug("Ignored popup close error: %r", close_exc)
    elif act_type in ("type", "fill"):
        loc = page.locator(target).first
        text = str(params.get("text", params.get("value", "")))
        if params.get("clear", True):
            await loc.fill(text, timeout=timeout_ms)
        else:
            await loc.type(text, timeout=timeout_ms)
        if params.get("press"):
            await loc.press(str(params["press"]))
        elif params.get("submit", False):
            await loc.press("Enter")
    elif act_type == "press":
        await page.keyboard.press(str(params.get("key", target)))
    elif act_type == "select":
        await page.locator(target).first.select_option(str(params.get("value", "")), timeout=timeout_ms)
    elif act_type == "drag":
        dst = _resolve_vars(str(params.get("to") or params.get("destination") or ""), variables)
        await page.locator(target).first.drag_to(page.locator(dst).first, timeout=timeout_ms)
    elif act_type == "upload":
        file_path = _resolve_vars(str(params.get("file_path") or params.get("path") or ""), variables)
        loc = page.locator(target).first
        tag = await loc.evaluate("el => el.tagName.toLowerCase()")
        if tag == "input":
            await loc.set_input_files(file_path, timeout=timeout_ms)
        else:
            async with page.expect_file_chooser(timeout=timeout_ms) as fc_info:
                await loc.click(timeout=timeout_ms)
            chooser = await fc_info.value
            await chooser.set_files(file_path)
    elif act_type == "download":
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        async with page.expect_download(timeout=timeout_ms) as dl_info:
            await page.locator(target).first.click(timeout=timeout_ms)
        dl = await dl_info.value
        dest = out / (dl.suggested_filename or "download.bin")
        await dl.save_as(str(dest))
        extra_data = {"download_path": str(dest)}
    elif act_type == "paginate":
        item_sel = _resolve_vars(str(params.get("item_selector") or "article, li, tr"), variables)
        next_sel = _resolve_vars(str(params.get("next_selector") or target or "a:has-text('Next'), button:has-text('Next')"), variables)
        max_pages = max(1, int(params.get("max_pages", 3)))
        items: list[str] = []
        for idx_p in range(max_pages):
            batch = await page.eval_on_selector_all(item_sel, "els => els.map(e => (e.innerText || '').trim()).filter(Boolean)")
            items.extend(batch)
            if idx_p + 1 >= max_pages:
                break
            nxt = page.locator(next_sel).first
            if await nxt.count() == 0:
                break
            await nxt.click(timeout=timeout_ms)
            await page.wait_for_load_state("domcontentloaded", timeout=timeout_ms)
        extra_data = {"pages_items": items}
    elif act_type == "wait":
        ms = int(float(params.get("seconds", 0.2)) * 1000) if target == "noop" else 0
        if ms > 0:
            await asyncio.sleep(ms / 1000.0)
        elif target and target != "noop":
            await page.locator(target).first.wait_for(timeout=timeout_ms)
    elif act_type == "scroll":
        await page.evaluate(f"window.scrollBy(0, {int(params.get('amount', 600))})")
    elif act_type == "extract":
        pass  # handled below
    else:
        return {"success": False, "error": f"Unsupported async step action: {act_type}"}

    # Challenge / human-handoff detection after navigation/interaction
    if act_type in ("navigate", "click", "type", "fill"):
        ch = await detect_async_page_challenge(page)
        if ch.detected:
            return {
                "success": False,
                "paused": True,
                "pause_state": ch.pause_state,
                "challenge_kind": ch.kind,
                "guidance": ch.guidance,
                "error": ch.reason,
            }

    extracted: Any = extra_data
    ext_cfg = step.extract or (params if act_type == "extract" else None)
    if ext_cfg:
        ext_type = str(ext_cfg.get("type", "text")).lower()
        sel = _resolve_vars(str(ext_cfg.get("selector", "body")), variables)
        loc = page.locator(sel).first
        if ext_type == "html":
            extracted = await loc.inner_html(timeout=timeout_ms)
        elif ext_type == "links":
            extracted = await page.eval_on_selector_all(
                sel if sel != "body" else "a[href]",
                "els => els.slice(0, 100).map(a => ({text: (a.innerText||'').trim(), href: a.href||''}))",
            )
        else:
            extracted = (await loc.inner_text(timeout=timeout_ms)).strip()

    return {"success": True, "extracted": extracted}


class AsyncBatchExecutor:
    """Executes DATR batch missions concurrently across N overlapping async Playwright tabs."""

    @staticmethod
    async def run_with_context(
        mission: Mission,
        context: Any,
        store: SQLiteStateStore,
        *,
        concurrency: int = 3,
        safety_gate: SafetyGate | None = None,
        notifier: CompositeNotifier | None = None,
        timeout_ms: int = 15000,
        output_dir: str = "./output",
        policy_runtime: Any | None = None,
    ) -> dict[str, Any]:
        """Runs async batch against a caller-supplied async BrowserContext."""
        concurrency = max(1, int(concurrency))
        worker_id = new_worker_id()
        wf: WorkflowDefinition = mission.workflow
        store.update_mission_status(mission.mission_id, "running")
        t0 = time.perf_counter()
        results: list[dict[str, Any]] = []
        paused_state = ""
        paused_kind = ""
        paused_guidance = ""

        # Pre-claim all jobs cleanly under single event loop thread so tabs overlap true I/O waits
        claimed_jobs: list[Any] = []
        while True:
            job = store.claim_job(worker_id, mission_id=mission.mission_id)
            if not job:
                break
            claimed_jobs.append(job)

        sem = asyncio.Semaphore(concurrency)

        async def _run_job(job: Any) -> dict[str, Any]:
            nonlocal paused_state, paused_kind, paused_guidance
            async with sem:
                page = await context.new_page()
                variables = {**wf.variables, **(job.input_data or {})}
                eff_timeout_ms = timeout_ms
                if policy_runtime is not None:
                    try:
                        u_hint = str(variables.get("url") or variables.get("start_url") or "")
                        pol = policy_runtime.resolve(u_hint)
                        eff_timeout_ms = max(timeout_ms, int(pol.click_timeout_ms) * 4)
                    except DOM_PROBE_SQLITE_ERRORS as _exc:
                        log.debug("Ignored policy resolution error: %r", _exc)
                extracted_items: dict[str, Any] = {}
                try:
                    for step in wf.steps:
                        res = await _run_async_step(
                            page,
                            step,
                            variables,
                            safety_gate=safety_gate,
                            timeout_ms=eff_timeout_ms,
                            output_dir=output_dir,
                        )
                        if res.get("extracted") is not None:
                            extracted_items[step.step_id] = res["extracted"]
                        if not res.get("success"):
                            err = str(res.get("error") or "async step failed")
                            if res.get("paused"):
                                p_state = str(res.get("pause_state") or "paused_confirm")
                                p_kind = str(res.get("challenge_kind") or "")
                                p_guide = str(res.get("guidance") or "")
                                paused_state = p_state
                                paused_kind = p_kind or paused_kind
                                paused_guidance = p_guide or paused_guidance
                                store._conn.execute(
                                    "UPDATE jobs SET status = ?, error = ? WHERE job_id = ?",
                                    (p_state, err, job.job_id),
                                )
                                store._conn.commit()
                                return {
                                    "success": False,
                                    "paused": True,
                                    "pause_state": p_state,
                                    "challenge_kind": p_kind,
                                    "guidance": p_guide,
                                    "job_id": job.job_id,
                                    "error": err,
                                }
                            store.fail_job(job.job_id, err, retryable=False)
                            return {"success": False, "job_id": job.job_id, "error": err}
                    store.complete_job(job.job_id, [])
                    return {"success": True, "job_id": job.job_id, "extracted": extracted_items}
                except Exception as exc:  # noqa: BLE001
                    err = f"{type(exc).__name__}: {exc}"
                    store.fail_job(job.job_id, err, retryable=False)
                    return {"success": False, "job_id": job.job_id, "error": err}
                finally:
                    try:
                        await page.close()
                    except PLAYWRIGHT_LIFECYCLE_ERRORS as _exc:
                        log.debug("Ignored async page close error: %r", _exc)

        if claimed_jobs:
            results = list(await asyncio.gather(*(_run_job(j) for j in claimed_jobs)))

        completed = sum(1 for r in results if r.get("success"))
        failed = sum(1 for r in results if not r.get("success"))
        if paused_state:
            status = paused_state
        else:
            status = "completed" if failed == 0 else ("partial" if completed > 0 else "failed")
        store.update_mission_status(mission.mission_id, status)

        if notifier is not None:
            lvl = "warning" if paused_state or status == "partial" else ("error" if status == "failed" else "info")
            notifier.notify(NotificationEvent(
                title=f"Async Batch {status.capitalize()}: {mission.name}",
                body=f"{completed}/{len(results)} job(s) completed, {failed} failed.",
                level=lvl,
                mission_id=mission.mission_id,
                pause_state=paused_state,
                challenge_kind=paused_kind,
                guidance=paused_guidance,
            ))

        return {
            "mission_id": mission.mission_id,
            "mode": "async_multi_tab",
            "concurrency": concurrency,
            "status": status,
            "total_jobs": len(results),
            "completed": completed,
            "failed": failed,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
            "results": results,
        }

    @classmethod
    def run(
        cls,
        mission: Mission,
        *,
        db_path: str = "data/datr_state.db",
        concurrency: int = 3,
        headless: bool = True,
        user_data_dir: str | None = None,
        safety_gate: SafetyGate | None = None,
        notifier: CompositeNotifier | None = None,
        timeout_ms: int = 15000,
        output_dir: str = "./output",
        policy_runtime: Any | None = None,
    ) -> dict[str, Any]:
        """Synchronous entrypoint launching playwright.async_api inside asyncio.run()."""
        async def _main() -> dict[str, Any]:
            from playwright.async_api import async_playwright

            store = SQLiteStateStore(db_path)
            try:
                async with async_playwright() as p:
                    if user_data_dir:
                        ctx = await p.chromium.launch_persistent_context(
                            user_data_dir=user_data_dir,
                            headless=headless,
                            accept_downloads=True,
                        )
                        try:
                            return await cls.run_with_context(
                                mission, ctx, store,
                                concurrency=concurrency,
                                safety_gate=safety_gate,
                                notifier=notifier,
                                timeout_ms=timeout_ms,
                                output_dir=output_dir,
                                policy_runtime=policy_runtime,
                            )
                        finally:
                            await ctx.close()
                    else:
                        browser = await p.chromium.launch(headless=headless)
                        ctx = await browser.new_context(accept_downloads=True)
                        try:
                            return await cls.run_with_context(
                                mission, ctx, store,
                                concurrency=concurrency,
                                safety_gate=safety_gate,
                                notifier=notifier,
                                timeout_ms=timeout_ms,
                                output_dir=output_dir,
                                policy_runtime=policy_runtime,
                            )
                        finally:
                            await ctx.close()
                            await browser.close()
            finally:
                store.close()

        return asyncio.run(_main())
