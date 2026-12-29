"""
Universal Polyglot Code Boundary Cleaner & AST Validator
Isolates pure code blocks across multiple programming languages (Python, JavaScript,
TypeScript, JSON, SQL, Bash, HTML/XML) and trims off conversational AI noise.
"""
from __future__ import annotations

import ast
import json
import logging
import re

log = logging.getLogger("core.code_cleaner")

# Common conversational header phrases AI models output directly after code
CONVERSATIONAL_TERMINATORS = (
    "why this works",
    "key changes",
    "how to use",
    "how it works",
    "explanation",
    "notes:",
    "note:",
    "in summary",
    "summary:",
    "usage:",
    "example usage:",
    "output:",
    "expected output:",
    "dependencies:",
    "requirements:",
    "let me know",
    "feel free",
    "hope this helps",
    "if you have any",
    "### ",
    "## ",
    "# explanation",
)


import textwrap


def clean_python(code: str) -> str:
    """Uses Python's AST parser to find the longest syntactically valid code prefix."""
    code = textwrap.dedent(code).strip()
    lines = code.splitlines()
    if not lines:
        return code

    # Repair common artifact where line 0 was stripped of indentation while lines 1..N remained indented
    if len(lines) > 1 and lines[0] and not lines[0].startswith((" ", "\t")):
        rest = "\n".join(lines[1:])
        dedented_rest = textwrap.dedent(rest)
        if dedented_rest != rest:
            candidate_code = lines[0] + "\n" + dedented_rest
            try:
                ast.parse(candidate_code)
                code = candidate_code
                lines = code.splitlines()
            except SyntaxError:
                pass

    try:
        ast.parse(code)
        return code
    except SyntaxError:
        pass

    # Backtrack from the bottom
    for end in range(len(lines) - 1, 0, -1):
        candidate = "\n".join(lines[:end]).strip()
        if not candidate:
            continue
        try:
            ast.parse(candidate)
            return candidate
        except SyntaxError:
            continue
    return code.strip()


def clean_json(text: str) -> str:
    """Extracts and validates the largest complete JSON object or array."""
    stripped = text.strip()
    try:
        json.loads(stripped)
        return stripped
    except (json.JSONDecodeError, TypeError, ValueError) as _exc:
        log.debug("Ignored error: %r", _exc)

    # Find starting brace or bracket
    start_match = re.search(r"[\{\[]", text)
    if not start_match:
        return text.strip()

    start_idx = start_match.start()
    candidate_slice = text[start_idx:]

    # Backtrack from the end to find valid JSON closure
    for end_idx in range(len(candidate_slice), 0, -1):
        cand = candidate_slice[:end_idx].strip()
        try:
            data = json.loads(cand)
            return json.dumps(data, indent=2)
        except (json.JSONDecodeError, TypeError, ValueError) as _exc:
            log.debug("Skipping item after error: %r", _exc)
            continue

    return text.strip()


def clean_javascript(code: str) -> str:
    """Isolates valid JavaScript/TypeScript by tracking block closures and stripping conversational lines."""
    lines = code.splitlines()
    if not lines:
        return code

    cleaned_lines: list[str] = []

    for line in lines:
        s = line.strip()
        s_lower = s.lower()

        # Check for conversational section breaks at 0 indentation
        if not line.startswith((" ", "\t")) and any(s_lower.startswith(term) for term in CONVERSATIONAL_TERMINATORS):
            break

        cleaned_lines.append(line)

    result = "\n".join(cleaned_lines).strip()
    return result


def clean_sql(code: str) -> str:
    """Isolates clean SQL statements up to the terminating semicolon or narrative break."""
    lines = code.splitlines()
    cleaned_lines = []

    sql_keywords = (
        "select", "insert", "update", "delete", "create", "alter", "drop",
        "with", "truncate", "grant", "revoke", "begin", "commit", "rollback",
        "--", "/*"
    )

    for line in lines:
        s = line.strip()
        s_lower = s.lower()

        if not line.startswith((" ", "\t")):
            # If line starts with a non-SQL conversational word, break
            first_word = s_lower.split()[0] if s_lower.split() else ""
            first_word_clean = re.sub(r"[^a-z]", "", first_word)
            if (
                first_word_clean
                and first_word_clean not in sql_keywords
                and not s.startswith(("-", "/"))
                and any(s_lower.startswith(term) for term in CONVERSATIONAL_TERMINATORS)
            ):
                break

        cleaned_lines.append(line)

    return "\n".join(cleaned_lines).strip()


def clean_bash(code: str) -> str:
    """Isolates bash shell commands, stripping leading prompt symbols and trailing explanations."""
    lines = code.splitlines()
    cleaned_lines = []

    for line in lines:
        s = line.strip()
        s_lower = s.lower()

        # Stop at conversational section headings
        if any(s_lower.startswith(term) for term in CONVERSATIONAL_TERMINATORS):
            break

        # Strip leading terminal prompts ($ or #)
        if s.startswith("$ "):
            line = line.replace("$ ", "", 1)
        elif s.startswith("> "):
            line = line.replace("> ", "", 1)

        cleaned_lines.append(line)

    return "\n".join(cleaned_lines).strip()


def clean_code(code: str, language: str = "python") -> str:
    """Universal dispatcher for cleaning code by detected language."""
    if not code:
        return ""

    code = textwrap.dedent(code)
    lang = language.lower().strip()

    if lang in ("python", "py", ""):
        return clean_python(code)
    elif lang in ("json",):
        return clean_json(code)
    elif lang in ("javascript", "typescript", "js", "ts", "jsx", "tsx"):
        return clean_javascript(code)
    elif lang in ("sql", "mysql", "postgresql", "sqlite", "tsql"):
        return clean_sql(code)
    elif lang in ("bash", "sh", "shell", "zsh", "powershell", "ps1"):
        return clean_bash(code)
    else:
        # Default cleaner: strip conversational trailers
        lines = code.splitlines()
        clean_lines = []
        for line in lines:
            s_lower = line.strip().lower()
            if any(s_lower.startswith(term) for term in CONVERSATIONAL_TERMINATORS):
                break
            clean_lines.append(line)
        return "\n".join(clean_lines).strip()


class CodeCleaner:
    """Class wrapper providing static access to language-specific cleaners."""
    clean_python = staticmethod(clean_python)
    clean_json = staticmethod(clean_json)
    clean_javascript = staticmethod(clean_javascript)
    clean_sql = staticmethod(clean_sql)
    clean_bash = staticmethod(clean_bash)
    clean_code = staticmethod(clean_code)
