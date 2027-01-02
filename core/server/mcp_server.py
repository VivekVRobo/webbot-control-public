"""MCP-compatible tool schema & JSON-RPC dispatcher exposing the universal web controller."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from core.diagnostics.trace import TraceRecorder
from core.policy.safety_gate import SafetyGate
from core.state.sqlite_store import SQLiteStateStore

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "web_mission_status",
        "description": "Retrieve status and progress counts for a DATR mission.",
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
        "inputSchema": {
            "type": "object",
            "properties": {"mission_id": {"type": "string"}},
            "required": ["mission_id"],
        },
    },
    {
        "name": "web_list_missions",
        "description": "List recent DATR missions and stuck-row counts.",
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
        "inputSchema": {
            "type": "object",
            "properties": {
                "status": {"type": "string"},
                "limit": {"type": "integer", "default": 20},
            },
        },
    },
    {
        "name": "web_kpis",
        "description": "Summarize verified step success rate, median latency, and resolution tier counts.",
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "web_check_safety",
        "description": "Evaluate whether a URL and action are allowed by the SafetyGate policy.",
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "action": {"type": "string"},
                "intent": {"type": "string"},
            },
            "required": ["url", "action"],
        },
    },
    {
        "name": "web_inspect",
        "description": "Inspect a URL with unified PagePerceiver (elements + ARIA snapshot).",
        "annotations": {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "headless": {"type": "boolean", "default": True},
            },
            "required": ["url"],
        },
    },
    {
        "name": "web_do",
        "description": "Execute a safe, verified universal goal on any URL behind SafetyGate.",
        "annotations": {
            "readOnlyHint": False,
            "destructiveHint": True,
            "idempotentHint": False,
            "openWorldHint": True,
        },
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "goal": {"type": "string"},
                "dry_run": {"type": "boolean", "default": False},
                "headless": {"type": "boolean", "default": True},
            },
            "required": ["url", "goal"],
        },
    },
]


class WebBotMCPServer:
    """Minimal dependency-free MCP JSON-RPC 2.0 handler."""

    def __init__(
        self,
        *,
        datr_db_path: str | Path = Path("data") / "datr_state.db",
        trace_path: str | Path = Path("data") / "traces" / "steps.jsonl",
        safety_gate: SafetyGate | None = None,
    ):
        self.datr_db_path = Path(datr_db_path)
        self.traces = TraceRecorder(trace_path)
        self.safety_gate = safety_gate or SafetyGate()

    def handle_request(self, req: dict[str, Any]) -> dict[str, Any]:
        req_id = req.get("id")
        method = req.get("method", "")
        params = req.get("params") or {}

        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "webbot-control", "version": "2.1.0"},
                },
            }
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOL_DEFINITIONS}}
        if method == "tools/call":
            name = params.get("name", "")
            args = params.get("arguments") or {}
            try:
                payload = self._call_tool(name, args)
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"content": [{"type": "text", "text": json.dumps(payload)}]},
                }
            except Exception as exc:  # noqa: BLE001
                return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32000, "message": str(exc)}}
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Unknown method: {method}"}}

    def _call_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name == "web_kpis":
            return self.traces.summarize_kpis()
        if name == "web_check_safety":
            dec = self.safety_gate.check_action(args["url"], args["action"], args.get("intent", ""))
            return {
                "allowed": dec.allowed,
                "risk": dec.risk.value,
                "requires_confirmation": dec.requires_confirmation,
                "reason": dec.reason,
            }
        if name == "web_mission_status":
            if not self.datr_db_path.exists():
                return {"error": "State database not found"}
            store = SQLiteStateStore(str(self.datr_db_path))
            try:
                return store.get_mission_summary(args["mission_id"])
            finally:
                store.close()
        if name == "web_list_missions":
            if not self.datr_db_path.exists():
                return {"missions": [], "stuck": {}}
            store = SQLiteStateStore(str(self.datr_db_path))
            try:
                return {
                    "missions": store.list_missions(limit=int(args.get("limit", 20)), status=args.get("status")),
                    "stuck": store.get_stuck_counts(),
                }
            finally:
                store.close()
        if name == "web_inspect":
            url_dec = self.safety_gate.check_url(args["url"])
            if not url_dec.allowed:
                return {"success": False, "error": url_dec.reason}
            from core.autonomous.perception import PagePerceiver
            from core.browser import UniversalBrowser
            browser = UniversalBrowser(app_id="mcp_inspect", headless=bool(args.get("headless", True)))
            try:
                page = browser.start()
                page.goto(args["url"], wait_until="domcontentloaded")
                snap = PagePerceiver.capture(page, include_aria_snapshot=True, include_frames=True)
                return {
                    "success": True,
                    "url": snap.url,
                    "title": snap.title,
                    "element_count": len(snap.elements),
                    "site_profile": snap.site_profile,
                    "elements": [{"ref": e.ref, "role": e.role, "name": e.name, "container": e.container} for e in snap.elements[:50]],
                    "aria_snapshot": snap.aria_snapshot[:4000],
                }
            finally:
                browser.close()
        if name == "web_do":
            from core.autonomous.planner import AutonomousPlanner
            from core.browser import UniversalBrowser
            gate = SafetyGate(
                allowed_domains=list(self.safety_gate.allowed_domains) or None,
                denied_domains=list(self.safety_gate.denied_domains) or None,
                confirm_irreversible=True,
                dry_run=bool(args.get("dry_run", False)),
            )
            browser = UniversalBrowser(app_id="mcp_do", headless=bool(args.get("headless", True)))
            try:
                page = browser.start()
                res = AutonomousPlanner(safety_gate=gate).run(page, args["url"], args["goal"])
                return {
                    "success": res.success,
                    "status": res.status,
                    "final_url": res.final_url,
                    "playbooks": res.playbooks,
                    "site_profile": res.site_profile,
                    "steps": res.steps,
                    "error": res.error,
                }
            finally:
                browser.close()
        raise ValueError(f"Unknown tool: {name}")

    def serve_stdio(self) -> None:
        for line in sys.stdin:
            if not line.strip():
                continue
            resp = self.handle_request(json.loads(line))
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
