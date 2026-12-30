"""Intent-first 5-tier hierarchical element resolver with optional pluggable AI grounding."""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any, Protocol

from playwright.sync_api import Locator, Page

from core.autonomous.inspector import InteractiveElement
from core.autonomous.matcher import IntentMatcher
from core.autonomous.perception import PagePerceiver, PageSnapshot, PerceivedElement
from core.errors import DOM_PROBE_ERRORS, DOM_PROBE_SQLITE_ERRORS
from core.locators.fingerprint import ElementFingerprint, FingerprintMatcher

log = logging.getLogger("core.autonomous.resolver")


@dataclass
class GroundingResult:
    """Output from an optional external LLM/vision grounding provider."""
    ref: str = ""
    selector: str = ""
    action: str = "click"
    payload: str = ""
    confidence: float = 0.0
    reason: str = ""
    click_coordinates: tuple[float, float] | None = None


class GroundingProvider(Protocol):
    """Pluggable provider invoked only when deterministic tiers 0-3 fail or are ambiguous."""
    def ground(
        self,
        snapshot: PageSnapshot,
        instruction: str,
        screenshot: bytes | None = None,
    ) -> GroundingResult | None: ...


@dataclass
class ResolvedTarget:
    """Unified output of the hierarchical resolver."""
    locator: Locator | None
    action: str
    target_query: str
    payload: str
    selector: str
    resolution_tier: str
    confidence: float
    element: PerceivedElement | None = None
    reason: str = ""
    click_coordinates: tuple[float, float] | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


class HierarchicalResolver:
    """
    Resolves natural-language instructions against arbitrary web pages:
      Tier 0: Verified KnowledgeStore binding (domain + route template + intent)
      Tier 1: Semantic Playwright role/label/placeholder locators
      Tier 2: Weighted IntentMatcher scoring over unified PageSnapshot (shadow DOM + frames)
      Tier 3: Upgraded FingerprintMatcher recovery
      Tier 4: Optional GroundingProvider (LLM/Vision), disabled unless explicitly supplied
    """

    @classmethod
    def resolve(
        cls,
        page: Page,
        instruction: str,
        *,
        snapshot: PageSnapshot | None = None,
        knowledge_store: Any | None = None,
        provider: GroundingProvider | None = None,
        ambiguity_margin: float = 0.08,
        bandit: Any | None = None,
        policy: Any | None = None,
    ) -> ResolvedTarget | None:
        action, target_query, payload = IntentMatcher._parse_instruction(instruction.strip())
        intent_key = f"{action}:{target_query.lower().strip()}"
        snap = snapshot or PagePerceiver.capture(page, include_screenshot=False)
        res_order = str(getattr(policy, "resolution_order", "dom_first") or "dom_first")

        def _try_tier0() -> ResolvedTarget | None:
            if knowledge_store is None:
                return None
            try:
                candidates: list[dict[str, Any]] = []
                if bandit is not None and hasattr(knowledge_store, "list_candidate_bindings"):
                    candidates = knowledge_store.list_candidate_bindings(snap.url, intent_key, limit=5)
                else:
                    single = knowledge_store.best_binding(snap.url, intent_key)
                    if single:
                        candidates = [single]

                if not candidates:
                    return None
                chosen_sel = ""
                if bandit is not None and len(candidates) >= 2:
                    from core.locators.knowledge_store import normalize_route
                    dom, rt = normalize_route(snap.url)
                    ctx_key = f"{dom}{rt}|{intent_key}"
                    sel_arms = [str(c["selector"]) for c in candidates if c.get("selector")]
                    try:
                        chosen_sel = bandit.select_arm(ctx_key, "selector", sel_arms)
                    except ValueError:
                        chosen_sel = sel_arms[0] if sel_arms else ""
                    ordered = sorted(candidates, key=lambda c: 0 if str(c.get("selector")) == chosen_sel else 1)
                else:
                    ordered = candidates

                for binding in ordered:
                    sel = binding.get("selector")
                    if not sel:
                        continue
                    loc = page.locator(sel).first
                    if cls._is_ready(loc):
                        return ResolvedTarget(
                            locator=loc,
                            action=action,
                            target_query=target_query,
                            payload=payload,
                            selector=sel,
                            resolution_tier="tier0_bandit" if (bandit is not None and len(candidates) >= 2) else "tier0_cache",
                            confidence=0.95,
                            reason="Matched verified KnowledgeStore binding" + (" via bandit" if bandit is not None and len(candidates) >= 2 else ""),
                            metadata={"binding": binding, "candidate_count": len(candidates)},
                        )
            except DOM_PROBE_SQLITE_ERRORS as exc:
                log.debug("TIER0_CACHE_ERR error=%r", exc)
            return None

        def _try_tier1() -> ResolvedTarget | None:
            return cls._try_semantic_playwright(page, action, target_query, payload)

        def _try_tier2() -> ResolvedTarget | None:
            proxy_elements = [
                InteractiveElement(
                    index=el.index,
                    tag=el.tag,
                    role=el.role,
                    name=el.name,
                    selector=el.selector,
                    placeholder=el.placeholder,
                    value=el.value,
                    element_type=el.element_type,
                    bounding_box=el.bounding_box,
                    is_visible=el.is_visible,
                    is_enabled=el.is_enabled,
                    attributes=el.attributes,
                )
                for el in snap.elements
            ]
            match = IntentMatcher.match(proxy_elements, instruction)
            if match is None:
                return None
            scores = sorted(
                (IntentMatcher._score_element(pe, match.action, target_query, payload)[0] for pe in proxy_elements),
                reverse=True,
            )
            ambiguous = len(scores) >= 2 and scores[0] > 0 and (scores[0] - scores[1]) / 100.0 < ambiguity_margin
            el = snap.elements[match.element.index - 1]
            if not ambiguous or provider is None:
                loc = PagePerceiver.resolve_locator(page, el)
                if cls._exists(loc):
                    return ResolvedTarget(
                        locator=loc,
                        action=match.action,
                        target_query=target_query,
                        payload=match.payload,
                        selector=el.selector,
                        resolution_tier="tier2_intent",
                        confidence=match.confidence,
                        element=el,
                        reason=match.reason,
                    )
            return None

        def _try_tier3() -> ResolvedTarget | None:
            if knowledge_store is None:
                return None
            try:
                fp_dict = knowledge_store.best_fingerprint(snap.url, intent_key)
                if fp_dict:
                    fp = ElementFingerprint(**fp_dict)
                    loc = FingerprintMatcher.match(page, fp)
                    if loc is not None and cls._exists(loc):
                        return ResolvedTarget(
                            locator=loc,
                            action=action,
                            target_query=target_query,
                            payload=payload,
                            selector=f"fingerprint:{fp.signature_hash}",
                            resolution_tier="tier3_fingerprint",
                            confidence=0.72,
                            reason="Recovered element via structural fingerprint",
                        )
            except DOM_PROBE_SQLITE_ERRORS as exc:
                log.debug("TIER3_FINGERPRINT_ERR error=%r", exc)
            return None

        def _try_tier3b() -> ResolvedTarget | None:
            if action == "click" and target_query and 1 <= len(target_query) <= 40:
                try:
                    scoped_cands = [
                        (page.locator("[role='dialog'], [aria-modal='true'], .modal").get_by_text(target_query, exact=True).first, "modal_text"),
                        (page.get_by_text(target_query, exact=True).first, "visible_text"),
                    ]
                    for loc, src in scoped_cands:
                        if cls._is_ready(loc):
                            return ResolvedTarget(
                                locator=loc,
                                action="click",
                                target_query=target_query,
                                payload=payload,
                                selector=f"text={json.dumps(target_query)}",
                                resolution_tier="tier3b_visible_text",
                                confidence=0.68 if src == "modal_text" else 0.62,
                                reason=f"Matched visible exact text ({src})",
                            )
                except DOM_PROBE_ERRORS as exc:
                    log.debug("TIER3B_TEXT_ERR error=%r", exc)
            return None

        def _try_tier4() -> ResolvedTarget | None:
            if provider is None:
                return None
            try:
                snap.password_boxes = cls._collect_password_boxes(page)
                ss = snap.screenshot or page.screenshot(full_page=False, timeout=4000)
                grounded = provider.ground(snap, instruction, screenshot=ss)
                if grounded:
                    el = snap.by_ref(grounded.ref) if grounded.ref else None
                    if el:
                        loc = PagePerceiver.resolve_locator(page, el)
                        sel = el.selector
                    elif grounded.selector:
                        loc = page.locator(grounded.selector).first
                        sel = grounded.selector
                    elif grounded.click_coordinates is not None:
                        cx, cy = grounded.click_coordinates
                        return ResolvedTarget(
                            locator=None,
                            action=grounded.action or "click",
                            target_query=target_query,
                            payload=grounded.payload or payload,
                            selector=f"coords:{int(cx)},{int(cy)}",
                            resolution_tier="tier4_visual_coords",
                            confidence=grounded.confidence or 0.72,
                            element=None,
                            reason=grounded.reason or "Visual coordinate grounding",
                            click_coordinates=(float(cx), float(cy)),
                        )
                    else:
                        loc = None
                        sel = ""
                    if loc is not None and cls._exists(loc):
                        return ResolvedTarget(
                            locator=loc,
                            action=grounded.action or action,
                            target_query=target_query,
                            payload=grounded.payload or payload,
                            selector=sel,
                            resolution_tier="tier4_grounding",
                            confidence=grounded.confidence or 0.75,
                            element=el,
                            reason=grounded.reason or "Resolved by external GroundingProvider",
                        )
            except Exception as exc:  # noqa: BLE001  # boundary: external pluggable GroundingProvider
                log.debug("TIER4_GROUNDING_ERR error=%r", exc)
            return None

        order_map = {
            "dom_first": (_try_tier0, _try_tier1, _try_tier2, _try_tier3, _try_tier3b, _try_tier4),
            "aria_first": (_try_tier0, _try_tier1, _try_tier2, _try_tier3, _try_tier3b, _try_tier4),
            "text_fallback_first": (_try_tier0, _try_tier1, _try_tier3b, _try_tier2, _try_tier3, _try_tier4),
            "visual_som_first": (_try_tier0, _try_tier4, _try_tier1, _try_tier2, _try_tier3, _try_tier3b),
        }
        for tier_fn in order_map.get(res_order, order_map["dom_first"]):
            found = tier_fn()
            if found is not None:
                found.metadata.setdefault("policy_resolution_order", res_order)
                return found

        return None

    @classmethod
    def _try_semantic_playwright(
        cls,
        page: Page,
        action: str,
        target_query: str,
        payload: str,
    ) -> ResolvedTarget | None:
        if not target_query:
            return None
        candidates: list[tuple[Locator, str]] = []
        if action in ("type", "search"):
            q = json.dumps(target_query)
            candidates.extend([
                (page.get_by_label(target_query, exact=True), f"label:{target_query}"),
                (page.get_by_placeholder(target_query, exact=True), f"placeholder:{target_query}"),
                (page.get_by_role("textbox", name=target_query, exact=True), f"role=textbox[name={q}]"),
                (page.get_by_role("searchbox", name=target_query, exact=True), f"role=searchbox[name={q}]"),
            ])
        elif action == "select":
            q = json.dumps(target_query)
            candidates.extend([
                (page.get_by_label(target_query, exact=True), f"label:{target_query}"),
                (page.get_by_role("combobox", name=target_query, exact=True), f"role=combobox[name={q}]"),
            ])
        else:
            q = json.dumps(target_query)
            candidates.extend([
                (page.get_by_role("button", name=target_query, exact=True), f"role=button[name={q}]"),
                (page.get_by_role("link", name=target_query, exact=True), f"role=link[name={q}]"),
                (page.get_by_role("tab", name=target_query, exact=True), f"role=tab[name={q}]"),
                (page.get_by_role("menuitem", name=target_query, exact=True), f"role=menuitem[name={q}]"),
            ])

        for loc, desc in candidates:
            try:
                if loc.count() == 1 and loc.first.is_visible(timeout=400):
                    return ResolvedTarget(
                        locator=loc.first,
                        action=action,
                        target_query=target_query,
                        payload=payload,
                        selector=desc,
                        resolution_tier="tier1_aria",
                        confidence=0.92,
                        reason=f"Unique semantic match via {desc}",
                    )
            except DOM_PROBE_ERRORS as _exc:
                log.debug("Skipping item after error: %r", _exc)
                continue
        return None

    @staticmethod
    def _exists(loc: Locator) -> bool:
        try:
            return loc.count() > 0
        except DOM_PROBE_ERRORS:
            return False

    @staticmethod
    def _is_ready(loc: Locator) -> bool:
        try:
            return loc.count() > 0 and loc.is_visible(timeout=400)
        except DOM_PROBE_ERRORS:
            return False

    @staticmethod
    def _collect_password_boxes(page: Page) -> list[dict[str, float]]:
        """Collects bounding boxes of visible password inputs across main page and frames for SoM redaction."""
        boxes: list[dict[str, float]] = []
        frames = getattr(page, "frames", [page])
        for frame in frames:
            try:
                locs = frame.locator('input[type="password"]')
                count = min(locs.count(), 10)
                for i in range(count):
                    el = locs.nth(i)
                    if el.is_visible(timeout=200):
                        box = el.bounding_box()
                        if box and box.get("width", 0) > 0 and box.get("height", 0) > 0:
                            boxes.append(box)
            except DOM_PROBE_ERRORS as _exc:
                log.debug("Skipping item after error: %r", _exc)
                continue
        return boxes
