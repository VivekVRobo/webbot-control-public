"""Easy -> Medium -> Complex -> Ultra-Complex live multi-site task matrix.

Exercises the REAL production stack (UniversalBrowser + AutonomousPlanner +
AutonomousActor + primitives + ChallengeDetector + PlanCache + AsyncBatchExecutor)
across ~20 diverse safe public websites with semantic post-conditions so silent
empty/wrong results are caught as `false_pass`.

Usage:
    python scripts/complex_task_matrix.py
    python scripts/complex_task_matrix.py --tier complex
    python scripts/complex_task_matrix.py --only wiki_multi_hop,heroku_drag_and_drop
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import shutil
import stat
import sys
import tempfile
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

# Ensure repo root is importable
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.autonomous.plan_cache import PlanCache
from core.autonomous.planner import AutonomousPlanner
from core.browser import UniversalBrowser
from core.engine.action_chain import ActionChain
from core.engine.async_batch_executor import AsyncBatchExecutor
from core.locators.knowledge_store import KnowledgeStore
from core.policy.safety_gate import SafetyGate
from core.runtime.contracts import Mission
from core.state.sqlite_store import SQLiteStateStore


@dataclass(frozen=True)
class TaskSpec:
    name: str
    tier: str          # easy | medium | complex | chaos
    category: str
    url: str
    goal: str
    expect_challenge: bool = False
    expect_url_contains: tuple[str, ...] = ()
    expect_text_any: tuple[str, ...] = ()
    min_items: int = 0
    min_text_len: int = 0
    needs_upload_file: bool = False
    timeout_steps: int = 10


def _build_tasks(upload_path: str) -> list[TaskSpec]:
    return [
        # ---------------- TIER 1: EASY ----------------
        TaskSpec("wiki_extract_text", "easy", "extract_text",
                 "https://en.wikipedia.org/wiki/Python_(programming_language)", "extract text",
                 expect_text_any=("python", "guido", "programming"), min_text_len=500),
        TaskSpec("mdn_extract_links", "easy", "extract_links",
                 "https://developer.mozilla.org/en-US/docs/Web/API/Fetch_API", "extract links",
                 min_items=10),
        TaskSpec("hn_extract_links", "easy", "extract_links",
                 "https://news.ycombinator.com/", "extract links",
                 min_items=20),
        TaskSpec("heroku_tables", "easy", "extract_table",
                 "https://the-internet.herokuapp.com/tables", "extract table",
                 expect_text_any=("smith", "bach", "doe"), min_items=1),
        TaskSpec("books_extract_links", "easy", "extract_links",
                 "https://books.toscrape.com/", "extract links",
                 min_items=15),
        TaskSpec("quotes_js_text", "easy", "js_render",
                 "https://quotes.toscrape.com/js/", "extract text",
                 expect_text_any=("einstein", "world", "thinking"), min_text_len=200),
        TaskSpec("heroku_dropdown", "easy", "dropdown_select",
                 "https://the-internet.herokuapp.com/dropdown", "select Option 2 from dropdown",
                 expect_url_contains=("dropdown",)),
        TaskSpec("heroku_checkbox", "easy", "checkbox_toggle",
                 "https://the-internet.herokuapp.com/checkboxes", "toggle checkbox"),

        # ---------------- TIER 2: MEDIUM ----------------
        TaskSpec("wiki_search_extract", "medium", "search_chain",
                 "https://en.wikipedia.org/wiki/Main_Page", "search for Ada Lovelace; then extract text",
                 expect_url_contains=("Ada_Lovelace", "Search"), expect_text_any=("lovelace", "babbage", "analytical"), min_text_len=300),
        TaskSpec("wiktionary_search_extract", "medium", "search_chain",
                 "https://en.wiktionary.org/wiki/Wiktionary:Main_Page", "search serendipity; then extract text",
                 expect_text_any=("serendipity",), min_text_len=200),
        TaskSpec("arxiv_search_extract", "medium", "search_chain",
                 "https://arxiv.org/search/", "search quantum computing; then extract text",
                 expect_text_any=("quantum",), min_text_len=200),
        TaskSpec("pypi_search_extract", "medium", "search_chain",
                 "https://pypi.org/", "search playwright; then extract text",
                 expect_text_any=("playwright",), min_text_len=200),
        TaskSpec("python_org_search", "medium", "search_chain",
                 "https://www.python.org/", "search asyncio; then extract text",
                 expect_text_any=("asyncio",), min_text_len=200),
        TaskSpec("hn_paginate_3", "medium", "pagination",
                 "https://news.ycombinator.com/", "paginate list 3",
                 min_items=60),
        TaskSpec("quotes_paginate_3", "medium", "pagination",
                 "https://quotes.toscrape.com/", "paginate list 3",
                 min_items=20),
        TaskSpec("quotes_infinite_scroll", "medium", "infinite_scroll",
                 "https://quotes.toscrape.com/scroll", "scroll down 1200; then extract text",
                 expect_text_any=("einstein", "life", "world"), min_text_len=400),
        TaskSpec("heroku_dynamic_load_2", "medium", "ajax_wait",
                 "https://the-internet.herokuapp.com/dynamic_loading/2", "click Start; then extract text",
                 expect_text_any=("hello world",)),
        TaskSpec("heroku_dynamic_load_1", "medium", "ajax_wait",
                 "https://the-internet.herokuapp.com/dynamic_loading/1", "click Start; then extract text",
                 expect_text_any=("hello world",)),

        # ---------------- TIER 3: COMPLEX ----------------
        TaskSpec("wiki_multi_hop", "complex", "multi_hop_nav",
                 "https://en.wikipedia.org/wiki/Main_Page",
                 "search for Alan Turing; then click History; then extract text",
                 expect_text_any=("turing", "revision", "history"), min_text_len=200),
        TaskSpec("books_category_drill", "complex", "category_drill",
                 "https://books.toscrape.com/", "click Science; then extract links",
                 expect_url_contains=("science",), min_items=8),
        TaskSpec("books_deep_book", "complex", "multi_hop_nav",
                 "https://books.toscrape.com/",
                 "click Travel; then click It's Only the Himalayas; then extract text",
                 expect_url_contains=("himalayas",), expect_text_any=("himalayas", "price", "45.17", "stock")),
        TaskSpec("quotes_tag_paginate", "complex", "filter_and_paginate",
                 "https://quotes.toscrape.com/", "click love; then paginate list 2",
                 expect_url_contains=("/tag/love",), min_items=10),
        TaskSpec("hn_ask_paginate", "complex", "filter_and_paginate",
                 "https://news.ycombinator.com/", "click Ask; then paginate list 2",
                 expect_url_contains=("ask",), min_items=30),
        TaskSpec("lobsters_active_links", "complex", "multi_hop_nav",
                 "https://lobste.rs/", "click Active; then extract links",
                 expect_url_contains=("active",), min_items=15),
        TaskSpec("github_topics_links", "complex", "multi_hop_nav",
                 "https://github.com/explore", "click Topics; then extract links",
                 expect_url_contains=("topics",), min_items=10),
        TaskSpec("huggingface_search_links", "complex", "spa_search",
                 "https://huggingface.co/models", "search whisper; then extract links",
                 expect_url_contains=("whisper",), min_items=8),
        TaskSpec("datatables_filter_table", "complex", "dynamic_table",
                 "https://datatables.net/examples/basic_init/zero_configuration.html",
                 "search Tokyo; then extract table",
                 expect_text_any=("tokyo", "airisatou", "airi satou", "accountant")),
        TaskSpec("heroku_drag_and_drop", "complex", "drag_and_drop",
                 "https://the-internet.herokuapp.com/drag_and_drop", "drag A to B"),
        TaskSpec("heroku_file_upload", "complex", "file_upload",
                 "https://the-internet.herokuapp.com/upload",
                 f'upload "{upload_path}" to file-upload; then click Upload; then extract text',
                 expect_text_any=("file uploaded", "webbot_upload_probe"), needs_upload_file=True),
        TaskSpec("heroku_file_download", "complex", "file_download",
                 "https://the-internet.herokuapp.com/download", "download some-file.txt"),

        # ---------------- TIER 4: ULTRA-COMPLEX / CHAOS & BOUNDARIES ----------------
        TaskSpec("heroku_popup_tab", "chaos", "popup_tab",
                 "https://the-internet.herokuapp.com/windows", "click Click Here; then extract text",
                 expect_url_contains=("/windows/new",), expect_text_any=("new window",)),
        TaskSpec("heroku_js_alert", "chaos", "js_dialog",
                 "https://the-internet.herokuapp.com/javascript_alerts",
                 "click Click for JS Alert; then extract text",
                 expect_text_any=("alert", "result")),
        TaskSpec("heroku_dynamic_controls", "chaos", "dynamic_mutation",
                 "https://the-internet.herokuapp.com/dynamic_controls",
                 "click Enable; then extract text",
                 expect_text_any=("enabled", "disable")),
        TaskSpec("heroku_entry_ad_overlay", "chaos", "overlay_modal",
                 "https://the-internet.herokuapp.com/entry_ad",
                 "click Close; then extract text",
                 expect_text_any=("entry ad", "modal")),
        TaskSpec("heroku_shadow_dom", "chaos", "shadow_dom",
                 "https://the-internet.herokuapp.com/shadowdom", "extract text",
                 expect_text_any=("different text", "let's have some")),
        TaskSpec("heroku_disappearing_nav", "chaos", "unstable_dom",
                 "https://the-internet.herokuapp.com/disappearing_elements",
                 "click Home; then extract text",
                 expect_url_contains=("herokuapp.com/",)),
        TaskSpec("amazon_search_or_waf", "chaos", "real_ecommerce",
                 "https://www.amazon.com/", "search for wireless mouse; then extract text",
                 expect_challenge=True, expect_text_any=("mouse", "results"), min_text_len=300),
        TaskSpec("stackoverflow_cf", "chaos", "expected_challenge",
                 "https://stackoverflow.com/questions", "extract links",
                 expect_challenge=True, min_items=10),
        TaskSpec("metmuseum_waf", "chaos", "expected_challenge",
                 "https://www.metmuseum.org/", "extract links",
                 expect_challenge=True, min_items=10),
    ]


def _extract_summary(extracted_data: list[dict[str, Any]]) -> tuple[str, int]:
    """Flattens extracted payloads into (combined_lowercase_text, max_item_count)."""
    text_parts: list[str] = []
    max_items = 0
    for ext in extracted_data or []:
        if not isinstance(ext, dict):
            continue
        if isinstance(ext.get("item_count"), int):
            max_items = max(max_items, ext["item_count"])
        for k in ("items", "links", "rows", "tables"):
            val = ext.get(k)
            if isinstance(val, list):
                if k == "tables":
                    row_count = sum(len(t.get("rows", [])) for t in val if isinstance(t, dict))
                    max_items = max(max_items, row_count)
                else:
                    max_items = max(max_items, len(val))
        text_parts.append(json.dumps(ext, ensure_ascii=False))
    blob = "\n".join(text_parts)
    return blob.lower(), max_items


def _evaluate_semantics(spec: TaskSpec, status: str, success: bool, final_url: str, extracted_data: list[dict[str, Any]], steps: list[dict[str, Any]]) -> tuple[str, str]:
    """Returns (outcome, detail) where outcome in passed|paused_expected|false_pass|failed."""
    if status.startswith("paused"):
        if spec.expect_challenge and status in ("paused_captcha", "paused_passkey", "paused_2fa"):
            return "paused_expected", f"honestly paused ({status})"
        return "failed", f"unexpected pause ({status})"
    if not success:
        return "failed", f"planner failed ({status})"

    blob, max_items = _extract_summary(extracted_data)
    low_url = (final_url or "").lower()
    if spec.expect_url_contains and not any(tok.lower() in low_url for tok in spec.expect_url_contains):
        return "false_pass", f"url '{final_url}' missing any of {spec.expect_url_contains}"
    if spec.min_items and max_items < spec.min_items:
        return "false_pass", f"item_count={max_items} < min_items={spec.min_items}"
    if spec.min_text_len and len(blob) < spec.min_text_len:
        return "false_pass", f"extracted_len={len(blob)} < min_text_len={spec.min_text_len}"
    if spec.expect_text_any and not any(tok.lower() in blob for tok in spec.expect_text_any):
        return "false_pass", f"extracted text missing any of {spec.expect_text_any}"
    return "passed", f"items={max_items} chars={len(blob)} steps={len(steps)}"


def _run_plan_cache_test(context: Any, tmp_dir: Path) -> dict[str, Any]:
    """Proves parameterized zero-AI replay across two different entities on Wikipedia."""
    t0 = time.perf_counter()
    kb = KnowledgeStore(db_path=str(tmp_dir / "matrix_kb.db"))
    cache = PlanCache(kb, workflows_dir=tmp_dir / "cached_wf")
    planner = AutonomousPlanner(safety_gate=SafetyGate(confirm_irreversible=False), knowledge_store=kb, output_dir=str(tmp_dir / "out"))
    page = context.new_page()
    try:
        r1 = planner.run(page, "https://en.wikipedia.org/wiki/Main_Page", "search for Marie Curie")
        if not r1.success:
            return {"name": "plan_cache_param_reuse", "tier": "system", "category": "cache_replay", "outcome": "failed",
                    "status": r1.status, "elapsed_s": round(time.perf_counter() - t0, 2), "detail": r1.error[:160]}
        saved = cache.save("https://en.wikipedia.org/wiki/Main_Page", "search for Marie Curie", r1.steps)
        hit = cache.lookup("https://en.wikipedia.org/wiki/Main_Page", "search for Rosalind Franklin")
        if not hit:
            return {"name": "plan_cache_param_reuse", "tier": "system", "category": "cache_replay", "outcome": "failed",
                    "status": "cache_miss", "elapsed_s": round(time.perf_counter() - t0, 2), "detail": f"saved={saved}, lookup missed"}
        page.goto("https://en.wikipedia.org/wiki/Main_Page", wait_until="domcontentloaded")
        r2 = cache.replay(
            page,
            "https://en.wikipedia.org/wiki/Main_Page",
            "search for Rosalind Franklin",
            hit,
            safety_gate=SafetyGate(confirm_irreversible=False),
            output_dir=str(tmp_dir / "out"),
        )
        ok = bool(r2.success and ("rosalind" in (r2.final_url or "").lower() or "franklin" in (page.title() or "").lower()))
        return {
            "name": "plan_cache_param_reuse", "tier": "system", "category": "cache_replay",
            "outcome": "passed" if ok else "false_pass",
            "status": r2.status, "elapsed_s": round(time.perf_counter() - t0, 2),
            "detail": f"cache_hit=True final_url={r2.final_url}",
            "url": "https://en.wikipedia.org/wiki/Main_Page",
            "goal": "search for Marie Curie -> replay Rosalind Franklin",
        }
    except Exception as exc:  # noqa: BLE001
        return {"name": "plan_cache_param_reuse", "tier": "system", "category": "cache_replay",
                "outcome": "failed", "status": "exception", "elapsed_s": round(time.perf_counter() - t0, 2),
                "detail": f"{type(exc).__name__}: {exc}"[:180]}
    finally:
        try:
            page.close()
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)
        kb.close()


def _run_async_parallel_test(tmp_dir: Path) -> dict[str, Any]:
    """Runs 5 diverse public websites concurrently in AsyncBatchExecutor (1 context, 5 overlapping tabs)."""
    t0 = time.perf_counter()
    db_path = str(tmp_dir / "async_matrix.db")
    targets = [
        {"url": "https://en.wikipedia.org/wiki/Python_(programming_language)"},
        {"url": "https://news.ycombinator.com/"},
        {"url": "https://books.toscrape.com/"},
        {"url": "https://quotes.toscrape.com/"},
        {"url": "https://the-internet.herokuapp.com/tables"},
    ]
    wf = ActionChain("async_matrix").navigate("{url}").scrape("a", save_as="links").compile()
    mission = Mission(mission_id="complex_async_5", name="complex_async_5", workflow=wf)
    store = SQLiteStateStore(db_path)
    try:
        store.create_mission(mission)
        for idx, row in enumerate(targets):
            store.create_job(mission.mission_id, row, idx)
    finally:
        store.close()
    try:
        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            res = pool.submit(
                AsyncBatchExecutor.run,
                mission,
                db_path=db_path,
                concurrency=5,
                headless=True,
                safety_gate=SafetyGate(confirm_irreversible=False),
                output_dir=str(tmp_dir / "out"),
            ).result(timeout=60)
        ok = res.get("status") == "completed" and res.get("completed", 0) == 5 and res.get("failed", 0) == 0
        return {
            "name": "async_multi_tab_5_sites", "tier": "system", "category": "async_parallel",
            "outcome": "passed" if ok else "failed",
            "status": str(res.get("status")), "elapsed_s": round(time.perf_counter() - t0, 2),
            "detail": f"completed={res.get('completed')}/5 failed={res.get('failed')} elapsed_ms={res.get('elapsed_ms')}",
            "url": "5 live public sites", "goal": "overlapping async navigate + scrape links",
        }
    except Exception as exc:  # noqa: BLE001
        return {"name": "async_multi_tab_5_sites", "tier": "system", "category": "async_parallel",
                "outcome": "failed", "status": "exception", "elapsed_s": round(time.perf_counter() - t0, 2),
                "detail": f"{type(exc).__name__}: {exc}"[:180]}


def _summarize(results: list[dict[str, Any]]) -> dict[str, Any]:
    counts = Counter(r["outcome"] for r in results)
    by_tier: dict[str, dict[str, int]] = defaultdict(lambda: {"passed": 0, "paused_expected": 0, "false_pass": 0, "failed": 0, "total": 0})
    for r in results:
        b = by_tier[r["tier"]]
        b["total"] += 1
        b[r["outcome"]] += 1
    tot = len(results)
    return {
        "total": tot,
        "passed": counts["passed"],
        "paused_expected": counts["paused_expected"],
        "false_pass": counts["false_pass"],
        "failed": counts["failed"],
        "strict_ok_rate": round((counts["passed"] + counts["paused_expected"]) / max(1, tot), 4),
        "by_tier": dict(by_tier),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Easy -> Medium -> Complex -> Chaos live multi-site task matrix")
    parser.add_argument("--tier", default="", help="Filter tier: easy | medium | complex | chaos")
    parser.add_argument("--only", default="", help="Comma-separated task names to run")
    parser.add_argument("--skip-system", action="store_true", help="Skip PlanCache and AsyncBatchExecutor tests")
    parser.add_argument("--with-learning", action="store_true", help="Enable persistent PolicyRuntime + HierarchicalBandit (data/matrix_learning.db)")
    parser.add_argument("--account", default="complex_matrix_tmp", help="Temporary isolated account name")
    parser.add_argument("--output", default="data/canary_complex_matrix.json", help="Output report JSON path")
    args = parser.parse_args()

    tmp_dir = Path(tempfile.mkdtemp(prefix="webbot_complex_matrix_"))
    upload_file = tmp_dir / "webbot_upload_probe.txt"
    upload_file.write_text("WebBot live upload verification payload\n", encoding="utf-8")
    out_dir = tmp_dir / "downloads"
    out_dir.mkdir(exist_ok=True)

    all_tasks = _build_tasks(str(upload_file))
    if args.tier:
        all_tasks = [t for t in all_tasks if t.tier == args.tier.lower()]
    if args.only:
        wanted = {x.strip() for x in args.only.split(",") if x.strip()}
        all_tasks = [t for t in all_tasks if t.name in wanted]

    results: list[dict[str, Any]] = []
    browser = UniversalBrowser(
        app_id="universal",
        account_name=args.account,
        browser_name="chrome",
        shared_profile=False,
        isolated=True,
        headless=True,
    )
    gate = SafetyGate(confirm_irreversible=False)
    traj_store = None
    bandit_policy = None
    policy_rt = None
    if args.with_learning:
        from core.learning import HierarchicalBandit, PolicyRuntime, ThompsonBandit, TrajectoryStore
        traj_store = TrajectoryStore(Path("data/matrix_learning.db"))
        bandit_policy = HierarchicalBandit(ThompsonBandit(traj_store))
        policy_rt = PolicyRuntime(traj_store)
    try:
        main_page = browser.start()
        context = main_page.context
        context.set_default_timeout(20000)

        for i, spec in enumerate(all_tasks, 1):
            t0 = time.perf_counter()
            page = context.new_page()
            kb = KnowledgeStore(db_path=str(tmp_dir / f"kb_{spec.name}.db"))
            planner = AutonomousPlanner(
                safety_gate=gate,
                knowledge_store=kb,
                max_steps=spec.timeout_steps,
                output_dir=str(out_dir),
                trajectory_store=traj_store,
                bandit=bandit_policy,
                policy_runtime=policy_rt,
            )
            try:
                res = planner.run(page, spec.url, spec.goal)
                outcome, detail = _evaluate_semantics(spec, res.status, res.success, res.final_url, res.extracted_data, res.steps)
                err = res.error or ""
                row = {
                    "name": spec.name,
                    "tier": spec.tier,
                    "category": spec.category,
                    "url": spec.url,
                    "goal": spec.goal,
                    "outcome": outcome,
                    "status": res.status,
                    "challenge_kind": res.challenge_kind,
                    "elapsed_s": round(time.perf_counter() - t0, 2),
                    "detail": detail if outcome in ("passed", "paused_expected") else f"{detail} | err={err[:140]}",
                    "steps": [{"intent": s.get("intent"), "action": s.get("action"), "verified": s.get("verified"),
                               "tier": s.get("resolution_tier"), "error": (s.get("error") or "")[:120]} for s in res.steps],
                    "final_url": res.final_url,
                }
            except Exception as exc:  # noqa: BLE001
                row = {
                    "name": spec.name, "tier": spec.tier, "category": spec.category,
                    "url": spec.url, "goal": spec.goal,
                    "outcome": "failed", "status": "exception", "challenge_kind": "",
                    "elapsed_s": round(time.perf_counter() - t0, 2),
                    "detail": f"{type(exc).__name__}: {exc}"[:200],
                    "steps": [], "final_url": "",
                }
            finally:
                # Close any extra popup tabs opened by this task
                for p in list(context.pages):
                    if p != page:
                        try:
                            p.close()
                        except Exception as _exc:  # noqa: BLE001
                            log.debug("Ignored error: %r", _exc)
                try:
                    page.close()
                except Exception as _exc:  # noqa: BLE001
                    log.debug("Ignored error: %r", _exc)
                kb.close()

            results.append(row)
            print(f"[{i:>2}/{len(all_tasks)}] [{row['outcome'].upper():<15}] [{row['tier']:<7}] {row['name']:<26} {row['elapsed_s']:>5.1f}s | {row['detail'][:80]}", flush=True)

        if not args.skip_system and not args.only and not args.tier:
            cache_row = _run_plan_cache_test(context, tmp_dir)
            results.append(cache_row)
            print(f"[SYS ] [{cache_row['outcome'].upper():<15}] [system ] {cache_row['name']:<26} {cache_row['elapsed_s']:>5.1f}s | {cache_row['detail'][:80]}", flush=True)
    finally:
        if traj_store is not None:
            try:
                traj_store.close()
            except Exception as _exc:  # noqa: BLE001
                log.debug("Ignored error: %r", _exc)
        try:
            browser.close()
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)
        pdir = Path("profiles/shared") / args.account
        if pdir.exists():
            shutil.rmtree(pdir, onexc=lambda fn, p, e: (os.chmod(p, stat.S_IWRITE), fn(p)))

    if not args.skip_system and not args.only and not args.tier:
        async_row = _run_async_parallel_test(tmp_dir)
        results.append(async_row)
        print(f"[SYS ] [{async_row['outcome'].upper():<15}] [system ] {async_row['name']:<26} {async_row['elapsed_s']:>5.1f}s | {async_row['detail'][:80]}", flush=True)

    shutil.rmtree(tmp_dir, ignore_errors=True)

    summary = _summarize(results)
    report = {
        "timestamp": datetime.now(UTC).isoformat(),
        "summary": summary,
        "results": results,
    }
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print("\n=== COMPLEX TASK MATRIX SUMMARY ===")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
