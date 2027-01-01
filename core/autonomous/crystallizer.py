"""Workflow crystallizer: converts verified autonomous traces into reusable YAML workflows."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yaml


def _slugify(value: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", value.strip().lower()).strip("_")
    return cleaned or "learned_task"


class WorkflowCrystallizer:
    """Compiles a verified PlanRunResult / step history into a deterministic WorkflowCompiler YAML file."""

    @classmethod
    def to_workflow_dict(
        cls,
        name: str,
        start_url: str,
        steps: list[dict[str, Any]],
        app_id: str | None = None,
    ) -> dict[str, Any]:
        domain = urlparse(start_url).netloc.lower() or "generic"
        resolved_app = app_id or _slugify(domain.replace(".", "_"))
        yaml_steps: list[dict[str, Any]] = [
            {
                "id": "nav_start",
                "navigate": start_url,
                "completion": {"conditions": [{"strategy": "navigation"}]},
            }
        ]
        for idx, s in enumerate(steps, 1):
            if not s.get("verified"):
                continue
            action = s.get("action", "click")
            target = s.get("selector") or s.get("target_name") or s.get("intent", "")
            step_id = f"step_{idx:02d}_{_slugify(action)}"
            if action == "navigate":
                yaml_steps.append({"id": step_id, "navigate": s.get("intent", start_url)})
            elif action in ("extract", "scrape"):
                parts = (s.get("intent") or "").split()
                kind = parts[1].lower() if len(parts) >= 2 else "auto"
                yaml_steps.append({
                    "id": step_id,
                    "action": "extract",
                    "target": kind,
                    "params": {"kind": kind},
                    "metadata": {"intent": s.get("intent", "")},
                })
            elif action == "scroll_collect":
                limit = re.search(r"(\d+)$", s.get("intent") or "")
                yaml_steps.append({"id": step_id, "action": action, "target": "",
                                   "params": {"max_items": int(limit.group(1)) if limit else 100}})
            elif action == "scroll":
                parts = (s.get("intent") or "").split()
                direction = parts[1].lower() if len(parts) >= 2 else "down"
                yaml_steps.append({
                    "id": step_id,
                    "action": "scroll",
                    "target": direction,
                    "params": {"direction": direction},
                })
            elif action == "paginate":
                m = re.match(r"paginate(?:\s+(table|list|links|auto))?(?:\s+(\d+))?", (s.get("intent") or "").lower())
                kind = (m.group(1) if m and m.group(1) else "list")
                max_pages = int(m.group(2)) if (m and m.group(2)) else 5
                yaml_steps.append({
                    "id": step_id,
                    "action": "paginate",
                    "target": kind,
                    "params": {"kind": kind, "max_pages": max_pages},
                    "metadata": {"intent": s.get("intent", "")},
                })
            elif action == "upload":
                m = re.match(r"upload\s+(.+?)(?:\s+(?:to|into)\s+(.+))?$", s.get("intent") or "", re.IGNORECASE)
                file_path = m.group(1).strip().strip('"').strip("'") if m else ""
                target_label = (m.group(2) or "").strip() if m else ""
                yaml_steps.append({
                    "id": step_id,
                    "action": "upload",
                    "target": target_label,
                    "params": {"file_path": file_path},
                    "metadata": {"intent": s.get("intent", "")},
                })
            elif action == "download":
                m = re.match(r"download\s+(.+)", s.get("intent") or "", re.IGNORECASE)
                target_label = m.group(1).strip() if m else target
                yaml_steps.append({
                    "id": step_id,
                    "action": "download",
                    "target": target_label,
                    "params": {},
                    "metadata": {"intent": s.get("intent", "")},
                })
            elif action == "drag":
                m = re.match(r"drag\s+(.+?)\s+(?:to|onto|into)\s+(.+)", s.get("intent") or "", re.IGNORECASE)
                src_label = m.group(1).strip() if m else ""
                dst_label = m.group(2).strip() if m else ""
                yaml_steps.append({
                    "id": step_id,
                    "action": "drag",
                    "target": src_label,
                    "params": {"destination": dst_label},
                    "metadata": {"intent": s.get("intent", "")},
                })
            elif action in ("type", "fill", "search"):
                yaml_steps.append({
                    "id": step_id,
                    "type": {
                        "field": target,
                        "text": s.get("payload", s.get("intent", "")),
                        "submit": action == "search",
                    },
                    "metadata": {"intent": s.get("intent", ""), "target_name": s.get("target_name", "")},
                })
            else:
                yaml_steps.append({
                    "id": step_id,
                    "click": target,
                    "metadata": {"intent": s.get("intent", ""), "target_name": s.get("target_name", "")},
                })
        return {
            "name": _slugify(name),
            "app": resolved_app,
            "variables": {"start_url": start_url},
            "steps": yaml_steps,
        }

    @classmethod
    def save_yaml(
        cls,
        name: str,
        start_url: str,
        steps: list[dict[str, Any]],
        output_dir: str | Path | None = None,
    ) -> Path:
        domain = _slugify(urlparse(start_url).netloc.lower().replace(".", "_") or "generic")
        base_dir = Path(output_dir) if output_dir else Path("workflows") / "learned" / domain
        base_dir.mkdir(parents=True, exist_ok=True)
        out_path = base_dir / f"{_slugify(name)}.yaml"
        wf_dict = cls.to_workflow_dict(name=name, start_url=start_url, steps=steps)
        out_path.write_text(yaml.safe_dump(wf_dict, sort_keys=False, allow_unicode=True), encoding="utf-8")
        return out_path
