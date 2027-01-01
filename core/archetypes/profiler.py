"""Lightweight DOM + JSON-LD + AppCapabilities site profiler (reuses PageSnapshot when available)."""
from __future__ import annotations

import logging
import time
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse
from weakref import WeakKeyDictionary

from playwright.sync_api import Page

from core.archetypes.playbooks import select_playbooks
from core.archetypes.profile import SiteCapabilities, SiteProfile
from core.errors import DOM_PROBE_ERRORS
from core.runtime.capabilities import APP_CAPABILITIES

log = logging.getLogger("core.archetypes.profiler")

# Per-tab cache. Reloads and SPA mutations invalidate the document revision.
_PROFILE_CACHE: WeakKeyDictionary[Page, tuple[str, float, str, dict[str, Any]]] = WeakKeyDictionary()
_REVISION_JS = """() => {
    const key = Symbol.for("webbot.profile.revision");
    if (!document[key]) {
        const state = {id: String(performance.timeOrigin) + ':' + Math.random(), revision: 0};
        new MutationObserver(() => state.revision++).observe(document, {
            subtree:true, childList:true, attributes:true, characterData:true
        });
        document[key] = state;
    }
    const state = document[key];
    return state.id + ':' + state.revision + ':' + innerWidth + ':' + innerHeight;
}"""


_PROFILE_JS = """() => {
    const htmlEl = document.documentElement;
    const lang = (htmlEl && (htmlEl.getAttribute('lang') || '') || '').trim().toLowerCase();
    const dir = (htmlEl && (htmlEl.getAttribute('dir') || '') || '').trim().toLowerCase();
    const bodyText = document.body ? (document.body.innerText || '').slice(0, 6000) : '';
    const titleText = document.title || '';
    const urlPath = (location.pathname || '').toLowerCase();

    // JSON-LD schema.org @type values
    const schemaTypes = [];
    for (const s of document.querySelectorAll('script[type="application/ld+json"]')) {
        try {
            const raw = JSON.parse(s.textContent || '{}');
            const nodes = Array.isArray(raw) ? raw : (raw['@graph'] ? raw['@graph'] : [raw]);
            for (const n of nodes) {
                if (n && n['@type']) {
                    if (Array.isArray(n['@type'])) schemaTypes.push(...n['@type'].map(String));
                    else schemaTypes.push(String(n['@type']));
                }
            }
        } catch (e) {}
    }

    const visible = (el) => {
        if (!el) return false;
        const st = window.getComputedStyle(el);
        if (st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity || '1') === 0) return false;
        const r = el.getBoundingClientRect();
        return r.width > 0 && r.height > 0;
    };

    const hasSearch = Boolean(
        document.querySelector('input[type="search"], [role="search"], [role="searchbox"], input[name="q"], input[name="query"], input[name="search"]')
    );

    const hasFileUpload = Boolean(document.querySelector('input[type="file"]'));

    const hasTable = Boolean(
        Array.from(document.querySelectorAll('table, [role="table"], [role="grid"]')).some((t) => {
            if (!visible(t)) return false;
            return t.querySelectorAll('tr, [role="row"]').length >= 2;
        })
    );

    const cardCount = document.querySelectorAll(
        'article, .product_pod, .quote, [data-testid*="result"], [data-testid*="card"], [itemtype*="schema.org"]'
    ).length;
    const listItemCount = document.querySelectorAll('main li, [role="listitem"], [role="list"] > *').length;
    const hasCardGridOrList = cardCount >= 3 || listItemCount >= 6;

    const hasInfiniteScroll = Boolean(document.querySelector(
        '[role="feed"], [data-infinite-scroll], [data-virtualized], [class*="infinite-scroll"]'
    ));
    const hasPagination = Boolean(
        document.querySelector('a[rel="next"], link[rel="next"], [aria-label*="next" i], .pagination, .pager, .morelink')
    );

    const hasMedia = Boolean(document.querySelector('video, audio, [data-testid*="player" i]'));

    const hasCodeEditor = Boolean(
        document.querySelector('.monaco-editor, .CodeMirror, .cm-editor, .ace_editor, [data-mode-id]')
    );

    // Dominant canvas/WebGL surface (>= 25% of viewport)
    const vpArea = Math.max(1, window.innerWidth * window.innerHeight);
    let maxCanvasRatio = 0;
    for (const c of document.querySelectorAll('canvas')) {
        if (!visible(c)) continue;
        const r = c.getBoundingClientRect();
        maxCanvasRatio = Math.max(maxCanvasRatio, (r.width * r.height) / vpArea);
    }
    const hasCanvas = maxCanvasRatio >= 0.25;

    // Chat composer cue: textarea or contenteditable alongside send/stop control or conversation turns
    const composers = Array.from(document.querySelectorAll('textarea, [contenteditable="true"], [role="textbox"]')).filter(visible);
    const hasSendControl = Boolean(
        document.querySelector(
            'button[type="submit"], button[data-testid*="send" i], button[aria-label*="send" i], button[aria-label*="submit" i]'
        )
    );
    const hasStreamingCue = Boolean(
        document.querySelector(
            'button[aria-label*="stop" i], button[data-testid*="stop" i], [aria-live="polite"], [data-message-author-role]'
        )
    );
    const hasChatComposer = Boolean(
        composers.some((el) => {
            const ph = ((el.getAttribute('placeholder') || '') + ' ' + (el.getAttribute('aria-label') || '') + ' ' + (el.id || '')).toLowerCase();
            return /prompt|message|ask|chat|reply|send/.test(ph);
        }) || (composers.length > 0 && hasStreamingCue) || (composers.length > 0 && hasSendControl && /chat|assistant|prompt|claude|gemini|deepseek/.test((location.hostname + ' ' + titleText).toLowerCase()))
    );

    // Multi-field / multi-step form cue
    const formInputs = Array.from(document.querySelectorAll('form input:not([type="hidden"]):not([type="search"]), form select, form textarea')).filter(visible);
    const hasStepper = Boolean(document.querySelector('[role="progressbar"], .stepper, [data-testid*="step" i], [aria-current="step"]'));
    const hasMultiStepForm = formInputs.length >= 3 || (formInputs.length >= 1 && hasStepper);

    const hasPasswordInput = Boolean(document.querySelector('input[type="password"]'));
    const hasCheckoutRisk = Boolean(
        /\\/(checkout|cart|payment|billing|order)/.test(urlPath) ||
        /\\b(add to cart|proceed to checkout|place order|pay now|credit card|card number|cvv)\\b/i.test(bodyText)
    );
    const hasSendOrPostRisk = Boolean(
        /\\b(compose|send email|send message|post reply|publish post|new tweet)\\b/i.test(bodyText) ||
        Boolean(document.querySelector('button[aria-label*="send" i], button[aria-label*="publish" i], button[data-testid*="tweet" i]'))
    );

    const hasRtlScript = /[\\u0590-\\u08FF]/.test(bodyText.slice(0, 1200));

    return {
        lang: lang || (hasRtlScript ? 'rtl-auto' : 'en'),
        isRtl: dir === 'rtl' || hasRtlScript,
        schemaTypes: Array.from(new Set(schemaTypes)).slice(0, 12),
        hasSearch,
        hasFileUpload,
        hasTable,
        hasCardGridOrList,
        hasPagination,
        hasInfiniteScroll,
        hasMedia,
        hasCodeEditor,
        hasCanvas,
        maxCanvasRatio: Math.round(maxCanvasRatio * 100) / 100,
        hasChatComposer,
        hasStreamingCue,
        hasMultiStepForm,
        hasPasswordInput,
        hasCheckoutRisk,
        hasSendOrPostRisk,
    };
}"""


def profile_page_from_signals(
    url: str,
    signals: dict[str, Any],
    *,
    app_id: str = "",
    has_json_api_traffic: bool = False,
) -> SiteProfile:
    """Pure, testable builder turning raw DOM/app signals into a SiteProfile with playbooks."""
    domain = urlparse(url or "").netloc.lower()
    caps = SiteCapabilities(
        has_search=bool(signals.get("hasSearch")),
        has_chat_composer=bool(signals.get("hasChatComposer")),
        has_streaming_response=bool(signals.get("hasStreamingCue")),
        has_data_table=bool(signals.get("hasTable")),
        has_card_grid_or_list=bool(signals.get("hasCardGridOrList")),
        has_pagination=bool(signals.get("hasPagination")),
        has_infinite_scroll=bool(signals.get("hasInfiniteScroll")),
        has_multi_step_form=bool(signals.get("hasMultiStepForm")),
        has_file_upload=bool(signals.get("hasFileUpload")),
        has_media_player=bool(signals.get("hasMedia")),
        has_code_editor=bool(signals.get("hasCodeEditor")),
        has_canvas_surface=bool(signals.get("hasCanvas")),
        has_auth_wall=bool(signals.get("hasPasswordInput")),
        has_checkout_or_pay_risk=bool(signals.get("hasCheckoutRisk")),
        has_send_or_post_risk=bool(signals.get("hasSendOrPostRisk")),
        has_json_api_traffic=bool(has_json_api_traffic or signals.get("hasJsonApiTraffic")),
    )

    # Merge static registry knowledge when app_id is registered (unified source of truth)
    known = APP_CAPABILITIES.get(app_id) if app_id else None
    if known is not None:
        if known.streaming:
            caps.has_streaming_response = True
        if known.authentication_required and signals.get("hasPasswordInput"):
            caps.has_auth_wall = True

    conf: dict[str, float] = {}
    for flag in caps.active_flags():
        if flag == "has_canvas_surface":
            conf[flag] = min(1.0, float(signals.get("maxCanvasRatio", 0.5)) * 1.5)
        elif flag in ("has_checkout_or_pay_risk", "has_send_or_post_risk"):
            conf[flag] = 0.75
        else:
            conf[flag] = 0.85

    prof = SiteProfile(
        domain=domain,
        url=url,
        lang=str(signals.get("lang") or "en"),
        is_rtl=bool(signals.get("isRtl")),
        schema_types=[str(s) for s in (signals.get("schemaTypes") or [])],
        capabilities=caps,
        confidence=conf,
        app_id=app_id,
        detected_at=datetime.now(UTC).isoformat(),
    )
    prof.playbooks = select_playbooks(prof)
    return prof


def profile_page(
    page: Any,
    *,
    snapshot: Any | None = None,
    app_id: str = "",
    use_cache: bool = True,
    has_json_api_traffic: bool = False,
) -> SiteProfile:
    """Reuse structural signals for up to 15 seconds within the same unchanged document."""
    url = str((getattr(snapshot, "url", "") if snapshot is not None else "") or getattr(page, "url", "") or "")
    signals: dict[str, Any] = {}
    if hasattr(page, "evaluate"):
        try:
            # Fresh probes are mandatory for safety decisions, even on a cache hit elsewhere.
            revision = page.evaluate(_REVISION_JS) if use_cache and isinstance(page, Page) else ""
            cached = _PROFILE_CACHE.get(page) if revision else None
            now = time.monotonic()
            if cached and cached[0] == url and now < cached[1] and cached[2] == revision:
                signals = cached[3].copy()
            else:
                raw = page.evaluate(_PROFILE_JS)
                if isinstance(raw, dict):
                    signals = raw
                    if revision:
                        _PROFILE_CACHE[page] = (url, now + 15, revision, raw.copy())
        except DOM_PROBE_ERRORS as exc:
            log.debug("SITE_PROFILE_PROBE_FAILED url=%s error=%r", url, exc)

    # Reuse PageSnapshot password_boxes so we stay consistent with PagePerceiver
    if snapshot is not None and getattr(snapshot, "password_boxes", None):
        signals["hasPasswordInput"] = True

    from core.autonomous.network_sniffer import NetworkSniffer
    observer = NetworkSniffer.current(page)
    if observer and observer.records():
        has_json_api_traffic = True
    return profile_page_from_signals(
        url,
        signals,
        app_id=app_id,
        has_json_api_traffic=has_json_api_traffic,
    )
