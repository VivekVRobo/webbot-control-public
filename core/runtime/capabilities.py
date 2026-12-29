"""
DATR Runtime — App Capability Declarations
Apps declare capabilities as flags, not exclusive categories.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class AppCapabilities:
    """Capability flags for a web application."""
    navigation: bool = True               # Click → page navigates
    streaming: bool = False               # Response streams over time (AI chatbots)
    authentication_required: bool = False
    stateful: bool = False                # Operations depend on session state
    batchable: bool = False               # Same workflow can repeat N times
    transactional: bool = False           # Operations must be atomic (email, payment)
    downloadable: bool = False            # Can produce downloadable files
    idempotency_required: bool = False    # Retries can cause duplicates

    def to_dict(self) -> dict[str, bool]:
        return {
            "navigation": self.navigation,
            "streaming": self.streaming,
            "authentication_required": self.authentication_required,
            "stateful": self.stateful,
            "batchable": self.batchable,
            "transactional": self.transactional,
            "downloadable": self.downloadable,
            "idempotency_required": self.idempotency_required,
        }

# ---------------------------------------------------------------------------
# Capability Registry — All 131 Apps
# ---------------------------------------------------------------------------

APP_CAPABILITIES: dict[str, AppCapabilities] = {
    # ─── AI & Productivity ─────────────────────────────────────────────
    "chatgpt":       AppCapabilities(streaming=True, authentication_required=True, stateful=True, batchable=True, downloadable=True),
    "claude":        AppCapabilities(streaming=True, authentication_required=True, stateful=True, batchable=True),
    "gemini":        AppCapabilities(streaming=True, authentication_required=True, stateful=True, batchable=True),
    "perplexity":    AppCapabilities(streaming=True, authentication_required=True, stateful=True),
    "poe":           AppCapabilities(streaming=True, authentication_required=True, stateful=True),
    "huggingface":   AppCapabilities(navigation=True, authentication_required=True, batchable=True),
    "replicate":     AppCapabilities(navigation=True, authentication_required=True, batchable=True, downloadable=True),

    # ─── Developer & Code ─────────────────────────────────────────────
    "github":        AppCapabilities(navigation=True, authentication_required=True, stateful=True, batchable=True),
    "gitlab":        AppCapabilities(navigation=True, authentication_required=True, stateful=True, batchable=True),
    "stackoverflow": AppCapabilities(navigation=True, batchable=True),
    "npm":           AppCapabilities(navigation=True, batchable=True),
    "pypi":          AppCapabilities(navigation=True, batchable=True),

    # ─── Project Management ───────────────────────────────────────────
    "jira":          AppCapabilities(authentication_required=True, stateful=True, transactional=True, batchable=True, idempotency_required=True),
    "trello":        AppCapabilities(authentication_required=True, stateful=True, transactional=True, batchable=True),
    "asana":         AppCapabilities(authentication_required=True, stateful=True, transactional=True, batchable=True),
    "monday":        AppCapabilities(authentication_required=True, stateful=True, transactional=True, batchable=True),
    "clickup":       AppCapabilities(authentication_required=True, stateful=True, transactional=True, batchable=True),
    "linear":        AppCapabilities(authentication_required=True, stateful=True, transactional=True, batchable=True),
    "basecamp":      AppCapabilities(authentication_required=True, stateful=True, transactional=True),
    "todoist":       AppCapabilities(authentication_required=True, stateful=True, transactional=True, batchable=True),

    # ─── Communication ────────────────────────────────────────────────
    "gmail":         AppCapabilities(authentication_required=True, stateful=True, transactional=True, batchable=True, idempotency_required=True),
    "outlook":       AppCapabilities(authentication_required=True, stateful=True, transactional=True, batchable=True, idempotency_required=True),
    "slack":         AppCapabilities(authentication_required=True, stateful=True, transactional=True, batchable=True),
    "discord":       AppCapabilities(authentication_required=True, stateful=True, transactional=True, batchable=True),
    "teams":         AppCapabilities(authentication_required=True, stateful=True, transactional=True, batchable=True),
    "telegram":      AppCapabilities(authentication_required=True, stateful=True, transactional=True, batchable=True),
    "whatsapp":      AppCapabilities(authentication_required=True, stateful=True, transactional=True),
    "zoom":          AppCapabilities(authentication_required=True, stateful=True),

    # ─── Docs & Knowledge ────────────────────────────────────────────
    "notion":        AppCapabilities(authentication_required=True, stateful=True, transactional=True, batchable=True),
    "confluence":    AppCapabilities(authentication_required=True, stateful=True, transactional=True, batchable=True),
    "google_docs":   AppCapabilities(authentication_required=True, stateful=True, transactional=True),
    "google_sheets": AppCapabilities(authentication_required=True, stateful=True, transactional=True, batchable=True),
    "airtable":      AppCapabilities(authentication_required=True, stateful=True, transactional=True, batchable=True),
    "coda":          AppCapabilities(authentication_required=True, stateful=True, transactional=True),

    # ─── Search & Reference ──────────────────────────────────────────
    "wikipedia":     AppCapabilities(navigation=True, batchable=True),

    # ─── Social Media ─────────────────────────────────────────────────
    "reddit":        AppCapabilities(navigation=True, authentication_required=True, stateful=True),
    "twitter":       AppCapabilities(authentication_required=True, stateful=True, transactional=True, batchable=True),
    "linkedin":      AppCapabilities(authentication_required=True, stateful=True, transactional=True, batchable=True),
    "pinterest":     AppCapabilities(navigation=True, authentication_required=True, batchable=True, downloadable=True),
    "tumblr":        AppCapabilities(navigation=True, authentication_required=True),
    "mastodon":      AppCapabilities(authentication_required=True, stateful=True, transactional=True),

    # ─── E-Commerce ───────────────────────────────────────────────────
    "amazon":        AppCapabilities(navigation=True, batchable=True),
    "ebay":          AppCapabilities(navigation=True, batchable=True),
    "etsy":          AppCapabilities(navigation=True, batchable=True),
    "shopify":       AppCapabilities(authentication_required=True, stateful=True, transactional=True, batchable=True),
    "aliexpress":    AppCapabilities(navigation=True, batchable=True),

    # ─── Cloud & DevOps ──────────────────────────────────────────────
    "vercel":        AppCapabilities(authentication_required=True, stateful=True, transactional=True),
    "netlify":       AppCapabilities(authentication_required=True, stateful=True, transactional=True),
    "digitalocean":  AppCapabilities(authentication_required=True, stateful=True, transactional=True),
    "cloudflare":    AppCapabilities(authentication_required=True, stateful=True, transactional=True),

    # ─── Design ───────────────────────────────────────────────────────
    "figma":         AppCapabilities(authentication_required=True, stateful=True, downloadable=True),
    "canva":         AppCapabilities(authentication_required=True, stateful=True, downloadable=True, batchable=True),
    "dribbble":      AppCapabilities(navigation=True, batchable=True, downloadable=True),
    "behance":       AppCapabilities(navigation=True, batchable=True),

    # ─── Media & Entertainment ────────────────────────────────────────
    "youtube":       AppCapabilities(navigation=True, authentication_required=True, downloadable=True),
    "spotify":       AppCapabilities(authentication_required=True, stateful=True),
    "twitch":        AppCapabilities(navigation=True, authentication_required=True, streaming=True),
    "soundcloud":    AppCapabilities(navigation=True, downloadable=True),
    "vimeo":         AppCapabilities(navigation=True, authentication_required=True, downloadable=True),

    # ─── CRM & Sales ─────────────────────────────────────────────────
    "salesforce":    AppCapabilities(authentication_required=True, stateful=True, transactional=True, batchable=True, idempotency_required=True),
    "hubspot":       AppCapabilities(authentication_required=True, stateful=True, transactional=True, batchable=True),
    "zendesk":       AppCapabilities(authentication_required=True, stateful=True, transactional=True, batchable=True),
    "freshdesk":     AppCapabilities(authentication_required=True, stateful=True, transactional=True, batchable=True),
    "intercom":      AppCapabilities(authentication_required=True, stateful=True, transactional=True),

    # ─── Finance & Payments ──────────────────────────────────────────
    "stripe":        AppCapabilities(authentication_required=True, stateful=True, transactional=True, idempotency_required=True),
    "paypal":        AppCapabilities(authentication_required=True, stateful=True, transactional=True, idempotency_required=True),
    "wise":          AppCapabilities(authentication_required=True, stateful=True, transactional=True, idempotency_required=True),

    # ─── CI/CD & Monitoring ──────────────────────────────────────────
    "datadog":       AppCapabilities(authentication_required=True, stateful=True, batchable=True),
    "sentry":        AppCapabilities(authentication_required=True, stateful=True, batchable=True),

    # ─── Education & Learning ────────────────────────────────────────
    "coursera":      AppCapabilities(navigation=True, authentication_required=True),
    "udemy":         AppCapabilities(navigation=True, authentication_required=True),
    "khan_academy":  AppCapabilities(navigation=True),
    "leetcode":      AppCapabilities(navigation=True, authentication_required=True, stateful=True),
    "hackerrank":    AppCapabilities(navigation=True, authentication_required=True, stateful=True),

    # ─── Storage & Files ─────────────────────────────────────────────
    "google_drive":  AppCapabilities(authentication_required=True, stateful=True, downloadable=True, batchable=True),
    "dropbox":       AppCapabilities(authentication_required=True, stateful=True, downloadable=True, batchable=True),
    "onedrive":      AppCapabilities(authentication_required=True, stateful=True, downloadable=True, batchable=True),
    "box":           AppCapabilities(authentication_required=True, stateful=True, downloadable=True, batchable=True),
    "mega":          AppCapabilities(authentication_required=True, stateful=True, downloadable=True),

    # ─── Misc ─────────────────────────────────────────────────────────
    "loom":          AppCapabilities(authentication_required=True, stateful=True, downloadable=True),
    "miro":          AppCapabilities(authentication_required=True, stateful=True),
    "postman":       AppCapabilities(authentication_required=True, stateful=True, batchable=True),
    "webflow":       AppCapabilities(authentication_required=True, stateful=True, downloadable=True),
    "wordpress":     AppCapabilities(authentication_required=True, stateful=True, transactional=True, batchable=True),
    "medium":        AppCapabilities(authentication_required=True, stateful=True, transactional=True),
    "substack":      AppCapabilities(authentication_required=True, stateful=True, transactional=True),
    "kaggle":        AppCapabilities(navigation=True, authentication_required=True, downloadable=True, batchable=True),

    # ─── Aliases & Additional Registered Apps (Full 131-App Coverage) ──
    "artstation":     AppCapabilities(navigation=True, batchable=True, downloadable=True),
    "arxiv":          AppCapabilities(navigation=True, batchable=True, downloadable=True),
    "aws":            AppCapabilities(authentication_required=True, stateful=True, transactional=True, idempotency_required=True),
    "azure":          AppCapabilities(authentication_required=True, stateful=True, transactional=True, idempotency_required=True),
    "bluesky":        AppCapabilities(authentication_required=True, stateful=True, transactional=True),
    "brevo":          AppCapabilities(authentication_required=True, stateful=True, transactional=True, batchable=True),
    "cohere":         AppCapabilities(streaming=True, authentication_required=True, stateful=True, batchable=True),
    "coingecko":      AppCapabilities(navigation=True, batchable=True),
    "coinmarketcap":  AppCapabilities(navigation=True, batchable=True),
    "deepseek":       AppCapabilities(streaming=True, authentication_required=True, stateful=True, batchable=True),
    "dockerhub":      AppCapabilities(navigation=True, authentication_required=True, batchable=True),
    "edx":            AppCapabilities(navigation=True, authentication_required=True),
    "evernote":       AppCapabilities(authentication_required=True, stateful=True, transactional=True),
    "framer":         AppCapabilities(authentication_required=True, stateful=True, downloadable=True),
    "gcp":            AppCapabilities(authentication_required=True, stateful=True, transactional=True, idempotency_required=True),
    "glassdoor":      AppCapabilities(navigation=True, batchable=True),
    "google_calendar": AppCapabilities(authentication_required=True, stateful=True, transactional=True),
    "google_keep":    AppCapabilities(authentication_required=True, stateful=True, transactional=True),
    "google_meet":    AppCapabilities(authentication_required=True, stateful=True),
    "grok":           AppCapabilities(streaming=True, authentication_required=True, stateful=True, batchable=True),
    "groq":           AppCapabilities(streaming=True, authentication_required=True, stateful=True, batchable=True),
    "huggingchat":    AppCapabilities(streaming=True, stateful=True, batchable=True),
    "indeed":         AppCapabilities(navigation=True, batchable=True),
    "mailchimp":      AppCapabilities(authentication_required=True, stateful=True, transactional=True, batchable=True),
    "microsoft_todo": AppCapabilities(authentication_required=True, stateful=True, transactional=True, batchable=True),
    "mistral":        AppCapabilities(streaming=True, authentication_required=True, stateful=True, batchable=True),
    "mural":          AppCapabilities(authentication_required=True, stateful=True),
    "onenote":        AppCapabilities(authentication_required=True, stateful=True, transactional=True),
    "openrouter":     AppCapabilities(navigation=True, authentication_required=True, batchable=True),
    "protonmail":     AppCapabilities(authentication_required=True, stateful=True, transactional=True, idempotency_required=True),
    "quora":          AppCapabilities(navigation=True, batchable=True),
    "railway":        AppCapabilities(authentication_required=True, stateful=True, transactional=True),
    "render":         AppCapabilities(authentication_required=True, stateful=True, transactional=True),
    "revolut":        AppCapabilities(authentication_required=True, stateful=True, transactional=True, idempotency_required=True),
    "supabase":       AppCapabilities(authentication_required=True, stateful=True, transactional=True),
    "threads":        AppCapabilities(authentication_required=True, stateful=True, transactional=True),
    "together":       AppCapabilities(streaming=True, authentication_required=True, stateful=True, batchable=True),
    "tradingview":    AppCapabilities(navigation=True, batchable=True),
    "wandb":          AppCapabilities(authentication_required=True, stateful=True, batchable=True),
    "wetransfer":     AppCapabilities(navigation=True, downloadable=True, batchable=True),
    "wix":            AppCapabilities(authentication_required=True, stateful=True, downloadable=True),
    "yahoo_finance":  AppCapabilities(navigation=True, batchable=True),
    "zoho_crm":       AppCapabilities(authentication_required=True, stateful=True, transactional=True, batchable=True),
    "zoho_mail":      AppCapabilities(authentication_required=True, stateful=True, transactional=True, idempotency_required=True),
}

def get_capabilities(app_id: str) -> AppCapabilities:
    """Get capabilities for an app, falling back to defaults."""
    return APP_CAPABILITIES.get(app_id, AppCapabilities())
