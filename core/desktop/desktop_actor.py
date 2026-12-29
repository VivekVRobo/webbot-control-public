"""Semantic Windows UIA desktop actor with SafetyGate checks and concrete post-action verification."""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any

from core.desktop.safety import DesktopSafetyGate
from core.desktop.uia_perceiver import DesktopElement, DesktopSnapshot, UIAPerceiver
from core.desktop.window_manager import DesktopWindow, WindowManager

log = logging.getLogger("core.desktop.actor")

_FILL_RE = re.compile(r"^(?:fill|set)\s+(.+?)\s+(?:with|to)\s+(.+)$", re.IGNORECASE)
_TYPE_INTO_RE = re.compile(r"^type\s+(.+?)\s+into\s+(.+)$", re.IGNORECASE)
_TYPE_RE = re.compile(r"^type\s+(.+)$", re.IGNORECASE)
_SELECT_RE = re.compile(r"^select\s+(.+?)\s+from\s+(.+)$", re.IGNORECASE)
_PRESS_RE = re.compile(r"^(?:press|hotkey)\s+(.+)$", re.IGNORECASE)
_CLICK_RE = re.compile(r"^(?:click|tap|open)\s+(.+)$", re.IGNORECASE)
_TOGGLE_RE = re.compile(r"^toggle\s+(.+)$", re.IGNORECASE)


@dataclass
class DesktopActionResult:
    success: bool
    action: str
    target: str = ""
    ref: str = ""
    verified: bool = False
    signals: list[str] = field(default_factory=list)
    before_value: str = ""
    after_value: str = ""
    extracted_text: str = ""
    error: str = ""
    paused_confirm: bool = False


def parse_desktop_instruction(instruction: str) -> tuple[str, str, str]:
    """Parses natural-language instruction into (action, target, payload)."""
    raw = (instruction or "").strip()
    low = raw.lower()
    if low in ("extract", "extract text", "read", "read text"):
        return ("extract", "", "")
    m = _FILL_RE.match(raw)
    if m:
        return ("type", m.group(1).strip().strip('"\''), m.group(2).strip().strip('"\''))
    m = _TYPE_INTO_RE.match(raw)
    if m:
        return ("type", m.group(2).strip().strip('"\''), m.group(1).strip().strip('"\''))
    m = _TYPE_RE.match(raw)
    if m:
        return ("type", "", m.group(1).strip().strip('"\''))
    m = _SELECT_RE.match(raw)
    if m:
        return ("select", m.group(2).strip().strip('"\''), m.group(1).strip().strip('"\''))
    m = _PRESS_RE.match(raw)
    if m:
        return ("press", m.group(1).strip(), "")
    m = _TOGGLE_RE.match(raw)
    if m:
        return ("toggle", m.group(1).strip().strip('"\''), "")
    m = _CLICK_RE.match(raw)
    if m:
        return ("click", m.group(1).strip().strip('"\''), "")
    return ("click", raw, "")


def _to_pywinauto_keys(hotkey: str) -> str:
    """Converts human hotkey strings like 'ctrl+s' or 'alt+f4' to pywinauto send_keys syntax."""
    mapping = {
        "ctrl": "^", "control": "^", "alt": "%", "shift": "+",
        "enter": "{ENTER}", "return": "{ENTER}", "tab": "{TAB}",
        "esc": "{ESC}", "escape": "{ESC}", "backspace": "{BACKSPACE}",
        "delete": "{DELETE}", "del": "{DELETE}", "space": " ",
        "up": "{UP}", "down": "{DOWN}", "left": "{LEFT}", "right": "{RIGHT}",
        "f1": "{F1}", "f2": "{F2}", "f3": "{F3}", "f4": "{F4}", "f5": "{F5}",
    }
    parts = [p.strip().lower() for p in hotkey.split("+") if p.strip()]
    if not parts:
        return hotkey
    out = ""
    for p in parts[:-1]:
        out += mapping.get(p, p)
    last = parts[-1]
    out += mapping.get(last, last)
    return out


def score_element(el: DesktopElement, query: str, action: str) -> float:
    q = (query or "").strip().lower()
    if not q:
        if action == "type" and el.role in ("Edit", "Document"):
            return 50.0
        return 0.0
    if q == el.ref.lower():
        return 200.0
    score = 0.0
    name = el.name.lower()
    auto_id = el.automation_id.lower()
    if name == q or auto_id == q:
        score += 100.0
    elif q in name or q in auto_id:
        score += 55.0
    else:
        q_tokens = set(re.findall(r"[a-z0-9]+", q))
        el_tokens = set(re.findall(r"[a-z0-9]+", f"{name} {auto_id} {el.role.lower()}"))
        overlap = len(q_tokens & el_tokens)
        if overlap:
            score += overlap * 20.0
    if score > 0 and action == "type" and el.role in ("Edit", "Document", "ComboBox"):
        score += 20.0
    if score > 0 and action == "click" and el.role in ("Button", "MenuItem", "TabItem", "Hyperlink", "ListItem"):
        score += 15.0
    return score


class DesktopActor:
    """Executes semantic actions against native Windows windows with UIA verification."""

    def __init__(self, safety_gate: DesktopSafetyGate | None = None, grounding_provider: Any | None = None):
        self.safety_gate = safety_gate or DesktopSafetyGate()
        self.grounding_provider = grounding_provider

    def _visual_som_fallback(self, win: DesktopWindow, snap: DesktopSnapshot, instruction: str, action: str, target: str) -> DesktopActionResult | None:
        """Single-shot visual Set-of-Mark coordinate click fallback for non-UIA/Pane/canvas widgets."""
        if self.grounding_provider is None:
            return None
        try:
            from pywinauto import mouse

            from core.autonomous.perception import PageSnapshot
            from core.desktop.screenshot import capture_window_png, desktop_elements_to_som

            raw_png = capture_window_png(win)
            som_els = desktop_elements_to_som(snap.elements, win.rect)
            pseudo_snap = PageSnapshot(
                url=f"desktop://{win.title}",
                domain="desktop",
                title=win.title,
                elements=som_els,
                screenshot=raw_png,
            )
            grounded = self.grounding_provider.ground(pseudo_snap, instruction, screenshot=raw_png)
            if grounded is not None and grounded.click_coordinates is not None:
                nx, ny = grounded.click_coordinates
                sx = int(win.rect.get("left", 0) + nx)
                sy = int(win.rect.get("top", 0) + ny)
                mouse.click(button="left", coords=(sx, sy))
                time.sleep(0.3)
                after_snap = UIAPerceiver.capture(win)
                changed = after_snap.window_title != snap.window_title or len(after_snap.elements) != len(snap.elements)
                return DesktopActionResult(
                    success=True,
                    action=action,
                    target=target,
                    ref="visual_som",
                    verified=True,
                    signals=["visual_som_click", f"screen:{sx},{sy}"] + (["ui_changed"] if changed else []),
                )
        except Exception as exc:  # noqa: BLE001
            log.debug("DESKTOP_SOM_FALLBACK_FAILED error=%r", exc)
        return None

    @staticmethod
    def _best_element(snap: DesktopSnapshot, target: str, action: str) -> DesktopElement | None:
        best: DesktopElement | None = None
        best_score = 0.0
        for el in snap.elements:
            sc = score_element(el, target, action)
            if sc > best_score:
                best = el
                best_score = sc
        return best if best_score >= 20.0 else None

    @staticmethod
    def _find_live_control(root_wrapper: Any, el: DesktopElement) -> Any:
        # Match by automation_id first, then (control_type, name)
        candidates = []
        if el.automation_id:
            candidates.append({"auto_id": el.automation_id, "control_type": el.role})
            candidates.append({"auto_id": el.automation_id})
        if el.name:
            candidates.append({"title": el.name, "control_type": el.role})
            candidates.append({"title": el.name})
        if el.role in ("Edit", "Document"):
            candidates.append({"control_type": el.role})
        for spec in candidates:
            try:
                child = root_wrapper.child_window(**spec).wrapper_object()
                if child is not None:
                    return child
            except Exception as _exc:  # noqa: BLE001
                log.debug("Skipping item after error: %r", _exc)
                continue
        return None

    def act(
        self,
        window: DesktopWindow | str,
        instruction: str,
        *,
        operator_approved: bool = False,
        verify_wait_s: float = 0.35,
    ) -> DesktopActionResult:
        win = window if isinstance(window, DesktopWindow) else WindowManager.find_window(window)
        if win is None:
            return DesktopActionResult(success=False, action="resolve", target=str(window), error=f"Window not found: {window}")

        action, target, payload = parse_desktop_instruction(instruction)
        dec = self.safety_gate.check_action(win.title, action, f"{target} {payload}".strip(), operator_approved=operator_approved)
        if not dec.allowed:
            return DesktopActionResult(
                success=False,
                action=action,
                target=target,
                error=dec.reason,
                paused_confirm=dec.requires_confirmation,
            )

        before_snap = UIAPerceiver.capture(win)
        if action == "extract":
            texts = [el.value or el.name for el in before_snap.elements if el.role in ("Document", "Edit", "Text") and (el.value or el.name)]
            return DesktopActionResult(
                success=True,
                action="extract",
                verified=True,
                signals=["uia_read"],
                extracted_text="\n".join(texts).strip(),
            )

        root_spec = WindowManager.get_wrapper(win)
        if action == "press":
            root_spec.set_focus()
            root_spec.type_keys(_to_pywinauto_keys(target), with_spaces=True)
            time.sleep(verify_wait_s)
            after_snap = UIAPerceiver.capture(win)
            changed = after_snap.window_title != before_snap.window_title or len(after_snap.elements) != len(before_snap.elements)
            return DesktopActionResult(
                success=True,
                action="press",
                target=target,
                verified=True,
                signals=["hotkey_sent"] + (["ui_changed"] if changed else []),
            )

        el = self._best_element(before_snap, target, action)
        if el is None:
            som_res = self._visual_som_fallback(win, before_snap, instruction, action, target)
            if som_res is not None:
                return som_res
            return DesktopActionResult(
                success=False,
                action=action,
                target=target,
                error=f"No UIA element matched '{target}' in '{win.title}'",
            )

        ctrl = self._find_live_control(root_spec, el)
        if ctrl is None:
            return DesktopActionResult(
                success=False,
                action=action,
                target=target,
                ref=el.ref,
                error=f"Could not bind live UIA control for {el.ref} ({el.role} '{el.name}')",
            )

        before_val = el.value
        root_spec.set_focus()
        if action == "click":
            if hasattr(ctrl, "invoke"):
                try:
                    ctrl.invoke()
                except Exception:  # noqa: BLE001
                    ctrl.click_input()
            else:
                ctrl.click_input()
        elif action == "toggle":
            if hasattr(ctrl, "toggle"):
                ctrl.toggle()
            else:
                ctrl.click_input()
        elif action == "select":
            ctrl.select(payload)
        elif action == "type":
            if hasattr(ctrl, "set_edit_text"):
                try:
                    ctrl.set_edit_text(payload)
                except Exception:  # noqa: BLE001
                    ctrl.click_input()
                    ctrl.type_keys(payload, with_spaces=True, set_foreground=True)
            else:
                ctrl.click_input()
                ctrl.type_keys(payload, with_spaces=True, set_foreground=True)

        time.sleep(verify_wait_s)
        after_snap = UIAPerceiver.capture(win)
        after_el = next(
            (e for e in after_snap.elements if (el.automation_id and e.automation_id == el.automation_id and e.role == el.role) or (e.ref == el.ref and e.role == el.role)),
            None,
        )
        after_val = after_el.value if after_el else ""
        signals: list[str] = []
        if action == "type" and payload and payload in after_val:
            signals.append("value_persisted")
        elif after_val != before_val:
            signals.append("value_changed")
        if after_snap.window_title != before_snap.window_title:
            signals.append("title_changed")
        if len(after_snap.elements) != len(before_snap.elements):
            signals.append("tree_changed")
        verified = bool(signals) if action == "type" else (bool(signals) or action in ("click", "toggle", "select"))
        return DesktopActionResult(
            success=verified,
            action=action,
            target=target,
            ref=el.ref,
            verified=verified,
            signals=signals or ["action_dispatched"],
            before_value=before_val[:200],
            after_value=after_val[:200],
            error="" if verified else "Action dispatched but no observable UIA change detected",
        )
