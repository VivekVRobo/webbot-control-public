"""Two-way opt-in Telegram Bot API long-polling relay restricted strictly to TELEGRAM_CHAT_ID."""
from __future__ import annotations

import logging
import os
import time
from pathlib import Path
from typing import Any

from core.state.sqlite_store import SQLiteStateStore

log = logging.getLogger("core.notifications.telegram_relay")


class TelegramRelay:
    """Authorized operator command relay for /status, /paused, /approve <id>, and /abort <id>."""

    def __init__(
        self,
        *,
        bot_token: str | None = None,
        allowed_chat_id: str | None = None,
        datr_db_path: str | Path = Path("data") / "datr_state.db",
        learning_db_path: str | Path | None = None,
        http_timeout: float = 35.0,
    ):
        self.bot_token = (bot_token if bot_token is not None else os.getenv("TELEGRAM_BOT_TOKEN", "")).strip()
        self.allowed_chat_id = str(
            allowed_chat_id if allowed_chat_id is not None else os.getenv("TELEGRAM_CHAT_ID", "")
        ).strip()
        self.datr_db_path = Path(datr_db_path)
        self.learning_db_path = Path(learning_db_path) if learning_db_path is not None else None
        self.http_timeout = http_timeout
        self._offset = 0

    def _record_fb(self, mission_id: str, signal: str) -> None:
        try:
            from core.learning import trajectory_store as ts_mod
            dbp = self.learning_db_path if self.learning_db_path is not None else Path(ts_mod.DEFAULT_LEARNING_DB)
            ts = ts_mod.TrajectoryStore(dbp)
            try:
                ts.record_human_feedback(signal=signal, mission_id=mission_id, source="telegram")
            finally:
                ts.close()
        except Exception as _exc:  # noqa: BLE001
            log.debug("Ignored error: %r", _exc)

    @property
    def configured(self) -> bool:
        return bool(self.bot_token and self.allowed_chat_id)

    def _api(self, method: str) -> str:
        return f"https://api.telegram.org/bot{self.bot_token}/{method}"

    def _open_store(self) -> SQLiteStateStore | None:
        if not self.datr_db_path.exists():
            return None
        return SQLiteStateStore(str(self.datr_db_path))

    def dispatch_command(self, text: str) -> str:
        """Executes an already-authorized command string and returns a concise operator reply."""
        parts = (text or "").strip().split()
        if not parts:
            return "Empty command. Send /help for available commands."
        cmd = parts[0].split("@")[0].lower()

        if cmd in ("/start", "/help"):
            return (
                "WebBot Operator Relay\n"
                "/status - mission counts & stuck state\n"
                "/paused - list paused HITL missions\n"
                "/approve <mission_id> - requeue paused mission\n"
                "/abort <mission_id> - abort mission\n"
                "/repairs - list code-repair patches awaiting approval\n"
                "/repair_approve <patch_id> - merge approved patch\n"
                "/repair_reject <patch_id> - reject & drop repair branch\n"
                "/rollback <version_id> - roll back active RL policy"
            )

        if cmd == "/repairs":
            from core.learning import trajectory_store as ts_mod
            ts = ts_mod.TrajectoryStore(self.learning_db_path if self.learning_db_path is not None else Path(ts_mod.DEFAULT_LEARNING_DB))
            try:
                patches = ts.list_repair_patches(status="awaiting_approval", limit=15)
                if not patches:
                    return "No repair patches awaiting approval."
                return "\n".join(f"- {p['patch_id']}: {p['summary']} (/repair_approve {p['patch_id']} | /repair_reject {p['patch_id']})" for p in patches)
            finally:
                ts.close()

        if cmd in ("/repair_approve", "/repair_reject"):
            if len(parts) < 2:
                return f"Usage: {cmd} <patch_id>"
            from core.learning import trajectory_store as ts_mod
            from core.repair.sandbox import WorktreeRepairSandbox
            ts = ts_mod.TrajectoryStore(self.learning_db_path if self.learning_db_path is not None else Path(ts_mod.DEFAULT_LEARNING_DB))
            try:
                sb = WorktreeRepairSandbox(".", store=ts)
                if cmd == "/repair_approve":
                    out = sb.apply_approved_patch(parts[1].strip())
                    return f"Applied repair patch {out['patch_id']} ({out['branch_name']})."
                out = sb.reject_patch(parts[1].strip(), reason="Rejected via Telegram")
                return f"Rejected repair patch {out['patch_id']}."
            except Exception as exc:  # noqa: BLE001
                return f"Repair command failed: {exc}"
            finally:
                ts.close()

        if cmd == "/rollback":
            if len(parts) < 2:
                return "Usage: /rollback <version_id>"
            from core.learning import trajectory_store as ts_mod
            ts = ts_mod.TrajectoryStore(self.learning_db_path if self.learning_db_path is not None else Path(ts_mod.DEFAULT_LEARNING_DB))
            try:
                out = ts.rollback_to(parts[1].strip())
                return f"Rolled back active RL policy to {out['version_id']}."
            except Exception as exc:  # noqa: BLE001
                return f"Rollback failed: {exc}"
            finally:
                ts.close()

        store = self._open_store()
        if store is None:
            return f"State database not found: {self.datr_db_path}"
        try:
            if cmd == "/status":
                missions = store.list_missions(limit=10)
                stuck = store.get_stuck_counts()
                lines = [f"Stuck: {stuck}", f"Recent missions ({len(missions)}):"]
                for m in missions[:6]:
                    lines.append(f"- {m['mission_id']} [{m['status']}] {m['name']}")
                return "\n".join(lines)

            if cmd == "/paused":
                rows = store._conn.execute(
                    """SELECT m.mission_id, m.status,
                              (SELECT error FROM jobs j WHERE j.mission_id=m.mission_id AND j.status LIKE 'paused%' LIMIT 1) AS error
                       FROM missions m WHERE m.status LIKE 'paused%'
                       ORDER BY m.updated_at DESC LIMIT 15"""
                ).fetchall()
                if not rows:
                    return "No paused missions."
                lines = []
                for r in rows:
                    tag = r["status"].replace("paused_", "").upper()
                    lines.append(f"- [{tag}] {r['mission_id']} ({r['status']}): {r['error'] or ''}\n  Reply /approve {r['mission_id']} or /abort {r['mission_id']}")
                return "\n".join(lines)

            if cmd == "/approve":
                if len(parts) < 2:
                    return "Usage: /approve <mission_id>"
                mid = parts[1].strip()
                if not store.get_mission(mid):
                    return f"Mission not found: {mid}"
                released = store.release_paused_jobs(mid)
                store.update_mission_status(mid, "pending")
                self._record_fb(mid, "approve")
                return f"Approved {mid} (released {released} job(s)).\nResume: python bot.py mission resume {mid}"

            if cmd == "/abort":
                if len(parts) < 2:
                    return "Usage: /abort <mission_id>"
                mid = parts[1].strip()
                if not store.get_mission(mid):
                    return f"Mission not found: {mid}"
                store.update_mission_status(mid, "aborted")
                self._record_fb(mid, "abort")
                return f"Aborted {mid}."

            return f"Unknown command: {cmd}. Send /help for available commands."
        finally:
            store.close()

    def handle_update(self, update: dict[str, Any]) -> tuple[str, str] | None:
        """Validates sender chat_id strictly and returns (chat_id, reply_text) or None if ignored/unauthorized."""
        upd_id = update.get("update_id")
        if isinstance(upd_id, int) and upd_id >= self._offset:
            self._offset = upd_id + 1

        msg = update.get("message") or update.get("edited_message")
        if not isinstance(msg, dict):
            return None
        chat_id = str((msg.get("chat") or {}).get("id", "")).strip()
        text = str(msg.get("text") or "").strip()
        if not chat_id or not text:
            return None

        if not self.allowed_chat_id or chat_id != self.allowed_chat_id:
            log.warning("TELEGRAM_UNAUTHORIZED_CHAT chat_id=%s", chat_id)
            return None

        reply = self.dispatch_command(text)
        return (chat_id, reply)

    def send_reply(self, chat_id: str, text: str) -> bool:
        import httpx
        try:
            resp = httpx.post(
                self._api("sendMessage"),
                json={"chat_id": chat_id, "text": text[:3900]},
                timeout=10.0,
            )
            return 200 <= resp.status_code < 300
        except Exception as exc:  # noqa: BLE001
            log.debug("TELEGRAM_SEND_FAILED error=%r", exc)
            return False

    def poll_once(self, *, timeout_seconds: int = 25) -> int:
        """Fetches and handles one long-poll batch; returns count of authorized replies sent."""
        if not self.configured:
            raise RuntimeError("TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID must be set.")
        import httpx
        resp = httpx.get(
            self._api("getUpdates"),
            params={"offset": self._offset, "timeout": timeout_seconds},
            timeout=max(self.http_timeout, timeout_seconds + 10),
        )
        resp.raise_for_status()
        payload = resp.json()
        handled = 0
        for upd in payload.get("result") or []:
            out = self.handle_update(upd)
            if out is not None:
                cid, reply = out
                if self.send_reply(cid, reply):
                    handled += 1
        return handled

    def serve_forever(self, *, poll_timeout: int = 25, retry_delay: float = 2.0) -> None:
        if not self.configured:
            raise RuntimeError("TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID must be set.")
        log.info("TelegramRelay started (allowed_chat_id=%s)", self.allowed_chat_id)
        try:
            while True:
                try:
                    self.poll_once(timeout_seconds=poll_timeout)
                except KeyboardInterrupt:
                    raise
                except Exception as exc:  # noqa: BLE001
                    log.warning("TELEGRAM_POLL_ERROR error=%r", exc)
                    time.sleep(retry_delay)
        except KeyboardInterrupt:
            log.info("TelegramRelay stopped.")
