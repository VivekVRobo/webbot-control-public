"""Unit tests for the expanded 60-site diversity benchmark suite and scoreboard renderer."""
from __future__ import annotations

from collections import Counter

from scripts.diversity_benchmark import (
    DIVERSITY_SUITE,
    compute_scoreboard,
    render_scoreboard_markdown,
    select_sites,
)


def test_diversity_suite_is_60_unique_balanced_public_targets():
    assert len(DIVERSITY_SUITE) == 60
    names = [s[0] for s in DIVERSITY_SUITE]
    assert len(set(names)) == 60
    assert all(s[2].startswith("https://") for s in DIVERSITY_SUITE)

    counts = Counter(s[1] for s in DIVERSITY_SUITE)
    assert counts == {
        "knowledge_search": 10,
        "dev_ecosystems": 10,
        "tables_and_apis": 8,
        "forums_pagination": 8,
        "ecommerce_spa": 6,
        "i18n_non_english_rtl": 6,
        "sandbox_ui": 6,
        "expected_challenge": 4,
        "canvas_media_surface": 2,
    }
    assert sum(1 for s in DIVERSITY_SUITE if s[4]) == 4


def test_select_sites_filters_by_bucket_and_limit():
    i18n = select_sites(bucket="i18n_non_english_rtl")
    assert len(i18n) == 6
    assert len(select_sites(bucket="dev_ecosystems", limit=3)) == 3
    assert select_sites(bucket="nonexistent") == []


def test_compute_scoreboard_and_markdown_renderer():
    assert compute_scoreboard([])["total"] == 0

    results = [
        {
            "bucket": "knowledge_search",
            "outcome": "passed",
            "status": "completed",
            "elapsed_s": 2.0,
            "expected_capabilities": ["has_search", "has_pagination"],
            "detected_capabilities": ["has_search"],
        },
        {
            "bucket": "expected_challenge",
            "outcome": "paused_expected",
            "status": "paused_captcha",
            "elapsed_s": 4.0,
        },
        {
            "bucket": "sandbox_ui",
            "outcome": "failed",
            "status": "timeout",
            "elapsed_s": 65.0,
        },
    ]
    board = compute_scoreboard(results)
    assert board["total"] == 3
    assert board["passed"] == 1
    assert board["paused_expected"] == 1
    assert board["failed"] == 1
    assert board["effective_ok_rate"] == 0.6667
    assert board["median_elapsed_s"] == 4.0
    assert board["error_buckets"] == {"timeout": 1}
    assert board["profiler_recall"] == 0.5

    md = render_scoreboard_markdown({"timestamp": "2027-01-02T05:55:00Z", "scoreboard": board})
    assert "# Web Capability Scoreboard" in md
    assert "`knowledge_search` | 1 | 0 | 0 | 1" in md
    assert "`timeout`: 1" in md
