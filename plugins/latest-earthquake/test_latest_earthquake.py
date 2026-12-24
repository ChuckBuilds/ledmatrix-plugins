"""Tests for Latest Earthquake. No network: the API client is replaced.

    PYTHONPATH=/path/to/LEDMatrix python -m pytest test_latest_earthquake.py
"""

import json
import sys
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest

PLUGIN_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(PLUGIN_DIR))

from manager import (  # noqa: E402
    FEED_URL, SEARCH_URL, STYLES, LatestEarthquakePlugin, describe_age, split_place,
)
from src.plugin_system.testing import (  # noqa: E402
    MockCacheManager, MockPluginManager, VisualTestDisplayManager,
)

DAY = 86400


def quake(mag, days_ago, place="55 km SSE of Tobelo, Indonesia", kind="earthquake"):
    return {"properties": {"mag": mag, "time": int((time.time() - days_ago * DAY) * 1000),
                           "place": place, "type": kind}}


def answer(plugin, feed=(), search=()):
    """Set what the feed and the search return; None means the request failed."""
    def get(url, **_):
        features = {FEED_URL: feed, SEARCH_URL: search}[url]
        return None if features is None else {"features": list(features)}
    plugin.api.get.reset_mock()
    plugin.api.get.side_effect = get


def make(width=128, height=32):
    instance = LatestEarthquakePlugin(
        "latest-earthquake", {"enabled": True, "min_magnitude": 6.0},
        VisualTestDisplayManager(width, height), MockCacheManager(), MockPluginManager())
    instance.api = MagicMock()
    answer(instance, feed=[quake(4.8, 0.1), quake(6.4, 1), quake(7.5, 3)])
    return instance


@pytest.fixture
def plugin():
    return make()


def test_update_then_display_draws(plugin):
    plugin.update()
    assert plugin.display(force_clear=True) is True
    assert plugin.display_manager.image.getbbox() is not None


def test_newest_big_one_wins(plugin):
    plugin.update()
    assert plugin.data["magnitude"] == 6.4
    assert (plugin.data["region"], plugin.data["near"]) == ("Indonesia", "SSE of Tobelo")
    assert plugin.api.get.call_count == 1  # the feed was enough


def test_other_events_and_missing_magnitudes_are_ignored(plugin):
    answer(plugin, feed=[quake(None, 0), quake(6.5, 0.1, kind="nuclear explosion"), quake(6.1, 2)])
    plugin.update()
    assert plugin.data["magnitude"] == 6.1


def test_quiet_week_searches_once_then_keeps_the_answer(plugin):
    answer(plugin, feed=[quake(5, 1)], search=[quake(6.8, 20)])
    plugin.update()
    assert plugin.data["magnitude"] == 6.8
    answer(plugin, feed=[quake(5, 1)], search=None)
    plugin.update()
    assert plugin.data["magnitude"] == 6.8
    assert plugin.api.get.call_count == 1


def test_downgraded_quake_is_replaced(plugin):
    plugin.update()
    answer(plugin, feed=[quake(5.9, 1)], search=[quake(6.8, 20)])
    plugin.update()
    assert plugin.data["magnitude"] == 6.8


def test_display_never_fetches(plugin):
    plugin.update()
    plugin.api.get.reset_mock()
    plugin.display()
    plugin.api.get.assert_not_called()


def test_no_data_skips_the_screen(plugin):
    answer(plugin, feed=None)
    plugin.update()
    assert plugin.display() is False


def test_failed_fetch_keeps_recent_data(plugin):
    plugin.update()
    answer(plugin, feed=None)
    plugin.update()
    assert plugin.data["magnitude"] == 6.4


def test_very_old_data_is_dropped(plugin):
    plugin.update()
    plugin.cache_manager._cache_timestamps[plugin._cache_key()] = 0
    answer(plugin, feed=None)
    plugin.update()
    assert plugin.display() is False


def test_restart_reuses_the_cache(plugin):
    plugin.update()
    plugin.data = None
    plugin.api.get.reset_mock()
    plugin.update()
    plugin.api.get.assert_not_called()
    assert plugin.data["magnitude"] == 6.4


def test_saved_settings_apply_without_a_restart(plugin):
    plugin.update()
    plugin.on_config_change({"enabled": True, "min_magnitude": 7, "update_interval": 600})
    assert plugin.data is None  # the smaller earthquake is gone
    plugin.update()
    assert plugin.data["magnitude"] == 7.5
    assert plugin.get_update_interval() == 600


@pytest.mark.parametrize("raw, expected", [
    ("55 km SSE of Tobelo, Indonesia", ("Indonesia", "SSE of Tobelo")),
    ("East of Hokkaido, Japan", ("Japan", "E of Hokkaido")),
    ("9 km S of Grytviken, South Georgia and the South Sandwich Islands",
     ("South Georgia", "S of Grytviken")),
    ("southern East Pacific Rise", ("Southern East Pacific Rise", "")),
    ("2025 Kamchatka Peninsula, Russia Earthquake", ("Russia", "Kamchatka Peninsula")),
    ("9 km NE of Ridgecrest, CA", ("California", "NE of Ridgecrest")),
    ("30 km E of \u014cfunato, Japan", ("Japan", "E of Ofunato")),
    (None, ("Unknown place", "")),
    (",", ("Unknown place", "")),
])
def test_place_names(raw, expected):
    assert split_place(raw) == expected


@pytest.mark.parametrize("seconds, expected", [
    (-30, "Just now"), (90, "1 min ago"), (3600, "1 hour ago"), (7200, "2 hours ago"),
    (DAY, "1 day ago"), (59 * DAY, "59 days ago"), (1157 * DAY, "9 Sep 2001"),
])
def test_age(seconds, expected):
    assert describe_age(1_000_000_000, 1_000_000_000 + seconds) == expected


def test_user_font_is_used(plugin):
    plugin.update()
    plugin.display()
    before = plugin.display_manager.image.tobytes()
    plugin.on_config_change({**plugin.config, "customization": {"age_text": {"font_size": 10}}})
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


def test_ticker_card_is_compact(plugin):
    """In the scrolling ticker the words sit right beside the number."""
    plugin.update()
    before = plugin.display_manager.image.tobytes()
    card = plugin.get_vegas_content()
    assert plugin.display_manager.image.tobytes() == before  # drew on its own canvas
    assert card.height == 32
    ink = [card.crop((x, 0, x + 1, card.height)).getbbox() is not None for x in range(card.width)]
    assert ink[0] and ink[-1]
    longest = max(len(run) for run in "".join(".#"[on] for on in ink).split("#"))
    assert longest <= 12


def test_ticker_card_keeps_the_town_on_a_small_panel():
    plugin = make(64, 32)
    plugin.update()
    assert plugin.get_vegas_content().width > 64


def test_ticker_has_no_card_without_data_or_visible_text(plugin):
    assert plugin.get_vegas_content() is None
    plugin.update()
    plugin.on_config_change({**plugin.config, "customization": {
        name: {"visible": False} for name in STYLES}})
    assert plugin.get_vegas_content() is None
