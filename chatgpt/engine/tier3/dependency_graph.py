"""
Instagram Posts AI Studio — Tier 3: Dependency Graph

Enforces job dependency chains within a campaign.

Supported dependency stages:
    approval → generation → validation → adaptation → publishing

Rules:
  - A job cannot be claimed if any declared dependency is not COMPLETED.
  - Circular dependencies are detected on insert and rejected.
  - Multi-level chains (A → B → C) are fully supported.

Storage: dependency links live in campaign_jobs.depends_on_job_id.
Single-dependency model — one job depends on at most one predecessor.
For multi-fan dependencies, chain them: C depends_on B, B depends_on A.
"""

from __future__ import annotations

import logging

log = logging.getLogger("instagram.chatgpt.tier3.dependency")


class CircularDependencyError(ValueError):
    pass


class DependencyGraph:
    """
    Validates and queries job dependencies stored in campaign_jobs.
    Read queries hit the DB directly; write operations check for cycles first.
    """

    def __init__(self, db_conn):
        self.conn = db_conn

    # ── Declare ──────────────────────────────────────────────────────────────

    def declare_dependency(
        self, campaign_id: str, job_id: str, depends_on_job_id: str
    ) -> None:
        """
        Set job_id to depend on depends_on_job_id within campaign_id.
        Raises CircularDependencyError if this would create a cycle.
        """
        if job_id == depends_on_job_id:
            raise CircularDependencyError(
                f"Job {job_id!r} cannot depend on itself."
            )
        if self._would_create_cycle(campaign_id, job_id, depends_on_job_id):
            raise CircularDependencyError(
                f"Declaring {job_id!r} → {depends_on_job_id!r} would create a cycle."
            )
        self.conn.execute(
            """UPDATE campaign_jobs
               SET depends_on_job_id = ?
               WHERE campaign_id = ? AND job_id = ?""",
            (depends_on_job_id, campaign_id, job_id),
        )
        self.conn.commit()
        log.debug("DEPENDENCY_SET job=%s depends_on=%s", job_id, depends_on_job_id)

    # ── Query ─────────────────────────────────────────────────────────────────

    def is_runnable(self, job_id: str, campaign_id: str | None = None) -> bool:
        """
        Returns True if job_id has no unmet dependencies.
        A job is runnable if its depends_on_job_id is NULL or COMPLETED.
        """
        query = "SELECT depends_on_job_id FROM campaign_jobs WHERE job_id=?"
        params: list = [job_id]
        if campaign_id:
            query += " AND campaign_id=?"
            params.append(campaign_id)

        row = self.conn.execute(query, params).fetchone()
        if not row or row[0] is None:
            return True  # No dependency declared

        dep_id = row[0]
        dep_status = self._job_status(dep_id)
        return dep_status == "COMPLETED"

    def get_blocked_jobs(self, campaign_id: str) -> list[str]:
        """Returns job_ids in this campaign whose dependency is not yet COMPLETED."""
        rows = self.conn.execute(
            "SELECT job_id, depends_on_job_id FROM campaign_jobs "
            "WHERE campaign_id=? AND depends_on_job_id IS NOT NULL",
            (campaign_id,),
        ).fetchall()
        blocked = []
        for row in rows:
            dep_status = self._job_status(row[1])
            if dep_status != "COMPLETED":
                blocked.append(row[0])
        return blocked

    def get_dependency_chain(self, job_id: str, campaign_id: str) -> list[str]:
        """
        Returns the full ordered dependency chain leading to job_id.
        Example: [A, B, C] means A → B → C → job_id.
        """
        chain: list[str] = []
        visited: set[str] = set()
        current = job_id
        while True:
            row = self.conn.execute(
                "SELECT depends_on_job_id FROM campaign_jobs "
                "WHERE job_id=? AND campaign_id=?",
                (current, campaign_id),
            ).fetchone()
            if not row or row[0] is None:
                break
            dep = row[0]
            if dep in visited:
                break  # Cycle safety (shouldn't happen post-validation)
            visited.add(dep)
            chain.insert(0, dep)
            current = dep
        return chain

    # ── Private ───────────────────────────────────────────────────────────────

    def _job_status(self, job_id: str) -> str | None:
        row = self.conn.execute(
            "SELECT status FROM jobs WHERE job_id=?", (job_id,)
        ).fetchone()
        return row[0] if row else None

    def _would_create_cycle(
        self, campaign_id: str, job_id: str, new_dep: str
    ) -> bool:
        """
        Check if new_dep transitively depends on job_id (which would create a cycle).
        Walks the dependency chain from new_dep upward.
        """
        visited: set[str] = set()
        current = new_dep
        while current:
            if current == job_id:
                return True
            if current in visited:
                break
            visited.add(current)
            row = self.conn.execute(
                "SELECT depends_on_job_id FROM campaign_jobs "
                "WHERE job_id=? AND campaign_id=?",
                (current, campaign_id),
            ).fetchone()
            current = row[0] if row and row[0] else None
        return False
