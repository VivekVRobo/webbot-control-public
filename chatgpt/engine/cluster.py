"""
Instagram Posts AI Studio - Multi-Worker Cluster Coordinator & Metrics Dashboard
"""

from __future__ import annotations

import multiprocessing
import time
from dataclasses import dataclass
from typing import Any

from chatgpt.config import EngineConfig, default_config

from .locking import EngineLock, EngineLockedError


@dataclass
class WorkerMetrics:
    worker_id: str
    pid: int = 0
    status: str = "IDLE"
    current_job: str | None = None
    jobs_completed: int = 0
    jobs_failed: int = 0
    jobs_healed: int = 0
    last_heartbeat: float = 0.0


def _worker_process_entry(
    worker_index: int,
    total_workers: int,
    sources: list[str],
    count: int | None,
    deity: str | None,
    retry_failed: bool,
    duplicate_policy: str,
    safe: bool,
    format_name: str | None,
    delay: float | None,
    max_per_chat: int | None,
) -> int:
    """Entrypoint executed inside each worker process."""
    # Build worker-specific config
    overrides: dict[str, Any] = {
        "inter_prompt_delay_seconds": delay if delay is not None else 5.0,
    }
    if max_per_chat is not None:
        overrides["max_images_per_chat"] = max_per_chat

    base_config = default_config(**overrides)
    worker_profile = (
        base_config.runtime_root / "browser_profile"
        if worker_index == 0
        else base_config.runtime_root / f"browser_profile_worker_{worker_index}"
    )
    worker_profile.mkdir(parents=True, exist_ok=True)
    worker_lock_path = base_config.state_dir / f"engine_worker_{worker_index}.lock"

    # Lazy import to ensure clean process initialization
    from .jobs import JobManager
    from .state import StateStore

    store = StateStore(base_config)
    try:
        with EngineLock(worker_lock_path, worker_profile, "1.1.0"):
            manager = JobManager(base_config, store)
            result = manager.run(
                sources=sources,
                count=count,
                job_id=None,
                retry_failed=retry_failed,
                duplicate_policy=duplicate_policy,
                safe=safe,
                deity=deity,
                worker_id_override=f"worker-{worker_index}" if worker_index > 0 else None,
                profile_dir_override=worker_profile,
            )
            return 0 if result.get("status") == "COMPLETED" else 1
    except EngineLockedError:
        print(f"[Worker {worker_index}] Lock already held by another process. Exiting.")
        return 1
    except Exception as exc:  # noqa: BLE001
        print(f"[Worker {worker_index}] Fatal error: {exc}")
        return 1


class WorkerCluster:
    """Coordinates multiple concurrent Playwright worker processes."""

    def __init__(self, config: EngineConfig, num_workers: int = 1):
        self.config = config
        self.num_workers = max(1, num_workers)
        self.workers: list[multiprocessing.Process] = []

    def run_cluster(
        self,
        sources: list[str],
        count: int | None = None,
        deity: str | None = None,
        retry_failed: bool = False,
        duplicate_policy: str = "ask",
        safe: bool = False,
        format_name: str | None = None,
        delay: float | None = None,
        max_per_chat: int | None = None,
    ) -> dict[str, Any]:
        """Spawns and coordinates worker processes."""
        per_worker_count = None
        if count is not None:
            # Jobs are claimed atomically from SQLite queue; count is a global ceiling
            per_worker_count = count

        print("=" * 70)
        print(f"MULTI-WORKER CLUSTER: Launching {self.num_workers} Concurrent Worker(s)")
        print(f"Target Deity  : {deity or 'ALL'}")
        print(f"Total Ceiling : {count or 'Full Queue'}")
        print("=" * 70)

        processes: list[multiprocessing.Process] = []
        for i in range(self.num_workers):
            target_deity = deity[i] if isinstance(deity, (list, tuple)) and i < len(deity) else (deity if not isinstance(deity, (list, tuple)) else None)
            p = multiprocessing.Process(
                target=_worker_process_entry,
                args=(
                    i,
                    self.num_workers,
                    sources,
                    per_worker_count,
                    target_deity,
                    retry_failed,
                    duplicate_policy,
                    safe,
                    format_name,
                    delay,
                    max_per_chat,
                ),
                name=f"ig-worker-{i}",
            )
            p.start()
            processes.append(p)
            print(f"✓ Started Worker {i} for [{target_deity or 'ALL'}] (PID {p.pid})")
            time.sleep(3.0)  # Stagger launch to give primary browser time to open and expose CDP port

        # Monitor processes
        try:
            for p in processes:
                p.join()
        except KeyboardInterrupt:
            print("\n[Cluster] Interrupted by user. Terminating worker processes...")
            for p in processes:
                if p.is_alive():
                    p.terminate()

        exit_codes = [p.exitcode for p in processes]
        all_success = all(code == 0 for code in exit_codes)

        return {
            "status": "COMPLETED" if all_success else "FAILED",
            "workers_count": self.num_workers,
            "exit_codes": exit_codes,
        }
