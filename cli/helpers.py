"""Shared CLI helpers (logging, code extraction, clipboard)."""
from __future__ import annotations

import logging
import sys
from pathlib import Path

from core.code_cleaner import clean_code

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

log = logging.getLogger(__name__)


def setup_logging(verbose: bool = False) -> None:
    level = logging.INFO if verbose else logging.WARNING
    logging.basicConfig(
        level=level,
        format="%(asctime)s │ %(name)-25s │ %(levelname)-7s │ %(message)s",
        datefmt="%H:%M:%S",
    )


def extract_code_blocks(text: str) -> list[dict[str, str]]:
    """Extracts all code blocks or clean code from a text response using polyglot AST/syntax validation."""
    import re

    # 1. Closed code blocks
    pattern = r"```([a-zA-Z0-9_\-\.\+]*)\s*\n(.*?)```"
    matches = re.findall(pattern, text, re.DOTALL)
    if matches:
        blocks = []
        for lang, code in matches:
            clean_c = clean_code(code, lang.strip() or "python")
            if clean_c:
                blocks.append({"language": lang.strip() or "python", "code": clean_c})
        if blocks:
            return blocks

    # 2. Unclosed code block (e.g. streaming truncated at end)
    unclosed = re.search(r"```([a-zA-Z0-9_\-\.\+]*)\s*\n(.*)$", text, re.DOTALL)
    if unclosed:
        lang = unclosed.group(1).strip() or "python"
        code = clean_code(unclosed.group(2), lang)
        if code:
            return [{"language": lang, "code": code}]

    # 3. Raw code with leading conversational preamble (e.g. 'Python\nimport ...')
    lines = text.splitlines()
    code_start_idx = -1
    for idx, line in enumerate(lines):
        s = line.strip()
        if s.startswith(("import ", "from ", "def ", "class ", "#!/", "# ", "const ", "let ", "function ", "SELECT ", "CREATE ")):
            code_start_idx = idx
            break

    if code_start_idx != -1 and code_start_idx < len(lines) - 2:
        candidate_code = "\n".join(lines[code_start_idx:]).strip()
        first_line = lines[code_start_idx].strip()
        lang = "python"
        if first_line.startswith(("const ", "let ", "function ")):
            lang = "javascript"
        elif first_line.startswith(("SELECT ", "CREATE ", "WITH ")):
            lang = "sql"
        clean_c = clean_code(candidate_code, lang)
        return [{"language": lang, "code": clean_c}]

    return []


def copy_to_clipboard(text: str) -> bool:
    """Copies text to the system clipboard on Windows using PowerShell or pyperclip."""
    try:
        import pyperclip
        pyperclip.copy(text)
        return True
    except (ImportError, OSError, RuntimeError) as _exc:
        log.debug("Ignored error: %r", _exc)
    try:
        import subprocess
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", "Set-Clipboard -Value $input"],
            input=text,
            text=True,
            timeout=5,
            check=True
        )
        return True
    except (ImportError, OSError, subprocess.SubprocessError):
        return False
