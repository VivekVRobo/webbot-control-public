"""Desktop window screenshot capture + Set-of-Mark (SoM) bridge reusing core.autonomous.som_annotator."""
from __future__ import annotations

import io
import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager

from core.autonomous.perception import PerceivedElement
from core.autonomous.som_annotator import AnnotatedImage, annotated_screenshot
from core.desktop.uia_perceiver import DesktopElement
from core.desktop.window_manager import DesktopWindow


def capture_window_png(window: DesktopWindow) -> bytes:
    """Captures the bounding rectangle of a visible desktop window as PNG bytes."""
    if sys.platform != "win32":
        raise NotImplementedError("Window screenshot capture currently supports Windows only.")
    from PIL import ImageGrab

    r = window.rect
    bbox = (int(r["left"]), int(r["top"]), int(r["right"]), int(r["bottom"]))
    img = ImageGrab.grab(bbox=bbox, all_screens=True)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def desktop_elements_to_som(elements: Sequence[DesktopElement], window_rect: dict[str, int]) -> list[PerceivedElement]:
    """Converts desktop absolute screen bounding boxes to window-relative PerceivedElement marks."""
    ox = int(window_rect.get("left", 0))
    oy = int(window_rect.get("top", 0))
    out: list[PerceivedElement] = []
    for el in elements:
        bb = el.bounding_box or {}
        w = float(bb.get("width", 0))
        h = float(bb.get("height", 0))
        if w < 6 or h < 6:
            continue
        out.append(PerceivedElement(
            ref=el.ref,
            index=el.index,
            tag=el.role.lower(),
            role=el.role.lower(),
            name=el.name,
            selector=el.automation_id or el.name,
            bounding_box={
                "x": float(bb.get("x", 0)) - ox,
                "y": float(bb.get("y", 0)) - oy,
                "width": w,
                "height": h,
            },
        ))
    return out


@contextmanager
def annotated_window_screenshot(
    screenshot_bytes: bytes,
    elements: Sequence[DesktopElement],
    window_rect: dict[str, int],
    *,
    force_grid: bool = False,
) -> Iterator[AnnotatedImage]:
    """Creates a temporary Set-of-Mark annotated window PNG (auto-deleted on exit)."""
    som_els = desktop_elements_to_som(elements, window_rect)
    with annotated_screenshot(screenshot_bytes, som_els, force_grid=force_grid or len(som_els) < 3) as ann:
        yield ann
