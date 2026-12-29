"""
Instagram Posts AI Studio - Generation State Machine & Shimmer Guard
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any


class GenerationPageState(StrEnum):
    WAITING_FOR_SUBMISSION = "WAITING_FOR_SUBMISSION"
    SUBMITTED = "SUBMITTED"
    GENERATING = "GENERATING"
    SHIMMER_ACTIVE = "SHIMMER_ACTIVE"
    AB_COMPARISON = "AB_COMPARISON"
    IMAGE_CANDIDATE_AVAILABLE = "IMAGE_CANDIDATE_AVAILABLE"
    FINAL_IMAGE_AVAILABLE = "FINAL_IMAGE_AVAILABLE"
    GENERATION_REFUSED = "GENERATION_REFUSED"
    RATE_LIMITED = "RATE_LIMITED"
    GENERATION_TIMEOUT = "GENERATION_TIMEOUT"


class GenerationMonitor:
    """
    Monitors page DOM to accurately identify generation phase, shimmer/loading overlay,
    A/B image comparison UI state, and rate limiting quota notifications.
    """

    @staticmethod
    def detect_page_state(page: Any) -> GenerationPageState:
        """Inspects ChatGPT DOM elements in-browser to classify current page generation state."""
        try:
            state_str = page.evaluate("""() => {
                const text = (document.body.innerText || '').toLowerCase();
                const rateLimitTriggers = [
                    "you're out of images",
                    "you're out of image creations",
                    "upgrade your plan to continue",
                    "hit the go plan limit",
                    "limit resets in",
                ];
                if (rateLimitTriggers.some(t => text.includes(t))) {
                    return "RATE_LIMITED";
                }
                const refusalTriggers = [
                    "cannot create",
                    "unable to generate",
                    "violates our safety policy",
                    "content policy"
                ];
                if (refusalTriggers.some(t => text.includes(t))) {
                    return "GENERATION_REFUSED";
                }
                if (text.includes("image 1 is better") || text.includes("image 2 is better")) {
                    return "AB_COMPARISON";
                }
                const stopBtn = document.querySelector("button[aria-label*='Stop' i]");
                if (stopBtn && stopBtn.offsetParent !== null) {
                    return "SHIMMER_ACTIVE";
                }
                const imgs = document.querySelectorAll("article img[src*='blob:'], article img[src*='files.oaiusercontent.com'], img[alt*='Generated' i]");
                if (imgs.length > 0) {
                    return "FINAL_IMAGE_AVAILABLE";
                }
                return "GENERATING";
            }""")
            return GenerationPageState(state_str)
        except Exception:  # noqa: BLE001
            return GenerationPageState.GENERATING
