"""CLI command handlers: ops."""
from __future__ import annotations

import argparse
import json
import logging
import sys

from core.errors import SQLITE_ERRORS

log = logging.getLogger(__name__)

def cmd_dashboard(args: argparse.Namespace) -> int:
    import uvicorn

    from core.server.dashboard import create_app
    app = create_app()
    uvicorn.run(app, host="127.0.0.1", port=getattr(args, "port", 8765))
    return 0


def cmd_mcp(args: argparse.Namespace) -> int:
    from core.server.mcp_server import WebBotMCPServer
    WebBotMCPServer().serve_stdio()
    return 0


def cmd_telegram_relay(args: argparse.Namespace) -> int:
    from core.notifications.telegram_relay import TelegramRelay
    relay = TelegramRelay(datr_db_path=getattr(args, "db", "data/datr_state.db"))
    if not relay.configured:
        print("Error: set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID before starting telegram-relay.", file=sys.stderr)
        return 2
    relay.serve_forever(poll_timeout=getattr(args, "poll_timeout", 25))
    return 0


def cmd_desktop(args: argparse.Namespace) -> int:
    from core.desktop import DesktopSafetyGate, UIAPerceiver, WindowManager
    dc = getattr(args, "desktop_command", None)
    if dc == "list":
        wins = [w.to_dict() for w in WindowManager.list_windows()]
        print(json.dumps({"windows": wins}, indent=2))
        return 0
    if dc == "inspect":
        snap = UIAPerceiver.capture(args.window, max_elements=getattr(args, "max_elements", 60))
        print(json.dumps({
            "window_title": snap.window_title,
            "window_handle": snap.window_handle,
            "elements": [e.to_dict() for e in snap.elements],
        }, indent=2))
        return 0
    if dc == "do":
        from core.desktop import DesktopPlanCache, DesktopPlanner
        from core.notifications.notifier import CompositeNotifier
        gate = DesktopSafetyGate(dry_run=bool(getattr(args, "dry_run", False)), confirm_irreversible=True)
        approved = bool(getattr(args, "yes", False))
        win = WindowManager.find_window(args.window)
        if win is None and getattr(args, "launch", None):
            _, win = WindowManager.launch(
                args.launch,
                wait_title=args.window,
                safety_gate=gate,
                operator_approved=approved,
            )
        if win is None:
            print(json.dumps({"success": False, "error": f"Window not found: {args.window}"}, indent=2))
            return 1
        d_cache = None if getattr(args, "no_cache", False) else DesktopPlanCache()
        d_ts = None
        d_bandit = None
        if not getattr(args, "no_learning", False):
            try:
                from core.learning import ThompsonBandit, TrajectoryStore
                d_ts = TrajectoryStore()
                d_bandit = ThompsonBandit(d_ts)
            except SQLITE_ERRORS:
                d_ts = None
                d_bandit = None
        try:
            res = DesktopPlanner(
                safety_gate=gate,
                plan_cache=d_cache,
                notifier=CompositeNotifier(),
                trajectory_store=d_ts,
                bandit=d_bandit,
            ).run(
                win,
                args.goal,
                operator_approved=approved,
                no_cache=bool(getattr(args, "no_cache", False)),
                replan=bool(getattr(args, "replan", False)),
            )
        finally:
            if d_ts is not None:
                d_ts.close()
            if d_cache is not None:
                d_cache.close()
        print(json.dumps(res.__dict__, indent=2))
        return 0 if res.success else 1
    print("Usage: python bot.py desktop <list|inspect|do>", file=sys.stderr)
    return 2


