"""Offline browser checks for SPA extraction and bounded JSON observation."""

from __future__ import annotations

import json

import pytest

from core.archetypes.profiler import profile_page
from core.autonomous.actor import AutonomousActor
from core.autonomous.network_sniffer import NetworkSniffer
from core.autonomous.perception import PagePerceiver
from core.autonomous.planner import AutonomousPlanner
from core.autonomous.primitives import extract_structured
from core.engine.completion import CompletionEngine
from core.runtime.contracts import CompletionCondition, CompletionPolicy

URL = "https://spa.example/"


def _route(route):
    request = route.request
    if request.url == URL:
        return route.fulfill(
            content_type="text/html; charset=utf-8",
            body="""<html lang="ar" dir="rtl"><body>
        <table><tr><th>اسم</th></tr><tr><td>اختبار</td></tr></table>
        <script>fetch('/data?private=do-not-return')</script></body></html>""",
        )
    body = json.dumps(
        {
            "id": request.url.split("=")[-1] if "id=" in request.url else 1,
            "auth": {"password": "p455word", "api_key": "secret_key", "authorization": "basic foo"},
        }
    )
    headers = {"access-control-allow-origin": "*", "content-length": str(len(body))}
    mime = "application/json; charset=utf-8"
    if "big" in request.url:
        body = json.dumps({"oversize": "z" * 2048})
        headers["content-length"] = str(len(body))
    if "wrong" in request.url:
        mime = "text/plain"
    if "bad" in request.url:
        body = "{" * len(body)
    return route.fulfill(status=403 if "denied" in request.url else 200, headers=headers, content_type=mime, body=body)


def test_json_requires_consent_and_redacts(fresh_page):
    page = fresh_page
    page.route("**/*", _route)
    with pytest.raises(ValueError):
        NetworkSniffer(page, URL, "//other.example/x")
    with pytest.raises(ValueError):
        NetworkSniffer(page, URL, "/x?token=123")
    assert not AutonomousActor.execute_instruction(page, "extract api_json").success
    with NetworkSniffer(page, URL, "/data") as observer:
        res = AutonomousPlanner().run(page, URL, "extract api_json")
        assert res.success, res.error
        assert res.site_profile["capabilities"]["has_json_api_traffic"]
        assert res.site_profile["directives"]["completion_strategy"] == "api_json_received"
        data = res.extracted_data[0]
        assert data["responses"][0]["data"]["auth"]["password"] == "[REDACTED]"
        assert not any(k in json.dumps(data) for k in ("p455word", "basic foo", "secret_key", "do-not-return"))
        assert len(observer.records()) == 1
        snap = PagePerceiver.capture(page, include_aria_snapshot=False)
        assert snap.lang == "ar" and snap.is_rtl
    assert observer.records() == []
    assert not profile_page(page).capabilities.has_json_api_traffic
    with pytest.raises(ValueError):
        extract_structured(page, kind="api_json")


def test_json_scope_limits_and_navigation(fresh_page):
    page = fresh_page
    page.route("**/*", _route)
    page.goto(URL, wait_until="networkidle")
    with NetworkSniffer(page, URL, "/data", capacity=2, max_bytes=512) as observer:
        for path in (
            "/else",
            "/data?big",
            "/data?wrong",
            "/data?bad",
            "/data?denied",
            "https://other.example/data",
            "https://spa.example:444/data",
        ):
            page.evaluate("p => fetch(p).then(r=>r.text())", path)
        page.wait_for_timeout(50)
        assert not observer.records()
        for i in range(3):
            page.evaluate("p=>fetch(p).then(r=>r.json())", f"/data?id={i}")
        page.wait_for_timeout(50)
        assert [r["data"]["id"] for r in observer.records()] == ["1", "2"]
        seq = observer.sequence
        assert not observer.records(after=seq)
        page.evaluate("() => {setTimeout(()=>fetch('/data?id=4'), 40)}")
        policy = CompletionPolicy(
            [CompletionCondition("api_json_received", {"after": seq, "path": "/data"})], timeout_seconds=3
        )
        assert CompletionEngine(page, observe_downloads=False).await_completion(policy)
        assert observer.records(after=seq)[0]["data"]["id"] == "4"
        page.goto("about:blank")
        assert not observer.records()


VIRTUAL = """<html lang="ja"><body>
<section role="feed" style="height:120px;overflow:auto">
  <div style="height:1200px;position:relative">
    <article></article><article></article><article></article><article></article>
  </div>
</section>
<script>
const feed = document.querySelector('[role=feed]');
function draw() {
 const first = Math.floor(feed.scrollTop / 40);
 document.querySelectorAll('article').forEach((el, slot) => {
   const index = first + slot;
   el.dataset.index = index;
   el.style.cssText = 'position:absolute;height:40px;top:' + (index*40) + 'px';
   el.hidden = index >= 30;
   el.textContent = '項目 ' + index;
 });
}
feed.addEventListener('scroll', draw);
draw();
</script></body></html>"""


def test_virtual_recycled_nodes_and_cache(fresh_page, tmp_path):
    from core.autonomous.plan_cache import PlanCache
    from core.locators.knowledge_store import KnowledgeStore

    fresh_page.route(URL, lambda r: r.fulfill(content_type="text/html; charset=utf-8", body=VIRTUAL))
    goal = "scroll collect 12"
    result = AutonomousPlanner().run(fresh_page, URL, goal)
    assert result.success and result.site_profile["capabilities"]["has_infinite_scroll"]
    expected = [f"項目 {i}" for i in range(12)]
    assert result.extracted_data[0]["items"] == expected
    kb = KnowledgeStore(tmp_path / "demo.db")
    try:
        cache = PlanCache(kb, workflows_dir=tmp_path / "learned")
        assert cache.save(URL, goal, result.steps)
        replay = cache.replay(fresh_page, URL, goal, cache.lookup(URL, goal))
        assert replay.success and replay.extracted_data[0]["items"] == expected

        blocked = VIRTUAL.replace(
            "feed.addEventListener('scroll', draw);",
            "feed.onscroll = () => document.body.innerHTML = 'Verify you are human';",
        )
        fresh_page.route(URL, lambda r: r.fulfill(content_type="text/html; charset=utf-8", body=blocked))
        paused = cache.replay(fresh_page, URL, goal, cache.lookup(URL, goal))
        assert not paused.success and paused.status == "paused_captcha"
        assert not paused.extracted_data
    finally:
        kb.close()


def test_scroll_termination_and_challenge(fresh_page):
    from core.autonomous.primitives import scroll_collect

    fresh_page.set_content("<ul><li data-id='x'>Same</li><li data-id='y'>Same</li></ul>")
    data = scroll_collect(fresh_page, settle_ms=5)
    assert data["stop_reason"] == "idle" and data["items"] == ["Same", "Same"]
    assert scroll_collect(fresh_page, max_steps=1)["stop_reason"] == "step_limit"
    with pytest.raises(ValueError):
        scroll_collect(fresh_page, max_items=0)
    with pytest.raises(ValueError):
        scroll_collect(fresh_page, container="#absent")
    fresh_page.route(
        URL, lambda r: r.fulfill(content_type="text/html; charset=utf-8", body="<main>Verify you are human</main>")
    )
    fresh_page.goto(URL)
    assert scroll_collect(fresh_page)["stop_reason"].startswith("paused")


def test_non_english_next_takes_priority(fresh_page):
    from core.autonomous.primitives import paginate_and_extract

    fresh_page.set_content("""<html lang="hi"><body>
        <button onclick="window.wrong=true">Next</button>
        <ul><li>पहला</li></ul><a rel="next" href="#two" onclick="document.querySelector('li').textContent='दूसरा'">आगे</a>
        </body></html>""")
    data = paginate_and_extract(fresh_page, max_pages=2)
    assert data["items"] == ["पहला", "दूसरा"] and not fresh_page.evaluate("() => window.wrong")


def test_json_command_scopes_observer(fresh_page, tmp_path, capsys):
    from unittest.mock import patch

    from cli.commands.autonomous import cmd_do
    from cli.parser import build_parser
    from core.locators.knowledge_store import KnowledgeStore

    fresh_page.route("**/*", _route)
    args = build_parser().parse_args(["do", URL, "extract api_json", "--observe-json", "/data", "--headless"])
    with (
        patch("core.browser.UniversalBrowser") as browser,
        patch("core.locators.knowledge_store.KnowledgeStore", return_value=KnowledgeStore(tmp_path / "cli.db")),
    ):
        browser.return_value.start.return_value = fresh_page
        assert cmd_do(args) == 0
    output = capsys.readouterr().out
    data = json.loads(output)
    assert data["extracted_data"][0]["responses"][0]["data"]["id"] == 1
    assert "p455word" not in output and "do-not-return" not in output
    assert not data["cache_hit"] and not data["plan_saved_to"]
    assert NetworkSniffer.current(fresh_page) is None
