"""Set-of-Mark (SoM) screenshot annotator using Pillow for zero-API visual grounding."""
from __future__ import annotations

import io
import logging
import tempfile
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from core.autonomous.perception import PerceivedElement

log = logging.getLogger(__name__)


@dataclass
class AnnotatedImage:
    png_path: Path
    ref_map: dict[str, str] = field(default_factory=dict)  # "1" -> "e1"
    width: int = 0
    height: int = 0
    has_grid: bool = False


def _load_font(size: int = 14) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        return ImageFont.truetype("arial.ttf", size)
    except Exception:  # noqa: BLE001
        return ImageFont.load_default()


def annotate_bytes(
    screenshot_bytes: bytes,
    elements: Sequence[PerceivedElement],
    *,
    output_path: str | Path | None = None,
    max_marks: int = 45,
    force_grid: bool = False,
    mask_boxes: Sequence[dict[str, float]] = (),
) -> AnnotatedImage:
    """Draws redaction masks over sensitive fields, numbered bounding boxes ([1], [2], ...), and an optional 0..1000 grid."""
    img = Image.open(io.BytesIO(screenshot_bytes)).convert("RGBA")
    width, height = img.size
    font = _load_font(13)

    # Paint opaque redaction rectangles over password/sensitive fields BEFORE any overlay or export
    if mask_boxes:
        mask_draw = ImageDraw.Draw(img)
        for box in mask_boxes:
            mx = max(0, int(float(box.get("x", 0))))
            my = max(0, int(float(box.get("y", 0))))
            mw = int(float(box.get("width", 0)))
            mh = int(float(box.get("height", 0)))
            if mw <= 0 or mh <= 0 or mx >= width or my >= height:
                continue
            mx2 = min(width - 1, mx + mw)
            my2 = min(height - 1, my + mh)
            mask_draw.rectangle([mx, my, mx2, my2], fill=(15, 23, 42, 255), outline=(148, 163, 184, 255), width=1)
            mask_draw.text((mx + 3, my + 2), "[REDACTED]", fill=(226, 232, 240, 255), font=font)

    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    ref_map: dict[str, str] = {}

    marked = 0
    for el in elements:
        if marked >= max_marks:
            break
        box = el.bounding_box or {}
        x = float(box.get("x", 0))
        y = float(box.get("y", 0))
        w = float(box.get("width", 0))
        h = float(box.get("height", 0))
        if w < 6 or h < 6 or x >= width or y >= height or x + w <= 0 or y + h <= 0:
            continue
        x1 = max(0, int(x))
        y1 = max(0, int(y))
        x2 = min(width - 1, int(x + w))
        y2 = min(height - 1, int(y + h))

        marked += 1
        mark_id = str(marked)
        ref_map[mark_id] = el.ref

        color = (239, 68, 68, 220) if el.role in ("button", "link") else (14, 165, 233, 220)
        draw.rectangle([x1, y1, x2, y2], outline=color, width=2)
        tag_text = f"[{mark_id}]"
        tw = len(tag_text) * 8 + 6
        th = 18
        ty = max(0, y1 - th)
        draw.rectangle([x1, ty, min(width - 1, x1 + tw), ty + th], fill=color)
        draw.text((x1 + 3, ty + 2), tag_text, fill=(255, 255, 255, 255), font=font)

    has_grid = force_grid or marked < 3
    if has_grid:
        grid_color = (234, 179, 8, 120)
        for i in range(1, 10):
            gx = int(width * i / 10)
            gy = int(height * i / 10)
            norm = i * 100
            draw.line([(gx, 0), (gx, height)], fill=grid_color, width=1)
            draw.line([(0, gy), (width, gy)], fill=grid_color, width=1)
            draw.text((gx + 2, 2), str(norm), fill=(250, 204, 21, 230), font=font)
            draw.text((2, gy + 2), str(norm), fill=(250, 204, 21, 230), font=font)

    merged = Image.alpha_composite(img, overlay).convert("RGB")
    if output_path:
        out_path = Path(output_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
    else:
        with tempfile.NamedTemporaryFile(prefix="webbot_som_", suffix=".png", delete=False) as tmp:
            out_path = Path(tmp.name)

    merged.save(out_path, format="PNG")
    return AnnotatedImage(png_path=out_path, ref_map=ref_map, width=width, height=height, has_grid=has_grid)


@contextmanager
def annotated_screenshot(
    screenshot_bytes: bytes,
    elements: Sequence[PerceivedElement],
    *,
    max_marks: int = 45,
    force_grid: bool = False,
    mask_boxes: Sequence[dict[str, float]] = (),
) -> Iterator[AnnotatedImage]:
    """Context manager creating a temporary Set-of-Mark PNG and deleting it automatically on exit."""
    annotated = annotate_bytes(
        screenshot_bytes,
        elements,
        max_marks=max_marks,
        force_grid=force_grid,
        mask_boxes=mask_boxes,
    )
    try:
        yield annotated
    finally:
        try:
            annotated.png_path.unlink(missing_ok=True)
        except OSError as _exc:
            log.debug("Ignored error: %r", _exc)
