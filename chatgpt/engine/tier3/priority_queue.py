"""
Instagram Posts AI Studio — Tier 3: Priority Queue Manager

Wraps StateStore.claim_next() with priority-aware job ordering.
Enforces starvation prevention for LOW priority jobs.

Priority ladder:  CRITICAL(0) > HIGH(1) > NORMAL(2) > LOW(3)

Starvation guard: after `guard_every_n` non-LOW claims, one LOW/NORMAL
job is forced through even if higher-priority items exist.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any

log = logging.getLogger("instagram.chatgpt.tier3.priority_queue")

_PRIORITY_VALUES = {"CRITICAL": 0, "HIGH": 1, "NORMAL": 2, "LOW": 3}


class PriorityQueueManager:
    """
    Priority-aware job claiming built on top of the existing StateStore.
    Maintains a starvation counter in memory (acceptable — restarts are safe;
    the worst case is a single extra delay for LOW jobs after a restart).
    """

    def __init__(self, store, campaign_manager, guard_every_n: int = 10):
        """
        Args:
            store: StateStore instance (Tier 1)
            campaign_manager: CampaignManager instance (Tier 3)
            guard_every_n: After this many high-priority claims, force a LOW job
        """
        self.store = store
        self.campaign_manager = campaign_manager
        self.guard_every_n = guard_every_n
        self._normal_claims_since_low = 0

    def claim_next_prioritised(
        self,
        worker_id: str,
        run_id: str,
        campaign_id: str | None = None,
        source_types: Sequence[str] | None = None,
        retry_failed: bool = False,
        deity: str | None = None,
    ) -> Any | None:
        """
        Claims the highest-priority available job for worker_id.

        If campaign_id is given, only jobs in that campaign are considered.
        Priority order is derived from campaign_jobs.priority.
        Falls back to standard claim if no campaign context.
        """
        if campaign_id is None:
            # No campaign context — fall through to standard Tier 1 claim
            return self.store.claim_next(
                worker_id, run_id,
                source_types=source_types,
                retry_failed=retry_failed,
                deity=deity,
            )

        # Get ordered job list from campaign
        campaign_jobs = self.campaign_manager.get_jobs(campaign_id, priority_order=True)
        if not campaign_jobs:
            return None

        # Starvation guard: if we've claimed `guard_every_n` non-LOW jobs in a row,
        # try a LOW or NORMAL job first.
        force_low = self._normal_claims_since_low >= self.guard_every_n

        # Build priority-ordered job_id list
        if force_low:
            # Sort: LOW first, then others
            ordered = sorted(
                campaign_jobs,
                key=lambda x: (0 if x["priority"] in ("LOW", "NORMAL") else 1,
                               _PRIORITY_VALUES.get(x["priority"], 99)),
            )
            log.debug("STARVATION_GUARD activated after %d normal claims", self._normal_claims_since_low)
        else:
            ordered = campaign_jobs  # Already priority-sorted

        for link in ordered:
            row = self.store.claim_next(
                worker_id, run_id,
                job_id=link["job_id"],
                source_types=source_types,
                retry_failed=retry_failed,
                deity=deity,
            )
            if row is not None:
                priority = link["priority"]
                if priority in ("LOW", "NORMAL") or force_low:
                    self._normal_claims_since_low = 0
                else:
                    self._normal_claims_since_low += 1
                log.debug(
                    "PRIORITY_CLAIM job=%s priority=%s starvation_ctr=%d",
                    row["job_id"], priority, self._normal_claims_since_low,
                )
                return row

        return None

    def reset_starvation_counter(self) -> None:
        """Reset starvation counter (call on campaign switch or run start)."""
        self._normal_claims_since_low = 0
