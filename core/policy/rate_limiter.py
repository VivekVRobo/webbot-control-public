"""
DATR Policy — Rate Limiter
Per-app rate limits, quotas, backoff, and concurrency caps.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass

logger = logging.getLogger(__name__)

@dataclass
class ServicePolicy:
    """Per-app execution constraints."""
    requests_per_minute: int = 60
    minimum_action_interval_ms: int = 500
    daily_budget: int | None = None
    concurrency_limit: int = 1
    retry_after_seconds: float = 5.0
    backoff_multiplier: float = 2.0
    max_backoff_seconds: float = 300.0

# ---------------------------------------------------------------------------
# Service Policy Registry — All 131 Apps
# ---------------------------------------------------------------------------

SERVICE_POLICIES: dict[str, ServicePolicy] = {
    # AI apps — careful rate limiting to avoid bans
    "chatgpt":      ServicePolicy(requests_per_minute=10, minimum_action_interval_ms=3000, concurrency_limit=1),
    "claude":       ServicePolicy(requests_per_minute=10, minimum_action_interval_ms=3000, concurrency_limit=1),
    "gemini":       ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "perplexity":   ServicePolicy(requests_per_minute=10, minimum_action_interval_ms=3000, concurrency_limit=1),

    # Email / messaging — transactional, careful
    "gmail":        ServicePolicy(requests_per_minute=20, daily_budget=500, concurrency_limit=2),
    "outlook":      ServicePolicy(requests_per_minute=20, daily_budget=500, concurrency_limit=2),
    "slack":        ServicePolicy(requests_per_minute=30, minimum_action_interval_ms=1000, concurrency_limit=3),
    "discord":      ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "teams":        ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),

    # Developer tools — more generous
    "github":       ServicePolicy(requests_per_minute=30, minimum_action_interval_ms=1000, concurrency_limit=3),
    "gitlab":       ServicePolicy(requests_per_minute=30, minimum_action_interval_ms=1000, concurrency_limit=3),
    "stackoverflow": ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),

    # Project management
    "jira":         ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "trello":       ServicePolicy(requests_per_minute=25, minimum_action_interval_ms=1200, concurrency_limit=2),
    "asana":        ServicePolicy(requests_per_minute=25, minimum_action_interval_ms=1200, concurrency_limit=2),
    "notion":       ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),

    # Search — generous but respectful
    "wikipedia":    ServicePolicy(requests_per_minute=30, minimum_action_interval_ms=1000, concurrency_limit=3),

    # Social media — conservative to avoid bans
    "twitter":      ServicePolicy(requests_per_minute=10, minimum_action_interval_ms=3000, concurrency_limit=1),
    "reddit":       ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "linkedin":     ServicePolicy(requests_per_minute=10, minimum_action_interval_ms=3000, concurrency_limit=1),

    # E-commerce — moderate
    "amazon":       ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "ebay":         ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "shopify":      ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),

    # CRM — moderate
    "salesforce":   ServicePolicy(requests_per_minute=10, minimum_action_interval_ms=2000, concurrency_limit=1),
    "hubspot":      ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "zendesk":      ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),

    # Finance — very conservative
    "stripe":       ServicePolicy(requests_per_minute=10, minimum_action_interval_ms=3000, daily_budget=100, concurrency_limit=1),
    "paypal":       ServicePolicy(requests_per_minute=10, minimum_action_interval_ms=3000, daily_budget=100, concurrency_limit=1),
    "revolut":      ServicePolicy(requests_per_minute=10, minimum_action_interval_ms=3000, daily_budget=100, concurrency_limit=1),
    "wise":         ServicePolicy(requests_per_minute=10, minimum_action_interval_ms=3000, daily_budget=100, concurrency_limit=1),

    # Additional AI, cloud, communication, and social apps (aligned with apps/ IDs)
    "deepseek":     ServicePolicy(requests_per_minute=10, minimum_action_interval_ms=3000, concurrency_limit=1),
    "grok":         ServicePolicy(requests_per_minute=10, minimum_action_interval_ms=3000, concurrency_limit=1),
    "groq":         ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "cohere":       ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "mistral":      ServicePolicy(requests_per_minute=12, minimum_action_interval_ms=2500, concurrency_limit=1),
    "poe":          ServicePolicy(requests_per_minute=10, minimum_action_interval_ms=3000, concurrency_limit=1),
    "together":     ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "huggingchat":  ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "aws":          ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "gcp":          ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "azure":        ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "dockerhub":    ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "protonmail":   ServicePolicy(requests_per_minute=15, daily_budget=300, concurrency_limit=1),
    "zoho_mail":    ServicePolicy(requests_per_minute=20, daily_budget=500, concurrency_limit=2),
    "whatsapp":     ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "telegram":     ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "bluesky":      ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "mastodon":     ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "threads":      ServicePolicy(requests_per_minute=10, minimum_action_interval_ms=3000, concurrency_limit=1),
    "pinterest":    ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "tumblr":       ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "quora":        ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "linear":       ServicePolicy(requests_per_minute=25, minimum_action_interval_ms=1200, concurrency_limit=2),
    "supabase":     ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "vercel":       ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "netlify":      ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "railway":      ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "render":       ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "cloudflare":   ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "zoho_crm":     ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=2),
    "freshdesk":    ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "intercom":     ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "mailchimp":    ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "brevo":        ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "aliexpress":   ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "etsy":         ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "coingecko":    ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "coinmarketcap": ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "tradingview":  ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "yahoo_finance": ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "arxiv":        ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "medium":       ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "substack":     ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),

    # Productivity, collaboration, storage, media, education, developer, and remaining AI apps
    "airtable":     ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "artstation":   ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "basecamp":     ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "behance":      ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "box":          ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "canva":        ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "clickup":      ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "coda":         ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "confluence":   ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "coursera":     ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "datadog":      ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "digitalocean": ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "dribbble":     ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "dropbox":      ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "edx":          ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "evernote":     ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "figma":        ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "framer":       ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "glassdoor":    ServicePolicy(requests_per_minute=10, minimum_action_interval_ms=3000, concurrency_limit=1),
    "google_calendar": ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "google_docs":  ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "google_drive": ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "google_keep":  ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "google_meet":  ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "google_sheets": ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "hackerrank":   ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "huggingface":  ServicePolicy(requests_per_minute=25, minimum_action_interval_ms=1200, concurrency_limit=2),
    "indeed":       ServicePolicy(requests_per_minute=10, minimum_action_interval_ms=3000, concurrency_limit=1),
    "kaggle":       ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "khan_academy": ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "leetcode":     ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "loom":         ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "mega":         ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "microsoft_todo": ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "miro":         ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "monday":       ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "mural":        ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "npm":          ServicePolicy(requests_per_minute=30, minimum_action_interval_ms=1000, concurrency_limit=3),
    "onedrive":     ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "onenote":      ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "openrouter":   ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "postman":      ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "pypi":         ServicePolicy(requests_per_minute=30, minimum_action_interval_ms=1000, concurrency_limit=3),
    "replicate":    ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "sentry":       ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "soundcloud":   ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "spotify":      ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "todoist":      ServicePolicy(requests_per_minute=25, minimum_action_interval_ms=1200, concurrency_limit=2),
    "twitch":       ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "udemy":        ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "vimeo":        ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "wandb":        ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "webflow":      ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "wetransfer":   ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "wix":          ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "wordpress":    ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=2),
    "youtube":      ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
    "zoom":         ServicePolicy(requests_per_minute=15, minimum_action_interval_ms=2000, concurrency_limit=1),
}

class RateLimiter:
    """
    Thread-safe per-app rate limiter with token bucket and minimum interval enforcement.
    """

    def __init__(self):
        self._last_action: dict[str, float] = {}
        self._action_counts: dict[str, int] = {}
        self._minute_start: dict[str, float] = {}
        self._daily_counts: dict[str, int] = {}
        self._daily_start: dict[str, float] = {}
        self._cooldown_until: dict[str, float] = {}
        self._default_policy = ServicePolicy(requests_per_minute=20, minimum_action_interval_ms=1500, concurrency_limit=1)
        self._lock = threading.Lock()

    def record_rate_limit(self, app_or_domain: str, retry_after_seconds: float | None = None) -> float:
        """Records a 429 / soft-block signal and enforces adaptive cooldown for the domain/app."""
        policy = SERVICE_POLICIES.get(app_or_domain, self._default_policy)
        delay = float(retry_after_seconds) if retry_after_seconds is not None else policy.retry_after_seconds * 2.0
        delay = min(max(delay, 1.0), policy.max_backoff_seconds)
        with self._lock:
            self._cooldown_until[app_or_domain] = max(
                self._cooldown_until.get(app_or_domain, 0.0),
                time.monotonic() + delay,
            )
        logger.warning("Adaptive rate-limit cooldown %.1fs set for %s", delay, app_or_domain)
        return delay

    def wait_if_needed(self, app_id: str) -> None:
        """Block until the rate limit allows the next action."""
        policy = SERVICE_POLICIES.get(app_id, self._default_policy)

        with self._lock:
            now = time.monotonic()

            cooldown = self._cooldown_until.get(app_id, 0.0) - now
            if cooldown > 0:
                logger.info("Adaptive cooldown: sleeping %.1fs for %s", cooldown, app_id)
                time.sleep(cooldown)
                now = time.monotonic()

            # Minimum action interval
            last = self._last_action.get(app_id, 0)
            interval_s = policy.minimum_action_interval_ms / 1000.0
            wait = interval_s - (now - last)
            if wait > 0:
                logger.debug(f"Rate limit: waiting {wait:.1f}s for {app_id}")
                time.sleep(wait)
                now = time.monotonic()

            # Per-minute rate limit
            minute_start = self._minute_start.get(app_id, 0)
            if now - minute_start >= 60:
                self._minute_start[app_id] = now
                self._action_counts[app_id] = 0

            count = self._action_counts.get(app_id, 0)
            if count >= policy.requests_per_minute:
                sleep_time = 60 - (now - self._minute_start[app_id])
                if sleep_time > 0:
                    logger.info(f"Rate limit: {app_id} hit {policy.requests_per_minute}/min, sleeping {sleep_time:.1f}s")
                    time.sleep(sleep_time)
                self._minute_start[app_id] = time.monotonic()
                self._action_counts[app_id] = 0

            # Daily budget
            if policy.daily_budget:
                daily_start = self._daily_start.get(app_id, 0)
                if now - daily_start >= 86400:
                    self._daily_start[app_id] = now
                    self._daily_counts[app_id] = 0

                daily_count = self._daily_counts.get(app_id, 0)
                if daily_count >= policy.daily_budget:
                    logger.warning(f"Rate limit: {app_id} hit daily budget of {policy.daily_budget}")
                    raise RateLimitExceeded(f"Daily budget exceeded for {app_id}")

                self._daily_counts[app_id] = daily_count + 1

            # Track this action
            self._last_action[app_id] = time.monotonic()
            self._action_counts[app_id] = self._action_counts.get(app_id, 0) + 1

    def get_backoff(self, app_id: str, attempt: int) -> float:
        """Calculate exponential backoff duration."""
        policy = SERVICE_POLICIES.get(app_id, self._default_policy)
        backoff = policy.retry_after_seconds * (policy.backoff_multiplier ** attempt)
        return min(backoff, policy.max_backoff_seconds)

class RateLimitExceeded(Exception):
    """Raised when an app's rate limit or daily budget is exceeded."""
