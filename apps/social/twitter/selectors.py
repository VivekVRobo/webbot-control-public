"""
Twitter / X UI Selectors Registry
Comprehensive multi-tier fallback selectors for automating https://x.com
"""
from __future__ import annotations

TWITTER_SELECTORS = {
    # ── Auth Markers (Strictly verified account DOM) ────────────────────────
    "auth_indicators": [
        'div[data-testid="SideNav_AccountSwitcher_Button"]',
        'a[data-testid="AppTabBar_Profile_Link"]',
        'a[aria-label="Profile"]',
        'div[data-testid="primaryColumn"] div[data-testid="tweetTextarea_0"]',
    ],
    "login_screen_markers": [
        'a[href="/login"]',
        'a[data-testid="loginButton"]',
        'a:has-text("Sign in")',
        'input[autocomplete="username"]',
        'div[data-testid="sheetDialog"]',
    ],

    # ── Compose Tweet / Post ────────────────────────────────────────────────
    "tweet_textarea": [
        'div[data-testid="tweetTextarea_0"]',
        'div[role="textbox"][data-testid="tweetTextarea_0"]',
        'div[aria-label="Post text"]',
        'div[role="textbox"]',
    ],
    "tweet_button": [
        'button[data-testid="tweetButtonInline"]',
        'button[data-testid="tweetButton"]',
        'div[data-testid="tweetButtonInline"]',
        'button:has-text("Post")',
    ],
    "new_post_nav": [
        'a[data-testid="SideNav_NewTweet_Button"]',
        'a[aria-label="Post"]',
        'button:has-text("Post")',
    ],

    # ── Feed & Tweets ───────────────────────────────────────────────────────
    "tweet_articles": [
        'article[data-testid="tweet"]',
        'div[data-testid="cellInnerDiv"] article',
    ],

    # ── Search ──────────────────────────────────────────────────────────────
    "search_input": [
        'input[data-testid="SearchBox_Search_Input"]',
        'input[aria-label="Search query"]',
        'input[placeholder*="Search"]',
    ],
    "notifications_tab": [
        'a[data-testid="AppTabBar_Notifications_Link"]',
        'a[aria-label*="Notifications"]',
    ],
}
