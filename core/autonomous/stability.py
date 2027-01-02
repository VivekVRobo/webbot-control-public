"""DOM-stability wait helper replacing brittle fixed sleeps after navigation/SPA transitions."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass

from playwright.sync_api import Page

from core.errors import PLAYWRIGHT_ERRORS

log = logging.getLogger("core.autonomous.stability")


@dataclass
class StabilityResult:
    stable: bool
    elapsed_ms: float
    ready_state: str = ""
    element_count: int = 0
    interactive_count: int = 0
    title: str = ""
    polls: int = 0


def wait_for_dom_stable(
    page: Page,
    *,
    timeout_ms: int = 4000,
    quiet_ms: int = 400,
    poll_ms: int = 150,
    require_non_blank_http: bool = True,
) -> StabilityResult:
    """Waits until readyState, interactive count, and text-length signature stop changing for `quiet_ms`."""
    t0 = time.perf_counter()
    deadline = t0 + (max(100, timeout_ms) / 1000.0)
    last_sig = ""
    stable_since: float | None = None
    ready_state = ""
    el_count = 0
    inter_count = 0
    title = ""
    polls = 0

    while True:
        polls += 1
        now = time.perf_counter()
        try:
            url = str(getattr(page, "url", "") or "")
            snap = page.evaluate("""() => {
                const body = document.body;
                const elCount = body ? body.getElementsByTagName('*').length : 0;
                const inter = document.querySelectorAll('a[href], button, input, select, textarea, [role="button"], [role="link"]').length;
                const txtLen = body ? (body.innerText || '').length : 0;
                return {
                    rs: document.readyState || '',
                    el: elCount,
                    inter: inter,
                    txtLen: txtLen,
                    title: document.title || '',
                };
            }""")
            ready_state = str(snap.get("rs", ""))
            el_count = int(snap.get("el", 0))
            inter_count = int(snap.get("inter", 0))
            txt_len = int(snap.get("txtLen", 0))
            title = str(snap.get("title", ""))

            # On live HTTP(S) pages, don't settle on an empty splash shell before JS hydration kicks in
            is_blank_shell = (
                require_non_blank_http
                and url.startswith(("http://", "https://"))
                and inter_count == 0
                and not title
            )
            sig = f"{ready_state}:{el_count}:{inter_count}:{txt_len // 16}"
            if ready_state in ("interactive", "complete") and not is_blank_shell and sig == last_sig:
                if stable_since is None:
                    stable_since = now
                elif (now - stable_since) * 1000.0 >= quiet_ms:
                    return StabilityResult(
                        stable=True,
                        elapsed_ms=round((now - t0) * 1000.0, 1),
                        ready_state=ready_state,
                        element_count=el_count,
                        interactive_count=inter_count,
                        title=title,
                        polls=polls,
                    )
            else:
                last_sig = sig
                stable_since = None
        except PLAYWRIGHT_ERRORS as exc:
            # Execution context destroyed during fast client-side redirect — reset stability clock & keep waiting
            log.debug("DOM_STABILITY_POLL_RETRY error=%r", exc)
            last_sig = ""
            stable_since = None

        if now >= deadline:
            return StabilityResult(
                stable=False,
                elapsed_ms=round((now - t0) * 1000.0, 1),
                ready_state=ready_state,
                element_count=el_count,
                interactive_count=inter_count,
                title=title,
                polls=polls,
            )
        time.sleep(max(0.05, poll_ms / 1000.0))
