"""Local-only (127.0.0.1) interactive FastAPI operator dashboard for missions, paused HITL inbox, KPIs, knowledge store, and failure screenshots."""
from __future__ import annotations

import json
import logging
import os
import secrets
from pathlib import Path
from typing import Any

from core.diagnostics.trace import TraceRecorder
from core.locators.knowledge_store import KnowledgeStore
from core.state.sqlite_store import SQLiteStateStore

log = logging.getLogger(__name__)


def create_app(
    *,
    datr_db_path: str | Path = Path("data") / "datr_state.db",
    knowledge_db_path: str | Path = Path("profiles") / "knowledge.db",
    trace_path: str | Path = Path("data") / "traces" / "steps.jsonl",
    failed_dir: str | Path = Path("failed"),
    learning_db_path: str | Path | None = None,
) -> Any:
    """Creates an interactive FastAPI dashboard bound for local operator observability."""
    from fastapi import FastAPI, HTTPException, Request
    from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

    app = FastAPI(title="WebBot Control — Operator Dashboard", version="3.0.0")
    traces = TraceRecorder(trace_path)
    failed_root = Path(failed_dir).resolve()
    required_token = os.getenv("WEBBOT_DASHBOARD_TOKEN", "").strip()

    def _learning_db() -> Path:
        if learning_db_path is not None:
            return Path(learning_db_path)
        from core.learning import trajectory_store as ts_mod
        return Path(ts_mod.DEFAULT_LEARNING_DB)

    def _record_fb(mission_id: str, signal: str) -> None:
        try:
            from core.learning.trajectory_store import TrajectoryStore
            ts = TrajectoryStore(_learning_db())
            try:
                ts.record_human_feedback(signal=signal, mission_id=mission_id, source="dashboard")
            finally:
                ts.close()
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)

    @app.middleware("http")
    async def _optional_token_guard(request: Request, call_next: Any) -> Any:
        if required_token and request.url.path != "/health":
            auth = request.headers.get("authorization", "")
            bearer = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
            supplied = bearer or request.query_params.get("token", "").strip()
            if not supplied or not secrets.compare_digest(supplied, required_token):
                return JSONResponse(status_code=401, content={"detail": "Unauthorized"})
        return await call_next(request)

    _HTML = """<!doctype html>
<html><head><meta charset="utf-8"><title>WebBot Control v3 — Operator Dashboard</title>
<style>
body{font-family:system-ui,sans-serif;background:#0f172a;color:#e2e8f0;margin:0;padding:24px}
h1{margin:0 0 12px} .bar{display:flex;gap:8px;margin-bottom:16px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:16px}
.card{background:#1e293b;border-radius:10px;padding:16px;border:1px solid #334155}
button{background:#38bdf8;color:#0f172a;border:0;padding:7px 12px;border-radius:6px;font-weight:600;cursor:pointer;margin-right:6px}
button.danger{background:#f87171;color:#0f172a} button.ok{background:#4ade80;color:#0f172a}
pre{background:#020617;padding:10px;border-radius:6px;overflow:auto;max-height:260px;font-size:12px}
.row{padding:8px;border-bottom:1px solid #334155;font-size:13px}
a{color:#38bdf8}
</style></head><body>
<h1>WebBot Control v3 — Operator Dashboard</h1>
<div class="bar"><button onclick="refresh()">Refresh</button><button onclick="reconcile()">Reconcile Stale Runs</button></div>
<div class="grid">
  <div class="card"><h3>Paused Inbox (HITL)</h3><div id="paused">Loading...</div></div>
  <div class="card"><h3>KPIs</h3><pre id="kpis">Loading...</pre></div>
  <div class="card"><h3>Missions & Stuck State</h3><pre id="missions">Loading...</pre></div>
  <div class="card"><h3>Knowledge Store</h3><pre id="kb">Loading...</pre></div>
  <div class="card"><h3>Recent Failure Bundles</h3><div id="failures">Loading...</div></div>
  <div class="card"><h3>Self-Improvement / RL</h3><pre id="learning">Loading...</pre></div>
  <div class="card"><h3>Code Self-Repair Patches</h3><div id="repairs">Loading...</div></div>
  <div class="card"><h3>Recent Traces</h3><pre id="traces">Loading...</pre></div>
</div>
<script>
const qs = window.location.search || '';
async function act(url){await fetch(url+qs,{method:'POST'});await refresh();}
async function reconcile(){await act('/api/missions/reconcile');}
async function refresh(){
  const sep=qs?'&':'?';
  const [p,k,m,b,f,l,r,t]=await Promise.all([
    fetch('/api/paused'+qs).then(r=>r.json()),
    fetch('/api/kpis'+qs).then(r=>r.json()),
    fetch('/api/missions'+qs).then(r=>r.json()),
    fetch('/api/knowledge'+qs+sep+'limit=20').then(r=>r.json()),
    fetch('/api/failures'+qs+sep+'limit=15').then(r=>r.json()),
    fetch('/api/learning'+qs).then(r=>r.json()),
    fetch('/api/repairs'+qs).then(r=>r.json()),
    fetch('/api/traces'+qs+sep+'limit=20').then(r=>r.json()),
  ]);
  const pd=document.getElementById('paused');
  if(!p.paused.length){pd.innerHTML='<div class="row">No paused missions.</div>';}
  else{pd.innerHTML=p.paused.map(x=>`<div class="row"><b>${x.mission_id}</b> (${x.status}${x.challenge_kind?' · '+x.challenge_kind:''})<br>${x.error||''}${x.guidance?'<br><small>'+x.guidance+'</small>':''}${x.screenshot_url?` <a href="${x.screenshot_url}${qs}" target="_blank">screenshot</a>`:''}<br><button class="ok" onclick="act('/api/missions/${x.mission_id}/approve')">Approve & Requeue</button><button class="danger" onclick="act('/api/missions/${x.mission_id}/abort')">Abort</button></div>`).join('');}
  document.getElementById('kpis').textContent=JSON.stringify(k,null,2);
  document.getElementById('missions').textContent=JSON.stringify(m,null,2);
  document.getElementById('kb').textContent=JSON.stringify(b,null,2);
  document.getElementById('learning').textContent=JSON.stringify(l,null,2);
  const rd=document.getElementById('repairs');
  if(!r.patches || !r.patches.length){rd.innerHTML='<div class="row">No repair patches.</div>';}
  else{rd.innerHTML=r.patches.map(x=>`<div class="row"><b>${x.patch_id}</b> [${x.status}] — ${x.summary||''}<br><small>red→green: ${x.verification?.red_before_ok?'PASS':'-'}→${x.verification?.green_after_ok?'PASS':'-'} · safety: ${x.verification?.safety_suite_ok?'PASS':'-'}</small>${x.status==='awaiting_approval'?`<br><button class="ok" onclick="act('/api/repairs/${x.patch_id}/approve')">Approve & Merge</button><button class="danger" onclick="act('/api/repairs/${x.patch_id}/reject')">Reject</button>`:''}</div>`).join('');}
  const fd=document.getElementById('failures');
  if(!f.failures.length){fd.innerHTML='<div class="row">No failure bundles.</div>';}
  else{fd.innerHTML=f.failures.map(x=>`<div class="row"><b>${x.app_id}/${x.stamp}</b> — ${x.error_type||''} ${x.has_screenshot?`<a href="/api/failures/${x.app_id}/${x.stamp}/screenshot${qs}" target="_blank">screenshot</a>`:''}</div>`).join('');}
  document.getElementById('traces').textContent=JSON.stringify(t,null,2);
}
refresh();
</script></body></html>"""

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return _HTML

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "service": "webbot-operator", "version": "3.0.0"}

    @app.get("/api/missions")
    def list_missions(status: str | None = None, limit: int = 50) -> dict[str, Any]:
        if not Path(datr_db_path).exists():
            return {"missions": [], "stuck": {}}
        store = SQLiteStateStore(str(datr_db_path))
        try:
            return {
                "missions": store.list_missions(limit=limit, status=status),
                "stuck": store.get_stuck_counts(),
            }
        finally:
            store.close()

    @app.get("/api/paused")
    def list_paused() -> dict[str, Any]:
        if not Path(datr_db_path).exists():
            return {"paused": []}
        store = SQLiteStateStore(str(datr_db_path))
        try:
            rows = store._conn.execute(
                """SELECT m.mission_id, m.name, m.status, m.updated_at,
                          (SELECT error FROM jobs j WHERE j.mission_id=m.mission_id AND j.status LIKE 'paused%' LIMIT 1) AS error
                   FROM missions m
                   WHERE m.status LIKE 'paused%'
                   ORDER BY m.updated_at DESC LIMIT 50"""
            ).fetchall()
            # Match latest failure bundle diagnostics for challenge kind / guidance / screenshot preview
            enriched: list[dict[str, Any]] = []
            recent_bundles: list[dict[str, Any]] = []
            if failed_root.exists():
                for app_dir in sorted(failed_root.iterdir()):
                    if not app_dir.is_dir():
                        continue
                    for sdir in sorted(app_dir.iterdir(), reverse=True)[:5]:
                        dp = sdir / "diagnostics.json"
                        if dp.exists():
                            try:
                                d = json.loads(dp.read_text(encoding="utf-8"))
                                recent_bundles.append({
                                    "app_id": app_dir.name,
                                    "stamp": sdir.name,
                                    "error_type": str(d.get("error_type", "")),
                                    "challenge_kind": str(d.get("challenge_kind", "")),
                                    "guidance": str(d.get("guidance", "")),
                                    "has_screenshot": (sdir / "screenshot.png").exists(),
                                })
                            except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as _exc:
                                log.debug("Ignored error: %r", _exc)
                recent_bundles.sort(key=lambda b: b["stamp"], reverse=True)
            for r in rows:
                item = dict(r)
                match = next((b for b in recent_bundles if b["error_type"] == item["status"]), None)
                if match:
                    item["challenge_kind"] = match["challenge_kind"]
                    item["guidance"] = match["guidance"]
                    if match["has_screenshot"]:
                        item["screenshot_url"] = f"/api/failures/{match['app_id']}/{match['stamp']}/screenshot"
                enriched.append(item)
            return {"paused": enriched}
        finally:
            store.close()

    @app.post("/api/missions/{mission_id}/approve")
    def approve_mission(mission_id: str) -> dict[str, Any]:
        if not Path(datr_db_path).exists():
            raise HTTPException(status_code=404, detail="State database not found")
        store = SQLiteStateStore(str(datr_db_path))
        try:
            if not store.get_mission(mission_id):
                raise HTTPException(status_code=404, detail="Mission not found")
            released = store.release_paused_jobs(mission_id)
            store.update_mission_status(mission_id, "pending")
            _record_fb(mission_id, "approve")
            return {
                "approved": True,
                "mission_id": mission_id,
                "released_jobs": released,
                "resume_command": f"python bot.py mission resume {mission_id}",
            }
        finally:
            store.close()

    @app.post("/api/missions/{mission_id}/abort")
    def abort_mission(mission_id: str) -> dict[str, Any]:
        if not Path(datr_db_path).exists():
            raise HTTPException(status_code=404, detail="State database not found")
        store = SQLiteStateStore(str(datr_db_path))
        try:
            if not store.get_mission(mission_id):
                raise HTTPException(status_code=404, detail="Mission not found")
            store.update_mission_status(mission_id, "aborted")
            _record_fb(mission_id, "abort")
            return {"aborted": True, "mission_id": mission_id}
        finally:
            store.close()

    @app.get("/api/missions/{mission_id}")
    def get_mission(mission_id: str) -> dict[str, Any]:
        if not Path(datr_db_path).exists():
            raise HTTPException(status_code=404, detail="State database not found")
        store = SQLiteStateStore(str(datr_db_path))
        try:
            summary = store.get_mission_summary(mission_id)
            if "error" in summary:
                raise HTTPException(status_code=404, detail=summary["error"])
            return summary
        finally:
            store.close()

    @app.post("/api/missions/reconcile")
    def reconcile_missions() -> dict[str, Any]:
        if not Path(datr_db_path).exists():
            return {"recovered_jobs": 0, "interrupted_missions": 0}
        store = SQLiteStateStore(str(datr_db_path))
        try:
            return store.reconcile_interrupted_missions(max_age_seconds=0)
        finally:
            store.close()

    @app.get("/api/failures")
    def list_failures(limit: int = 20) -> dict[str, Any]:
        if not failed_root.exists():
            return {"failures": []}
        bundles: list[dict[str, Any]] = []
        for app_dir in sorted(failed_root.iterdir()):
            if not app_dir.is_dir():
                continue
            for stamp_dir in sorted(app_dir.iterdir(), reverse=True):
                if not stamp_dir.is_dir():
                    continue
                diag_path = stamp_dir / "diagnostics.json"
                err_type = ""
                if diag_path.exists():
                    try:
                        err_type = str(json.loads(diag_path.read_text(encoding="utf-8")).get("error_type", ""))
                    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as _exc:
                        log.debug("Ignored error: %r", _exc)
                bundles.append({
                    "app_id": app_dir.name,
                    "stamp": stamp_dir.name,
                    "error_type": err_type,
                    "has_screenshot": (stamp_dir / "screenshot.png").exists(),
                })
        bundles.sort(key=lambda x: x["stamp"], reverse=True)
        return {"failures": bundles[:limit]}

    @app.get("/api/failures/{app_id}/{stamp}/screenshot")
    def get_failure_screenshot(app_id: str, stamp: str) -> Any:
        target = (failed_root / app_id / stamp / "screenshot.png").resolve()
        try:
            target.relative_to(failed_root)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid failure path")
        if not target.exists() or not target.is_file():
            raise HTTPException(status_code=404, detail="Screenshot not found")
        return FileResponse(str(target), media_type="image/png")

    @app.get("/api/kpis")
    def get_kpis() -> dict[str, Any]:
        return traces.summarize_kpis()

    @app.get("/api/traces")
    def get_traces(limit: int = 100) -> dict[str, Any]:
        return {"traces": traces.read_recent(limit=limit)}

    @app.get("/api/learning")
    def get_learning() -> dict[str, Any]:
        from core.learning.policy_runtime import is_self_heal_disabled
        ldb = _learning_db()
        if not ldb.exists():
            return {"episodes": 0, "transitions": 0, "mean_episode_reward": 0.0, "active_policy_version": "v1", "kill_switch_active": is_self_heal_disabled(), "top_arms": [], "versions": [], "repair_summary": {"engine_bug_clusters": 0, "awaiting_approval": 0}}
        from core.learning.trajectory_store import TrajectoryStore
        ts = TrajectoryStore(ldb)
        try:
            st = ts.summary_stats()
            st["kill_switch_active"] = is_self_heal_disabled()
            return st
        finally:
            ts.close()

    @app.get("/api/repairs")
    def get_repairs() -> dict[str, Any]:
        ldb = _learning_db()
        if not ldb.exists():
            return {"clusters": [], "patches": []}
        from core.learning.trajectory_store import TrajectoryStore
        ts = TrajectoryStore(ldb)
        try:
            return {"clusters": ts.list_repair_clusters(limit=50), "patches": ts.list_repair_patches(limit=50)}
        finally:
            ts.close()

    @app.get("/api/repairs/{patch_id}")
    def get_repair_detail(patch_id: str) -> dict[str, Any]:
        ldb = _learning_db()
        if not ldb.exists():
            raise HTTPException(status_code=404, detail="Learning DB not found")
        from core.learning.trajectory_store import TrajectoryStore
        ts = TrajectoryStore(ldb)
        try:
            rec = ts.get_repair_patch(patch_id)
            if not rec:
                raise HTTPException(status_code=404, detail="Repair patch not found")
            return rec
        finally:
            ts.close()

    @app.post("/api/repairs/{patch_id}/approve")
    def approve_repair(patch_id: str) -> dict[str, Any]:
        from core.learning.trajectory_store import TrajectoryStore
        from core.repair.sandbox import WorktreeRepairSandbox
        ts = TrajectoryStore(_learning_db())
        try:
            return WorktreeRepairSandbox(".", store=ts).apply_approved_patch(patch_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        finally:
            ts.close()

    @app.post("/api/repairs/{patch_id}/reject")
    def reject_repair(patch_id: str) -> dict[str, Any]:
        from core.learning.trajectory_store import TrajectoryStore
        from core.repair.sandbox import WorktreeRepairSandbox
        ts = TrajectoryStore(_learning_db())
        try:
            return WorktreeRepairSandbox(".", store=ts).reject_patch(patch_id, reason="Rejected via dashboard")
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        finally:
            ts.close()

    @app.get("/api/knowledge")
    def get_knowledge(limit: int = 100) -> dict[str, Any]:
        if not Path(knowledge_db_path).exists():
            return {"bindings": [], "task_plans": []}
        kb = KnowledgeStore(knowledge_db_path)
        try:
            plans = [dict(r) for r in kb._conn.execute("SELECT * FROM task_plans ORDER BY hits DESC LIMIT ?", (limit,)).fetchall()]
            return {"bindings": kb.list_bindings(limit=limit), "task_plans": plans}
        finally:
            kb.close()

    return app
