"""
Instagram Posts AI Studio - Generation Result Classifier
"""

from __future__ import annotations

from enum import StrEnum


class GenerationOutcome(StrEnum):
    SUCCESS = "SUCCESS"
    REFUSAL = "REFUSAL"
    TEXT_ONLY_RESPONSE = "TEXT_ONLY_RESPONSE"
    TIMEOUT = "TIMEOUT"
    BROWSER_ERROR = "BROWSER_ERROR"
    NETWORK_ERROR = "NETWORK_ERROR"
    INVALID_IMAGE = "INVALID_IMAGE"
    UNKNOWN_FAILURE = "UNKNOWN_FAILURE"


REFUSAL_PHRASES = [
    "i cannot create",
    "i'm unable to create",
    "i cannot generate",
    "i'm unable to generate",
    "content policy",
    "safety policy",
    "violates our",
    "against our policies",
    "cannot fulfill this request",
    "i can't help with",
    "unable to assist with that",
    "terms of use",
]


class ResultClassifier:
    """Classifies generation outcomes into structured categories."""

    @staticmethod
    def classify_text_response(text: str) -> GenerationOutcome:
        """Inspects assistant response text when no image was generated."""
        if not text or not text.strip():
            return GenerationOutcome.UNKNOWN_FAILURE
        text_lower = text.lower()
        for phrase in REFUSAL_PHRASES:
            if phrase in text_lower:
                return GenerationOutcome.REFUSAL
        # If assistant replied with substantial text but no refusal keyword
        if len(text.strip()) > 30:
            return GenerationOutcome.TEXT_ONLY_RESPONSE
        return GenerationOutcome.UNKNOWN_FAILURE

    @staticmethod
    def classify_exception(exc: Exception) -> GenerationOutcome:
        """Classifies runtime exceptions."""
        exc_str = str(exc).lower()
        exc_type = type(exc).__name__.lower()

        if "timeout" in exc_str or "timeout" in exc_type:
            return GenerationOutcome.TIMEOUT
        if "network" in exc_str or "connection" in exc_str or "dns" in exc_str:
            return GenerationOutcome.NETWORK_ERROR
        if "browser" in exc_str or "target closed" in exc_str or "playwright" in exc_str:
            return GenerationOutcome.BROWSER_ERROR
        if "aspect ratio" in exc_str or "invalid image" in exc_str or "decode" in exc_str:
            return GenerationOutcome.INVALID_IMAGE
        return GenerationOutcome.UNKNOWN_FAILURE
