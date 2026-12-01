"""WoW: Forever as the display controller sees it: the harness fixture
(invented characters in the companion cache, one recorded-shape Battle.net
profile) frozen on 2026-11-28. Needs the LEDMatrix core on the path."""

import copy
import json
import os
import sys
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

pytest.importorskip("src.plugin_system.base_plugin", reason="needs the LEDMatrix core on PYTHONPATH")
freezegun = pytest.importorskip("freezegun")
from src.plugin_system.testing import MockCacheManager, MockDisplayManager, MockPluginManager  # noqa: E402

import manager as manager_mod  # noqa: E402

with open(os.path.join(HERE, "test", "harness.json"), encoding="utf-8") as fh:
    HARNESS = json.load(fh)
with open(os.path.join(HERE, "test", "fixtures", "cache.json"), encoding="utf-8") as fh:
    FIXTURE = json.load(fh)
ID = "wow-forever"


class NoNetwork:
    headers = {}

    def get(self, url, **kwargs):
        raise ConnectionError(f"tests are offline: {url}")

    post = get

    def close(self):
        pass


def make_plugin(overrides=None, fixture=None, size=(128, 64)):
    config = copy.deepcopy(HARNESS["config"])
    for key, value in (overrides or {}).items():
        if isinstance(value, dict) and isinstance(config.get(key), dict):
            config[key] = {**config[key], **value}
        else:
            config[key] = value
    cache = MockCacheManager()
    for key, value in (FIXTURE if fixture is None else fixture).items():
        cache.set(key, copy.deepcopy(value))
    display = MockDisplayManager(*size)
    plugin = manager_mod.WowForeverPlugin(ID, config, display, cache, MockPluginManager())
    plugin.api.session = NoNetwork()
    return plugin, display, cache


@pytest.fixture
def frozen():
    with freezegun.freeze_time(HARNESS["freeze_time"]) as clock:
        yield clock


def test_every_mode_draws(frozen):
    plugin, display, _ = make_plugin()
    plugin.update()
    keys = [c["key"] for c in plugin.characters]
    assert keys[:2] == ["thrak-ironhide", "zuli-moonfang"]  # the manual list leads
    assert set(keys) == {"thrak-ironhide", "zuli-moonfang", "brannoc-ashwood", "elira-dawnsong"}
    expected = {"character", "rested", "pvp", "reputation", "professions", "gear", "mail", "roster", "legacy"}
    assert set(plugin.content) == expected
    for mode in plugin.modes:
        if mode == manager_mod.LIVE_MODE:
            continue
        display.image.paste((0, 0, 0), (0, 0, 128, 64))
        assert plugin.display(force_clear=True, display_mode=mode) is True, mode
        assert display.image.getbbox() is not None, mode


def test_api_profile_merges_into_the_companion_character(frozen):
    plugin, _, _ = make_plugin()
    plugin.update()
    thrak = plugin.characters[0]
    assert thrak["sources"]["api"] and thrak["sources"]["companion"]
    assert thrak["gear_quality"]["epic"] == 2  # only the API has gear quality
    assert thrak["money"] == 4825317  # only the companion has gold


def test_screens_and_characters_obey_config(frozen):
    plugin, _, _ = make_plugin({"screens": {"mail": {"enabled": False}},
                                "characters": [{"name": "Zuli", "surname": "Moonfang", "enabled": False}],
                                "auto_discover": True, "min_level": 30})
    plugin.update()
    keys = {c["key"] for c in plugin.characters}
    assert "zuli-moonfang" not in keys and "brannoc-ashwood" not in keys
    assert plugin.display(force_clear=True, display_mode="wowf_mail") is False


def test_auto_discover_off_shows_only_the_list(frozen):
    plugin, _, _ = make_plugin({"auto_discover": False})
    plugin.update()
    assert [c["key"] for c in plugin.characters] == ["thrak-ironhide", "zuli-moonfang"]


def test_fields_off_remove_screens(frozen):
    plugin, _, _ = make_plugin({"fields": {"rested": False, "honor": False, "pvp_rank": False, "mail": False}})
    plugin.update()
    for gone in ("rested", "pvp", "mail"):
        assert gone not in plugin.content


def test_level_up_queues_a_celebration_with_live_priority(frozen):
    plugin, display, cache = make_plugin()
    plugin.update()
    assert not plugin.has_live_content()  # nothing on the first load
    state = copy.deepcopy(FIXTURE["wow-forever:companion"])
    state["data"]["characters"]["zuli-moonfang"]["level"] = 38
    state["data"]["generated_at"] += 60
    plugin.companion._state = state["data"]
    frozen.tick(60)
    plugin.update()
    assert plugin.has_live_content()
    assert plugin.get_live_modes() == ["wowf_alerts"]
    assert plugin.display(force_clear=True, display_mode="wowf_alerts") is True
    assert plugin.alerts.current["kind"] == "ding"
    frozen.tick(plugin.alert_seconds + 1)
    assert plugin.display(display_mode="wowf_alerts") is False


def test_snapshot_survives_a_restart(frozen):
    plugin, _, cache = make_plugin()
    plugin.update()
    again = manager_mod.WowForeverPlugin(ID, copy.deepcopy(HARNESS["config"]), MockDisplayManager(128, 64), cache,
                                         MockPluginManager())
    assert again._snapshot and "thrak-ironhide" in again._snapshot


def test_nothing_configured_shows_nothing(frozen):
    plugin, display, _ = make_plugin({"characters": []}, fixture={})
    plugin.update()
    assert plugin.characters == []
    assert plugin.problem
    for mode in plugin.modes:
        assert plugin.display(force_clear=True, display_mode=mode) is False


def test_vegas_scroll_and_fixed(frozen):
    plugin, _, _ = make_plugin(size=(192, 32))
    plugin.update()
    cards = plugin.get_vegas_content()
    assert len(cards) == 1 + len(plugin.characters)
    assert all(c.height == 32 for c in cards)
    plugin.vegas_mode = "fixed"
    blocks = plugin.get_vegas_content()
    assert blocks and all(b.size == (192, 32) for b in blocks)
    assert plugin.get_vegas_content_type() == "multi"


def test_wide_panels_pair_characters(frozen):
    plugin, _, _ = make_plugin(size=(256, 64))
    plugin.update()
    assert plugin.content["rested"][0].get("pair")


def test_config_change_applies_live(frozen):
    plugin, _, _ = make_plugin()
    plugin.update()
    cfg = copy.deepcopy(HARNESS["config"])
    cfg["screens"] = {"roster": {"enabled": True, "sort_by": "gold"}}
    plugin.on_config_change(cfg)
    assert plugin.roster_sort == "gold"
    assert plugin.content["roster"][0]["rows"][0]["char"]["key"] == "thrak-ironhide"


def test_display_duration_counts_items(frozen):
    plugin, _, _ = make_plugin()
    plugin.update()
    plugin.display(force_clear=True, display_mode="wowf_character")
    assert plugin.get_display_duration() == 4 * plugin.item_seconds


def test_animated_frames_and_high_fps(frozen):
    plugin, display, _ = make_plugin({"advanced": {"animations": True}})
    plugin.update()
    assert plugin.display(force_clear=True, display_mode="wowf_character")
    assert plugin.needs_high_fps
    frozen.tick(0.5)
    assert plugin.display(display_mode="wowf_character")
    assert time.time()


def test_app_transport_shows_the_pairing_card_and_takes_the_panel_on_request(frozen):
    plugin, display, _ = make_plugin({"companion": {"transport": "app", "listen_port": 0}})
    try:
        plugin.update()
        receiver = plugin.companion.receiver
        assert receiver.running and not receiver.paired
        items = plugin._screen_items("character")
        assert items[0].get("pairing") and len(items) > 1  # in the rotation, ahead of the characters
        assert plugin.get_live_modes() == [manager_mod.LIVE_MODE]
        receiver.request_code()  # the app is on its "code from the panel" step
        assert plugin.has_live_priority() and plugin.has_live_content()
        assert plugin.get_live_modes() == ["wowf_character"]
        assert [bool(i.get("pairing")) for i in plugin._screen_items("character")] == [True]
        assert plugin.display(force_clear=True, display_mode="wowf_character") is True
        receiver.pair(receiver.code, "pc")
        assert not plugin._code_requested()
        assert plugin._pairing_item() is None  # paired: the card leaves the rotation
    finally:
        plugin.cleanup()


class IconServer:
    """Answers only Blizzard's public icon server, with a real (tiny) JPEG."""
    headers = {}

    def __init__(self):
        import io
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (56, 56), (200, 60, 20)).save(buf, "JPEG")
        self.jpeg, self.urls = buf.getvalue(), []

    def get(self, url, **kwargs):
        if not url.startswith("https://render.worldofwarcraft.com/"):
            raise ConnectionError(f"only the icon server: {url}")
        self.urls.append(url)
        resp = type("R", (), {})()
        resp.status_code, resp.content, resp.headers = 200, self.jpeg, {"content-type": "image/jpeg"}
        resp.raise_for_status = lambda: None
        return resp

    post = get

    def close(self):
        pass


def test_official_icons_load_without_battlenet_keys(frozen):
    import wowf_art as art
    art.clear_official()
    try:
        plugin, _, _ = make_plugin({"advanced": {"official_icons": True}})
        assert not plugin.api.configured
        server = plugin.api.session = IconServer()
        plugin.update()
        classes = {c["class"] for c in plugin.characters if c.get("class") in manager_mod.CLASS_ICON_FILES}
        assert classes and all(art.has_official("class", cls) for cls in classes)
        assert all("/forever-us/icons/56/" in u for u in server.urls)
        # an item the addon reported with its icon file number
        assert plugin._load_icons([{"worn": [{"item_id": 19019, "icon": 135349}]}], "ns")
        assert art.has_official("item", 19019)
        assert server.urls[-1].endswith("/135349.jpg")
        # without the file number (and without keys) there is nothing to fetch
        assert not plugin._load_icons([{"worn": [{"item_id": 25}]}], "ns")
        # the setting turns them off (and drops what was loaded)
        plugin.on_config_change({**plugin.config, "advanced": {"official_icons": False}})
        assert not art.has_official("item", 19019)
        assert not plugin._load_icons([{"worn": [{"item_id": 7, "icon": 135349}]}], "ns")
    finally:
        art.clear_official()


def test_a_fresh_install_listens_for_the_app_and_shows_the_pairing_card(frozen):
    config = {k: v for k, v in HARNESS["config"].items() if k != "companion"}
    config["companion"] = {"listen_port": 0}
    plugin = manager_mod.WowForeverPlugin(ID, config, MockDisplayManager(128, 64), MockCacheManager(),
                                          MockPluginManager())
    try:
        plugin.api.session = NoNetwork()
        assert plugin.transport == "app" and plugin.companion.receiver.running
        plugin.update()
        assert plugin._pairing_item() is not None
    finally:
        plugin.cleanup()
