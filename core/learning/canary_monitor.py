"""Post-promotion canary health monitor with automatic rollback to parent strategy version."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from core.learning.trajectory_store import TrajectoryStore

log = logging.getLogger("core.learning.canary_monitor")


@dataclass
class RollbackCheckResult:
    rolled_back: bool
    active_version_id: str
    target_version_id: str = ""
    reason: str = ""
    active_stats: dict[str, Any] | None = None
    parent_stats: dict[str, Any] | None = None


class AutoRollbackMonitor:
    """Monitors live episode win rate and human aborts after promotion, auto-reverting on degradation."""

    def __init__(
        self,
        store: TrajectoryStore,
        *,
        min_episodes: int = 10,
        max_win_rate_drop: float = 0.15,
        max_human_aborts: int = 2,
    ):
        self.store = store
        self.min_episodes = max(1, int(min_episodes))
        self.max_win_rate_drop = float(max_win_rate_drop)
        self.max_human_aborts = max(1, int(max_human_aborts))

    def check(self, *, notifier: Any | None = None) -> RollbackCheckResult:
        active_ver, _ = self.store.get_active_policy()
        row = self.store._conn.execute(
            "SELECT parent_version_id FROM strategy_versions WHERE version_id=?",
            (active_ver,),
        ).fetchone()
        parent_ver = str(row["parent_version_id"] or "") if row else ""
        if not parent_ver:
            return RollbackCheckResult(rolled_back=False, active_version_id=active_ver, reason="Baseline policy has no parent to roll back to.")

        cur = self.store.window_stats(active_ver, last_n=self.min_episodes)
        prev = self.store.window_stats(parent_ver, last_n=self.min_episodes)

        # Immediate abort guard (even before min_episodes reached)
        if int(cur["human_aborts"]) >= self.max_human_aborts:
            return self._trigger_rollback(
                active_ver, parent_ver, cur, prev,
                f"Human aborts ({cur['human_aborts']}) hit threshold ({self.max_human_aborts}) on {active_ver}",
                notifier=notifier,
            )

        if int(cur["episodes"]) < self.min_episodes:
            return RollbackCheckResult(
                rolled_back=False, active_version_id=active_ver, active_stats=cur, parent_stats=prev,
                reason=f"Insufficient live episodes on {active_ver} ({cur['episodes']}/{self.min_episodes})",
            )

        if int(prev["episodes"]) > 0 and (float(prev["win_rate"]) - float(cur["win_rate"])) > self.max_win_rate_drop:
            return self._trigger_rollback(
                active_ver, parent_ver, cur, prev,
                f"Win rate dropped {prev['win_rate']:.2f} -> {cur['win_rate']:.2f} (> {self.max_win_rate_drop:.2f})",
                notifier=notifier,
            )

        return RollbackCheckResult(
            rolled_back=False, active_version_id=active_ver, active_stats=cur, parent_stats=prev,
            reason=f"{active_ver} healthy (win_rate={cur['win_rate']:.2f} over {cur['episodes']} episodes)",
        )

    def _trigger_rollback(
        self,
        active_ver: str,
        parent_ver: str,
        cur: dict[str, Any],
        prev: dict[str, Any],
        reason: str,
        *,
        notifier: Any | None = None,
    ) -> RollbackCheckResult:
        log.warning("AUTO_ROLLBACK %s -> %s reason=%s", active_ver, parent_ver, reason)
        self.store.rollback_to(parent_ver)
        self.store._conn.execute(
            "UPDATE strategy_versions SET reason=? WHERE version_id=?",
            (f"AUTO-ROLLED BACK: {reason}"[:400], active_ver),
        )
        self.store._conn.commit()
        if notifier is not None:
            try:
                from core.notifications.notifier import NotificationEvent
                notifier.send(NotificationEvent(
                    title=f"Auto-Rollback: {active_ver} → {parent_ver}",
                    body=reason,
                    severity="warning",
                ))
            except Exception as exc:  # noqa: BLE001
                log.debug("ROLLBACK_NOTIFY_ERR error=%r", exc)
        return RollbackCheckResult(
            rolled_back=True,
            active_version_id=parent_ver,
            target_version_id=active_ver,
            reason=reason,
            active_stats=cur,
            parent_stats=prev,
        )
