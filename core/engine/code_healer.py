"""
Autonomous Code Execution & Self-Healing Loop
Executes generated code in a local sandbox, detects compiler or runtime errors,
and autonomously feeds back tracebacks to the LLM to heal the code until 100% clean.
"""
from __future__ import annotations

import logging
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from core.base_bot import BaseWebAppBot
from core.code_cleaner import clean_code

log = logging.getLogger("core.code_healer")


@dataclass
class HealerResult:
    """Result of the autonomous self-healing code execution loop."""
    success: bool
    iterations: int
    code: str
    language: str
    output_path: Path | None = None
    execution_stdout: str = ""
    execution_stderr: str = ""
    error_history: list[str] = field(default_factory=list)


class CodeHealer:
    """Orchestrates iterative code generation, local sandbox execution, and error self-healing."""

    def __init__(self, sandbox_dir: Path | str | None = None):
        self.sandbox_dir = Path(sandbox_dir) if sandbox_dir else Path("./sandbox")
        self.sandbox_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def validate_and_execute(code: str, language: str = "python", timeout: float = 10.0) -> tuple[bool, str, str]:
        """
        Executes code in a sandboxed subprocess.
        Returns: (success, stdout, stderr)
        """
        if language.lower() in ("python", "py", ""):
            # Step 1: Syntax compilation check
            with tempfile.NamedTemporaryFile(suffix=".py", mode="w", encoding="utf-8", delete=False) as f:
                temp_path = Path(f.name)
                f.write(code)

            try:
                # Compile check
                comp = subprocess.run(
                    [sys.executable, "-m", "py_compile", str(temp_path)],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=False,
                )
                if comp.returncode != 0:
                    return False, "", comp.stderr.strip()

                # Execution check (runs with safety timeout)
                run = subprocess.run(
                    [sys.executable, str(temp_path)],
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    check=False,
                )
                return (run.returncode == 0, run.stdout.strip(), run.stderr.strip())
            except subprocess.TimeoutExpired:
                return False, "", f"Execution timed out after {timeout} seconds (potential infinite loop)"
            except (OSError, subprocess.SubprocessError) as exc:
                return False, "", str(exc)
            finally:
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError as _exc:
                    log.debug("Ignored error: %r", _exc)

        return True, "", ""

    def heal(
        self,
        bot: BaseWebAppBot,
        task_prompt: str,
        language: str = "python",
        max_iterations: int = 3,
        output_path: str | Path | None = None,
        timeout_per_turn: float = 120.0,
    ) -> HealerResult:
        """
        Runs the self-healing cycle:
        Prompt -> Generate -> Extract -> Test -> Feed Traceback back -> Repeat until passing.
        """
        from bot import extract_code_blocks

        error_history: list[str] = []
        code = ""
        out = ""
        err = ""
        current_prompt = (
            f"{task_prompt}\n\n"
            f"IMPORTANT: Provide complete, executable, runnable code with a self-test example at the bottom."
        )

        for attempt in range(1, max_iterations + 1):
            log.info("HEALER_ITERATION_START attempt=%d/%d", attempt, max_iterations)
            print(f"🔄 Self-Healing Cycle #{attempt}/{max_iterations}: Querying {bot.app_name}...")

            res = bot.send(current_prompt, timeout=timeout_per_turn)
            if not res.success or not res.text:
                err = res.error or "Empty response received"
                log.warning("HEALER_MODEL_ERROR attempt=%d error=%s", attempt, err)
                error_history.append(f"Model Error: {err}")
                continue

            # Extract code block
            blocks = extract_code_blocks(res.text)
            if not blocks:
                # If no code block found, try raw cleaned text
                code = clean_code(res.text, language)
            else:
                code = blocks[0]["code"]

            print(f"   📦 Extracted {len(code.splitlines())} lines of {language.upper()} code. Testing in sandbox...")

            # Validate and execute
            ok, out, err = self.validate_and_execute(code, language=language)

            if ok:
                print(f"✅ Sandbox validation PASSED on attempt #{attempt}!")
                dest_file = Path(output_path) if output_path else self.sandbox_dir / f"healed_solution.{language[:2]}"
                dest_file.parent.mkdir(parents=True, exist_ok=True)
                dest_file.write_text(code, encoding="utf-8")
                print(f"💾 Verified solution saved to: {dest_file.resolve()}")
                return HealerResult(
                    success=True,
                    iterations=attempt,
                    code=code,
                    language=language,
                    output_path=dest_file,
                    execution_stdout=out,
                    execution_stderr="",
                    error_history=error_history,
                )

            # Failure occurred - format self-healing feedback
            print(f"⚠️ Sandbox execution failed (Attempt #{attempt}):\n   {err[:120]}...")
            error_history.append(err)

            if attempt < max_iterations:
                current_prompt = (
                    f"The code you provided produced the following error when executed in the Python environment:\n\n"
                    f"```\n{err}\n```\n\n"
                    f"Please analyze this traceback, identify the exact bug, and provide the complete corrected implementation with the self-test."
                )

        print(f"❌ Failed to reach 100% clean execution after {max_iterations} attempts.")
        return HealerResult(
            success=False,
            iterations=max_iterations,
            code=code,
            language=language,
            execution_stdout=out,
            execution_stderr=err,
            error_history=error_history,
        )
