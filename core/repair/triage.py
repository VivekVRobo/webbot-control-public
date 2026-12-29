"""Deterministic failure triage classifying traces/DB/reports into 4 actionable buckets."""
from __future__ import annotations

import hashlib
import json
import logging
from collections import defaultdict
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from core.learning.trajectory_store import TrajectoryStore
from core.security.redactor import redact_text

log = logging.getLogger(__name__)

CHALLENGE_TOKENS = ("paused_captcha", "paused_passkey", "paused_2fa", "paused_auth", "challenge_cloudflare", "challenge_waf", "challenge_captcha", "cloudflare", "turnstile", "aws waf", "vercel security checkpoint", "client challenge")
POLICY_TOKENS = ("timeout", "timed_out", "hydration", "intercept", "obscured", "tiny_list", "false_empty", "planner_unparseable", "planner_error", "conn_error")
CODE_BUG_TOKENS = ("false_pass", "traceback", "attributeerror", "typeerror", "keyerror", "unboundlocalerror", "importerror", "verify_failed", "primitive_failed", "exception")


def _cluster_id(error_code: str, action_kind: str, signature: str) -> str:
    raw = f"{error_code.upper()}|{action_kind.lower()}|{signature.lower()[:120]}"
    return hashlib.sha256(raw.encode("utf-8", errors="ignore")).hexdigest()[:12]


def _classify(error_code: str, error_msg: str, distinct_domains: int) -> str:
    blob = f"{error_code} {error_msg}".lower()
    if any(t in blob for t in CHALLENGE_TOKENS):
        return "CHALLENGE_BOUNDARY"
    if any(t in blob for t in CODE_BUG_TOKENS):
        return "ENGINE_CODE_BUG"
    if any(t in blob for t in POLICY_TOKENS):
        return "POLICY_FIXABLE"
    if distinct_domains >= 2 and ("resolve" in blob or "match" in blob):
        return "ENGINE_CODE_BUG"
    if "resolve" in blob or "match" in blob or "no_element" in blob:
        return "SITE_SELECTOR_DRIFT"
    return "POLICY_FIXABLE"


def _domain(url: str) -> str:
    try:
        return urlparse(url).netloc.lower() or "unknown"
    except Exception:  # noqa: BLE001
        return "unknown"


def triage_failures(
    store: TrajectoryStore,
    *,
    trace_path: str | Path = Path("data/traces/steps.jsonl"),
    report_paths: list[str | Path] | None = None,
) -> list[dict[str, Any]]:
    """Groups failures across TrajectoryStore, traces JSONL, and canary JSON reports."""
    buckets: dict[str, dict[str, Any]] = defaultdict(lambda: {
        "error_code": "",
        "action_kind": "",
        "signature": "",
        "urls": set(),
        "domains": set(),
        "occurrences": 0,
        "samples": [],
    })

    def _add(err_code: str, action: str, err_msg: str, url: str) -> None:
        lines = (err_msg or "").splitlines()
        safe_msg = redact_text(lines[0] if lines else "")[:160]
        ec = (err_code or "UNKNOWN").upper()
        act = (action or "auto").lower()
        sig = f"{ec}:{act}:{safe_msg[:80]}"
        cid = _cluster_id(ec, act, sig)
        b = buckets[cid]
        b["error_code"] = ec
        b["action_kind"] = act
        b["signature"] = sig
        if url:
            b["urls"].add(redact_text(url)[:180])
            b["domains"].add(_domain(url))
        b["occurrences"] += 1
        if len(b["samples"]) < 3:
            b["samples"].append({"url": redact_text(url)[:180], "error": safe_msg})

    # 1. TrajectoryStore failed transitions
    for tr in store.list_recent_transitions(limit=500):
        if int(tr.get("verified", 0)):
            continue
        ec = str(tr.get("error_code") or "")
        err = str(tr.get("error") or "")
        if not ec and not err:
            continue
        _add(ec, str(tr.get("action_kind") or ""), err, str(tr.get("state_sig") or tr.get("context_key") or ""))

    # 2. Trace recorder JSONL
    tp = Path(trace_path)
    if tp.exists():
        try:
            for line in tp.read_text(encoding="utf-8", errors="ignore").splitlines()[-500:]:
                if not line.strip():
                    continue
                rec = json.loads(line)
                if rec.get("verified", True):
                    continue
                _add(str(rec.get("error_code") or ""), str(rec.get("action") or ""), str(rec.get("error") or ""), f"https://{rec.get('domain','')}")
        except (OSError, json.JSONDecodeError, ValueError) as _exc:
            log.debug("Ignored error: %r", _exc)

    # 3. Canary / Matrix / Mass-audit JSON reports
    paths = list(report_paths) if report_paths is not None else sorted(Path("data").glob("canary_*.json"))
    for rp in paths:
        p = Path(rp)
        if not p.exists():
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, TypeError, ValueError, json.JSONDecodeError) as _exc:
            log.debug("Skipping item after error: %r", _exc)
            continue
        if isinstance(data, list):
            data = {"results": data}
        elif not isinstance(data, dict):
            continue
        for item in data.get("failures", []) or []:
            _add(str(item.get("error_code") or item.get("status") or ""), "audit", str(item.get("error") or ""), str(item.get("url") or ""))
        for item in data.get("challenged", []) or []:
            _add(f"CHALLENGE_{str(item.get('kind') or 'unknown').upper()}", "audit", str(item.get("title") or ""), str(item.get("url") or ""))
        for item in data.get("results", []) or []:
            out = str(item.get("outcome") or "")
            if out in ("failed", "false_pass"):
                _add(out.upper(), str(item.get("category") or "task"), str(item.get("detail") or ""), str(item.get("url") or ""))
            elif out == "paused_expected":
                _add("PAUSED_CAPTCHA", str(item.get("category") or "task"), str(item.get("detail") or ""), str(item.get("url") or ""))

    clusters: list[dict[str, Any]] = []
    for cid, b in buckets.items():
        dom_cnt = len(b["domains"])
        cls = _classify(b["error_code"], b["signature"], dom_cnt)
        rec = {
            "cluster_id": cid,
            "classification": cls,
            "error_code": b["error_code"],
            "action_kind": b["action_kind"],
            "signature": b["signature"],
            "sample_urls": sorted(b["urls"])[:5],
            "occurrences": b["occurrences"],
            "distinct_domains": dom_cnt,
            "evidence": {"samples": b["samples"]},
            "status": "blocked_challenge" if cls == "CHALLENGE_BOUNDARY" else "open",
        }
        store.upsert_repair_cluster(rec)
        clusters.append(rec)

    clusters.sort(key=lambda c: (c["classification"] != "ENGINE_CODE_BUG", -c["occurrences"]))
    return clusters
