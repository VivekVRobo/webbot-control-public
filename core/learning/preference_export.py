"""Layer 4 redacted DPO & GRPO preference dataset exporter with hard secret-regex drop gate."""
from __future__ import annotations

import json
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from core.learning.trajectory_store import TrajectoryStore
from core.security.redactor import redact_data

_SECRET_DROP_RE = re.compile(
    r"(?:AIza[0-9A-Za-z_-]{35}|sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{36}|AKIA[0-9A-Z]{16}|"
    r"xox[baprs]-[A-Za-z0-9-]{10,}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|"
    r"Bearer\s+[A-Za-z0-9._-]{16,})",
    re.IGNORECASE,
)


@dataclass
class ExportStats:
    format: str
    output_path: str
    written: int = 0
    dropped_secrets: int = 0
    skipped_low_margin: int = 0


class PreferenceExporter:
    """Exports double-redacted DPO/GRPO JSONL training data from TrajectoryStore."""

    def __init__(self, store: TrajectoryStore):
        self.store = store

    @staticmethod
    def _safe_line(record: dict[str, Any]) -> str | None:
        raw_line = json.dumps(record, ensure_ascii=False)
        if _SECRET_DROP_RE.search(raw_line):
            return None
        cleaned = redact_data(record)
        line = json.dumps(cleaned, ensure_ascii=False)
        if _SECRET_DROP_RE.search(line):
            return None
        return line

    def export_dpo(
        self,
        out_path: str | Path,
        *,
        min_margin: float = 0.5,
        limit: int = 5000,
    ) -> ExportStats:
        rows = self.store.list_recent_transitions(limit=limit)
        fb_rows = self.store.list_human_feedback(limit=limit)
        fb_by_ep: dict[str, str] = {}
        for f in fb_rows:
            if f.get("episode_id") and f["episode_id"] not in fb_by_ep:
                fb_by_ep[str(f["episode_id"])] = str(f["signal"])

        grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
        for r in rows:
            key = (str(r.get("context_key") or ""), str(r.get("decision_slot") or ""))
            grouped[key].append(r)

        stats = ExportStats(format="dpo", output_path=str(out_path))
        dest = Path(out_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        lines: list[str] = []

        for (ctx, slot), items in grouped.items():
            if len(items) < 2:
                continue
            items_sorted = sorted(items, key=lambda x: float(x.get("reward", 0.0)), reverse=True)
            best = items_sorted[0]
            worst = items_sorted[-1]
            margin = float(best.get("reward", 0.0)) - float(worst.get("reward", 0.0))
            if margin < min_margin:
                stats.skipped_low_margin += 1
                continue
            best_fb = fb_by_ep.get(str(best.get("episode_id") or ""), "")
            worst_fb = fb_by_ep.get(str(worst.get("episode_id") or ""), "")
            source = "human" if (best_fb or worst_fb) else "verifier"
            rec = {
                "prompt": f"context={ctx} slot={slot} state={best.get('state_sig') or best.get('intent')}",
                "chosen": f"action={best.get('action_kind')} arm={best.get('arm_id')} intent={best.get('intent')}",
                "rejected": f"action={worst.get('action_kind')} arm={worst.get('arm_id')} intent={worst.get('intent')} err={worst.get('error_code')}",
                "reward_chosen": round(float(best.get("reward", 0.0)), 4),
                "reward_rejected": round(float(worst.get("reward", 0.0)), 4),
                "reward_margin": round(margin, 4),
                "source": source,
            }
            safe = self._safe_line(rec)
            if safe is None:
                stats.dropped_secrets += 1
                continue
            lines.append(safe)

        dest.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        stats.written = len(lines)
        return stats

    def export_grpo(
        self,
        out_path: str | Path,
        *,
        min_group_size: int = 2,
        limit: int = 5000,
    ) -> ExportStats:
        rows = self.store.list_recent_transitions(limit=limit)
        grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
        for r in rows:
            grouped[(str(r.get("context_key") or ""), str(r.get("decision_slot") or ""))].append(r)

        stats = ExportStats(format="grpo", output_path=str(out_path))
        dest = Path(out_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        lines: list[str] = []

        for (ctx, slot), items in grouped.items():
            if len(items) < min_group_size:
                stats.skipped_low_margin += 1
                continue
            rec = {
                "prompt": f"context={ctx} slot={slot}",
                "completions": [
                    f"action={r.get('action_kind')} arm={r.get('arm_id')} intent={r.get('intent')}"
                    for r in items
                ],
                "rewards": [round(float(r.get("reward", 0.0)), 4) for r in items],
                "group_size": len(items),
            }
            safe = self._safe_line(rec)
            if safe is None:
                stats.dropped_secrets += 1
                continue
            lines.append(safe)

        dest.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        stats.written = len(lines)
        return stats
