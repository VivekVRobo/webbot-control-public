"""WebBot Control — Backwards-compatible CLI entrypoint shim (`webbot = "bot:main"`)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cli.helpers import copy_to_clipboard, extract_code_blocks, setup_logging
from cli.main import main
from cli.parser import build_parser

__all__ = [
    "build_parser",
    "copy_to_clipboard",
    "extract_code_blocks",
    "main",
    "setup_logging",
]

if __name__ == "__main__":
    raise SystemExit(main())
