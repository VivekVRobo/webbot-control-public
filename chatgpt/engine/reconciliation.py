from __future__ import annotations

from chatgpt.config import EngineConfig

from .acquisition import AcquisitionManager, safe_stem
from .state import StateStore
from .validation import ArtifactValidationError, validate_artifact


def reconcile(store: StateStore, config: EngineConfig, acquisition: AcquisitionManager) -> dict[str, int]:
    """Promote already-valid artifacts to complete; quarantine invalid remnants."""
    results = {"completed": 0, "quarantined": 0, "abandoned_leases": 0, "abandoned_runs": 0}
    abandoned = store.reconcile_abandoned_leases()
    results["abandoned_leases"] = len(abandoned)
    results["abandoned_runs"] = store.reconcile_abandoned_runs()
    for row in store.jobs_for_reconciliation():
        stem = safe_stem(row["job_id"], row["prompt_hash"])
        candidates = [p for p in config.output_dir.rglob(f"{stem}.*") if p.suffix != ".part"]
        for path in candidates:
            try:
                artifact = validate_artifact(path, row["requested_aspect_ratio"], config, "RECONCILED")
                # Existing data may have reached disk just before a crash. This is a
                # recovery transaction, not a normal state-machine transition.
                store.reconcile_with_artifact(row["job_id"], artifact)
                results["completed"] += 1
                break
            except (ArtifactValidationError, FileNotFoundError) as exc:
                if path.exists():
                    acquisition.quarantine(path, str(exc))
                    results["quarantined"] += 1
    return results
