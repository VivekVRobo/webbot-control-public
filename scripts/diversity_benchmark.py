"""25-site Live Diversity Benchmark Scoreboard for tracking universal engine health quantitatively over time.

Usage:
    python scripts/diversity_benchmark.py
    python scripts/diversity_benchmark.py --limit 10 --compare data/canary_diversity_report.json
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
    # Knowledge & Docs Search
    ("wikipedia_search", "knowledge_search", "https://en.wikipedia.org/wiki/Main_Page", "search for Ada Lovelace; then extract text", False),
    ("wiktionary_search", "knowledge_search", "https://en.wiktionary.org/wiki/Wiktionary:Main_Page", "search robot", False),
    ("arxiv_search", "knowledge_search", "https://arxiv.org/search/", "search quantum computing", False),
    ("mdn_fetch_docs", "knowledge_search", "https://developer.mozilla.org/en-US/docs/Web/API/Fetch_API", "extract text", False),
    ("python_docs", "knowledge_search", "https://docs.python.org/3/", "extract links", False),
    # E-commerce & Hydration Shells
    ("amazon_search_scrape", "ecommerce_spa", "https://www.amazon.com/", "search for wireless mouse; then extract text", False),
    ("books_toscrape", "ecommerce_spa", "https://books.toscrape.com/", "extract links", False),
    # Forums, Pagination & JS Rendering
    ("hn_links", "forums_pagination", "https://news.ycombinator.com/", "extract links", False),
    ("hn_paginate", "forums_pagination", "https://news.ycombinator.com/", "paginate", False),
    ("quotes_paginate", "forums_pagination", "https://quotes.toscrape.com/", "paginate", False),
    ("quotes_js", "forums_pagination", "https://quotes.toscrape.com/js/", "extract text", False),
    ("quotes_scroll", "forums_pagination", "https://quotes.toscrape.com/scroll", "scroll down; then extract text", False),
    ("lobsters_links", "forums_pagination", "https://lobste.rs/", "extract links", False),
    # Developer Ecosystems & SPAs
    ("pypi_search", "dev_ecosystems", "https://pypi.org/", "search playwright", False),
    ("python_org_search", "dev_ecosystems", "https://www.python.org/", "search asyncio", False),
    ("github_explore", "dev_ecosystems", "https://github.com/explore", "extract links", False),
    ("huggingface_models", "dev_ecosystems", "https://huggingface.co/models", "extract links", False),
    ("nodejs_org", "dev_ecosystems", "https://nodejs.org/en", "extract links", False),
    ("rust_lang", "dev_ecosystems", "https://www.rust-lang.org/", "extract links", False),
    ("react_dev", "dev_ecosystems", "https://react.dev/", "extract links", False),
    ("vuejs_org", "dev_ecosystems", "https://vuejs.org/", "extract links", False),
    # Tables, Dynamic Loading & Forms Sandboxes
    ("heroku_tables", "sandbox_ui", "https://the-internet.herokuapp.com/tables", "extract table", False),
    ("heroku_dynamic_load", "sandbox_ui", "https://the-internet.herokuapp.com/dynamic_loading/2", "click Start; then extract text", False),
    ("heroku_checkboxes", "sandbox_ui", "https://the-internet.herokuapp.com/checkboxes", "extract text", False),
    # Expected Anti-Bot / Cloudflare Pause Check
    ("stackoverflow_cf", "expected_challenge", "https://stackoverflow.com/questions", "extract links", True),
]


def compute_scoreboard(results: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(results)
    if total == 0:
        return {"total": 0, "passed": 0, "paused_expected": 0, "failed": 0, "pass_rate": 0.0, "effective_ok_rate": 0.0, "buckets": {}, "error_buckets": {}}
    passed = sum(1 for r in results if r["outcome"] == "passed")
    paused_exp = sum(1 for r in results if r["outcome"] == "paused_expected")
    failed = sum(1 for r in results if r["outcome"] == "failed")
    durations = sorted(float(r.get("elapsed_s", 0.0)) for r in results)
    median_s = durations[total // 2] if total % 2 else round((durations[total // 2 - 1] + durations[total // 2]) / 2.0, 2)

    by_bucket: dict[str, dict[str, int]] = defaultdict(lambda: {"passed": 0, "paused_expected": 0, "failed": 0, "total": 0})
    err_counts: Counter[str] = Counter()
    for r in results:
        b = by_bucket[r["bucket"]]
        b["total"] += 1
        b[r["outcome"]] += 1
        if r["outcome"] == "failed":
            err_counts[str(r.get("status") or "unknown")] += 1

    return {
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


def main() -> int:
    parser = argparse.ArgumentParser(description="Run 25-site live diversity benchmark scoreboard")
    parser.add_argument("--limit", type=int, default=0, help="Limit number of sites (0=all 25)")
    parser.add_argument("--account", default="diversity_tmp", help="Isolated account name")
    parser.add_argument("--timeout", type=int, default=65, help="Per-site subprocess timeout seconds")
    parser.add_argument("--output", default="data/canary_diversity_report.json", help="Scoreboard JSON path")
    parser.add_argument("--compare", default="", help="Optional previous scoreboard JSON to print delta")
    args = parser.parse_args()

    sites = DIVERSITY_SUITE[: args.limit] if args.limit and args.limit > 0 else DIVERSITY_SUITE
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
            print(f"[{outcome.upper():<15}] [{bucket:<18}] {name:<22} {elapsed:>5.1f}s | {status} {err[:60]}", flush=True)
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

    print("\n=== DIVERSITY SCOREBOARD ===")
    print(json.dumps(board, indent=2))
    if args.compare and Path(args.compare).exists():
        prev = json.loads(Path(args.compare).read_text(encoding="utf-8")).get("scoreboard", {})
        delta = round(board["effective_ok_rate"] - float(prev.get("effective_ok_rate", 0.0)), 4)
        print(f"DELTA effective_ok_rate: {prev.get('effective_ok_rate')} -> {board['effective_ok_rate']} ({delta:+.4f})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
