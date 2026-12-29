"""Bounded Windows UI Automation tree perceiver producing semantic refs compatible with web snapshots."""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any

from core.desktop.window_manager import DesktopWindow, WindowManager

log = logging.getLogger("core.desktop.uia_perceiver")


@dataclass
class DesktopElement:
    ref: str
    index: int
    role: str  # UIA control_type e.g. Button, Edit, Document, MenuItem, ComboBox, CheckBox
    name: str
    automation_id: str = ""
    class_name: str = ""
    value: str = ""
    bounding_box: dict[str, int] = field(default_factory=dict)
    is_enabled: bool = True
    is_visible: bool = True
    depth: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "ref": self.ref,
            "role": self.role,
            "name": self.name,
            "automation_id": self.automation_id,
            "class_name": self.class_name,
            "value": self.value[:200],
            "bounding_box": dict(self.bounding_box),
            "is_enabled": self.is_enabled,
            "is_visible": self.is_visible,
            "depth": self.depth,
        }


@dataclass
class DesktopSnapshot:
    window_title: str
    window_handle: int
    elements: list[DesktopElement] = field(default_factory=list)

    def by_ref(self, ref: str) -> DesktopElement | None:
        for el in self.elements:
            if el.ref == ref:
                return el
        return None

    def to_sanitized_text(self, *, max_elements: int = 60) -> str:
        """Wraps UIA controls in an untrusted data envelope matching web prompt-injection defense."""
        lines = []
        for el in self.elements[:max_elements]:
            safe_name = (el.name or "").replace("</untrusted_desktop_data>", "[ESCAPED_END_TAG]")[:120]
            safe_val = (el.value or "").replace("</untrusted_desktop_data>", "[ESCAPED_END_TAG]")[:80]
            lines.append(
                f"{el.ref} | {el.role} | name={json.dumps(safe_name)} | id={el.automation_id} | val={json.dumps(safe_val)}"
            )
        body = f"window={json.dumps(self.window_title)}\n" + "\n".join(lines)
        return f"<untrusted_desktop_data>\n{body}\n</untrusted_desktop_data>"


class UIAPerceiver:
    """Walks a Windows UIA window tree bounded by max_elements and max_depth."""

    @staticmethod
    def _read_value(ctrl: Any) -> str:
        try:
            if hasattr(ctrl, "get_value"):
                v = ctrl.get_value()
                if v is not None:
                    return str(v)
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)
        try:
            if hasattr(ctrl, "window_text"):
                return str(ctrl.window_text() or "")
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)
        return ""

    @classmethod
    def capture(
        cls,
        window: DesktopWindow | str,
        *,
        max_elements: int = 80,
        max_depth: int = 6,
    ) -> DesktopSnapshot:
        win = window if isinstance(window, DesktopWindow) else WindowManager.find_window(window)
        if win is None:
            raise LookupError(f"Desktop window not found: {window!r}")
        root = WindowManager.get_wrapper(win).wrapper_object()

        elements: list[DesktopElement] = []
        stack: list[tuple[Any, int]] = [(root, 0)]
        idx = 0
        while stack and len(elements) < max_elements:
            ctrl, depth = stack.pop(0)
            try:
                info = ctrl.element_info
                role = str(getattr(info, "control_type", "") or "").strip()
                name = str(getattr(info, "name", "") or "").strip()
                auto_id = str(getattr(info, "automation_id", "") or "").strip()
                cls_name = str(getattr(info, "class_name", "") or "").strip()
                is_vis = bool(ctrl.is_visible())
                is_en = bool(ctrl.is_enabled())
                if is_vis and (name or auto_id or role in ("Edit", "Document", "Button", "ComboBox", "CheckBox", "TabItem", "MenuItem")):
                    r = ctrl.rectangle()
                    idx += 1
                    val = cls._read_value(ctrl) if role in ("Edit", "Document", "ComboBox", "Text") else ""
                    elements.append(DesktopElement(
                        ref=f"d{idx}",
                        index=idx,
                        role=role or "Control",
                        name=name,
                        automation_id=auto_id,
                        class_name=cls_name,
                        value=val[:50000],
                        bounding_box={
                            "x": int(r.left),
                            "y": int(r.top),
                            "width": max(0, int(r.right - r.left)),
                            "height": max(0, int(r.bottom - r.top)),
                        },
                        is_enabled=is_en,
                        is_visible=is_vis,
                        depth=depth,
                    ))
                if depth < max_depth:
                    for child in ctrl.children():
                        stack.append((child, depth + 1))
            except Exception as _exc:  # noqa: BLE001
                log.debug("Skipping item after error: %r", _exc)
                continue

        return DesktopSnapshot(window_title=win.title, window_handle=win.handle, elements=elements)
