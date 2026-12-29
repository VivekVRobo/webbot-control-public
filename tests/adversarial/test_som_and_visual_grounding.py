"""Tests for Pillow Set-of-Mark annotator, canvas coordinate grid, upload grounding, and temp PNG cleanup."""
from __future__ import annotations

import io
from pathlib import Path

from PIL import Image

from core.autonomous.perception import PageSnapshot, PerceivedElement
from core.autonomous.providers import BrowserBotGroundingProvider
from core.autonomous.som_annotator import annotated_screenshot
from core.base_bot import BotResult


def _make_png(w: int = 800, h: int = 600) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (30, 41, 59)).save(buf, format="PNG")
    return buf.getvalue()


def test_som_annotator_draws_marks_grid_and_cleans_temp_file():
    png = _make_png()
    elements = [
        PerceivedElement(ref="e1", index=1, tag="button", role="button", name="A", selector="#a", bounding_box={"x": 50, "y": 60, "width": 120, "height": 40}),
        PerceivedElement(ref="e2", index=2, tag="input", role="textbox", name="B", selector="#b", bounding_box={"x": 200, "y": 60, "width": 200, "height": 40}),
    ]
    with annotated_screenshot(png, elements) as som:
        assert som.png_path.exists()
        assert som.ref_map == {"1": "e1", "2": "e2"}
        assert som.has_grid is True  # < 3 marks -> grid overlaid for canvas/sparse UIs
        assert som.width == 800 and som.height == 600
        saved_path = som.png_path
    assert not saved_path.exists()  # temp file automatically cleaned up


def test_browser_bot_grounding_uploads_som_png_and_scales_normalized_coords():
    captured_paths: list[str] = []

    class FakeVisionBot:
        def execute(self, action: str, **kwargs) -> BotResult:
            assert action == "upload"
            fp = kwargs["file_path"]
            captured_paths.append(fp)
            assert Path(fp).exists()
            return BotResult(
                success=True,
                text='{"mark": "1", "x": 500, "y": 250, "action": "click", "confidence": 0.91}',
            )

    snap = PageSnapshot(
        url="https://canvas.example/",
        domain="canvas.example",
        title="Canvas App",
        elements=[PerceivedElement(ref="e1", index=1, tag="button", role="button", name="", selector="#icon", bounding_box={"x": 100, "y": 100, "width": 40, "height": 40})],
    )
    gr = BrowserBotGroundingProvider(FakeVisionBot()).ground(snap, "click rocket icon", screenshot=_make_png(1000, 800))
    assert gr is not None
    assert gr.ref == "e1"
    assert gr.click_coordinates == (500.0, 200.0)  # normalized 500/1000 * 1000, 250/1000 * 800
    assert len(captured_paths) == 1
    assert not Path(captured_paths[0]).exists()
