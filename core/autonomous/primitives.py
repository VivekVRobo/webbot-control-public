"""First-class hard-web primitives: extract, scroll/paginate, upload/file-chooser, download, popup, and drag-and-drop."""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any

from playwright.sync_api import Locator, Page

from core.errors import DOM_PROBE_ERRORS, PLAYWRIGHT_ERRORS, PLAYWRIGHT_LIFECYCLE_ERRORS

log = logging.getLogger("core.autonomous.primitives")


def extract_structured(
    page: Page,
    *,
    kind: str = "auto",
    max_items: int = 100,
    list_mode: str = "auto",
    output_path: str | Path | None = None,
) -> dict[str, Any]:
    """Extracts structured tables, lists, links, or main text from any webpage."""
    if kind == "api_json":
        from core.autonomous.network_sniffer import NetworkSniffer
        from core.engine.completion import CompletionEngine
        from core.runtime.contracts import CompletionCondition, CompletionPolicy
        observer = NetworkSniffer.current(page)
        if not observer:
            raise ValueError("Use --observe-json /PATH to opt in before navigation")
        policy = CompletionPolicy(conditions=[CompletionCondition("api_json_received")], timeout_seconds=4)
        if not CompletionEngine(page, observe_downloads=False).await_completion(policy):
            raise ValueError("No permitted JSON response was observed")
        records = observer.records()
        if not records:
            raise ValueError("Page changed before JSON extraction")
        return {"kind": kind, "responses": records[-max_items:], "item_count": len(records[-max_items:])}

    data = page.evaluate(
        """({kind, maxItems, listMode}) => {
            function extractTables() {
                const tables = [];
                for (const tbl of document.querySelectorAll('table')) {
                    const headers = Array.from(tbl.querySelectorAll('thead th, tr:first-child th'))
                        .map(th => (th.innerText || '').trim());
                    const rows = [];
                    const trNodes = tbl.querySelectorAll('tbody tr');
                    const sourceRows = trNodes.length ? trNodes : tbl.querySelectorAll('tr');
                    for (const tr of sourceRows) {
                        const cells = Array.from(tr.querySelectorAll('td')).map(td => (td.innerText || '').trim());
                        if (!cells.length) continue;
                        if (headers.length && headers.length === cells.length) {
                            const obj = {};
                            headers.forEach((h, i) => obj[h || `col_${i}`] = cells[i]);
                            rows.push(obj);
                        } else {
                            rows.push(cells);
                        }
                        if (rows.length >= maxItems) break;
                    }
                    if (rows.length) tables.push({ headers, rows });
                }
                return tables;
            }
            function extractLinks() {
                const out = [];
                const seen = new Set();
                for (const a of document.querySelectorAll('a[href]')) {
                    const href = a.href || '';
                    const text = (a.innerText || a.textContent || '').trim().replace(/\\s+/g, ' ').slice(0, 120);
                    if (!href || seen.has(href)) continue;
                    seen.add(href);
                    out.push({ text, href });
                    if (out.length >= maxItems) break;
                }
                return out;
            }
            function extractLists() {
                const items = [];
                const seen = new Set();
                const isNavChrome = (el) => Boolean(el.closest && el.closest('nav, .pager, .pagination, [role="navigation"], header, footer'));
                const pushText = (el) => {
                    const text = (el.innerText || '').trim().replace(/\\s+/g, ' ').slice(0, 240);
                    if (text && !seen.has(text)) {
                        seen.add(text);
                        items.push(text);
                    }
                };
                const cardSel = '.quote, .product_pod, [itemtype*="schema.org"], [data-testid*="result"], [class*="result-item"], [class*="card"]';
                if (listMode === 'card_grid') {
                    for (const card of document.querySelectorAll(cardSel)) {
                        if (isNavChrome(card)) continue;
                        pushText(card);
                        if (items.length >= maxItems) return items;
                    }
                }
                for (const li of document.querySelectorAll('main li, article, tr.athing, [role="listitem"], ul > li, ol > li')) {
                    if (isNavChrome(li)) continue;
                    pushText(li);
                    if (items.length >= maxItems) return items;
                }
                if (listMode !== 'standard_list' && items.length < 3) {
                    for (const card of document.querySelectorAll(cardSel)) {
                        if (isNavChrome(card)) continue;
                        pushText(card);
                        if (items.length >= maxItems) return items;
                    }
                }
                return items;
            }
            const res = { url: location.href, title: document.title, kind };
            if (kind === 'table' || kind === 'auto') res.tables = extractTables();
            if (kind === 'links' || kind === 'auto') res.links = extractLinks();
            if (kind === 'list' || kind === 'auto') res.items = extractLists();
            if (kind === 'text' || (kind === 'auto' && !res.tables.length && !res.items.length)) {
                res.text = (document.body ? document.body.innerText : '').trim().slice(0, 12000);
            }
            return res;
        }""",
        {"kind": kind, "maxItems": max_items, "listMode": list_mode},
    )

    if output_path:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        data["saved_to"] = str(out)
    return data


def scroll_page(
    page: Page,
    *,
    direction: str = "down",
    pixels: int = 800,
) -> dict[str, Any]:
    """Scrolls the viewport down, up, top, or bottom and reports movement bounds."""
    return page.evaluate(
        """({dir, px}) => {
            const before = window.scrollY;
            const maxY = Math.max(0, document.documentElement.scrollHeight - window.innerHeight);
            if (dir === 'bottom') window.scrollTo(0, document.documentElement.scrollHeight);
            else if (dir === 'top') window.scrollTo(0, 0);
            else if (dir === 'up') window.scrollBy(0, -px);
            else window.scrollBy(0, px);
            const after = window.scrollY;
            return {
                scroll_before: Math.round(before),
                scroll_after: Math.round(after),
                moved: Math.round(after) !== Math.round(before),
                at_bottom: Math.round(after) >= Math.round(maxY) - 2,
                scroll_height: document.documentElement.scrollHeight,
            };
        }""",
        {"dir": direction.lower(), "px": int(pixels)},
    )


_SCROLL_ROOT = """
const candidates = '[role="feed"], [role="listbox"], [role="grid"], [role="list"], [data-virtualized], [data-infinite-scroll]';
const root = container ? document.querySelector(container) :
    Array.from(document.querySelectorAll(candidates)).find(el => el.clientHeight && el.scrollHeight > el.clientHeight)
    || document.scrollingElement;
"""


def scroll_collect(
    page: Page, *, max_items: int = 100, max_steps: int = 40,
    container: str = "", item_selector: str = "", settle_ms: int = 150,
) -> dict[str, Any]:
    """Read a bounded series of overlapping viewports, including recycled virtual rows."""
    from core.policy.challenge_detector import detect_page_challenge

    if not (1 <= max_items <= 1000 and 1 <= max_steps <= 100 and 0 <= settle_ms <= 2000):
        raise ValueError("Invalid scroll limits")
    items: list[str] = []
    seen: set[str] = set()
    stalled = 0
    reason = "step_limit"
    visits = 0
    for step in range(max_steps):
        challenge = detect_page_challenge(page)
        if challenge.detected:
            reason = challenge.pause_state
            break
        snap = page.evaluate(
            r"""({container, selector, limit}) => {
            """ + _SCROLL_ROOT + r"""
                if (!root) return null;
                const rows = root.querySelectorAll(selector ||
                    '[role="listitem"], [role="option"], [role="row"], [data-index], article, li, tbody tr');
                const entries = [];
                for (const row of rows) {
                    if (row.closest('nav,footer,header,[role="navigation"]') || !row.getClientRects().length) continue;
                    if (row.querySelector('[role="columnheader"]')) continue;
                    const text = (row.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 2048);
                    if (!text) continue;
                    const key = row.getAttribute('data-id') || row.getAttribute('data-key') ||
                        row.getAttribute('aria-rowindex') || row.getAttribute('aria-posinset') ||
                        row.getAttribute('data-index') || row.querySelector('a[href]')?.href || text;
                    entries.push([key, text]);
                    if (entries.length >= limit) break;
                }
                return {entries,
                    atEnd: root.scrollTop + root.clientHeight >= root.scrollHeight - 1};
            }""",
            {"container": container, "selector": item_selector, "limit": max_items},
        )
        if snap is None:
            raise ValueError("Scroll container not found")
        visits += 1
        before = len(items)
        for key, text in snap["entries"]:
            if key not in seen:
                seen.add(key)
                items.append(text)
                if len(items) == max_items:
                    break
        if len(items) == max_items:
            reason = "item_limit"
            break
        if snap["atEnd"] and len(items) == before:
            stalled += 1
            if stalled >= 3:
                reason = "idle"
                break
        else:
            stalled = 0
        if step + 1 < max_steps:
            page.evaluate(
                """container => {
                """ + _SCROLL_ROOT + """
                    if (root) root.scrollBy({top: Math.max(1, Math.floor(root.clientHeight * 0.8)), behavior: 'instant'});
                }""", container)
            page.wait_for_timeout(settle_ms)
    return {"kind": "scroll_collect", "items": items, "item_count": len(items),
            "viewports": visits, "stop_reason": reason}


def paginate_and_extract(
    page: Page,
    *,
    kind: str = "list",
    max_pages: int = 5,
    next_label: str = "Next",
    list_mode: str = "auto",
    output_path: str | Path | None = None,
) -> dict[str, Any]:
    """Collects deduplicated items/rows across paginated pages or infinite scroll."""
    collected_items: list[Any] = []
    seen_keys: set[str] = set()
    pages_visited = 0

    for page_num in range(1, max_pages + 1):
        pages_visited = page_num
        snap = extract_structured(page, kind=kind, max_items=200, list_mode=list_mode)
        batch: list[Any] = []
        if snap.get("tables"):
            for tbl in snap["tables"]:
                batch.extend(tbl.get("rows", []))
        elif snap.get("items"):
            batch.extend(snap["items"])
        elif snap.get("links"):
            batch.extend(snap["links"])

        new_count = 0
        for item in batch:
            key = json.dumps(item, sort_keys=True, ensure_ascii=False)
            if key not in seen_keys:
                seen_keys.add(key)
                collected_items.append(item)
                new_count += 1

        if page_num >= max_pages:
            break

        # Try clicking a visible Next / More / Load more control
        advanced = False
        for candidate in (next_label, "Next", "More", "Load more", "Show more"):
            for loc_fn in (
                lambda: page.locator("a[rel~='next'], button[rel~='next'], a.morelink, li.next a").first,
                lambda c=candidate: page.get_by_role("button", name=c, exact=False).first,
                lambda c=candidate: page.get_by_role("link", name=c, exact=False).first,
            ):
                try:
                    loc = loc_fn()
                    if loc.count() > 0 and loc.is_visible(timeout=400) and loc.is_enabled(timeout=400):
                        prev_sig = page.evaluate("() => (document.body ? document.body.innerText : '').slice(0, 4000)")
                        prev_url = page.url
                        loc.click(timeout=2000)
                        time.sleep(0.4)
                        try:
                            page.wait_for_load_state("domcontentloaded", timeout=3000)
                        except PLAYWRIGHT_ERRORS as _exc:
                            log.debug("Ignored wait_for_load_state error: %r", _exc)
                        cur_sig = page.evaluate("() => (document.body ? document.body.innerText : '').slice(0, 4000)")
                        if cur_sig != prev_sig or page.url != prev_url:
                            advanced = True
                            break
                except DOM_PROBE_ERRORS as _exc:
                    log.debug("Skipping pagination candidate after error: %r", _exc)
                    continue
            if advanced:
                break

        if not advanced:
            # Fallback to infinite scroll
            sc = scroll_page(page, direction="bottom")
            if sc.get("moved"):
                time.sleep(0.5)
                advanced = True
            elif new_count == 0:
                break
        if not advanced:
            break

    result: dict[str, Any] = {
        "pages_visited": pages_visited,
        "item_count": len(collected_items),
        "items": collected_items,
    }
    if output_path:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
        result["saved_to"] = str(out)
    return result


def upload_file(
    page: Page,
    file_path: str | Path,
    trigger_locator: Locator | None = None,
    *,
    timeout_ms: int = 8000,
) -> dict[str, Any]:
    """Uploads a local file via direct <input type=file> or button-triggered file chooser."""
    fp = Path(file_path).resolve()
    if not fp.exists():
        raise FileNotFoundError(f"Upload file not found: {fp}")

    # Direct file input path
    if trigger_locator is not None:
        try:
            tag_type = trigger_locator.evaluate("el => el.tagName.toLowerCase() + ':' + (el.type || '').toLowerCase()")
            if tag_type == "input:file":
                trigger_locator.set_input_files(str(fp), timeout=timeout_ms)
                return {"uploaded": True, "strategy": "direct_input", "file_name": fp.name, "file_path": str(fp)}
        except DOM_PROBE_ERRORS as _exc:
            log.debug("Direct file input probe failed: %r", _exc)

        # File-chooser triggered by clicking a button/label
        try:
            with page.expect_file_chooser(timeout=timeout_ms) as fc_info:
                trigger_locator.click(timeout=min(timeout_ms, 3000))
            fc_info.value.set_files(str(fp))
            return {"uploaded": True, "strategy": "file_chooser", "file_name": fp.name, "file_path": str(fp)}
        except PLAYWRIGHT_LIFECYCLE_ERRORS as exc:
            log.debug("FILE_CHOOSER_FALLBACK_ERR error=%r", exc)

    # Fallback: first file input on page
    file_input = page.locator('input[type="file"]').first
    if file_input.count() > 0:
        file_input.set_input_files(str(fp), timeout=timeout_ms)
        return {"uploaded": True, "strategy": "page_file_input", "file_name": fp.name, "file_path": str(fp)}

    raise RuntimeError(f"No file input or file chooser found on {page.url}")


def download_via_click(
    page: Page,
    locator: Locator,
    output_dir: str | Path = "./output",
    *,
    timeout_ms: int = 15000,
) -> dict[str, Any]:
    """Clicks a download trigger, saves the downloaded artifact to disk, and verifies size > 0."""
    out_dir = Path(output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    with page.expect_download(timeout=timeout_ms) as dl_info:
        locator.click(timeout=min(timeout_ms, 4000))
    download = dl_info.value
    suggested = download.suggested_filename or f"download_{int(time.time())}"
    suggested = Path(suggested).name
    dest = out_dir / suggested
    if dest.exists():
        from uuid import uuid4
        dest = out_dir / f"{uuid4().hex}_{suggested}"
    download.save_as(str(dest))
    size = dest.stat().st_size if dest.exists() else 0
    return {
        "downloaded": size > 0,
        "path": str(dest),
        "file_name": suggested,
        "size_bytes": size,
    }


def click_handling_popup(
    page: Page,
    locator: Locator,
    *,
    popup_timeout_ms: int = 1200,
    click_timeout_ms: int = 3000,
) -> tuple[Page, bool]:
    """Clicks an element and transparently captures any newly opened popup/tab."""
    ctx = getattr(page, "context", None)
    if ctx is None:
        locator.click(timeout=click_timeout_ms)
        return page, False
    clicked = False
    try:
        with ctx.expect_page(timeout=popup_timeout_ms) as page_info:
            locator.click(timeout=click_timeout_ms)
            clicked = True
        new_page = page_info.value
        try:
            new_page.wait_for_load_state("domcontentloaded", timeout=5000)
        except PLAYWRIGHT_ERRORS as _exc:
            log.debug("Ignored popup wait_for_load_state error: %r", _exc)
        return new_page, True
    except Exception as exc:
        msg_low = str(exc).lower()
        # If Playwright already fired the click and only timed out waiting for a slow navigation, don't double-click!
        if clicked or "click action done" in msg_low or "waiting for scheduled navigations to finish" in msg_low:
            return page, False
        # Otherwise propagate so actor can dismiss blocking overlays & retry
        raise


def drag_and_drop(
    source_locator: Locator,
    target_locator: Locator,
    *,
    timeout_ms: int = 5000,
) -> dict[str, Any]:
    """Performs drag-and-drop between two locators."""
    source_locator.scroll_into_view_if_needed(timeout=2000)
    target_locator.scroll_into_view_if_needed(timeout=2000)
    source_locator.drag_to(target_locator, timeout=timeout_ms)
    return {"dragged": True}


def capture_media_artifact(
    page: Page,
    image_locator: Locator,
    *,
    item_id: str,
    output_dir: str | Path = "./output",
    min_bytes: int = 1024,
    expected_ratio: float | None = None,
    ratio_tolerance: float = 0.08,
) -> dict[str, Any]:
    """Capture and validate a full-resolution image via core.media (4-tier + atomic promote/quarantine)."""
    import hashlib

    from core.media import MediaAcquisitionManager, MediaValidationError, validate_media_artifact

    content_hash = hashlib.sha256(item_id.encode("utf-8")).hexdigest()[:16]
    mgr = MediaAcquisitionManager(output_dir=output_dir, min_bytes=min_bytes)
    tmp_path, method = mgr.acquire(page, image_locator, item_id, content_hash)
    try:
        meta = validate_media_artifact(
            tmp_path,
            min_bytes=min_bytes,
            expected_ratio=expected_ratio,
            ratio_tolerance=ratio_tolerance,
            acquisition_method=method,
        )
    except MediaValidationError as exc:
        q_path = mgr.quarantine(tmp_path, str(exc))
        return {"captured": False, "quarantined_to": str(q_path), "error": str(exc)}
    final_path = mgr.promote(tmp_path, item_id, meta.sha256, meta.extension)
    return {
        "captured": True,
        "path": str(final_path),
        "method": meta.acquisition_method,
        "sha256": meta.sha256,
        "width": meta.width,
        "height": meta.height,
        "byte_size": meta.byte_size,
        "mime_type": meta.mime_type,
    }
