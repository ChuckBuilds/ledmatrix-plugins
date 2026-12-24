"""Tests for __PLUGIN_NAME__. No network: the API client is replaced.

    PYTHONPATH=/path/to/LEDMatrix python -m pytest test___MODULE__.py
"""

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

PLUGIN_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(PLUGIN_DIR))

from manager import STYLES, __CLASS_NAME__  # noqa: E402
from src.plugin_system.testing import (  # noqa: E402
    MockCacheManager, MockPluginManager, VisualTestDisplayManager,
)

PAYLOAD = {"name": "demo", "stargazers_count": 42, "open_issues_count": 3}


@pytest.fixture
def plugin():
    instance = __CLASS_NAME__(
        "__PLUGIN_ID__", {"enabled": True, "repo": "me/demo"},
        VisualTestDisplayManager(128, 32), MockCacheManager(), MockPluginManager())
    instance.api = MagicMock()
    instance.api.get.return_value = PAYLOAD
    return instance


def test_update_then_display_draws(plugin):
    plugin.update()
    assert plugin.display(force_clear=True) is True
    assert plugin.display_manager.image.getbbox() is not None


def test_display_never_fetches(plugin):
    plugin.update()
    plugin.api.get.reset_mock()
    plugin.display()
    plugin.api.get.assert_not_called()


def test_no_data_skips_the_screen(plugin):
    plugin.api.get.return_value = None
    plugin.update()
    assert plugin.display() is False


def test_failed_fetch_keeps_recent_data(plugin):
    plugin.update()
    plugin.api.get.return_value = None
    plugin.update()
    assert plugin.data["stars"] == 42


def test_very_old_data_is_dropped(plugin):
    plugin.update()
    plugin.cache_manager._cache_timestamps[plugin._cache_key()] = 0
    plugin.api.get.return_value = None
    plugin.update()
    assert plugin.display() is False


def test_restart_reuses_the_cache(plugin):
    plugin.update()
    plugin.data = None
    plugin.api.get.reset_mock()
    plugin.update()
    plugin.api.get.assert_not_called()
    assert plugin.data["stars"] == 42


def test_saved_settings_apply_without_a_restart(plugin):
    plugin.update()
    plugin.on_config_change({"enabled": True, "repo": "me/other", "update_interval": 600})
    assert plugin.repo == "me/other"
    assert plugin.data is None  # the old repository's numbers are gone
    plugin.update()
    assert plugin.get_update_interval() == 600


def test_user_font_is_used(plugin):
    plugin.update()
    plugin.display()
    before = plugin.display_manager.image.tobytes()
    plugin.on_config_change({**plugin.config, "customization": {"value_text": {"font_size": 10}}})
    plugin.display()
    assert plugin.display_manager.image.tobytes() != before


def test_code_and_schema_styles_agree():
    schema = json.loads((PLUGIN_DIR / "config_schema.json").read_text(encoding="utf-8"))
    declared = schema["properties"]["customization"]["x-style-elements"]
    assert set(declared) == set(STYLES)
    for name, style in STYLES.items():
        assert declared[name]["font"]["default"] == style["classic_font"]
        assert declared[name]["size"]["default"] == style["classic_size"]
        assert tuple(declared[name]["color"]["default"]) == style["classic_color"]
