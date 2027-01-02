"""Master CLI dispatcher routing subcommands to domain handler modules."""
from __future__ import annotations

import sys

from apps.registry import registry
from cli.commands import apps, autonomous, evolution, ops, site_packs, workflows
from cli.helpers import setup_logging
from cli.parser import build_parser

HANDLERS = {
    "list": apps.cmd_list,
    "reset-profile": apps.cmd_reset_profile,
    "scaffold": apps.cmd_scaffold,
    "login": apps.cmd_login,
    "doctor": apps.cmd_doctor,
    "run": apps.cmd_run,
    "chain": workflows.cmd_chain,
    "workflow": workflows.cmd_workflow,
    "batch": workflows.cmd_batch,
    "campaign": workflows.cmd_campaign,
    "mission": workflows.cmd_mission,
    "unified": workflows.cmd_unified,
    "inspect": autonomous.cmd_inspect,
    "auto": autonomous.cmd_auto,
    "do": autonomous.cmd_do,
    "swarm": autonomous.cmd_swarm,
    "code-heal": autonomous.cmd_code_heal,
    "dashboard": ops.cmd_dashboard,
    "mcp": ops.cmd_mcp,
    "telegram-relay": ops.cmd_telegram_relay,
    "desktop": ops.cmd_desktop,
    "learn": evolution.cmd_learn,
    "repair": evolution.cmd_repair,
    "site-pack": site_packs.cmd_site_pack,
}

_KNOWN_COMMANDS = frozenset(HANDLERS) | {"-h", "--help"}


def main() -> int:
    parser = build_parser()
    raw_args = sys.argv[1:]
    first_non_flag = None
    first_non_flag_idx = -1
    for i, a in enumerate(raw_args):
        if not a.startswith("-"):
            first_non_flag = a
            first_non_flag_idx = i
            break

    if first_non_flag and first_non_flag not in _KNOWN_COMMANDS:
        registry.discover_all()
        if registry.is_registered(first_non_flag) or first_non_flag in (
            "chatgpt", "claude", "gemini", "perplexity", "deepseek", "github"
        ):
            raw_args.insert(first_non_flag_idx, "run")

    args = parser.parse_args(raw_args)
    setup_logging(verbose=getattr(args, "verbose", False))

    if not args.command:
        parser.print_help()
        return 0

    handler = HANDLERS.get(args.command)
    if handler is None:
        parser.print_help()
        return 1
    result = handler(args)
    return int(result) if result is not None else 0
