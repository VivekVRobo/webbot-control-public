"""
Instagram Posts AI Studio – Shared Browser via CDP

Allows multiple CLI processes to share ONE Chrome window:
  • Worker 1 launches Chrome with remote debugging enabled (--remote-debugging-port).
  • Worker 2 connects to the same Chrome via CDP and opens a new tab.

Both workers share the same cookies/session → all authenticated automatically.
Each worker operates in its own separate tab → no interference.
"""

from __future__ import annotations

import json
import socket
from pathlib import Path

from chatgpt.config import EngineConfig

# Default CDP port used by the shared browser
DEFAULT_CDP_PORT = 9222
_CDP_INFO_FILE = "cdp_endpoint.json"


def _port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _cdp_info_path(config: EngineConfig) -> Path:
    return config.state_dir / _CDP_INFO_FILE


def save_cdp_info(config: EngineConfig, port: int, ws_endpoint: str) -> None:
    """Save CDP connection info so other workers can find the browser."""
    info = {"port": port, "ws_endpoint": ws_endpoint, "pid": __import__("os").getpid()}
    path = _cdp_info_path(config)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(info), encoding="utf-8")


def load_cdp_info(config: EngineConfig) -> dict | None:
    """Load CDP connection info saved by the primary worker."""
    path = _cdp_info_path(config)
    if not path.exists():
        return None
    try:
        info = json.loads(path.read_text(encoding="utf-8"))
        # Verify the port is still alive
        if _port_in_use(info["port"]):
            return info
        # Stale info – browser is gone
        path.unlink(missing_ok=True)
        return None
    except (OSError, KeyError, json.JSONDecodeError, TypeError, ValueError):
        return None


def cleanup_cdp_info(config: EngineConfig) -> None:
    """Remove CDP info file when the primary worker shuts down."""
    _cdp_info_path(config).unlink(missing_ok=True)
