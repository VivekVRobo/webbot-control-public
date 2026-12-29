"""WAL SQLite store for Layer 1 episodes/transitions/human feedback, Layer 2 bandit arms, and Layer 3 strategy versions."""
from __future__ import annotations

import json
import logging
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from core.security.redactor import redact_data

log = logging.getLogger("core.learning.trajectory_store")

DEFAULT_LEARNING_DB = Path("data") / "learning.db"


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _safe_json(obj: Any) -> str:
    return json.dumps(redact_data(obj), ensure_ascii=False)


class TrajectoryStore:
    """Thread-safe WAL SQLite store backing continuous self-improvement with strict secret redaction."""

    def __init__(self, db_path: str | Path = DEFAULT_LEARNING_DB):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA busy_timeout=5000")
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.executescript("""
            CREATE TABLE IF NOT EXISTS episodes (
                episode_id TEXT PRIMARY KEY,
                mission_id TEXT DEFAULT '',
                domain TEXT NOT NULL,
                route_template TEXT DEFAULT '/',
                goal TEXT NOT NULL,
                surface TEXT DEFAULT 'web',
                status TEXT DEFAULT 'running',
                total_reward REAL DEFAULT 0.0,
                ai_calls INTEGER DEFAULT 0,
                safety_blocks INTEGER DEFAULT 0,
                policy_version TEXT DEFAULT 'v1',
                started_at TEXT NOT NULL,
                ended_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_ep_domain ON episodes(domain, route_template, started_at);

            CREATE TABLE IF NOT EXISTS transitions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                episode_id TEXT NOT NULL,
                step_idx INTEGER NOT NULL,
                context_key TEXT NOT NULL,
                state_sig TEXT DEFAULT '',
                action_kind TEXT DEFAULT '',
                intent TEXT DEFAULT '',
                decision_slot TEXT DEFAULT '',
                arm_id TEXT DEFAULT '',
                reward REAL DEFAULT 0.0,
                reward_breakdown_json TEXT DEFAULT '{}',
                next_state_sig TEXT DEFAULT '',
                verified INTEGER DEFAULT 0,
                error_code TEXT DEFAULT '',
                error TEXT DEFAULT '',
                done INTEGER DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_tr_ep ON transitions(episode_id, step_idx);
            CREATE INDEX IF NOT EXISTS idx_tr_ctx ON transitions(context_key, decision_slot, verified);

            CREATE TABLE IF NOT EXISTS human_feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                episode_id TEXT DEFAULT '',
                mission_id TEXT DEFAULT '',
                transition_id INTEGER,
                signal TEXT NOT NULL,
                note TEXT DEFAULT '',
                source TEXT DEFAULT 'cli',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS bandit_arms (
                context_key TEXT NOT NULL,
                decision_slot TEXT NOT NULL,
                arm_id TEXT NOT NULL,
                alpha REAL DEFAULT 1.0,
                beta REAL DEFAULT 1.0,
                pulls INTEGER DEFAULT 0,
                reward_sum REAL DEFAULT 0.0,
                reward_sq_sum REAL DEFAULT 0.0,
                disabled INTEGER DEFAULT 0,
                last_updated_at TEXT NOT NULL,
                PRIMARY KEY (context_key, decision_slot, arm_id)
            );

            CREATE TABLE IF NOT EXISTS strategy_versions (
                version_id TEXT PRIMARY KEY,
                parent_version_id TEXT DEFAULT '',
                policy_json TEXT NOT NULL,
                eval_score REAL DEFAULT 0.0,
                eval_summary_json TEXT DEFAULT '{}',
                status TEXT NOT NULL,
                reason TEXT DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS repair_clusters (
                cluster_id TEXT PRIMARY KEY,
                classification TEXT NOT NULL,
                error_code TEXT DEFAULT '',
                action_kind TEXT DEFAULT '',
                signature TEXT NOT NULL,
                sample_urls_json TEXT DEFAULT '[]',
                occurrences INTEGER DEFAULT 0,
                distinct_domains INTEGER DEFAULT 0,
                evidence_json TEXT DEFAULT '{}',
                status TEXT DEFAULT 'open',
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS repair_patches (
                patch_id TEXT PRIMARY KEY,
                cluster_id TEXT NOT NULL,
                branch_name TEXT DEFAULT '',
                summary TEXT NOT NULL,
                target_files_json TEXT DEFAULT '[]',
                diff_text TEXT NOT NULL,
                test_file TEXT DEFAULT '',
                test_code TEXT DEFAULT '',
                verification_json TEXT DEFAULT '{}',
                status TEXT NOT NULL,
                reason TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
        """)
        # Seed immutable baseline v1 if empty
        existing = self._conn.execute("SELECT version_id FROM strategy_versions LIMIT 1").fetchone()
        if existing is None:
            baseline = {
                "wait_profile": "normal_600ms",
                "planner_choice": "claude",
                "resolution_order": "dom_first",
                "overrides": {},
                "disabled_arms": [],
            }
            self._conn.execute(
                """INSERT INTO strategy_versions
                   (version_id, parent_version_id, policy_json, eval_score, eval_summary_json, status, reason, created_at)
                   VALUES ('v1', '', ?, 0.0, '{}', 'active', 'initial baseline policy', ?)""",
                (json.dumps(baseline), _now()),
            )
        self._conn.commit()

    # ── Episodes & Transitions ─────────────────────────────────────────

    def start_episode(
        self,
        *,
        domain: str,
        goal: str,
        route_template: str = "/",
        surface: str = "web",
        mission_id: str = "",
        policy_version: str = "",
        episode_id: str | None = None,
    ) -> str:
        eid = episode_id or f"ep_{uuid.uuid4().hex[:12]}"
        pv = policy_version or self.get_active_policy()[0]
        safe_goal = str(redact_data({"goal": goal}).get("goal", ""))
        self._conn.execute(
            """INSERT OR REPLACE INTO episodes
               (episode_id, mission_id, domain, route_template, goal, surface, status, total_reward, ai_calls, safety_blocks, policy_version, started_at)
               VALUES (?, ?, ?, ?, ?, ?, 'running', 0.0, 0, 0, ?, ?)""",
            (eid, mission_id, domain.lower(), route_template or "/", safe_goal[:500], surface, pv, _now()),
        )
        self._conn.commit()
        return eid

    def record_transition(
        self,
        *,
        episode_id: str,
        step_idx: int,
        context_key: str,
        action_kind: str,
        reward: float,
        reward_breakdown: dict[str, float] | None = None,
        state_sig: str = "",
        next_state_sig: str = "",
        intent: str = "",
        decision_slot: str = "",
        arm_id: str = "",
        verified: bool = False,
        error_code: str = "",
        error: str = "",
        done: bool = False,
    ) -> int:
        safe_intent = str(redact_data({"v": intent}).get("v", ""))[:400]
        safe_err = str(redact_data({"v": error}).get("v", ""))[:400]
        safe_state = str(redact_data({"v": state_sig}).get("v", ""))[:600]
        safe_next = str(redact_data({"v": next_state_sig}).get("v", ""))[:600]
        cur = self._conn.execute(
            """INSERT INTO transitions
               (episode_id, step_idx, context_key, state_sig, action_kind, intent, decision_slot, arm_id,
                reward, reward_breakdown_json, next_state_sig, verified, error_code, error, done, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                episode_id, int(step_idx), context_key, safe_state, action_kind, safe_intent,
                decision_slot, arm_id, float(reward), _safe_json(reward_breakdown or {}),
                safe_next, 1 if verified else 0, error_code, safe_err, 1 if done else 0, _now(),
            ),
        )
        self._conn.execute(
            "UPDATE episodes SET total_reward = total_reward + ? WHERE episode_id = ?",
            (float(reward), episode_id),
        )
        self._conn.commit()
        return int(cur.lastrowid or 0)

    def finish_episode(
        self,
        episode_id: str,
        *,
        status: str,
        ai_calls: int = 0,
        safety_blocks: int = 0,
    ) -> None:
        self._conn.execute(
            """UPDATE episodes
               SET status=?, ai_calls=?, safety_blocks=?, ended_at=?
               WHERE episode_id=?""",
            (status, int(ai_calls), int(safety_blocks), _now(), episode_id),
        )
        self._conn.commit()

    def record_human_feedback(
        self,
        *,
        signal: str,
        episode_id: str = "",
        mission_id: str = "",
        transition_id: int | None = None,
        note: str = "",
        source: str = "cli",
    ) -> int:
        clean_sig = signal.strip().lower()
        if clean_sig not in ("approve", "abort", "reject", "correct"):
            raise ValueError(f"Unsupported human feedback signal: {signal!r}")
        safe_note = str(redact_data({"v": note}).get("v", ""))[:400]
        cur = self._conn.execute(
            """INSERT INTO human_feedback
               (episode_id, mission_id, transition_id, signal, note, source, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (episode_id, mission_id, transition_id, clean_sig, safe_note, source, _now()),
        )
        # Apply human override onto episode, latest matching transition, AND linked bandit arm
        target_eps: list[str] = []
        if episode_id:
            target_eps = [episode_id]
        elif mission_id:
            target_eps = [
                str(r["episode_id"])
                for r in self._conn.execute("SELECT episode_id FROM episodes WHERE mission_id=?", (mission_id,)).fetchall()
            ]
        for eid in target_eps:
            if clean_sig in ("abort", "reject"):
                self._conn.execute(
                    "UPDATE episodes SET total_reward = MAX(-2.0, MIN(-1.0, total_reward - 1.0)) WHERE episode_id = ?",
                    (eid,),
                )
            elif clean_sig == "approve":
                self._conn.execute(
                    "UPDATE episodes SET total_reward = MAX(-2.0, MIN(2.0, total_reward + 1.0)) WHERE episode_id = ?",
                    (eid,),
                )
            tr_row = None
            if transition_id is not None:
                tr_row = self._conn.execute("SELECT * FROM transitions WHERE id=?", (int(transition_id),)).fetchone()
            else:
                tr_row = self._conn.execute(
                    "SELECT * FROM transitions WHERE episode_id=? ORDER BY id DESC LIMIT 1",
                    (eid,),
                ).fetchone()
            if tr_row is not None:
                if clean_sig in ("abort", "reject"):
                    new_r = max(-2.0, min(-1.0, float(tr_row["reward"]) - 1.0))
                    r01 = 0.0
                elif clean_sig == "approve":
                    new_r = max(-2.0, min(2.0, float(tr_row["reward"]) + 1.0))
                    r01 = 1.0
                else:
                    continue
                self._conn.execute("UPDATE transitions SET reward=? WHERE id=?", (round(new_r, 4), int(tr_row["id"])))
                if tr_row["decision_slot"] and tr_row["arm_id"]:
                    arm = self.get_bandit_arm(str(tr_row["context_key"]), str(tr_row["decision_slot"]), str(tr_row["arm_id"]))
                    self.save_bandit_arm(
                        context_key=str(tr_row["context_key"]),
                        decision_slot=str(tr_row["decision_slot"]),
                        arm_id=str(tr_row["arm_id"]),
                        alpha=float(arm["alpha"]) + r01,
                        beta=float(arm["beta"]) + (1.0 - r01),
                        pulls=int(arm["pulls"]) + 1,
                        reward_sum=float(arm["reward_sum"]) + r01,
                        reward_sq_sum=float(arm["reward_sq_sum"]) + r01 * r01,
                        disabled=int(arm.get("disabled", 0)),
                    )
        self._conn.commit()
        return int(cur.lastrowid or 0)

    # ── Bandit Arms ────────────────────────────────────────────────────

    def get_bandit_arm(self, context_key: str, decision_slot: str, arm_id: str) -> dict[str, Any]:
        row = self._conn.execute(
            "SELECT * FROM bandit_arms WHERE context_key=? AND decision_slot=? AND arm_id=?",
            (context_key, decision_slot, arm_id),
        ).fetchone()
        if row:
            return dict(row)
        return {
            "context_key": context_key,
            "decision_slot": decision_slot,
            "arm_id": arm_id,
            "alpha": 1.0,
            "beta": 1.0,
            "pulls": 0,
            "reward_sum": 0.0,
            "reward_sq_sum": 0.0,
            "disabled": 0,
        }

    def save_bandit_arm(
        self,
        *,
        context_key: str,
        decision_slot: str,
        arm_id: str,
        alpha: float,
        beta: float,
        pulls: int,
        reward_sum: float,
        reward_sq_sum: float,
        disabled: int = 0,
    ) -> None:
        self._conn.execute(
            """INSERT INTO bandit_arms
               (context_key, decision_slot, arm_id, alpha, beta, pulls, reward_sum, reward_sq_sum, disabled, last_updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(context_key, decision_slot, arm_id) DO UPDATE SET
                   alpha=excluded.alpha,
                   beta=excluded.beta,
                   pulls=excluded.pulls,
                   reward_sum=excluded.reward_sum,
                   reward_sq_sum=excluded.reward_sq_sum,
                   disabled=excluded.disabled,
                   last_updated_at=excluded.last_updated_at""",
            (context_key, decision_slot, arm_id, float(alpha), float(beta), int(pulls), float(reward_sum), float(reward_sq_sum), int(disabled), _now()),
        )
        self._conn.commit()

    def disable_bandit_arm(self, context_key: str, decision_slot: str, arm_id: str, disabled: bool = True) -> None:
        arm = self.get_bandit_arm(context_key, decision_slot, arm_id)
        self.save_bandit_arm(
            context_key=context_key,
            decision_slot=decision_slot,
            arm_id=arm_id,
            alpha=arm["alpha"],
            beta=arm["beta"],
            pulls=arm["pulls"],
            reward_sum=arm["reward_sum"],
            reward_sq_sum=arm["reward_sq_sum"],
            disabled=1 if disabled else 0,
        )

    # ── Strategy Versions ──────────────────────────────────────────────

    def get_active_policy(self) -> tuple[str, dict[str, Any]]:
        row = self._conn.execute(
            "SELECT version_id, policy_json FROM strategy_versions WHERE status='active' ORDER BY created_at DESC LIMIT 1"
        ).fetchone()
        if row:
            return str(row["version_id"]), json.loads(row["policy_json"])
        return "v1", {"wait_profile": "normal_600ms", "planner_choice": "claude", "resolution_order": "dom_first", "overrides": {}, "disabled_arms": []}

    def record_strategy_version(
        self,
        *,
        version_id: str,
        parent_version_id: str,
        policy: dict[str, Any],
        eval_score: float,
        eval_summary: dict[str, Any],
        status: str,
        reason: str = "",
    ) -> None:
        if status == "active":
            self._conn.execute("UPDATE strategy_versions SET status='superseded' WHERE status='active'")
        self._conn.execute(
            """INSERT OR REPLACE INTO strategy_versions
               (version_id, parent_version_id, policy_json, eval_score, eval_summary_json, status, reason, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (version_id, parent_version_id, json.dumps(policy, sort_keys=True), float(eval_score), _safe_json(eval_summary), status, reason[:400], _now()),
        )
        self._conn.commit()

    def rollback_to(self, version_id: str) -> dict[str, Any]:
        row = self._conn.execute(
            "SELECT version_id, policy_json FROM strategy_versions WHERE version_id=?",
            (version_id,),
        ).fetchone()
        if row is None:
            raise KeyError(f"Strategy version not found: {version_id}")
        self._conn.execute("UPDATE strategy_versions SET status='rolled_back' WHERE status='active'")
        self._conn.execute("UPDATE strategy_versions SET status='active' WHERE version_id=?", (version_id,))
        self._conn.commit()
        return {"version_id": str(row["version_id"]), "policy": json.loads(row["policy_json"])}

    # ── Inspection / Stats ─────────────────────────────────────────────

    def list_recent_transitions(self, limit: int = 500) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM transitions ORDER BY id DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
        return [dict(r) for r in rows]

    def list_human_feedback(self, limit: int = 200) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM human_feedback ORDER BY id DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
        return [dict(r) for r in rows]

    def window_stats(self, version_id: str, *, last_n: int = 10) -> dict[str, Any]:
        """Returns rolling live health metrics for a promoted strategy version."""
        rows = self._conn.execute(
            "SELECT status, total_reward, safety_blocks FROM episodes WHERE policy_version=? ORDER BY started_at DESC LIMIT ?",
            (version_id, int(last_n)),
        ).fetchall()
        cnt = len(rows)
        if cnt == 0:
            return {"version_id": version_id, "episodes": 0, "win_rate": 0.0, "mean_reward": 0.0, "safety_blocks": 0, "human_aborts": 0}
        ok = sum(1 for r in rows if str(r["status"]) == "completed")
        mean_r = sum(float(r["total_reward"] or 0.0) for r in rows) / cnt
        s_blocks = sum(int(r["safety_blocks"] or 0) for r in rows)
        aborts = int(self._conn.execute(
            """SELECT COUNT(*) FROM human_feedback hf
               JOIN episodes e ON e.episode_id = hf.episode_id
               WHERE e.policy_version=? AND hf.signal IN ('abort', 'reject')""",
            (version_id,),
        ).fetchone()[0])
        return {
            "version_id": version_id,
            "episodes": cnt,
            "win_rate": round(ok / cnt, 4),
            "mean_reward": round(mean_r, 4),
            "safety_blocks": s_blocks,
            "human_aborts": aborts,
        }

    def prune_old_transitions(self, *, max_rows: int = 50000) -> int:
        cnt = int(self._conn.execute("SELECT COUNT(*) FROM transitions").fetchone()[0])
        excess = cnt - int(max_rows)
        if excess <= 0:
            return 0
        self._conn.execute(
            "DELETE FROM transitions WHERE id IN (SELECT id FROM transitions ORDER BY id ASC LIMIT ?)",
            (excess,),
        )
        self._conn.commit()
        return excess

    # ── Repair Clusters & Patches (Loop 2) ─────────────────────────────

    def upsert_repair_cluster(self, cluster: dict[str, Any]) -> None:
        self._conn.execute(
            """INSERT INTO repair_clusters
               (cluster_id, classification, error_code, action_kind, signature, sample_urls_json,
                occurrences, distinct_domains, evidence_json, status, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(cluster_id) DO UPDATE SET
                   classification=excluded.classification,
                   occurrences=excluded.occurrences,
                   distinct_domains=excluded.distinct_domains,
                   sample_urls_json=excluded.sample_urls_json,
                   evidence_json=excluded.evidence_json,
                   updated_at=excluded.updated_at""",
            (
                str(cluster["cluster_id"]),
                str(cluster["classification"]),
                str(cluster.get("error_code", "")),
                str(cluster.get("action_kind", "")),
                str(cluster.get("signature", ""))[:400],
                _safe_json(cluster.get("sample_urls", [])[:10]),
                int(cluster.get("occurrences", 1)),
                int(cluster.get("distinct_domains", 1)),
                _safe_json(cluster.get("evidence", {})),
                str(cluster.get("status", "open")),
                _now(),
            ),
        )
        self._conn.commit()

    def list_repair_clusters(self, *, classification: str = "", limit: int = 100) -> list[dict[str, Any]]:
        if classification:
            rows = self._conn.execute(
                "SELECT * FROM repair_clusters WHERE classification=? ORDER BY occurrences DESC, updated_at DESC LIMIT ?",
                (classification, int(limit)),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM repair_clusters ORDER BY occurrences DESC, updated_at DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["sample_urls"] = json.loads(d.pop("sample_urls_json", "[]") or "[]")
            d["evidence"] = json.loads(d.pop("evidence_json", "{}") or "{}")
            out.append(d)
        return out

    def save_repair_patch(self, patch: dict[str, Any]) -> None:
        now = _now()
        self._conn.execute(
            """INSERT OR REPLACE INTO repair_patches
               (patch_id, cluster_id, branch_name, summary, target_files_json, diff_text,
                test_file, test_code, verification_json, status, reason, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, COALESCE((SELECT created_at FROM repair_patches WHERE patch_id=?), ?), ?)""",
            (
                str(patch["patch_id"]),
                str(patch["cluster_id"]),
                str(patch.get("branch_name", "")),
                str(redact_data({"v": patch.get("summary", "")}).get("v", ""))[:400],
                json.dumps(patch.get("target_files", [])),
                str(redact_data({"v": patch.get("diff_text", "")}).get("v", "")),
                str(patch.get("test_file", "")),
                str(patch.get("test_code", "")),
                _safe_json(patch.get("verification", {})),
                str(patch.get("status", "proposed")),
                str(patch.get("reason", ""))[:400],
                str(patch["patch_id"]),
                now,
                now,
            ),
        )
        self._conn.commit()

    def get_repair_patch(self, patch_id: str) -> dict[str, Any] | None:
        row = self._conn.execute("SELECT * FROM repair_patches WHERE patch_id=?", (patch_id,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["target_files"] = json.loads(d.pop("target_files_json", "[]") or "[]")
        d["verification"] = json.loads(d.pop("verification_json", "{}") or "{}")
        return d

    def list_repair_patches(self, *, status: str = "", limit: int = 50) -> list[dict[str, Any]]:
        if status:
            rows = self._conn.execute(
                "SELECT * FROM repair_patches WHERE status=? ORDER BY updated_at DESC LIMIT ?",
                (status, int(limit)),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM repair_patches ORDER BY updated_at DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["target_files"] = json.loads(d.pop("target_files_json", "[]") or "[]")
            d["verification"] = json.loads(d.pop("verification_json", "{}") or "{}")
            out.append(d)
        return out

    def update_repair_patch_status(self, patch_id: str, status: str, *, reason: str = "", verification: dict[str, Any] | None = None) -> None:
        if verification is not None:
            self._conn.execute(
                "UPDATE repair_patches SET status=?, reason=?, verification_json=?, updated_at=? WHERE patch_id=?",
                (status, reason[:400], _safe_json(verification), _now(), patch_id),
            )
        else:
            self._conn.execute(
                "UPDATE repair_patches SET status=?, reason=?, updated_at=? WHERE patch_id=?",
                (status, reason[:400], _now(), patch_id),
            )
        self._conn.commit()

    def summary_stats(self) -> dict[str, Any]:
        ep_row = self._conn.execute(
            "SELECT COUNT(*) AS cnt, AVG(total_reward) AS avg_r, SUM(CASE WHEN status='completed' THEN 1 ELSE 0 END) AS ok_cnt FROM episodes"
        ).fetchone()
        tr_cnt = int(self._conn.execute("SELECT COUNT(*) FROM transitions").fetchone()[0])
        fb_cnt = int(self._conn.execute("SELECT COUNT(*) FROM human_feedback").fetchone()[0])
        top_arms = [
            dict(r) for r in self._conn.execute(
                "SELECT context_key, decision_slot, arm_id, alpha, beta, pulls, reward_sum, disabled "
                "FROM bandit_arms ORDER BY pulls DESC, alpha DESC LIMIT 20"
            ).fetchall()
        ]
        versions = [
            {"version_id": r["version_id"], "status": r["status"], "eval_score": r["eval_score"], "reason": r["reason"]}
            for r in self._conn.execute(
                "SELECT version_id, status, eval_score, reason FROM strategy_versions ORDER BY created_at DESC LIMIT 10"
            ).fetchall()
        ]
        active_ver, active_pol = self.get_active_policy()
        patch_cnt = int(self._conn.execute("SELECT COUNT(*) FROM repair_patches WHERE status='awaiting_approval'").fetchone()[0])
        cluster_cnt = int(self._conn.execute("SELECT COUNT(*) FROM repair_clusters WHERE classification='ENGINE_CODE_BUG'").fetchone()[0])
        rollbacks = [
            {"version_id": r["version_id"], "status": r["status"], "reason": r["reason"]}
            for r in self._conn.execute(
                "SELECT version_id, status, reason FROM strategy_versions WHERE status='rolled_back' ORDER BY created_at DESC LIMIT 10"
            ).fetchall()
        ]
        return {
            "episodes": int(ep_row["cnt"] or 0),
            "completed_episodes": int(ep_row["ok_cnt"] or 0),
            "mean_episode_reward": round(float(ep_row["avg_r"] or 0.0), 4),
            "transitions": tr_cnt,
            "human_feedback_count": fb_cnt,
            "active_policy_version": active_ver,
            "active_policy": active_pol,
            "rollback_history": rollbacks,
            "repair_summary": {"engine_bug_clusters": cluster_cnt, "awaiting_approval": patch_cnt},
            "top_arms": top_arms,
            "versions": versions,
        }

    def close(self) -> None:
        self._conn.close()
