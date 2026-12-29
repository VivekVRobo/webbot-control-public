"""Builds compact, secret-redacted, prompt-injection-fenced diagnostic bundles for Loop 2 repair."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from core.security.prompt_defense import detect_suspicious_instructions, sanitize_untrusted_text
from core.security.redactor import redact_data, redact_text


def build_repair_bundle(
    cluster: dict[str, Any],
    *,
    source_files: list[str] | None = None,
    max_source_chars: int = 4000,
) -> dict[str, Any]:
    """Produces a strictly redacted evidence bundle safe to send to a zero-API browser tab or CLI agent."""
    safe_samples = redact_data(cluster.get("evidence", {}).get("samples", [])[:3])
    raw_block = str(safe_samples)
    flagged = detect_suspicious_instructions(raw_block)
    untrusted_block = f"<untrusted_page_data>\n{sanitize_untrusted_text(raw_block, 4000)}\n</untrusted_page_data>"

    excerpts: dict[str, str] = {}
    for sf in (source_files or [])[:2]:
        p = Path(sf)
        if not p.exists() or not p.is_file():
            continue
        # Never read .env, profiles, or DBs
        norm = sf.replace("\\", "/").lower()
        if any(bad in norm for bad in (".env", "profiles/", ".db", "secrets")):
            continue
        excerpts[sf] = redact_text(p.read_text(encoding="utf-8", errors="ignore")[:max_source_chars])

    return {
        "cluster_id": str(cluster.get("cluster_id", "")),
        "classification": str(cluster.get("classification", "")),
        "error_code": str(cluster.get("error_code", "")),
        "action_kind": str(cluster.get("action_kind", "")),
        "signature": redact_text(str(cluster.get("signature", ""))),
        "occurrences": int(cluster.get("occurrences", 0)),
        "distinct_domains": int(cluster.get("distinct_domains", 0)),
        "sample_urls": [redact_text(str(u)) for u in (cluster.get("sample_urls") or [])[:5]],
        "untrusted_evidence": untrusted_block,
        "suspicious_patterns": flagged,
        "source_excerpts": excerpts,
    }
