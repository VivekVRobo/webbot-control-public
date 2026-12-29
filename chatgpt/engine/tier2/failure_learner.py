"""
ChatGPT Automation Engine — Tier 2: Historical Failure Learner

Queries the existing SQLite audit tables (events, job_attempts, healing_events,
jobs) to produce structured failure analytics and advisory recommendations.

NO automatic production changes. All recommendations are advisory only.
Output is written to state/runs/failure_learning_report_{timestamp}.json.

Analyzes:
  - Top failure codes (count + share)
  - Failure rate per deity (inferred from job_id patterns)
  - Failure rate per format (requested_aspect_ratio)
  - Effective vs ineffective healing rules
  - Recovery strategy success rates
"""

from __future__ import annotations

import json
import logging
import sqlite3
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

log = logging.getLogger("chatgpt.tier2.learner")

# Category inference helpers
def _infer_category(job_id: str) -> str:
    """Infers category prefix from job_id."""
    clean = (job_id or "").lower()
    for sep in ("/", ":", "__", "_"):
        if sep in clean:
            prefix = clean.split(sep)[0]
            if len(prefix) > 2 and not prefix.isdigit():
                return prefix
    return "general"


# ---------------------------------------------------------------------------
# Report model
# ---------------------------------------------------------------------------

@dataclass
class FailureLearningReport:
    generated_at: str
    total_jobs: int
    completed_jobs: int
    failed_jobs: int
    terminal_failure_rate_pct: float
    top_failure_codes: list[dict]        # [{code, count, share_pct}]
    failure_by_category: dict[str, dict] # category → {total, failed, rate_pct}
    failure_by_format: dict[str, dict]   # ratio → {total, failed, rate_pct}
    effective_healing_rules: list[dict]  # [{rule, applied, succeeded, success_rate}]
    recommendations: list[str]
    failure_by_deity: dict[str, dict] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Learner
# ---------------------------------------------------------------------------

class HistoricalFailureLearner:
    """
    Reads from existing SQLite tables and produces a FailureLearningReport.
    Does not write to any tables — read-only analysis.
    """

    def __init__(self, db_conn, report_dir: Path):
        self.conn = db_conn
        self.report_dir = report_dir

    def analyze(self) -> FailureLearningReport:
        """Run all analysis queries and build the report."""
        total_jobs = self._count("SELECT COUNT(*) FROM jobs")
        completed = self._count("SELECT COUNT(*) FROM jobs WHERE status='COMPLETED'")
        failed = self._count(
            "SELECT COUNT(*) FROM jobs WHERE status='FAILED' OR status='FAILED_NEEDS_REVIEW'"
        )
        terminal_rate = round(failed / total_jobs * 100, 2) if total_jobs > 0 else 0.0

        top_codes = self._top_failure_codes()
        by_category = self._failure_by_category()
        by_format = self._failure_by_format()
        healing_rules = self._healing_rule_effectiveness()
        recommendations = self._generate_recommendations(
            top_codes, by_category, by_format, healing_rules
        )

        return FailureLearningReport(
            generated_at=datetime.now(UTC).isoformat(),
            total_jobs=total_jobs,
            completed_jobs=completed,
            failed_jobs=failed,
            terminal_failure_rate_pct=terminal_rate,
            top_failure_codes=top_codes,
            failure_by_category=by_category,
            failure_by_format=by_format,
            effective_healing_rules=healing_rules,
            recommendations=recommendations,
            failure_by_deity=by_category,
        )

    def save(self, report: FailureLearningReport) -> Path:
        """Write report JSON to report_dir."""
        self.report_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
        path = self.report_dir / f"failure_learning_report_{stamp}.json"
        path.write_text(
            json.dumps(asdict(report), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        log.info("FAILURE_LEARNING_REPORT_SAVED path=%s", path)
        return path

    # ── Private query helpers ───────────────────────────────────────────────

    def _count(self, sql: str) -> int:
        try:
            row = self.conn.execute(sql).fetchone()
            return int(row[0]) if row else 0
        except (sqlite3.Error, TypeError, ValueError):
            return 0

    def _top_failure_codes(self, limit: int = 10) -> list[dict]:
        """Most common last_error_code values among failed jobs."""
        try:
            rows = self.conn.execute(
                """SELECT last_error_code, COUNT(*) cnt
                   FROM jobs
                   WHERE last_error_code IS NOT NULL
                   GROUP BY last_error_code
                   ORDER BY cnt DESC
                   LIMIT ?""",
                (limit,),
            ).fetchall()
            total = sum(r[1] for r in rows) or 1
            return [
                {"code": r[0], "count": r[1], "share_pct": round(r[1] / total * 100, 1)}
                for r in rows
            ]
        except (sqlite3.Error, TypeError, ValueError) as exc:
            log.warning("TOP_FAILURE_CODES_QUERY_FAILED error=%r", exc)
            return []

    def _failure_by_category(self) -> dict[str, dict]:
        """Failure rates broken down by category inferred from job_id."""
        result: dict[str, dict] = {}
        try:
            rows = self.conn.execute("SELECT job_id, status FROM jobs").fetchall()
            counts: dict[str, dict] = {}
            for row in rows:
                job_id = (row[0] or "").lower()
                status = row[1]
                category = _infer_category(job_id)
                if category not in counts:
                    counts[category] = {"total": 0, "failed": 0}
                counts[category]["total"] += 1
                if status in ("FAILED", "FAILED_NEEDS_REVIEW"):
                    counts[category]["failed"] += 1
            for category, c in counts.items():
                rate = round(c["failed"] / c["total"] * 100, 1) if c["total"] > 0 else 0.0
                result[category] = {**c, "failure_rate_pct": rate}
        except (sqlite3.Error, TypeError, ValueError) as exc:
            log.warning("CATEGORY_ANALYSIS_FAILED error=%r", exc)
        return result

    _failure_by_deity = _failure_by_category

    def _failure_by_format(self) -> dict[str, dict]:
        """Failure rates grouped by requested_aspect_ratio."""
        result: dict[str, dict] = {}
        try:
            rows = self.conn.execute(
                "SELECT requested_aspect_ratio, status FROM jobs"
            ).fetchall()
            counts: dict[str, dict] = {}
            for row in rows:
                fmt = row[0] or "unknown"
                status = row[1]
                if fmt not in counts:
                    counts[fmt] = {"total": 0, "failed": 0}
                counts[fmt]["total"] += 1
                if status in ("FAILED", "FAILED_NEEDS_REVIEW"):
                    counts[fmt]["failed"] += 1
            for fmt, c in counts.items():
                rate = round(c["failed"] / c["total"] * 100, 1) if c["total"] > 0 else 0.0
                result[fmt] = {**c, "failure_rate_pct": rate}
        except (sqlite3.Error, TypeError, ValueError) as exc:
            log.warning("FORMAT_ANALYSIS_FAILED error=%r", exc)
        return result

    def _healing_rule_effectiveness(self) -> list[dict]:
        """
        Which healing rules were applied and whether the job eventually completed.
        healing_events.healing_rules → joined to jobs.status.
        """
        try:
            rows = self.conn.execute(
                """SELECT he.healing_rules, j.status
                   FROM healing_events he
                   JOIN jobs j ON he.job_id = j.job_id"""
            ).fetchall()
            rule_stats: dict[str, dict] = {}
            for row in rows:
                try:
                    rules = json.loads(row[0] or "[]")
                except (TypeError, ValueError, json.JSONDecodeError):
                    rules = []
                succeeded = row[1] == "COMPLETED"
                for rule in rules:
                    if rule not in rule_stats:
                        rule_stats[rule] = {"applied": 0, "succeeded": 0}
                    rule_stats[rule]["applied"] += 1
                    if succeeded:
                        rule_stats[rule]["succeeded"] += 1
            results = []
            for rule, s in sorted(rule_stats.items(), key=lambda x: -x[1]["applied"]):
                rate = round(s["succeeded"] / s["applied"] * 100, 1) if s["applied"] > 0 else 0.0
                results.append({
                    "rule": rule,
                    "applied": s["applied"],
                    "succeeded": s["succeeded"],
                    "success_rate_pct": rate,
                })
            return results
        except (sqlite3.Error, TypeError, ValueError) as exc:
            log.warning("HEALING_ANALYSIS_FAILED error=%r", exc)
            return []

    def _generate_recommendations(
        self,
        top_codes: list[dict],
        by_deity: dict[str, dict],
        by_format: dict[str, dict],
        healing_rules: list[dict],
    ) -> list[str]:
        recs: list[str] = []

        # Top failure code
        if top_codes:
            top = top_codes[0]
            recs.append(
                f"Most common failure: '{top['code']}' ({top['share_pct']}% of failures). "
                f"Consider strengthening the corresponding healing rule."
            )

        # Category with highest failure rate
        high_failure_categories = [
            (d, v) for d, v in by_deity.items()
            if v["failure_rate_pct"] > 30 and v["total"] >= 5 and d != "unknown"
        ]
        for category, stats in sorted(high_failure_categories, key=lambda x: -x[1]["failure_rate_pct"])[:3]:
            recs.append(
                f"Category '{category}' has a {stats['failure_rate_pct']}% failure rate "
                f"({stats['failed']}/{stats['total']} jobs). Review prompts for this category."
            )

        # Format with highest failure rate
        high_failure_formats = [
            (f, v) for f, v in by_format.items()
            if v["failure_rate_pct"] > 25 and v["total"] >= 5
        ]
        for fmt, stats in sorted(high_failure_formats, key=lambda x: -x[1]["failure_rate_pct"])[:2]:
            recs.append(
                f"Format '{fmt}' has a {stats['failure_rate_pct']}% failure rate. "
                f"Consider strengthening framing tokens for this aspect ratio."
            )

        # Healing rules with low success rate
        low_success = [r for r in healing_rules if r["success_rate_pct"] < 40 and r["applied"] >= 3]
        for rule in low_success[:2]:
            recs.append(
                f"Healing rule '{rule['rule']}' has a low success rate "
                f"({rule['success_rate_pct']}% over {rule['applied']} applications). "
                f"Consider revising the transformation."
            )

        if not recs:
            recs.append("No critical failure patterns detected. Engine is performing well.")

        return recs
