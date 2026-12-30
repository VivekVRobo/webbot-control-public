"""v5 tests: AsyncBatchExecutor primitive parity (upload, download, paginate, drag, popup) and challenge pause."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from core.engine.async_batch_executor import AsyncBatchExecutor
from core.runtime.contracts import Action, Mission, StepDefinition, WorkflowDefinition
from core.state.sqlite_store import SQLiteStateStore


def _make_mission(tmp_path: Path, mid: str, steps: list[StepDefinition]) -> tuple[Mission, Path]:
    db = tmp_path / f"{mid}.db"
    store = SQLiteStateStore(str(db))
    wf = WorkflowDefinition(workflow_id=f"wf_{mid}", name=mid, app_id="demo", steps=steps)
    m = Mission(mission_id=mid, name=mid, workflow=wf, inputs=[{}])
    store.create_mission(m)
    store.create_job(m.mission_id, {}, 0)
    store.close()
    return m, db


def test_async_batch_primitives_upload_download_paginate_drag_popup(tmp_path: Path):
    import asyncio

    from playwright.async_api import async_playwright

    sample_file = tmp_path / "hello.txt"
    sample_file.write_text("async upload ok", encoding="utf-8")

    async def _run():
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            ctx = await browser.new_context(accept_downloads=True)

            async def _route(route):
                url = route.request.url
                if url.endswith("/file.txt"):
                    await route.fulfill(
                        status=200,
                        headers={"Content-Disposition": 'attachment; filename="dl_async.txt"'},
                        content_type="text/plain",
                        body="dl-body",
                    )
                elif url.endswith("/popup"):
                    await route.fulfill(status=200, content_type="text/html", body="<h1>Popup OK</h1>")
                elif "page=2" in url:
                    await route.fulfill(status=200, content_type="text/html", body="<li class='it'>C</li>")
                else:
                    await route.fulfill(
                        status=200,
                        content_type="text/html",
                        body=(
                            "<li class='it'>A</li><li class='it'>B</li>"
                            "<a id='nxt' href='https://aprim.example/?page=2'>Next</a>"
                            "<input id='up' type='file'>"
                            "<a id='dl' href='https://aprim.example/file.txt'>DL</a>"
                            "<a id='pop' href='https://aprim.example/popup' target='_blank'>Pop</a>"
                            "<div id='src' draggable='true'>S</div><div id='dst'>D</div>"
                        ),
                    )

            await ctx.route("https://aprim.example/**", _route)
            m, db = _make_mission(tmp_path, "m_aprim", [
                StepDefinition(step_id="nav", action=Action(type="navigate", target="https://aprim.example/")),
                StepDefinition(step_id="up", action=Action(type="upload", target="#up", params={"file_path": str(sample_file)})),
                StepDefinition(step_id="dl", action=Action(type="download", target="#dl")),
                StepDefinition(step_id="pop", action=Action(type="click_handling_popup", target="#pop")),
                StepDefinition(step_id="drag", action=Action(type="drag", target="#src", params={"to": "#dst"})),
                StepDefinition(step_id="pag", action=Action(type="paginate", target="#nxt", params={"item_selector": ".it", "max_pages": 2})),
            ])
            store = SQLiteStateStore(str(db))
            try:
                res = await AsyncBatchExecutor.run_with_context(
                    m, ctx, store, concurrency=1, output_dir=str(tmp_path / "out")
                )
                assert res["status"] == "completed", res
                ext = res["results"][0]["extracted"]
                assert Path(ext["dl"]["download_path"]).read_text(encoding="utf-8") == "dl-body"
                assert ext["pop"]["popup_url"].endswith("/popup")
                assert ext["pag"]["pages_items"] == ["A", "B", "C"]
            finally:
                store.close()
                await ctx.close()
                await browser.close()

    with ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(asyncio.run, _run()).result()


def test_async_batch_pauses_on_challenge(tmp_path: Path):
    import asyncio

    from playwright.async_api import async_playwright

    async def _run():
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            ctx = await browser.new_context()
            await ctx.route(
                "https://cf-async.example/",
                lambda r: r.fulfill(status=200, content_type="text/html", body="<h1>Just a moment...</h1><p>Checking your browser before accessing</p>"),
            )
            m, db = _make_mission(tmp_path, "m_acf", [
                StepDefinition(step_id="nav", action=Action(type="navigate", target="https://cf-async.example/")),
            ])
            store = SQLiteStateStore(str(db))
            try:
                res = await AsyncBatchExecutor.run_with_context(m, ctx, store, concurrency=1)
                assert res["status"] == "paused_captcha"
                assert res["results"][0]["challenge_kind"] == "cloudflare"
            finally:
                store.close()
                await ctx.close()
                await browser.close()

    with ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(asyncio.run, _run()).result()
