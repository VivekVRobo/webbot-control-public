"""Offline campaign acceptance tests. No external services or accounts."""
from __future__ import annotations

import pytest
from PIL import Image

from core.autonomous.planner import PlanRunResult
from core.engine.campaign_runner import CampaignRunner
from core.state.sqlite_store import SQLiteStateStore


@pytest.fixture()
def campaign(tmp_path):
    store = SQLiteStateStore(str(tmp_path / "campaign.db"))
    try:
        yield CampaignRunner(store, output_dir=tmp_path, dedup_enabled=True)
    finally:
        store.close()


def rows(n=1, goal="extract text"):
    return [{"id": str(i), "url": "https://campaign.example/", "goal": goal} for i in range(n)]


def result(status="completed", path=None):
    data = [{"path": str(path)}] if path is not None else []
    return PlanRunResult(status == "completed", "extract text", status, extracted_data=data)


def execute(runner, mid, fn):
    return runner.run(mission_id=mid, page_factory=object, item_executor=fn)


def test_bounded_failure_does_not_starve_queue(campaign, monkeypatch):
    delays = []
    monkeypatch.setattr("core.engine.campaign_runner.time.sleep", delays.append)
    seen = []

    def fail_first(_, row):
        seen.append(row["id"])
        assert len(seen) < 8, "unbounded retry"
        return result("failed" if row["id"] == "0" else "completed")

    data = rows(2)
    mid = campaign.create_or_resume_mission("bounded", data)
    summary = execute(campaign, mid, fail_first)
    assert (summary.failed, summary.completed, summary.status) == (1, 1, "completed_with_failures")
    assert seen == ["0", "0", "0", "1"] and delays == [1, 2]
    campaign.create_or_resume_mission("bounded", data, mission_id=mid, retry_failed=True)
    assert execute(campaign, mid, lambda *_: result()).completed == 2


def test_live_lease_and_expired_lease(campaign):
    data = rows()
    mid = campaign.create_or_resume_mission("crash", data)
    store = campaign.store
    store.claim_job("other", mission_id=mid)
    campaign.create_or_resume_mission("crash", data, mission_id=mid)
    assert execute(campaign, mid, lambda *_: pytest.fail("stole a live lease")).status == "running"
    store._conn.execute("UPDATE jobs SET lease_until='2000-01-01'")
    store._conn.commit()
    campaign.create_or_resume_mission("crash", data, mission_id=mid)
    assert execute(campaign, mid, lambda *_: result()).completed == 1


def test_output_accounting_and_mission_isolation(campaign, tmp_path):
    image = tmp_path / "sample.png"
    Image.new("RGB", (40, 40), "red").save(image)
    data = rows(3)
    mid = campaign.create_or_resume_mission("images", data)
    summary = execute(campaign, mid, lambda _, r: result(path=image if r["id"] != "2" else tmp_path / "missing.png"))
    assert (summary.completed, summary.failed, summary.skipped_duplicates) == (1, 2, 1)
    assert summary.status == "completed_with_failures"
    other = campaign.create_or_resume_mission("other", rows())
    assert execute(campaign, other, lambda *_: result(path=image)).completed == 1


def test_uncertain_write_stops_for_review(campaign):
    data = rows(goal="click Submit")
    mid = campaign.create_or_resume_mission("write", data)
    campaign.store.claim_job("crashed", lease_seconds=-1, mission_id=mid)
    campaign.create_or_resume_mission("write", data, mission_id=mid)
    assert execute(campaign, mid, lambda *_: pytest.fail("replayed a write")).status == "paused_review"


def test_100_jobs_pause_resume_and_retry(campaign, monkeypatch, tmp_path):
    monkeypatch.setattr("core.engine.campaign_runner.time.sleep", lambda _: None)
    data = rows(100)
    mid = campaign.create_or_resume_mission("hundred", data)
    seen = []

    def simulate(_, row):
        item = row["id"]
        seen.append(item)
        if item == "16" and seen.count(item) == 1:
            return result("failed")
        if item == "42" and seen.count(item) == 1:
            return result("paused_captcha")
        path = tmp_path / f"{item}.txt"
        path.write_text(item, encoding="utf-8")
        return result(path=path)

    first = execute(campaign, mid, simulate)
    assert (first.completed, first.paused, first.rotations) == (42, 1, 2)
    # No work may continue until the operator explicitly resumes.
    assert execute(campaign, mid, simulate).completed == 42
    campaign.create_or_resume_mission("hundred", data, mission_id=mid)
    last = execute(campaign, mid, simulate)
    assert last.status == "completed" and last.completed == 100
    assert len(seen) == 102 and len(set(seen)) == 100
    assert len(campaign.store.completed_artifacts(mid)) == 100
    (tmp_path / "42.txt").write_text("tampered", encoding="utf-8")
    assert execute(campaign, mid, simulate).failed == 1


def test_five_browser_jobs_capture_and_verify(campaign, fresh_context):
    import base64
    import io
    import random

    data = rows(5)
    for i, row in enumerate(data):
        row.update(url=f"https://campaign.example/page/{i}", image_selector="#result", expected_ratio="1:1")
        buf = io.BytesIO()
        Image.frombytes("RGB", (64, 64), random.Random(i).randbytes(64*64*3)).save(buf, format="PNG")
        source = base64.b64encode(buf.getvalue()).decode()
        html = f'<main>Generated image {i}</main><img id="result" src="data:image/png;base64,{source}">'
        fresh_context.route(row["url"], lambda route, _request, body=html: route.fulfill(content_type="text/html", body=body))
    campaign.max_per_session = 2
    mid = campaign.create_or_resume_mission("browser", data)
    summary = campaign.run(mission_id=mid, page_factory=fresh_context.new_page, page_closer=lambda p: p.close())
    assert (summary.completed, summary.rotations) == (5, 2), summary.items
    hashes = {art[0]["sha256"] for _, art in campaign.store.completed_artifacts(mid)}
    assert len(hashes) == 5


def test_rate_limit_and_resume_check(campaign, fresh_context, monkeypatch):
    data = rows()
    mid = campaign.create_or_resume_mission("cooldown", data)
    fresh_context.route(data[0]["url"], lambda r: r.fulfill(status=429, headers={"Retry-After": "120"}))
    first = campaign.run(mission_id=mid, page_factory=fresh_context.new_page, page_closer=lambda p: p.close())
    assert first.status == "paused_rate_limit"
    campaign.create_or_resume_mission("cooldown", data, mission_id=mid)
    assert execute(campaign, mid, lambda *_: pytest.fail("cooldown")).status == "paused_rate_limit"
    monkeypatch.setattr("core.state.sqlite_store.time.time", lambda: 10**10)
    campaign.create_or_resume_mission("cooldown", data, mission_id=mid)
    assert execute(campaign, mid, lambda *_: result()).completed == 1
    with pytest.raises(ValueError):
        campaign.create_or_resume_mission("cooldown", rows(2), mission_id=mid)
    with pytest.raises(ValueError):
        campaign.create_or_resume_mission("cooldown", data, mission_id="invalid")


def test_spa_profile_and_sensitive_action(fresh_page):
    from core.archetypes.profiler import profile_page
    from core.autonomous.planner import AutonomousPlanner

    fresh_page.set_content('<main>Store</main>')
    assert not profile_page(fresh_page).capabilities.has_checkout_or_pay_risk
    assert not profile_page(fresh_page).capabilities.has_checkout_or_pay_risk
    fresh_page.evaluate("""() => document.body.innerHTML =
        '<main>Proceed to checkout</main><button onclick="window.sent=1">Continue</button>'""")
    assert profile_page(fresh_page).capabilities.has_checkout_or_pay_risk
    res = AutonomousPlanner().run(fresh_page, fresh_page.url, "click Continue")
    assert res.status == "paused_confirm" and "search_listing_ecom" in res.playbooks
    assert not fresh_page.evaluate("() => window.sent")


def test_invalid_output_and_repeated_write(campaign, tmp_path):
    path = tmp_path / "invalid.png"
    path.write_bytes(b"invalid")
    mid = campaign.create_or_resume_mission("image", rows())
    assert execute(campaign, mid, lambda *_: result(path=path)).failed == 1
    mid = campaign.create_or_resume_mission("send", rows(goal="click Send"))
    assert execute(campaign, mid, lambda *_: result("failed")).status == "paused_review"


def test_review_skip_never_repeats_write(campaign):
    data = rows(2, "click Confirm")
    mid = campaign.create_or_resume_mission("uncertain", data)
    paused = execute(campaign, mid, lambda *_: result("failed"))
    assert paused.status == "paused_review"
    campaign.create_or_resume_mission("uncertain", data, mission_id=mid, skip_reviewed=paused.items[0]["job_id"])
    done = execute(campaign, mid, lambda _, row: result() if row["id"] == "1" else pytest.fail("write repeated"))
    assert done.failed == done.completed == 1
    campaign.create_or_resume_mission("uncertain", data, mission_id=mid, retry_failed=True)
    assert execute(campaign, mid, lambda *_: pytest.fail("reviewed job requeued")).failed == 1


def test_streaming_wait_and_navigation(fresh_page):
    from core.autonomous.planner import AutonomousPlanner

    fresh_page.set_content('<main>Initial</main><button data-testid="stop-button">Stop</button>')
    fresh_page.evaluate("""() => {
        setTimeout(() => {
            document.querySelector("main").textContent = "Finished answer";
            document.querySelector("button").remove();
        }, 500);
    }""")
    output = AutonomousPlanner().run(fresh_page, fresh_page.url, "extract text")
    assert output.success and "Finished answer" in str(output.extracted_data)
