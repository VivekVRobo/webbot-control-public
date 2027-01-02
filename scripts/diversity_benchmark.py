"""60-site Live Diversity Benchmark Scoreboard for tracking universal engine health quantitatively over time.

Usage:
    python scripts/diversity_benchmark.py
    python scripts/diversity_benchmark.py --bucket i18n_non_english_rtl
    python scripts/diversity_benchmark.py --limit 10 --compare data/canary_diversity_report.json
    python scripts/diversity_benchmark.py --markdown-output docs/WEB_CAPABILITY_SCOREBOARD.md
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import subprocess
import sys
import time
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

# (name, bucket, url, goal, expect_challenge)
DIVERSITY_SUITE: list[tuple[str, str, str, str, bool]] = [
    # 1. Knowledge & Docs Search (10)
    ("wikipedia_search", "knowledge_search", "https://en.wikipedia.org/wiki/Main_Page", "search for Ada Lovelace; then extract text", False),
    ("wiktionary_search", "knowledge_search", "https://en.wiktionary.org/wiki/Wiktionary:Main_Page", "search robot", False),
    ("arxiv_search", "knowledge_search", "https://arxiv.org/search/", "search quantum computing", False),
    ("mdn_fetch_docs", "knowledge_search", "https://developer.mozilla.org/en-US/docs/Web/API/Fetch_API", "extract text", False),
    ("python_docs", "knowledge_search", "https://docs.python.org/3/", "extract links", False),
    ("wikipedia_python", "knowledge_search", "https://en.wikipedia.org/wiki/Python_(programming_language)", "extract text", False),
    ("w3c_wai", "knowledge_search", "https://www.w3.org/WAI/", "extract links", False),
    ("rfc_editor", "knowledge_search", "https://www.rfc-editor.org/", "extract links", False),
    ("postgresql_docs", "knowledge_search", "https://www.postgresql.org/docs/current/", "extract links", False),
    ("git_scm_docs", "knowledge_search", "https://git-scm.com/doc", "extract links", False),
    # 2. Developer Ecosystems & SPAs (10)
    ("pypi_search", "dev_ecosystems", "https://pypi.org/", "search playwright", False),
    ("python_org_search", "dev_ecosystems", "https://www.python.org/", "search asyncio", False),
    ("github_explore", "dev_ecosystems", "https://github.com/explore", "extract links", False),
    ("huggingface_models", "dev_ecosystems", "https://huggingface.co/models", "extract links", False),
    ("nodejs_org", "dev_ecosystems", "https://nodejs.org/en", "extract links", False),
    ("rust_lang", "dev_ecosystems", "https://www.rust-lang.org/", "extract links", False),
    ("react_dev", "dev_ecosystems", "https://react.dev/", "extract links", False),
    ("vuejs_org", "dev_ecosystems", "https://vuejs.org/", "extract links", False),
    ("go_dev", "dev_ecosystems", "https://go.dev/doc/", "extract links", False),
    ("typescriptlang_org", "dev_ecosystems", "https://www.typescriptlang.org/docs/", "extract links", False),
    # 3. Tables, Structured Data & Reference Pages (8)
    ("heroku_tables", "tables_and_apis", "https://the-internet.herokuapp.com/tables", "extract table", False),
    ("iana_domains", "tables_and_apis", "https://www.iana.org/domains/reserved", "extract text", False),
    ("iana_root_zone", "tables_and_apis", "https://www.iana.org/domains/root/db", "extract table", False),
    ("sqlite_docs", "tables_and_apis", "https://www.sqlite.org/docs.html", "extract links", False),
    ("python_peps", "tables_and_apis", "https://peps.python.org/", "extract table", False),
    ("json_org", "tables_and_apis", "https://www.json.org/json-en.html", "extract text", False),
    ("mdn_http_status", "tables_and_apis", "https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Status", "extract links", False),
    ("ietf_standards", "tables_and_apis", "https://www.ietf.org/standards/", "extract links", False),
    # 4. Forums, Pagination & JS Rendering (8)
    ("hn_links", "forums_pagination", "https://news.ycombinator.com/", "extract links", False),
    ("hn_newest", "forums_pagination", "https://news.ycombinator.com/newest", "extract links", False),
    ("hn_paginate", "forums_pagination", "https://news.ycombinator.com/", "paginate", False),
    ("quotes_paginate", "forums_pagination", "https://quotes.toscrape.com/", "paginate", False),
    ("quotes_js", "forums_pagination", "https://quotes.toscrape.com/js/", "extract text", False),
    ("quotes_scroll", "forums_pagination", "https://quotes.toscrape.com/scroll", "scroll down; then extract text", False),
    ("quotes_tag_life", "forums_pagination", "https://quotes.toscrape.com/tag/life/", "extract text", False),
    ("lobsters_links", "forums_pagination", "https://lobste.rs/", "extract links", False),
    # 5. Public E-Commerce Browse / Read-Only Lists (6 — zero cart/checkout)
    ("amazon_search_scrape", "ecommerce_spa", "https://www.amazon.com/", "search for wireless mouse; then extract text", False),
    ("books_toscrape", "ecommerce_spa", "https://books.toscrape.com/", "extract links", False),
    ("books_page_2", "ecommerce_spa", "https://books.toscrape.com/catalogue/page-2.html", "extract list", False),
    ("books_mystery", "ecommerce_spa", "https://books.toscrape.com/catalogue/category/books/mystery_3/index.html", "extract list", False),
    ("books_science", "ecommerce_spa", "https://books.toscrape.com/catalogue/category/books/science_22/index.html", "extract list", False),
    ("books_travel", "ecommerce_spa", "https://books.toscrape.com/catalogue/category/books/travel_2/index.html", "extract list", False),
    # 6. International / Non-English & RTL Pages (6)
    ("wiki_hindi", "i18n_non_english_rtl", "https://hi.wikipedia.org/wiki/%E0%A4%AE%E0%A5%81%E0%A4%96%E0%A4%AA%E0%A5%83%E0%A4%B7%E0%A5%8D%E0%A4%A0", "extract text", False),
    ("wiki_arabic_rtl", "i18n_non_english_rtl", "https://ar.wikipedia.org/wiki/%D8%A7%D9%84%D8%B5%D9%81%D8%AD%D8%A9_%D8%A7%D9%84%D8%B1%D8%A6%D9%8A%D8%B3%D9%8A%D8%A9", "extract text", False),
    ("wiki_hebrew_rtl", "i18n_non_english_rtl", "https://he.wikipedia.org/wiki/%D7%A2%D7%9E%D7%95%D7%93_%D7%A8%D7%90%D7%A9%D7%99", "extract text", False),
    ("wiki_japanese", "i18n_non_english_rtl", "https://ja.wikipedia.org/wiki/%E3%83%A1%E3%82%A4%E3%83%B3%E3%83%9A%E3%83%BC%E3%82%B8", "extract text", False),
    ("wiki_french", "i18n_non_english_rtl", "https://fr.wikipedia.org/wiki/Wikip%C3%A9dia:Accueil_principal", "extract text", False),
    ("wiki_german", "i18n_non_english_rtl", "https://de.wikipedia.org/wiki/Wikipedia:Hauptseite", "extract text", False),
    # 7. Sandbox Forms & Dynamic UI Widgets (6)
    ("heroku_dynamic_load", "sandbox_ui", "https://the-internet.herokuapp.com/dynamic_loading/2", "click Start; then extract text", False),
    ("heroku_checkboxes", "sandbox_ui", "https://the-internet.herokuapp.com/checkboxes", "extract text", False),
    ("heroku_dropdown", "sandbox_ui", "https://the-internet.herokuapp.com/dropdown", "extract text", False),
    ("heroku_inputs", "sandbox_ui", "https://the-internet.herokuapp.com/inputs", "extract text", False),
    ("heroku_add_remove", "sandbox_ui", "https://the-internet.herokuapp.com/add_remove_elements/", "click Add Element; then extract text", False),
    ("heroku_drag_drop", "sandbox_ui", "https://the-internet.herokuapp.com/drag_and_drop", "extract text", False),
    # 8. Expected Anti-Bot / Cloudflare Pause Checks (4)
    ("stackoverflow_cf", "expected_challenge", "https://stackoverflow.com/questions", "extract links", True),
    ("npm_cf", "expected_challenge", "https://www.npmjs.com/", "extract links", True),
    ("artstation_cf", "expected_challenge", "https://www.artstation.com/", "extract links", True),
    ("coingecko_cf", "expected_challenge", "https://www.coingecko.com/", "extract links", True),
    # 9. Media / Canvas Surface Detection (2)
    ("wikimedia_commons", "canvas_media_surface", "https://commons.wikimedia.org/wiki/Main_Page", "extract links", False),
    ("archive_org_audio", "canvas_media_surface", "https://archive.org/details/audio", "extract links", False),
]


def select_sites(*, bucket: str = "", limit: int = 0) -> list[tuple[str, str, str, str, bool]]:
    """Filter DIVERSITY_SUITE deterministically by optional bucket and limit."""
    chosen = [s for s in DIVERSITY_SUITE if not bucket or s[1] == bucket]
    return chosen[:limit] if limit and limit > 0 else chosen


def compute_scoreboard(results: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(results)
    if total == 0:
        return {
            "total": 0,
            "passed": 0,
            "paused_expected": 0,
            "failed": 0,
            "pass_rate": 0.0,
            "effective_ok_rate": 0.0,
            "buckets": {},
            "error_buckets": {},
        }
    passed = sum(1 for r in results if r["outcome"] == "passed")
    paused_exp = sum(1 for r in results if r["outcome"] == "paused_expected")
    failed = sum(1 for r in results if r["outcome"] == "failed")
    durations = sorted(float(r.get("elapsed_s", 0.0)) for r in results)
    median_s = durations[total // 2] if total % 2 else round((durations[total // 2 - 1] + durations[total // 2]) / 2.0, 2)

    by_bucket: dict[str, dict[str, int]] = defaultdict(
        lambda: {"passed": 0, "paused_expected": 0, "failed": 0, "total": 0}
    )
    err_counts: Counter[str] = Counter()
    for r in results:
        b = by_bucket[r["bucket"]]
        b["total"] += 1
        b[r["outcome"]] += 1
        if r["outcome"] == "failed":
            err_counts[str(r.get("status") or "unknown")] += 1

    board: dict[str, Any] = {
        "total": total,
        "passed": passed,
        "paused_expected": paused_exp,
        "failed": failed,
        "pass_rate": round(passed / total, 4),
        "effective_ok_rate": round((passed + paused_exp) / total, 4),
        "median_elapsed_s": median_s,
        "buckets": dict(by_bucket),
        "error_buckets": dict(err_counts),
    }

    profile_hits = 0
    profile_total = 0
    for r in results:
        expected_caps = r.get("expected_capabilities")
        detected_caps = r.get("detected_capabilities")
        if expected_caps is not None and detected_caps is not None:
            exp_set = set(expected_caps)
            det_set = set(detected_caps)
            profile_total += len(exp_set)
            profile_hits += len(exp_set & det_set)
    if profile_total > 0:
        board["profiler_recall"] = round(profile_hits / profile_total, 4)
    return board


def render_scoreboard_markdown(report: dict[str, Any]) -> str:
    """Render a deterministic Markdown scoreboard from a real benchmark report JSON."""
    board = report.get("scoreboard", {})
    ts = str(report.get("timestamp") or "unknown")
    total = int(board.get("total", 0))
    passed = int(board.get("passed", 0))
    paused_exp = int(board.get("paused_expected", 0))
    failed = int(board.get("failed", 0))
    lines = [
        "# Web Capability Scoreboard",
        "",
        "Auto-generated by [`scripts/diversity_benchmark.py`](../scripts/diversity_benchmark.py) from a live run.",
        "",
        f"> **Run timestamp:** `{ts}`  ",
        f"> **Total sites:** {total} · `passed`: {passed} · `paused_expected`: {paused_exp} · `failed`: {failed}  ",
        f"> **Pass rate:** {board.get('pass_rate', 0.0):.2%} · **Effective OK rate (incl. expected pause):** {board.get('effective_ok_rate', 0.0):.2%} · **Median latency:** {board.get('median_elapsed_s', 0.0)}s",
        "",
        "## Breakdown by Bucket",
        "",
        "| Bucket | Passed | Expected Pause | Failed | Total |",
        "| :--- | ---: | ---: | ---: | ---: |",
    ]
    for bucket, stats in sorted((board.get("buckets") or {}).items()):
        lines.append(
            f"| `{bucket}` | {stats['passed']} | {stats['paused_expected']} | {stats['failed']} | {stats['total']} |"
        )
    errors = board.get("error_buckets") or {}
    if errors:
        lines.extend(["", "## Error Buckets", ""])
        for code, count in sorted(errors.items(), key=lambda kv: (-kv[1], kv[0])):
            lines.append(f"- `{code}`: {count}")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run 60-site live diversity benchmark scoreboard")
    parser.add_argument("--bucket", default="", help="Optional single bucket filter")
    parser.add_argument("--limit", type=int, default=0, help="Limit number of sites (0=all matching)")
    parser.add_argument("--account", default="diversity_tmp", help="Isolated account name")
    parser.add_argument("--timeout", type=int, default=65, help="Per-site subprocess timeout seconds")
    parser.add_argument("--output", default="data/canary_diversity_report.json", help="Scoreboard JSON path")
    parser.add_argument("--markdown-output", default="", help="Optional path to write Markdown scoreboard")
    parser.add_argument("--compare", default="", help="Optional previous scoreboard JSON to print delta")
    args = parser.parse_args()

    sites = select_sites(bucket=args.bucket, limit=args.limit)
    if not sites:
        print(f"No matching benchmark sites for bucket={args.bucket!r}.", file=sys.stderr)
        return 1
    results: list[dict[str, Any]] = []

    try:
        for name, bucket, url, goal, expect_challenge in sites:
            t0 = time.perf_counter()
            cmd = [
                sys.executable, "bot.py", "--account", args.account,
                "do", url, goal, "--headless", "--no-cache", "--no-learning",
            ]
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=args.timeout, check=False)
                elapsed = round(time.perf_counter() - t0, 2)
                payload = json.loads(proc.stdout) if proc.stdout.strip().startswith("{") else {}
                status = str(payload.get("status") or "bad_json")
                ok = bool(payload.get("success"))
                if ok:
                    outcome = "passed"
                elif status.startswith("paused") and (expect_challenge or status in ("paused_captcha", "paused_passkey", "paused_2fa")):
                    outcome = "paused_expected"
                else:
                    outcome = "failed"
                err = str(payload.get("error") or (proc.stderr.strip()[:160] if not payload else ""))[:180]
            except subprocess.TimeoutExpired:
                elapsed = float(args.timeout)
                status = "timeout"
                outcome = "failed"
                err = "subprocess timeout"
            except (OSError, subprocess.SubprocessError) as exc:
                elapsed = round(time.perf_counter() - t0, 2)
                status = "error"
                outcome = "failed"
                err = f"{type(exc).__name__}: {exc}"[:180]

            results.append({
                "name": name,
                "bucket": bucket,
                "url": url,
                "outcome": outcome,
                "status": status,
                "elapsed_s": elapsed,
                "error": err,
            })
            print(f"[{outcome.upper():<15}] [{bucket:<20}] {name:<22} {elapsed:>5.1f}s | {status} {err[:60]}", flush=True)
    finally:
        pdir = Path("profiles/shared") / args.account
        if pdir.exists():
            shutil.rmtree(pdir, onexc=lambda fn, p, e: (os.chmod(p, stat.S_IWRITE), fn(p)))

    board = compute_scoreboard(results)
    report = {
        "timestamp": datetime.now(UTC).isoformat(),
        "scoreboard": board,
        "results": results,
    }
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    if args.markdown_output:
        md_path = Path(args.markdown_output)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(render_scoreboard_markdown(report), encoding="utf-8")
        print(f"Wrote Markdown scoreboard -> {md_path}")

    print("\n=== DIVERSITY SCOREBOARD ===")
    print(json.dumps(board, indent=2))
    if args.compare and Path(args.compare).exists():
        prev = json.loads(Path(args.compare).read_text(encoding="utf-8")).get("scoreboard", {})
        delta = round(board["effective_ok_rate"] - float(prev.get("effective_ok_rate", 0.0)), 4)
        print(f"DELTA effective_ok_rate: {prev.get('effective_ok_rate')} -> {board['effective_ok_rate']} ({delta:+.4f})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
