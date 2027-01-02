"""CLI argument parser definitions."""
from __future__ import annotations

import argparse

_NATIVE_BROWSERS = ("chrome", "brave", "edge", "msedge")
_PLAYWRIGHT_BROWSERS = (*_NATIVE_BROWSERS, "chromium")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="bot",
        description="Web Automation Engine — Master Control Gateway for Web Applications",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--browser", choices=_NATIVE_BROWSERS, default="chrome",
                   help="Browser engine to use (chrome, brave, edge). Default: chrome.")
    p.add_argument("--account", default="default", help="Account workspace/profile (default: 'default', e.g. 'share1', 'share2', 'work')")
    p.add_argument("--profile", default=None, help="Custom profile name (e.g. 'work') or custom folder path")
    p.add_argument("--shared", action="store_true", default=True, help="Use unified shared profile across all apps (default: True)")
    p.add_argument("--isolated", action="store_true", help="Use isolated per-app profile instead of unified shared profile")
    p.add_argument("--headless", action="store_true", help="Run browser in headless mode")
    p.add_argument("--verbose", "-v", action="store_true", help="Enable verbose logging")

    sub = p.add_subparsers(dest="command", help="Master commands")

    # 1. list
    sub.add_parser("list", help="List all registered web app bots")

    # 2. scaffold
    scaffold_p = sub.add_parser("scaffold", help="Generate a new bot adapter")
    scaffold_p.add_argument("--app", required=True, help="App ID (e.g. perplexity, notion)")
    scaffold_p.add_argument("--category", default="ai", help="Category (e.g. ai, productivity, social)")
    scaffold_p.add_argument("--name", help="Display name (e.g. 'Perplexity AI')")
    scaffold_p.add_argument("--url", help="Default application URL")

    # 3. doctor (all bots or fast --system diagnostics)
    doc_p = sub.add_parser("doctor", help="Run health check across all installed bots (or --system for fast DB/lock/env audit)")
    doc_p.add_argument("--system", action="store_true", help="Fast offline audit: DB stuck rows, browsers, locks, traces, dependencies")
    doc_p.add_argument("--reconcile-stale", action="store_true", help="With --system: reconcile expired/orphaned running rows in datr_state.db")
    doc_p.add_argument("--shared", action="store_true", default=True, help="Check bots against shared profile (default: True)")
    doc_p.add_argument("--isolated", action="store_true", help="Check bots against isolated per-app profiles")
    doc_p.add_argument("--profile", default=None, help="Check bots against a custom profile")

    # 4. login (master shared browser login)
    login_p = sub.add_parser("login", help="Open master browser to authenticate accounts (Google, Claude, ChatGPT, etc.)")
    login_p.add_argument("--url", default="https://accounts.google.com/", help="Initial sign-in URL to load (default: Google sign-in)")
    login_p.add_argument("--shared", action="store_true", default=True, help="Store in shared profile (default: True)")
    login_p.add_argument("--isolated", action="store_true", help="Use isolated profile")
    login_p.add_argument("--profile", default=None, help="Target profile name or directory")

    # 5. run: bot <app> <action>
    run_p = sub.add_parser("run", help="Execute an action on a specific bot")
    run_p.add_argument("app", help="Application ID (e.g. chatgpt, claude, gemini)")
    run_p.add_argument("action", help="Action to execute (send, stream, login, doctor, upload, switch_model, new_chat, history, export, etc.)")
    run_p.add_argument("payload", nargs="?", default="", help="Message, prompt, model name, or file path")
    run_p.add_argument("extra_args", nargs="*", default=[], help="Additional arguments for action (e.g. field value for type)")
    run_p.add_argument("--stream", action="store_true", help="Stream response tokens")
    run_p.add_argument("--model", help="Specific model to request")
    run_p.add_argument("--timeout", type=float, default=300.0, help="Action timeout in seconds")
    run_p.add_argument("--wait", type=float, default=0.0, help="Optional seconds to wait for slow SPA hydration during doctor (stops immediately on login/Cloudflare)")
    run_p.add_argument("--shared", action="store_true", default=True, help="Use unified shared browser profile (default: True)")
    run_p.add_argument("--isolated", action="store_true", help="Use isolated per-app profile instead of shared profile")
    run_p.add_argument("--profile", default=None, help="Custom profile name or directory")
    run_p.add_argument("--browser", choices=_NATIVE_BROWSERS, default=None, help="Browser engine")
    run_p.add_argument("--headless", action="store_true", help="Run browser in headless mode")
    run_p.add_argument("--account", default="default", help="Account profile to use (default: 'default', e.g. 'share1', 'share2')")
    run_p.add_argument("--copy-code", action="store_true", help="Automatically copy extracted code blocks to Windows clipboard")
    run_p.add_argument("--save-code", help="Save extracted code blocks directly to specified file path")
    run_p.add_argument("--keep-open", action="store_true", help="Keep browser window open after executing action so you can see it")
    run_p.add_argument("--slow-mo", type=int, default=0, help="Slow down browser operations by milliseconds (e.g. 500)")
    run_p.add_argument("--watch", action="store_true", help="Watch mode: slows down operations by 500ms and keeps browser window open")

    # 6. inspect: bot inspect <url>
    inspect_p = sub.add_parser("inspect", help="Inspect any URL and extract its interactive elements")
    inspect_p.add_argument("url", help="Target website URL to inspect")
    inspect_p.add_argument("--browser", choices=_PLAYWRIGHT_BROWSERS, default=None, help="Browser engine")
    inspect_p.add_argument("--headless", action="store_true", help="Run browser in headless mode")
    inspect_p.add_argument("--profile-only", action="store_true", help="Print detected composable SiteProfile & active playbooks as JSON")

    # 7. auto: bot auto <url> "<instruction>"
    auto_p = sub.add_parser("auto", help="Execute an autonomous instruction on any arbitrary website")
    auto_p.add_argument("url", help="Target website URL")
    auto_p.add_argument("instruction", help="Natural language instruction (e.g. 'click Sign in', 'search for python')")
    auto_p.add_argument("--browser", choices=_PLAYWRIGHT_BROWSERS, default=None, help="Browser engine")
    auto_p.add_argument("--headless", action="store_true", help="Run browser in headless mode")
    auto_p.add_argument("--shared", action="store_true", default=True, help="Use unified shared browser profile (default: True)")
    auto_p.add_argument("--isolated", action="store_true", help="Use isolated per-app profile")
    auto_p.add_argument("--profile", default=None, help="Custom profile directory or name")

    # 8. chain: bot chain <app> <actions...>
    chain_p = sub.add_parser("chain", help="Execute a chain of actions on a web app")
    chain_p.add_argument("app", help="Application ID (e.g. wikipedia, github)")
    chain_p.add_argument(
        "actions", nargs="+",
        help="Actions: navigate URL | type SELECTOR TEXT | click TARGET | wait STRATEGY | scrape SELECTOR | screenshot",
    )
    chain_p.add_argument("--browser", choices=_PLAYWRIGHT_BROWSERS, default=None, help="Browser engine")
    chain_p.add_argument("--headless", action="store_true", help="Run browser in headless mode")
    chain_p.add_argument("--shared", action="store_true", default=True, help="Use shared profile (default: True)")
    chain_p.add_argument("--isolated", action="store_true", help="Use isolated per-app profile")
    chain_p.add_argument("--profile", default=None, help="Custom profile")
    chain_p.add_argument("--account", default="default", help="Account profile (default: 'default', e.g. 'share1', 'share2')")
    chain_p.add_argument("--watch", action="store_true", help="Watch mode: visible browser + slow operations")
    chain_p.add_argument("--output", default="./output", help="Output directory for extracted artifacts")

    # 9. workflow: bot workflow <name> --param value
    wf_p = sub.add_parser("workflow", help="Run a named workflow template")
    wf_p.add_argument("name", help="Workflow name (e.g. chatgpt_generate_image, gmail_send)")
    wf_p.add_argument("--preview", action="store_true", help="Print a JSON outline offline without running any steps")
    wf_p.add_argument("--browser", choices=_PLAYWRIGHT_BROWSERS, default=None, help="Browser engine")
    wf_p.add_argument("--headless", action="store_true", help="Run browser in headless mode")
    wf_p.add_argument("--shared", action="store_true", default=True, help="Use shared profile (default: True)")
    wf_p.add_argument("--isolated", action="store_true", help="Use isolated per-app profile")
    wf_p.add_argument("--profile", default=None, help="Custom profile")
    wf_p.add_argument("--account", default="default", help="Account profile (default: 'default', e.g. 'share1', 'share2')")
    wf_p.add_argument("--output", default="./output", help="Output directory")
    wf_p.add_argument("--var", action="append", default=[], help="Variables as key=value (repeatable)")

    # 10. batch: bot batch <workflow> --input file.csv --workers N
    batch_p = sub.add_parser("batch", help="Run a workflow in batch mode with multiple inputs")
    batch_p.add_argument("name", help="Workflow name")
    batch_p.add_argument("--input", required=True, help="Input file (CSV or JSON) with one row per job")
    batch_p.add_argument("--workers", type=int, default=1, help="Number of concurrent workers")
    batch_p.add_argument("--accounts", default=None, help="Optional comma-separated account names (e.g. work,personal) for multi-process parallel batching")
    batch_p.add_argument("--browser", choices=_PLAYWRIGHT_BROWSERS, default=None, help="Browser engine")
    batch_p.add_argument("--headless", action="store_true", default=True, help="Run headless (default for batch)")
    batch_p.add_argument("--headed", action="store_true", help="Run batch visibly (overrides --headless, useful for Cloudflare-gated apps)")
    batch_p.add_argument("--async-tabs", action="store_true", help="Use playwright.async_api overlapping multi-tab execution inside 1 context")
    batch_p.add_argument("--shared", action="store_true", default=True, help="Use shared profile (default: True)")
    batch_p.add_argument("--isolated", action="store_true", help="Use isolated per-app profile")
    batch_p.add_argument("--profile", default=None, help="Custom profile")
    batch_p.add_argument("--account", default="default", help="Account profile (default: 'default', e.g. 'share1', 'share2')")
    batch_p.add_argument("--output", default="./output", help="Output directory")
    batch_p.add_argument("--failure-budget", type=int, default=5, help="Max consecutive failures before abort")

    camp_p = sub.add_parser("campaign", help="Run a resumable batch campaign across any URL or registered app (reuses MissionRunner/RateLimiter/SafetyGate)")
    camp_p.add_argument("--manifest", required=True, help="Input manifest file (JSON, JSONL, or CSV)")
    camp_p.add_argument("--url", default="", help="Default target URL if manifest rows omit 'url'")
    camp_p.add_argument("--goal-template", default="", help="Optional goal template formatted with row fields (e.g. 'search {query}; then extract')")
    camp_p.add_argument("--app", default="", help="Optional registered app_id (for AppCapabilities + RateLimiter policy)")
    camp_p.add_argument("--count", type=int, default=0, help="Maximum jobs to process (0 = all)")
    camp_p.add_argument("--resume", action="store_true", help="Resume an existing campaign by --mission-id")
    camp_p.add_argument("--mission-id", default="", help="Mission ID to resume")
    camp_p.add_argument("--retry-failed", action="store_true", help="Retry failed read-only extractions on resume")
    camp_p.add_argument("--skip-reviewed", default="", metavar="JOB_ID", help="Mark a reviewed uncertain job failed without replay")
    camp_p.add_argument("--delay", type=float, default=0.0, help="Extra inter-job delay seconds")
    camp_p.add_argument("--max-retries", type=int, choices=range(11), default=2, help="Extra attempts for read-only extraction")
    camp_p.add_argument("--max-per-session", type=int, default=15, help="Rotate browser tab every N jobs to reduce chat/DOM drift (0 = disable)")
    camp_p.add_argument("--dedup", action="store_true", help="Skip duplicate media artifacts via SHA-256 + perceptual aHash")
    camp_p.add_argument("--dry-run", action="store_true", help="Validate manifest, safety gates, and plan without launching a browser")
    camp_p.add_argument("--browser", choices=_PLAYWRIGHT_BROWSERS, default=None, help="Browser engine")
    camp_p.add_argument("--account", default="default", help="Account profile name")
    camp_p.add_argument("--headless", action="store_true", default=True, help="Run headless (default)")
    camp_p.add_argument("--headed", action="store_true", help="Run visibly (overrides --headless)")
    camp_p.add_argument("--output-dir", default="./output/campaign", help="Output directory for artifacts and summary")
    camp_p.add_argument("--db-path", default="data/datr_state.db", help="Shared DATR SQLite state DB path")

    # 11. mission: bot mission <subcommand> <mission_id>
    msn_p = sub.add_parser("mission", help="Manage running or completed missions")
    msn_sub = msn_p.add_subparsers(dest="mission_command", help="Mission subcommands")
    msn_sub.add_parser("list", help="List all missions")
    status_p = msn_sub.add_parser("status", help="Get mission status")
    status_p.add_argument("mission_id", help="Mission ID")
    events_p = msn_sub.add_parser("events", help="View mission events")
    events_p.add_argument("mission_id", help="Mission ID")
    events_p.add_argument("--since", default=None, help="Show events since ISO timestamp")
    resume_p = msn_sub.add_parser("resume", help="Resume a paused/failed mission")
    resume_p.add_argument("mission_id", help="Mission ID")
    resume_p.add_argument("--account", default="default", help="Account profile (default: 'default')")
    resume_p.add_argument("--browser", choices=_PLAYWRIGHT_BROWSERS, default="chrome", help="Browser engine")
    resume_p.add_argument("--headless", action="store_true", help="Run browser in headless mode")
    resume_p.add_argument("--isolated", action="store_true", help="Use isolated per-app profile")
    abort_p = msn_sub.add_parser("abort", help="Abort a running mission")
    abort_p.add_argument("mission_id", help="Mission ID")

    # 12. reset-profile: bot reset-profile [--account default] [--browser chrome] [--app app_id] [--isolated]
    reset_p = sub.add_parser("reset-profile", help="Reset/wipe a browser profile to start fresh with clean state")
    reset_p.add_argument("--account", default="default", help="Account profile to reset (default: 'default')")
    reset_p.add_argument("--browser", choices=_NATIVE_BROWSERS, default="chrome", help="Browser engine")
    reset_p.add_argument("--app", default="shared", help="App ID if resetting an isolated profile")
    reset_p.add_argument("--isolated", action="store_true", help="Reset an isolated per-app profile")

    # 13. swarm: bot swarm "<prompt>" [--apps chatgpt claude gemini] [--headless]
    swarm_p = sub.add_parser("swarm", help="Run multi-model swarm intelligence consensus benchmark")
    swarm_p.add_argument("prompt", help="Query / problem prompt to benchmark across models")
    swarm_p.add_argument("--apps", nargs="+", default=["chatgpt", "claude", "gemini"], help="AI models to include in swarm")
    swarm_p.add_argument("--timeout", type=float, default=120.0, help="Per-model timeout in seconds")
    swarm_p.add_argument("--headless", action="store_true", help="Run models in headless mode")

    # 14. code-heal: bot code-heal <app> "<prompt>" [--output path.py] [--max-iterations N]
    heal_p = sub.add_parser("code-heal", help="Autonomous code-generation, sandbox test, and error repair loop")
    heal_p.add_argument("app", help="Application ID (chatgpt, claude, gemini, deepseek)")
    heal_p.add_argument("prompt", help="Coding task / problem description")
    heal_p.add_argument("--language", default="python", help="Programming language (default: python)")
    heal_p.add_argument("--max-iterations", type=int, default=3, help="Max self-healing repair iterations (default: 3)")
    heal_p.add_argument("--output", help="Destination file for verified healed code")
    heal_p.add_argument("--headless", action="store_true", help="Run browser in headless mode")

    # 15. do: universal zero-adapter planner + crystallizer
    do_p = sub.add_parser("do", help="Execute a universal multi-step goal on any URL without a site adapter")
    do_p.add_argument("url", help="Target website URL")
    do_p.add_argument("goal", help="Goal or ordered steps (e.g. 'fill Search with python; then click Go')")
    do_p.add_argument("--save-workflow", default=None, help="Crystallize verified steps to workflows/learned/<domain>/<name>.yaml")
    do_p.add_argument("--dry-run", action="store_true", help="Block mutating actions via SafetyGate")
    do_p.add_argument("--yes", action="store_true", help="Auto-approve irreversible actions without interactive prompt")
    do_p.add_argument("--provider", choices=["none", "auto", "gemini", "openai", "claude", "chatgpt"], default="none", help="Optional grounding fallback (default: none; claude/gemini/chatgpt use a zero-API signed-in tab)")
    do_p.add_argument("--planner", choices=["none", "claude", "gemini", "chatgpt"], default="none", help="Zero-API-key autonomous planner backed by a signed-in browser tab")
    do_p.add_argument("--planner-account", default=None, help="Optional separate account profile for the planner bot (default: reuse current browser context as a 2nd tab)")
    do_p.add_argument("--output", default="./output", help="Output directory for downloads and extracted JSON")
    do_p.add_argument("--observe-json", metavar="/PATH", help="Observe completed same-origin fetch/XHR JSON on this exact path for 'extract api_json'")
    do_p.add_argument("--no-cache", action="store_true", help="Skip task-plan cache lookup and auto-saving")
    do_p.add_argument("--replan", action="store_true", help="Force fresh planning and overwrite any cached task plan")
    do_p.add_argument("--no-learning", action="store_true", help="Disable Layer 1/2 trajectory logging and contextual bandit selection")
    do_p.add_argument("--allow-domain", action="append", default=[], help="Restrict execution to allowed domain(s)")
    do_p.add_argument("--browser", choices=_PLAYWRIGHT_BROWSERS, default=None, help="Browser engine")
    do_p.add_argument("--headless", action="store_true", help="Run browser in headless mode")
    do_p.add_argument("--shared", action="store_true", default=True, help="Use shared profile (default: True)")
    do_p.add_argument("--isolated", action="store_true", help="Use isolated profile")
    do_p.add_argument("--profile", default=None, help="Custom profile path or name")

    # 16. dashboard: local-only FastAPI operator dashboard
    dash_p = sub.add_parser("dashboard", help="Run local operator dashboard API on 127.0.0.1")
    dash_p.add_argument("--port", type=int, default=8765, help="Local port (default: 8765)")

    # 17. mcp: stdio MCP JSON-RPC tool server
    sub.add_parser("mcp", help="Run MCP-compatible stdio JSON-RPC server")

    # 18. telegram-relay: opt-in two-way Telegram Bot API command relay
    tg_p = sub.add_parser("telegram-relay", help="Run two-way Telegram Bot API relay restricted to TELEGRAM_CHAT_ID")
    tg_p.add_argument("--db", default="data/datr_state.db", help="State DB path")
    tg_p.add_argument("--poll-timeout", type=int, default=25, help="Long-poll timeout seconds")

    # 19. desktop: native Windows UI Automation app control
    desk_p = sub.add_parser("desktop", help="Inspect and control native Windows desktop apps via UI Automation")
    desk_sub = desk_p.add_subparsers(dest="desktop_command", help="Desktop subcommands")
    desk_sub.add_parser("list", help="List visible top-level Windows desktop windows")
    desk_insp = desk_sub.add_parser("inspect", help="Inspect UIA control tree of a window")
    desk_insp.add_argument("window", help="Window title substring")
    desk_insp.add_argument("--max-elements", type=int, default=60, help="Max controls to return")
    desk_do = desk_sub.add_parser("do", help="Execute a semantic action on a native Windows app")
    desk_do.add_argument("window", help="Window title substring")
    desk_do.add_argument("goal", help="Action instruction (e.g. 'type hello world', 'click Save', 'extract text')")
    desk_do.add_argument("--launch", default=None, help="Optional executable to launch if window is not open")
    desk_do.add_argument("--dry-run", action="store_true", help="Block mutating desktop actions")
    desk_do.add_argument("--yes", action="store_true", help="Approve irreversible desktop actions")
    desk_do.add_argument("--no-cache", action="store_true", help="Skip desktop plan cache lookup and saving")
    desk_do.add_argument("--replan", action="store_true", help="Force fresh desktop planning and overwrite cache")
    desk_do.add_argument("--no-learning", action="store_true", help="Disable Layer 1/2 trajectory logging and bandit updates")

    # 20. unified: mixed Web + Desktop YAML workflow orchestrator
    uni_p = sub.add_parser("unified", help="Run a unified Web + Desktop workflow YAML sharing variables")
    uni_p.add_argument("workflow", help="Path to unified workflow YAML")
    uni_p.add_argument("--headless", action="store_true", help="Run browser headless")
    uni_p.add_argument("--yes", action="store_true", help="Approve irreversible web/desktop actions")
    uni_p.add_argument("--output", default="./output", help="Output directory")

    # 21. learn: aligned continuous self-improvement (v6–v7)
    lrn_p = sub.add_parser("learn", help="Inspect rewards/bandits/policy, run eval-gated evolution, monitor/rollback, or export DPO/GRPO datasets")
    lrn_sub = lrn_p.add_subparsers(dest="learn_command", help="Learning subcommands")
    lrn_sub.add_parser("status", help="Show episodes, mean reward, top bandit arms, active policy, rollbacks, and repair summary")
    pol_p = lrn_sub.add_parser("policy", help="Show resolved clamped RuntimePolicy and source chain for a URL")
    pol_p.add_argument("url", help="Target URL")
    evo_p = lrn_sub.add_parser("evolve", help="Mine failure clusters and evaluate candidate policy patches against the 2-stage gate")
    evo_p.add_argument("--apply", action="store_true", help="Promote passing candidate version (default: dry-run report only)")
    evo_p.add_argument("--live-verify", action="store_true", help="Run Stage-2 live canary verification on failing URLs before promoting overrides")
    evo_p.add_argument("--min-occurrences", type=int, default=2, help="Minimum failure occurrences per cluster")
    evo_p.add_argument("--min-margin", type=float, default=0.02, help="Minimum mean reward gain required to promote")
    lrn_sub.add_parser("monitor", help="Check post-promotion canary health and auto-rollback if degraded")
    rb_p = lrn_sub.add_parser("rollback", help="Roll back active policy to a prior strategy version ID")
    rb_p.add_argument("version_id", help="Version ID (e.g. v1)")
    exp_p = lrn_sub.add_parser("export", help="Export double-redacted DPO or GRPO preference pairs as JSONL")
    exp_p.add_argument("--format", choices=["dpo", "grpo"], default="dpo", help="Dataset format")
    exp_p.add_argument("--out", default="data/preferences.jsonl", help="Output JSONL path")
    exp_p.add_argument("--min-margin", type=float, default=0.5, help="Minimum reward margin for DPO pairs")

    # 22. repair: branch-gated code self-repair workbench (Loop 2)
    rep_p = sub.add_parser("repair", help="Triage engine bugs and manage sandboxed branch-gated code-repair patches")
    rep_sub = rep_p.add_subparsers(dest="repair_command", help="Repair subcommands")
    rep_sub.add_parser("scan", help="Triage failures across learning.db, steps.jsonl, and canary JSON reports")
    r_prop = rep_sub.add_parser("propose", help="Propose & sandbox-verify a patch for a triaged ENGINE_CODE_BUG cluster")
    r_prop.add_argument("cluster_id", help="Cluster ID from `bot.py repair scan`")
    r_prop.add_argument("--provider", choices=["file", "claude", "gemini"], default="file", help="Patch proposer backend")
    r_prop.add_argument("--patch-json", default="", help="Path to ProposedPatch JSON (when --provider file)")
    r_prop.add_argument("--account", default="default", help="Account for signed-in browser tab proposer")
    r_prop.add_argument("--source", action="append", default=[], help="Source file path excerpt to include in bundle")
    rep_sub.add_parser("list", help="List repair patches and their verification status")
    r_show = rep_sub.add_parser("show", help="Show full diff & verification proof for a repair patch")
    r_show.add_argument("patch_id", help="Patch ID")
    r_app = rep_sub.add_parser("apply", help="Merge an explicitly approved awaiting_approval repair branch")
    r_app.add_argument("patch_id", help="Patch ID")
    r_app.add_argument("--yes", action="store_true", help="Skip interactive confirmation prompt")
    r_rej = rep_sub.add_parser("reject", help="Reject and delete a repair branch")
    r_rej.add_argument("patch_id", help="Patch ID")
    r_rej.add_argument("--reason", default="Rejected by operator", help="Rejection reason")

    # 23. site-pack: list, validate, and export portable YAML Site Packs
    sp_p = sub.add_parser("site-pack", help="List, validate, and export portable YAML Site Packs")
    sp_sub = sp_p.add_subparsers(dest="site_pack_command", help="Site-pack subcommands")
    sp_list = sp_sub.add_parser("list", help="List valid Site Packs in a directory")
    sp_list.add_argument("--dir", default="workflows/site_packs", help="Site packs root directory")
    sp_val = sp_sub.add_parser("validate", help="Strictly validate a Site Pack YAML file")
    sp_val.add_argument("path", help="Path to Site Pack YAML")
    sp_exp = sp_sub.add_parser("export", help="Create/export a starter portable Site Pack YAML")
    sp_exp.add_argument("--domain", required=True, help="Bare hostname (e.g. docs.example.org)")
    sp_exp.add_argument("--flow-id", required=True, help="Flow slug (e.g. docs_search)")
    sp_exp.add_argument("--action", required=True, help="Primary step action (e.g. search, extract, click)")
    sp_exp.add_argument("--instruction", default="", help="Optional natural-language instruction")
    sp_exp.add_argument("--route", default="/", help="Route pattern (default: /)")
    sp_exp.add_argument("--status", choices=["draft", "verified", "drifted"], default="draft", help="Initial status")
    sp_exp.add_argument("--dir", default="workflows/site_packs", help="Output root directory")

    return p
