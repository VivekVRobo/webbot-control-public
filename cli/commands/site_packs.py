"""CLI command handler: site-pack (list, validate, export portable YAML Site Packs)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import yaml
from pydantic import ValidationError

from core.archetypes.site_pack import (
    DEFAULT_SITE_PACKS_DIR,
    SitePack,
    SitePackStep,
    list_site_packs,
    load_site_pack,
    save_site_pack,
)


def cmd_site_pack(args: argparse.Namespace) -> int:
    sub = getattr(args, "site_pack_command", None)
    base_dir = Path(getattr(args, "dir", None) or DEFAULT_SITE_PACKS_DIR)

    if sub == "list":
        try:
            packs = list_site_packs(base_dir)
        except (OSError, yaml.YAMLError, TypeError, ValidationError) as exc:
            print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, indent=2))
            return 1
        print(
            json.dumps(
                {
                    "ok": True,
                    "count": len(packs),
                    "packs": [
                        {
                            "domain": p.domain,
                            "flow_id": p.flow_id,
                            "route_pattern": p.route_pattern,
                            "status": p.status,
                            "steps": len(p.steps),
                        }
                        for p in packs
                    ],
                },
                indent=2,
            )
        )
        return 0

    if sub == "validate":
        target = Path(args.path)
        try:
            pack = load_site_pack(target)
        except (OSError, yaml.YAMLError, TypeError, ValidationError) as exc:
            print(json.dumps({"ok": False, "path": str(target), "error": f"{type(exc).__name__}: {exc}"}, indent=2))
            return 1
        print(
            json.dumps(
                {
                    "ok": True,
                    "path": str(target),
                    "domain": pack.domain,
                    "flow_id": pack.flow_id,
                    "schema_version": pack.schema_version,
                    "status": pack.status,
                    "steps": len(pack.steps),
                    "parameters": [p.name for p in pack.parameters],
                },
                indent=2,
            )
        )
        return 0

    if sub == "export":
        try:
            pack = SitePack(
                domain=args.domain,
                flow_id=args.flow_id,
                route_pattern=getattr(args, "route", "/") or "/",
                steps=[
                    SitePackStep(
                        action=args.action,
                        instruction=getattr(args, "instruction", "") or "",
                    )
                ],
                status=getattr(args, "status", "draft") or "draft",
            )
            saved = save_site_pack(pack, base_dir=base_dir)
        except (OSError, ValueError, ValidationError) as exc:
            print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, indent=2))
            return 1
        print(
            json.dumps(
                {
                    "ok": True,
                    "saved_to": str(saved),
                    "domain": pack.domain,
                    "flow_id": pack.flow_id,
                    "status": pack.status,
                },
                indent=2,
            )
        )
        return 0

    print(json.dumps({"ok": False, "error": "Specify a site-pack subcommand: list, validate, or export"}, indent=2))
    return 1
