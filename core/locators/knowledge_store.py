"""SQLite-backed self-healing element knowledge store with route templating and auto-invalidation."""
from __future__ import annotations

import json
import logging
import re
import sqlite3
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from playwright.sync_api import Locator

from core.locators.fingerprint import ElementFingerprint

log = logging.getLogger("core.locators.knowledge_store")

_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.IGNORECASE)
_NUM_RE = re.compile(r"^\d+$")
_HEX_RE = re.compile(r"^[0-9a-f]{16,}$", re.IGNORECASE)


def normalize_route(url: str) -> tuple[str, str]:
    """Converts a concrete URL into (domain, route_template) so learnings generalize across IDs."""
    parsed = urlparse(url or "")
    domain = parsed.netloc.lower()
    segments = []
    for seg in (parsed.path or "/").split("/"):
        if not seg:
            continue
        if _UUID_RE.match(seg):
            segments.append(":uuid")
        elif _NUM_RE.match(seg):
            segments.append(":id")
        elif _HEX_RE.match(seg):
            segments.append(":hash")
        else:
            segments.append(seg.lower())
    route = "/" + "/".join(segments)
    return domain, route


class KnowledgeStore:
    """Atomic WAL SQLite store for verified element bindings, fingerprints, and decay/invalidation."""

    def __init__(self, db_path: str | Path = Path("profiles") / "knowledge.db", invalidate_after_failures: int = 2):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.invalidate_after_failures = invalidate_after_failures
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA busy_timeout=5000")
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.executescript("""
            CREATE TABLE IF NOT EXISTS element_bindings (
                domain TEXT NOT NULL,
                route_template TEXT NOT NULL,
                intent_key TEXT NOT NULL,
                selector TEXT NOT NULL,
                fingerprint_json TEXT,
                role TEXT DEFAULT '',
                accessible_name TEXT DEFAULT '',
                hits INTEGER DEFAULT 0,
                misses INTEGER DEFAULT 0,
                consecutive_failures INTEGER DEFAULT 0,
                disabled INTEGER DEFAULT 0,
                last_verified_at TEXT,
                PRIMARY KEY (domain, route_template, intent_key, selector)
            );
            CREATE INDEX IF NOT EXISTS idx_kb_lookup
                ON element_bindings(domain, route_template, intent_key, disabled);

            CREATE TABLE IF NOT EXISTS task_plans (
                plan_key TEXT PRIMARY KEY,
                domain TEXT NOT NULL,
                route_template TEXT NOT NULL,
                goal_normalized TEXT NOT NULL,
                workflow_path TEXT NOT NULL,
                goal_template TEXT,
                template_regex TEXT,
                slot_names_json TEXT,
                hits INTEGER DEFAULT 0,
                misses INTEGER DEFAULT 0,
                consecutive_failures INTEGER DEFAULT 0,
                disabled INTEGER DEFAULT 0,
                last_verified_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_task_plans_lookup
                ON task_plans(domain, route_template, goal_normalized, disabled);
        """)
        # Idempotent migration for pre-v3 task_plans tables missing template columns
        cols = {r[1] for r in self._conn.execute("PRAGMA table_info(task_plans)").fetchall()}
        for col_name in ("goal_template", "template_regex", "slot_names_json"):
            if col_name not in cols:
                self._conn.execute(f"ALTER TABLE task_plans ADD COLUMN {col_name} TEXT")
        self._conn.commit()

    def record_outcome(
        self,
        url: str,
        intent_key: str,
        selector: str,
        *,
        success: bool,
        locator: Locator | None = None,
        role: str = "",
        accessible_name: str = "",
    ) -> None:
        domain, route = normalize_route(url)
        now = datetime.now(UTC).isoformat()
        fp_json = None
        if success and locator is not None:
            fp = ElementFingerprint.capture(locator)
            if fp:
                fp_json = json.dumps(asdict(fp))

        row = self._conn.execute(
            """SELECT hits, misses, consecutive_failures, fingerprint_json
               FROM element_bindings
               WHERE domain=? AND route_template=? AND intent_key=? AND selector=?""",
            (domain, route, intent_key, selector),
        ).fetchone()

        if row is None:
            hits = 1 if success else 0
            misses = 0 if success else 1
            cf = 0 if success else 1
            disabled = 1 if cf >= self.invalidate_after_failures else 0
            self._conn.execute(
                """INSERT INTO element_bindings
                   (domain, route_template, intent_key, selector, fingerprint_json, role, accessible_name,
                    hits, misses, consecutive_failures, disabled, last_verified_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (domain, route, intent_key, selector, fp_json, role, accessible_name,
                 hits, misses, cf, disabled, now if success else None),
            )
        else:
            hits = int(row["hits"]) + (1 if success else 0)
            misses = int(row["misses"]) + (0 if success else 1)
            cf = 0 if success else int(row["consecutive_failures"]) + 1
            disabled = 1 if cf >= self.invalidate_after_failures else 0
            merged_fp = fp_json if fp_json else row["fingerprint_json"]
            self._conn.execute(
                """UPDATE element_bindings
                   SET fingerprint_json=?, hits=?, misses=?, consecutive_failures=?, disabled=?,
                       last_verified_at=COALESCE(?, last_verified_at)
                   WHERE domain=? AND route_template=? AND intent_key=? AND selector=?""",
                (merged_fp, hits, misses, cf, disabled, now if success else None,
                 domain, route, intent_key, selector),
            )
            if disabled and not success:
                log.info("KB_BINDING_INVALIDATED domain=%s route=%s intent=%s selector=%s", domain, route, intent_key, selector)
        self._conn.commit()

    def best_binding(self, url: str, intent_key: str) -> dict[str, Any] | None:
        domain, route = normalize_route(url)
        row = self._conn.execute(
            """SELECT * FROM element_bindings
               WHERE domain=? AND (route_template=? OR route_template='/')
                 AND intent_key=? AND disabled=0 AND hits>0
               ORDER BY (CASE WHEN route_template=? THEN 1 ELSE 0 END) DESC,
                        (CAST(hits AS REAL) / (hits + misses + 1.0)) DESC,
                        hits DESC
               LIMIT 1""",
            (domain, route, intent_key, route),
        ).fetchone()
        return dict(row) if row else None

    def list_candidate_bindings(self, url: str, intent_key: str, limit: int = 5) -> list[dict[str, Any]]:
        """Returns up to `limit` non-disabled verified bindings so Layer 2 bandits can explore safely."""
        domain, route = normalize_route(url)
        rows = self._conn.execute(
            """SELECT * FROM element_bindings
               WHERE domain=? AND (route_template=? OR route_template='/')
                 AND intent_key=? AND disabled=0 AND hits>0
               ORDER BY (CASE WHEN route_template=? THEN 1 ELSE 0 END) DESC,
                        (CAST(hits AS REAL) / (hits + misses + 1.0)) DESC,
                        hits DESC
               LIMIT ?""",
            (domain, route, intent_key, route, int(limit)),
        ).fetchall()
        return [dict(r) for r in rows]

    def best_fingerprint(self, url: str, intent_key: str) -> dict[str, Any] | None:
        domain, route = normalize_route(url)
        row = self._conn.execute(
            """SELECT fingerprint_json FROM element_bindings
               WHERE domain=? AND (route_template=? OR route_template='/')
                 AND intent_key=? AND fingerprint_json IS NOT NULL
               ORDER BY hits DESC LIMIT 1""",
            (domain, route, intent_key),
        ).fetchone()
        if row and row["fingerprint_json"]:
            try:
                return json.loads(row["fingerprint_json"])
            except (TypeError, ValueError, json.JSONDecodeError):
                return None
        return None

    def import_legacy_json(self, json_path: str | Path) -> int:
        """One-time safe import of legacy profiles/locators_cache.json entries."""
        p = Path(json_path)
        if not p.exists():
            return 0
        data = json.loads(p.read_text(encoding="utf-8"))
        stats = data.get("stats", {})
        fps = data.get("fingerprints", {})
        imported = 0
        for key, sel_map in stats.items():
            if not isinstance(sel_map, dict):
                continue
            fp_json = json.dumps(fps[key]) if key in fps else None
            domain = "legacy"
            for sel, count in sel_map.items():
                self._conn.execute(
                    """INSERT OR IGNORE INTO element_bindings
                       (domain, route_template, intent_key, selector, fingerprint_json, hits, misses, consecutive_failures, disabled, last_verified_at)
                       VALUES (?, '/', ?, ?, ?, ?, 0, 0, 0, ?)""",
                    (domain, key, sel, fp_json, int(count), datetime.now(UTC).isoformat()),
                )
                imported += 1
        self._conn.commit()
        return imported

    def list_bindings(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM element_bindings ORDER BY hits DESC, last_verified_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]

    # ── Task-Plan Cache ────────────────────────────────────────────────

    def save_task_plan(
        self,
        plan_key: str,
        url: str,
        goal_normalized: str,
        workflow_path: str | Path,
        *,
        goal_template: str | None = None,
        template_regex: str | None = None,
        slot_names: list[str] | None = None,
    ) -> str:
        domain, route = normalize_route(url)
        now = datetime.now(UTC).isoformat()
        slots_json = json.dumps(slot_names) if slot_names else None
        self._conn.execute(
            """INSERT INTO task_plans
               (plan_key, domain, route_template, goal_normalized, workflow_path,
                goal_template, template_regex, slot_names_json,
                hits, misses, consecutive_failures, disabled, last_verified_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 0, 0, ?)
               ON CONFLICT(plan_key) DO UPDATE SET
                   workflow_path=excluded.workflow_path,
                   goal_template=COALESCE(excluded.goal_template, task_plans.goal_template),
                   template_regex=COALESCE(excluded.template_regex, task_plans.template_regex),
                   slot_names_json=COALESCE(excluded.slot_names_json, task_plans.slot_names_json),
                   consecutive_failures=0,
                   disabled=0,
                   last_verified_at=excluded.last_verified_at""",
            (plan_key, domain, route, goal_normalized, str(workflow_path), goal_template, template_regex, slots_json, now),
        )
        self._conn.commit()
        return plan_key

    def find_matching_task_plans(self, url: str, limit: int = 30) -> list[dict[str, Any]]:
        domain, route = normalize_route(url)
        rows = self._conn.execute(
            """SELECT * FROM task_plans
               WHERE domain=? AND (route_template=? OR route_template='/')
                 AND disabled=0 AND template_regex IS NOT NULL AND slot_names_json IS NOT NULL
               ORDER BY (CASE WHEN route_template=? THEN 1 ELSE 0 END) DESC, hits DESC
               LIMIT ?""",
            (domain, route, route, limit),
        ).fetchall()
        return [dict(r) for r in rows]

    def best_task_plan(self, plan_key: str) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT * FROM task_plans WHERE plan_key=? AND disabled=0 LIMIT 1",
            (plan_key,),
        ).fetchone()
        return dict(row) if row else None

    def get_task_plan(self, plan_key: str) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT * FROM task_plans WHERE plan_key=? LIMIT 1",
            (plan_key,),
        ).fetchone()
        return dict(row) if row else None

    def record_plan_outcome(self, plan_key: str, *, success: bool) -> None:
        row = self._conn.execute(
            "SELECT hits, misses, consecutive_failures FROM task_plans WHERE plan_key=?",
            (plan_key,),
        ).fetchone()
        if row is None:
            return
        if success:
            now = datetime.now(UTC).isoformat()
            self._conn.execute(
                """UPDATE task_plans
                   SET hits=?, consecutive_failures=0, disabled=0, last_verified_at=?
                   WHERE plan_key=?""",
                (int(row["hits"]) + 1, now, plan_key),
            )
        else:
            cf = int(row["consecutive_failures"]) + 1
            disabled = 1 if cf >= self.invalidate_after_failures else 0
            self._conn.execute(
                """UPDATE task_plans
                   SET misses=?, consecutive_failures=?, disabled=?
                   WHERE plan_key=?""",
                (int(row["misses"]) + 1, cf, disabled, plan_key),
            )
            if disabled:
                log.info("TASK_PLAN_INVALIDATED plan_key=%s failures=%d", plan_key, cf)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()
