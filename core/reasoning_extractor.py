"""
Deep Reasoning & Chain-of-Thought Extractor
Isolates internal reasoning traces (e.g. DeepSeek-R1 <think> tags, OpenAI o1/o3-mini
thought accordions, Gemini 2.0 Flash Thinking) from the final response text.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass

log = logging.getLogger("core.reasoning_extractor")


@dataclass
class ReasoningResult:
    """Encapsulates thinking chain-of-thought and final answer text."""
    thought: str = ""
    answer: str = ""
    has_thinking: bool = False
    duration_seconds: float | None = None

    @property
    def reasoning(self) -> str:
        return self.thought

    @property
    def final_text(self) -> str:
        return self.answer


def extract_reasoning(text: str) -> ReasoningResult:
    """
    Extracts <think>...</think> tags and separates internal CoT from final answer.
    Handles complete blocks, unclosed streaming blocks, and multiple reasoning segments.
    """
    if not text:
        return ReasoningResult()

    # 1. Closed <think>...</think> tags
    think_pattern = r"<think>(.*?)</think>"
    matches = re.findall(think_pattern, text, re.DOTALL | re.IGNORECASE)
    if matches:
        combined_thoughts = "\n\n".join(m.strip() for m in matches if m.strip())
        clean_answer = re.sub(think_pattern, "", text, flags=re.DOTALL | re.IGNORECASE).strip()
        return ReasoningResult(
            thought=combined_thoughts,
            answer=clean_answer,
            has_thinking=bool(combined_thoughts),
        )

    # 2. Unclosed <think>... (actively streaming reasoning)
    unclosed_match = re.search(r"<think>(.*)$", text, re.DOTALL | re.IGNORECASE)
    if unclosed_match:
        thought_content = unclosed_match.group(1).strip()
        prefix = text[:unclosed_match.start()].strip()
        return ReasoningResult(
            thought=thought_content,
            answer=prefix,
            has_thinking=True,
        )

    # 3. DeepSeek-style UI markdown indicators e.g. "Thinking Process:\n..."
    cot_header = re.search(r"^(?:Thought for \d+ seconds|Thinking Process:?)\s*\n(.*?)(?:\n\n(?=[A-Z0-9#])|\Z)", text, re.DOTALL | re.IGNORECASE)
    if cot_header:
        thought_content = cot_header.group(1).strip()
        clean_answer = text[cot_header.end():].strip()
        return ReasoningResult(
            thought=thought_content,
            answer=clean_answer,
            has_thinking=True,
        )

    return ReasoningResult(thought="", answer=text.strip(), has_thinking=False)


class ReasoningExtractor:
    """Class wrapper providing static access to reasoning extraction."""
    @staticmethod
    def extract(text: str) -> ReasoningResult:
        return extract_reasoning(text)
