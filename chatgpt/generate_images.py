from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from chatgpt.config import default_config
from chatgpt.engine.browser import BrowserController
from chatgpt.engine.cluster import WorkerCluster
from chatgpt.engine.formats import FormatResolver
from chatgpt.engine.jobs import JobManager
from chatgpt.engine.locking import EngineLock, EngineLockedError
from chatgpt.engine.state import StateStore


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="ChatGPT Automation — Production Image Generation Engine")
    p.add_argument("--source", action="append", choices=["all", "generated_batch"], default=[],
                   help="Input source. Default: generated_batch.")
    p.add_argument("--topic", "--category", dest="topic", help="Filter jobs by category or topic")
    p.add_argument("--deity", help="Optional subject filter (alias for topic)")
    p.add_argument("--format", help="Preset format (feed [4:5], reels [9:16], square [1:1], wallpaper [16:9])")
    p.add_argument("--aspect-ratio", help="Explicit aspect ratio override (e.g. 4:5, 9:16, 16:9, 1:1)")
    p.add_argument("--workers", type=int, default=1, help="Number of concurrent worker instances (default: 1)")
    p.add_argument("--count", type=int, help="Maximum eligible jobs to process")
    p.add_argument("--job", help="Execute one job ID")
    p.add_argument("--resume", action="store_true", default=True, help="Resume queued work (default)")
    p.add_argument("--retry-failed", action="store_true", help="Include retryable failed jobs")
    p.add_argument("--duplicates", choices=["ask", "skip", "generate"], default="ask")
    p.add_argument("--max-per-chat", type=int, help="Maximum images per chat session before opening a new chat (default: 15)")
    p.add_argument("--delay", type=float, help="Delay in seconds between image generations and on retries (default: 5.0)")
    p.add_argument("--pre-send-delay", type=float, default=6.0, help="Delay in seconds after entering prompt before clicking Send/Enter (default: 6.0)")
    p.add_argument("--dry-run", action="store_true", help="Run complete preflight without launching ChatGPT")
    p.add_argument("--safe", action="store_true", help="Process at most one eligible job")
    p.add_argument("--status", action="store_true", help="Read-only engine status")
    p.add_argument("--doctor", action="store_true", help="Verify database, source inputs, and Playwright without opening ChatGPT")
    p.add_argument("--dashboard", action="store_true", help="Start real-time terminal monitoring dashboard")
    p.add_argument("--failure-report", action="store_true", help="Generate historical failure learning and intelligence report")
    p.add_argument("--batch-path", help="Direct path to custom prompt JSON batch file")
    p.add_argument("--worker-id", help="Worker instance identifier for browser profile isolation (e.g. worker1, worker2)")
    p.add_argument("--campaign", help="Execute work assigned to specific campaign ID")
    p.add_argument("--pause-campaign", help="Pause campaign execution")
    p.add_argument("--resume-campaign", help="Resume paused campaign execution")
    p.add_argument("--cancel-campaign", help="Cancel queued jobs in campaign")
    p.add_argument("--export-campaign", help="Export campaign manifest CSV and artifact inventory JSON")
    p.add_argument("--browser", choices=["chrome", "brave", "edge", "msedge", "chromium"], default=None,
                   help="Browser engine to use (chrome, brave, edge, chromium)")
    p.add_argument("--output-dir", help="Custom folder destination to download generated images into")
    p.add_argument("--profile", help="Custom browser profile directory path")
    p.add_argument("--cdp", type=int, nargs="?", const=9222, default=None,
                   help="Connect to existing browser over CDP port (default: 9222)")
    p.add_argument("--system-profile", action="store_true",
                   help="Use regular everyday system browser profile without automated test flags")
    return p


def main() -> int:
    args = parser().parse_args()
    import os
    if args.topic and not args.deity:
        args.deity = args.topic
    if args.batch_path:
        os.environ["POSTS_BATCH_PATH"] = args.batch_path
    if args.deity:
        os.environ["POSTS_TOPIC"] = str(args.deity)
        # Support comma-separated categories for multi-worker routing
        if "," in str(args.deity):
            args.deity = [d.strip() for d in str(args.deity).split(",")]

    # Validate format and aspect ratio presets early
    resolved_format_spec = None
    if args.format or args.aspect_ratio:
        try:
            resolved_format_spec = FormatResolver.resolve(format_name=args.format, aspect_ratio=args.aspect_ratio)
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2

    config_overrides = {}
    if args.max_per_chat is not None:
        config_overrides["max_images_per_chat"] = args.max_per_chat
    if args.delay is not None:
        config_overrides["inter_prompt_delay_seconds"] = args.delay
    if args.pre_send_delay is not None:
        config_overrides["pre_send_delay_seconds"] = args.pre_send_delay
    if resolved_format_spec:
        config_overrides["default_aspect_ratio"] = resolved_format_spec.ratio_str
    if getattr(args, "browser", None):
        config_overrides["browser_name"] = args.browser
    if getattr(args, "output_dir", None):
        config_overrides["custom_output_dir"] = Path(args.output_dir)
    if getattr(args, "profile", None):
        config_overrides["custom_profile_dir"] = Path(args.profile)
    if getattr(args, "cdp", None) is not None:
        config_overrides["cdp_port"] = args.cdp
    if getattr(args, "system_profile", False):
        config_overrides["use_system_profile"] = True

    config = default_config(**config_overrides)
    config.ensure_runtime_dirs()
    store = StateStore(config)
    if args.batch_path and not args.source:
        sources = ["generated_batch"]
    else:
        sources = args.source or ["all"]
    try:
        if args.pause_campaign:
            from chatgpt.engine.tier3.batch_controller import BatchController
            bc = BatchController(store.conn)
            bc.pause(args.pause_campaign)
            print(json.dumps({"status": "PAUSED", "campaign_id": args.pause_campaign}, indent=2))
            return 0

        if args.resume_campaign:
            from chatgpt.engine.tier3.batch_controller import BatchController
            bc = BatchController(store.conn)
            bc.resume(args.resume_campaign)
            print(json.dumps({"status": "RESUMED", "campaign_id": args.resume_campaign}, indent=2))
            return 0

        if args.cancel_campaign:
            from chatgpt.engine.tier3.batch_controller import BatchController
            bc = BatchController(store.conn)
            cancelled = bc.cancel(args.cancel_campaign)
            print(json.dumps({"status": "CANCELLED", "campaign_id": args.cancel_campaign, "jobs_cancelled": cancelled}, indent=2))
            return 0

        if args.export_campaign:
            from chatgpt.engine.tier3.batch_controller import BatchController
            bc = BatchController(store.conn)
            manifest, inventory = bc.export(args.export_campaign, config.runs_dir / "exports")
            print(json.dumps({"status": "EXPORTED", "campaign_id": args.export_campaign, "manifest": str(manifest), "inventory": str(inventory)}, indent=2))
            return 0

        if args.dashboard:
            from chatgpt.engine.tier3.dashboard import TerminalDashboard
            dashboard = TerminalDashboard(store, refresh_interval=config.dashboard_refresh_seconds)
            dashboard.run_loop()
            return 0

        if args.failure_report:
            from chatgpt.engine.tier2.failure_learner import HistoricalFailureLearner
            learner = HistoricalFailureLearner(store.conn, config.runs_dir)
            report = learner.analyze()
            report_path = learner.save(report)
            print(json.dumps({"report_path": str(report_path), "report": json.loads(json.dumps(report.__dict__))}, indent=2, ensure_ascii=False))
            return 0

        if args.status:
            print(json.dumps(store.status_summary(), indent=2, ensure_ascii=False))
            return 0

        if args.doctor:
            manager = JobManager(config, store)
            loads, prepared = manager.prepare(sources)
            health = {
                "database": store.health_check(),
                "playwright_chromium_available": BrowserController.chromium_available(),
                "sources": [{"type": load.snapshot.source_type, "count": len(load.jobs), "warning": load.warning}
                            for load in loads],
                "prepared": prepared,
            }
            health["ok"] = health["database"]["ok"] and health["playwright_chromium_available"] and not any(
                source["warning"] for source in health["sources"]
            )
            print(json.dumps(health, indent=2, ensure_ascii=False))
            return 0 if health["ok"] else 2

        if args.dry_run:
            manager = JobManager(config, store)
            loads, prepared = manager.prepare(sources)
            preflight = {"sources": [{"type": load.snapshot.source_type, "path": str(load.snapshot.source_path),
                                        "sha256": load.snapshot.sha256, "count": len(load.jobs), "warning": load.warning}
                                       for load in loads], "prepared": prepared, "workers": args.workers, "deity": args.deity}
            print(json.dumps(preflight, indent=2, ensure_ascii=False))
            return 0

        # Multi-worker cluster execution
        if args.workers and args.workers > 1:
            # First ensure jobs from all sources are prepared into the database
            manager = JobManager(config, store)
            manager.prepare(sources)

            cluster = WorkerCluster(config, num_workers=args.workers)
            result = cluster.run_cluster(
                sources=sources,
                count=args.count,
                deity=args.deity,
                retry_failed=args.retry_failed,
                duplicate_policy=args.duplicates,
                safe=args.safe,
                format_name=args.format,
                delay=args.delay,
                max_per_chat=args.max_per_chat,
            )
            print(json.dumps(result, indent=2, ensure_ascii=False))
            return 0 if result["status"] == "COMPLETED" else 2

        lock_file = config.lock_path.with_name(f"engine_{args.worker_id}.lock") if args.worker_id else config.lock_path
        prof_dir = config.profile_dir  # Always use the primary profile; workers share it via separate tabs
        with EngineLock(lock_file, prof_dir, "1.1.0"):
            manager = JobManager(config, store)
            result = manager.run(sources=sources, count=args.count, job_id=args.job, retry_failed=args.retry_failed,
                                 duplicate_policy=args.duplicates, safe=args.safe, deity=args.deity,
                                 campaign_id=args.campaign, worker_id_override=args.worker_id)
            print(json.dumps(result, indent=2, ensure_ascii=False))
            return 0 if result["status"] == "COMPLETED" else 2
    except (EngineLockedError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    finally:
        store.close()


if __name__ == "__main__":
    raise SystemExit(main())
