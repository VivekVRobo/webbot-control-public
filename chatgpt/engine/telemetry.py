from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def get_logger(log_dir: Path) -> logging.Logger:
    log_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("instagram-image-engine")
    if not logger.handlers:
        logger.setLevel(logging.INFO)
        handler = logging.FileHandler(log_dir / "engine.log", encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logger.addHandler(handler)
        logger.addHandler(logging.StreamHandler())
    return logger


def write_diagnostic(failed_dir: Path, *, run_id: str, job_id: str, stage: str, exception: Exception,
                     page: Any | None = None, selector_strategy: str | None = None) -> None:
    stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    safe = f"{job_id}__{stamp}".replace("/", "_").replace("\\", "_")
    metadata = {"run_id": run_id, "job_id": job_id, "stage": stage, "timestamp": datetime.now(UTC).isoformat(),
                "exception": repr(exception), "selector_strategy": selector_strategy}
    if page is not None:
        try:
            page.screenshot(path=str(failed_dir / "screenshots" / f"{safe}.png"), full_page=True)
            (failed_dir / "html" / f"{safe}.html").write_text(page.content(), encoding="utf-8")
            metadata["url"] = page.url
        except Exception as capture_error:  # noqa: BLE001
            metadata["diagnostic_capture_error"] = repr(capture_error)
    (failed_dir / "metadata" / f"{safe}.json").write_text(json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8")

