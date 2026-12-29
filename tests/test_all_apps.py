"""
Comprehensive test suite verifying all 131 web application adapters, registry,
browsers, stealth, and autonomous mechanisms.
"""
from apps.registry import registry
from core.base_bot import BaseWebAppBot
from core.browser import resolve_launch_kwargs
from core.locators import locators
from core.stealth import HumanMovement


def test_app_registry_discovers_all_apps():
    """Verify that all 131 web apps are discovered and registered."""
    apps = registry.list_apps()
    assert len(apps) >= 131, f"Expected at least 131 apps, got {len(apps)}"


def test_all_adapters_have_valid_metadata():
    """Verify every app conforms to the BaseWebAppBot contract."""
    apps = registry.list_apps()
    for app_meta in apps:
        app_id = app_meta["app_id"]
        bot = registry.get_bot(app_id)
        assert isinstance(bot, BaseWebAppBot), f"{app_id} is not a BaseWebAppBot"
        assert bot.app_id == app_id, f"Mismatch in bot.app_id: {bot.app_id} != {app_id}"
        assert bot.app_name, f"Missing app_name for {app_id}"
        assert bot.category, f"Missing category for {app_id}"
        assert bot.default_url.startswith("http"), f"Invalid default_url for {app_id}: {bot.default_url}"
        assert len(bot.capabilities) > 0, f"No capabilities defined for {app_id}"
        assert len(bot.supported_browsers) > 0, f"No supported browsers for {app_id}"


def test_all_categories_represented():
    """Verify all major industry web application categories exist."""
    expected_categories = {
        "ai",
        "business",
        "commerce",
        "communication",
        "developer",
        "education",
        "knowledge",
        "media",
        "productivity",
        "social",
        "storage",
    }
    apps = registry.list_apps()
    found_categories = {a["category"] for a in apps}
    for cat in expected_categories:
        assert cat in found_categories, f"Category '{cat}' missing from registry"


def test_browser_profiles_resolution():
    """Verify browser launcher correctly resolves kwargs for Chrome, Brave, and Edge."""
    chrome_kwargs = resolve_launch_kwargs("chrome")
    assert "channel" in chrome_kwargs or "executable_path" in chrome_kwargs

    edge_kwargs = resolve_launch_kwargs("edge")
    assert edge_kwargs.get("channel") == "msedge" or "executable_path" in edge_kwargs

    brave_kwargs = resolve_launch_kwargs("brave")
    assert "channel" in brave_kwargs or "executable_path" in brave_kwargs


def test_stealth_engine_human_movement():
    """Verify stealth human curve generation."""
    from core.stealth.human_input import _bezier_point
    p = _bezier_point(0, 100, 200, 300, 0.5)
    assert 100 < p < 200
    assert hasattr(HumanMovement, "move_mouse")
    assert hasattr(HumanMovement, "human_click")
    assert hasattr(HumanMovement, "type_text")


def test_locators_catalog():
    """Verify self-healing locator catalog functions."""
    assert locators is not None
    assert hasattr(locators, "find")
