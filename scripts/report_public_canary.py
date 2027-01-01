"""Summarize a public canary and keep one bot-owned issue for selector drift."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
from pathlib import Path

TITLE = "Canary Drift Alert (Live Public Adapters)"
MARKER = "<!-- webbot:public-selector-drift -->"


def summary(report: dict) -> str:
    lines = [
        f"## Public adapter checks ({report['total']})",
        f"Results: `{report['summary']}`",
        "",
        "| App | Status | Latency (ms) |",
        "| :--- | :--- | ---: |",
    ]
    for row in report["results"]:
        lines.append(f"| `{row['app_id']}` | {row['status']} | {row['latency_ms']} |")
    return "\n".join(lines) + "\n"


def update_drift_issue(report: dict) -> None:
    # Never post URLs, page text, account details or exception messages.
    ids = sorted({r["app_id"] for r in report["results"] if r["status"] == "selector_drift"})
    if not ids:
        return
    body = "\n".join([MARKER, "Selectors need review for these public adapters.", "",
                      *(f"- `{app_id}`" for app_id in ids), "",
                      "See the latest public-canary-report artifact for details."])
    issues = json.loads(subprocess.check_output(
        ["gh", "issue", "list", "--state", "open", "--search", f'in:title "{TITLE}"',
         "--json", "number,title,author,body"], text=True,
    ))
    for issue in issues:
        if issue["title"] != TITLE:
            continue
        previous = (issue.get("body") or "").strip()
        if previous == body:
            return
        # Do not overwrite a manually opened issue or an unrelated bot's text.
        if (issue.get("author") or {}).get("login") not in {"github-actions[bot]", "app/github-actions"}:
            continue
        if previous.startswith((MARKER, "Automated weekly public canary detected **selector drift**:")):
            subprocess.run(["gh", "issue", "edit", str(issue["number"]), "--body", body], check=True)
            return
    subprocess.run(["gh", "issue", "create", "--title", TITLE, "--body", body], check=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--summary", action="store_true")
    mode.add_argument("--alert", action="store_true")
    args = parser.parse_args()
    report = json.loads(Path("data/public_canary.json").read_text(encoding="utf-8"))
    if args.summary:
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as stream:
            stream.write(summary(report))
    else:
        update_drift_issue(report)


if __name__ == "__main__":
    main()
