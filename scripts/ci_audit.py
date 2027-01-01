"""Show dependency findings in Actions, and fail if the audit itself cannot run."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path


def main() -> int:
    scan = subprocess.run(
        ["pip-audit", "--skip-editable", "--format", "json"],
        stdout=subprocess.PIPE, text=True, check=False,
    )
    if scan.returncode not in (0, 1):
        return scan.returncode
    try:
        packages = json.loads(scan.stdout)["dependencies"]
        checked = [p for p in packages if "skip_reason" not in p]
        findings = [f"{p['name']} {p['version']} · {v['id']} · "
                    + (", ".join(v["fix_versions"]) or "No fix listed by scanner")
                    for p in checked for v in p["vulns"]]
    except (ValueError, KeyError, TypeError):
        print("::error::Missing or invalid pip-audit report.")
        return 1
    if not checked or bool(scan.returncode) != bool(findings):
        print("::error::Incomplete audit or inconsistent scan status.")
        return 1

    print(f"Dependency audit checked {len(checked)} packages and found {len(findings)} advisories.")
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as out:
        out.write(f"## Dependency audit\n\n{len(checked)} packages checked, {len(findings)} advisories.\n\n")
        for finding in findings:
            out.write(f"- {finding}\n")
            print(finding)
    if findings:
        print(f"::warning::Dependency audit found {len(findings)} advisories. Review the job summary.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
