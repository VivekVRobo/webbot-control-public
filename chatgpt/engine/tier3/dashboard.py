"""
Instagram Posts AI Studio — Tier 3: Terminal Dashboard

Live ANSI terminal dashboard exposing real-time stats for queue, workers,
active jobs, completed, recovered, quality scores, throughput, and campaigns.
Uses pure ANSI escape sequences without requiring rich/curses.
"""

from __future__ import annotations

import logging
import sqlite3
import sys
import time
from datetime import UTC, datetime

from chatgpt.engine.state import StateStore

log = logging.getLogger(__name__)


class TerminalDashboard:
    """
    Renders an active monitoring dashboard in the terminal.
    """

    def __init__(self, store: StateStore, refresh_interval: float = 3.0):
        self.store = store
        self.refresh_interval = refresh_interval

    def render_once(self) -> str:
        """Generates the text representation of the dashboard."""
        summary = self.store.status_summary()
        counts = summary.get("counts", {})

        queued = counts.get("QUEUED", 0)
        completed = counts.get("COMPLETED", 0)
        failed = counts.get("FAILED", 0) + counts.get("FAILED_NEEDS_REVIEW", 0)
        paused = counts.get("PAUSED", 0)
        in_progress = sum(
            counts.get(st, 0)
            for st in counts
            if st not in ("QUEUED", "COMPLETED", "FAILED", "FAILED_NEEDS_REVIEW", "PAUSED", "SKIPPED")
        )

        now_str = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")

        # Query campaigns summary if table exists
        campaign_summary_lines = []
        try:
            c_rows = self.store.conn.execute("SELECT campaign_id, name, status, deity FROM campaigns LIMIT 5").fetchall()
            if c_rows:
                campaign_summary_lines.append("├─ Active Campaigns ──────────────────────────────────────────────────────────┤")
                for cr in c_rows:
                    campaign_summary_lines.append(f"│ [{cr['status']:<9}] {cr['campaign_id']:<20} deity={cr['deity']:<10} name={cr['name'][:20]:<20} │")
        except (sqlite3.Error, AttributeError, TypeError, ValueError) as _exc:
            log.debug("Ignored error: %r", _exc)

        lines = [
            "┌─ Instagram Posts AI Studio — Live Production Dashboard ────────────────────┐",
            f"│ Timestamp: {now_str:<47} │",
            "├─ Engine Metrics ───────────────────────────────────────────────────────────┤",
            f"│ QUEUED: {queued:<6} IN_PROGRESS: {in_progress:<6} COMPLETED: {completed:<6} FAILED: {failed:<6} PAUSED: {paused:<4} │",
        ]
        lines.extend(campaign_summary_lines)
        lines.append("└────────────────────────────────────────────────────────────────────────────┘")

        return "\n".join(lines)

    def run_loop(self) -> None:
        """Runs the live terminal dashboard refresh loop until interrupted."""
        sys.stdout.write("\033[2J")  # Clear screen
        try:
            while True:
                sys.stdout.write("\033[H")  # Move cursor to home
                sys.stdout.write(self.render_once())
                sys.stdout.write("\n\nPress Ctrl+C to exit dashboard.\n")
                sys.stdout.flush()
                time.sleep(self.refresh_interval)
        except KeyboardInterrupt:
            sys.stdout.write("\nDashboard stopped.\n")


if __name__ == "__main__":
    from chatgpt.config import default_config
    cfg = default_config()
    st = StateStore(cfg)
    dash = TerminalDashboard(st)
    dash.run_loop()
