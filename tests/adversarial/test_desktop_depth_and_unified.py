"""v5 tests: DesktopPlanCache parameterized zero-AI replay, desktop platform backend, SoM mapping, and UnifiedOrchestrator."""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

import bot as bot_cli
from core.desktop import (
    DesktopElement,
    DesktopPlanCache,
    UnsupportedPlatformBackend,
    WindowManager,
)
from core.desktop.screenshot import desktop_elements_to_som
from core.engine.unified_orchestrator import UnifiedOrchestrator


def test_desktop_plan_cache_parameterized_replay(tmp_path: Path):
    cache = DesktopPlanCache(tmp_path / "dkb.db")
    try:
        cache.save("Untitled - Notepad", "type hello world", ["type hello world"])
        hit = cache.lookup("Draft - Notepad", "type goodbye moon")
        assert hit is not None
        row, bound = hit
        assert row["app_title_key"] == "notepad"
        assert "goodbye moon" in bound.values()
    finally:
        cache.close()


def test_unsupported_platform_backend_raises_actionable_error():
    with pytest.raises(NotImplementedError, match="AXUIElement"):
        UnsupportedPlatformBackend("darwin").list_windows()
    with pytest.raises(NotImplementedError, match="AT-SPI2"):
        UnsupportedPlatformBackend("linux").capture_snapshot(None)


def test_desktop_elements_to_som_relative_offsets():
    els = [DesktopElement(ref="d1", index=1, role="Button", name="OK", bounding_box={"x": 250, "y": 140, "width": 80, "height": 30})]
    mapped = desktop_elements_to_som(els, {"left": 200, "top": 100, "right": 600, "bottom": 400})
    assert len(mapped) == 1
    assert mapped[0].bounding_box == {"x": 50.0, "y": 40.0, "width": 80.0, "height": 30.0}


def test_cli_unified_and_desktop_cache_flags():
    p = bot_cli.build_parser()
    u = p.parse_args(["unified", "wf.yaml", "--headless", "--yes"])
    assert u.workflow == "wf.yaml" and u.headless is True and u.yes is True
    d = p.parse_args(["desktop", "do", "Notepad", "type hi", "--no-cache", "--replan"])
    assert d.no_cache is True and d.replan is True


@pytest.mark.live_desktop
@pytest.mark.skipif(sys.platform != "win32", reason="Windows UI Automation only")
def test_unified_web_plus_isolated_desktop_workflow(tmp_path: Path):
    """Chains Playwright web extraction -> isolated native WinForms desktop typing/click -> UIA verification."""
    ps_gui = (
        "Add-Type -AssemblyName System.Windows.Forms; "
        "$f = New-Object System.Windows.Forms.Form; "
        "$f.Text = 'WebBot Unified Fixture'; $f.Width = 420; $f.Height = 200; $f.TopMost = $true; "
        "$tb = New-Object System.Windows.Forms.TextBox; $tb.Name = 'InputBox'; $tb.Location = '20,20'; $tb.Width = 340; "
        "$lbl = New-Object System.Windows.Forms.Label; $lbl.Name = 'StatusLbl'; $lbl.Text = 'READY'; $lbl.Location = '20,60'; $lbl.Width = 340; "
        "$btn = New-Object System.Windows.Forms.Button; $btn.Text = 'Apply'; $btn.Location = '20,100'; $btn.Width = 120; "
        "$btn.Add_Click({ $lbl.Text = 'APPLIED:' + $tb.Text }); "
        "$f.Controls.AddRange(@($tb, $lbl, $btn)); "
        "[void]$f.ShowDialog()"
    )
    proc = subprocess.Popen(["powershell", "-NoProfile", "-STA", "-Command", ps_gui])
    try:
        win = None
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            win = WindowManager.find_window("WebBot Unified Fixture", exact=True)
            if win is not None:
                break
            time.sleep(0.25)
        assert win is not None

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            page.route(
                "https://uni-demo.example/",
                lambda r: r.fulfill(status=200, content_type="text/html", body="<article>SYNC_TOKEN_99</article>"),
            )
            try:
                spec = {
                    "name": "web_to_desktop_demo",
                    "steps": [
                        {"kind": "web", "url": "https://uni-demo.example/", "goal": "extract text", "save_as": "web_val"},
                        {"kind": "desktop", "window": "WebBot Unified Fixture", "goal": "type {web_val}; then click Apply; then extract text", "save_as": "desk_out"},
                    ],
                }
                cache = DesktopPlanCache(tmp_path / "uni_dkb.db")
                res = UnifiedOrchestrator(desktop_cache=cache).run(spec, page=page)
                cache.close()
                assert res.success is True, f"Unified run failed: {res}"
                assert "APPLIED:" in str(res.variables.get("desk_out", ""))
                assert "SYNC_TOKEN_99" in str(res.variables.get("desk_out", ""))
            finally:
                browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except Exception:  # noqa: BLE001
            proc.kill()
