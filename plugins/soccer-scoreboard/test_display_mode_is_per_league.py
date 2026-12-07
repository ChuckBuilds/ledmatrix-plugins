#!/usr/bin/env python3
"""Regression test: each league's Display Mode (switch/scroll) applies to that
league only.

display() used to ask whether ANY enabled league scrolled a game type. If one
league set Recent to 'scroll', every league's Recent slot drew one strip of the
scroll leagues' games, so a league left on 'switch' was never shown, and each
scroll league's slot repeated the same combined strip.

Expected: a per-league mode (soccer_esp.1_recent) follows esp.1's own setting.
A scroll league's slot scrolls that league's games only. Because the scroll
manager keeps one strip per game type, building one league's strip marks the
other league's strip of the same type for a rebuild.

Run standalone from the plugin directory:

    cd plugins/soccer-scoreboard
    python test_display_mode_is_per_league.py
"""

from __future__ import annotations

import contextlib
import sys
import threading
import time
from pathlib import Path

PLUGIN_DIR = Path(__file__).resolve().parent
if str(PLUGIN_DIR) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR))

import test_per_league_mode_scope as scope  # noqa: E402  (installs host stubs)

manager = scope.manager
FakeManager = scope.FakeManager


class FakeScroll:
    """The scroll manager: one strip per game type, like the real one."""

    def __init__(self):
        self.strips = {}
        self.prepared = []

    def prepare_and_display(self, games, mode_type, leagues, rankings):
        self.strips[mode_type] = [g["id"] for g in games]
        self.prepared.append((mode_type, tuple(leagues)))
        return True

    def display_frame(self, mode_type):
        return mode_type in self.strips

    def is_complete(self, mode_type):
        return False


def _make_plugin(managers_by_league, modes):
    """modes: {league: {'recent': 'scroll'|'switch', ...}}"""
    plugin = scope._make_plugin(managers_by_league)
    del plugin._should_use_scroll_mode  # the real "does any league scroll" check
    plugin._display_mode_settings = modes
    plugin._scroll_manager = FakeScroll()
    plugin._scroll_prepared = {}
    plugin._scroll_active = {}
    plugin._league_registry = {k: {"enabled": True} for k in managers_by_league}
    plugin._refresh_live_scroll_managers = lambda *a, **k: None
    plugin._live_scroll_needs_rebuild = lambda *a, **k: False
    plugin._ensure_manager_updated = lambda m: None
    plugin.has_live_content = lambda: False
    plugin._get_rankings_cache = lambda: {}
    plugin._live_scroll_fingerprint = lambda *a, **k: ()
    plugin._preserving_scroll_position = lambda *a, **k: contextlib.nullcontext()
    plugin._note_live_scroll_built = lambda *a, **k: None
    plugin._get_games_from_manager = lambda m, mt: [dict(g) for g in m.games_list]
    return plugin


def test_switch_league_still_shows_when_another_scrolls() -> None:
    eng = FakeManager("eng.1", [{"id": "ars-che"}])
    esp = FakeManager("esp.1", [{"id": "rma-bar"}])
    plugin = _make_plugin({"eng.1": eng, "esp.1": esp},
                          {"eng.1": {"recent": "scroll"}, "esp.1": {"recent": "switch"}})

    assert plugin.display("soccer_esp.1_recent") is True
    assert esp.display_calls == 1, "esp.1 is on 'switch': its slot must draw its own card"
    assert plugin._scroll_manager.prepared == [], (
        "esp.1's slot built a scroll strip because another league scrolls")
    print("  [ok] a 'switch' league is drawn while another league scrolls")


def test_scroll_league_scrolls_only_its_own_games() -> None:
    eng = FakeManager("eng.1", [{"id": "ars-che"}])
    ger = FakeManager("ger.1", [{"id": "bay-bvb"}])
    plugin = _make_plugin({"eng.1": eng, "ger.1": ger},
                          {"eng.1": {"recent": "scroll"}, "ger.1": {"recent": "scroll"}})

    assert plugin.display("soccer_eng.1_recent") is True
    assert plugin._scroll_manager.strips.get("recent") == ["ars-che"], (
        f"eng.1's strip holds {plugin._scroll_manager.strips.get('recent')}")
    assert plugin.display("soccer_ger.1_recent") is True
    assert plugin._scroll_manager.strips.get("recent") == ["bay-bvb"], (
        f"ger.1's strip holds {plugin._scroll_manager.strips.get('recent')}")
    assert eng.display_calls == ger.display_calls == 0, "scroll slots must not switch-draw"
    print("  [ok] each scroll league's slot scrolls its own games")


def test_shared_strip_is_rebuilt_when_its_league_comes_back() -> None:
    eng = FakeManager("eng.1", [{"id": "ars-che"}])
    ger = FakeManager("ger.1", [{"id": "bay-bvb"}])
    plugin = _make_plugin({"eng.1": eng, "ger.1": ger},
                          {"eng.1": {"recent": "scroll"}, "ger.1": {"recent": "scroll"}})

    plugin.display("soccer_eng.1_recent")
    plugin.display("soccer_ger.1_recent")
    plugin.display("soccer_eng.1_recent")
    assert plugin._scroll_manager.strips.get("recent") == ["ars-che"], (
        "eng.1's slot came back to ger.1's strip: the strip it built earlier "
        "was overwritten but still counted as prepared")
    assert len(plugin._scroll_manager.prepared) == 3
    print("  [ok] a league's strip is rebuilt after another league replaced it")


def test_other_game_types_are_untouched() -> None:
    eng = FakeManager("eng.1", [{"id": "ars-che"}])
    plugin = _make_plugin({"eng.1": eng},
                          {"eng.1": {"recent": "scroll", "upcoming": "scroll"}})
    plugin.display("soccer_eng.1_recent")
    plugin.display("soccer_eng.1_upcoming")
    plugin.display("soccer_eng.1_recent")
    assert len(plugin._scroll_manager.prepared) == 2, (
        "building the upcoming strip must not force the recent one to rebuild")
    print("  [ok] building one game type's strip leaves the others prepared")


def test_generic_mode_keeps_the_combined_strip() -> None:
    eng = FakeManager("eng.1", [{"id": "ars-che"}])
    esp = FakeManager("esp.1", [{"id": "rma-bar"}])
    plugin = _make_plugin({"eng.1": eng, "esp.1": esp},
                          {"eng.1": {"recent": "scroll"}, "esp.1": {"recent": "switch"}})
    calls = []
    plugin._display_scroll_mode = lambda dm, mt, fc, league_key=None: calls.append(league_key) or True
    # the generic soccer_<type> mode still scrolls every scroll league together
    plugin._should_use_scroll_mode = lambda mt: True
    assert plugin.display("soccer_recent") is True
    assert calls == [None], f"generic soccer_recent called scroll with {calls}"
    print("  [ok] generic soccer_recent keeps the combined strip")


def test_live_rebuild_keeps_position_only_on_its_own_strip() -> None:
    """A live rebuild after another league replaced the strip starts at zero."""
    eng = FakeManager("eng.1", [{"id": "ars-che"}])
    ger = FakeManager("ger.1", [{"id": "bay-bvb"}])
    plugin = _make_plugin({"eng.1": eng, "ger.1": ger},
                          {"eng.1": {"live": "scroll"}, "ger.1": {"live": "scroll"}})
    preserved = []

    def preserving(mode_type, active, scroll_key=None):
        preserved.append((scroll_key, active))
        return contextlib.nullcontext()

    plugin._preserving_scroll_position = preserving
    plugin.display("soccer_eng.1_live")               # eng.1 builds the live strip
    plugin.display("soccer_ger.1_live")               # ger.1 replaces it
    plugin._live_scroll_needs_rebuild = lambda *a, **k: True  # a score changes
    plugin.display("soccer_eng.1_live")               # eng.1 rebuilds
    assert preserved[-1][1] is False, (
        f"eng.1's rebuild kept ger.1's scroll position: {preserved}")
    plugin.display("soccer_eng.1_live")               # another score change, same strip
    assert preserved[-1][1] is True, (
        f"a refresh of eng.1's own strip must keep its position: {preserved}")
    print("  [ok] live rebuild keeps the position only on its own strip")


def test_internal_cycling_moves_to_the_live_league() -> None:
    """With no mode from the core, cycling settles on a league that is live."""
    eng = FakeManager("eng.1", [])
    usa = FakeManager("usa.1", [{"id": "mia-la"}])
    plugin = _make_plugin({"eng.1": eng, "usa.1": usa},
                          {"eng.1": {"live": "scroll"}, "usa.1": {"live": "scroll"}})
    plugin._config_lock = threading.RLock()
    plugin.modes = ["soccer_eng.1_live", "soccer_usa.1_live"]
    plugin.current_mode_index = 0
    plugin.last_mode_switch = time.time()   # no timed rotation during the test
    plugin.display_duration = 3600
    plugin.has_live_content = lambda: True  # MLS is live
    plugin._live_league_keys = lambda priority_only=False: ["usa.1"]
    shown = []
    plugin._display_scroll_mode = (
        lambda dm, mt, fc, league_key=None: shown.append(league_key) or True)
    for _ in range(3):
        plugin.display()
    assert shown == ["usa.1"] * 3, f"internal cycling showed {shown}"
    assert plugin.current_mode_index == 1
    print("  [ok] internal cycling moves to the league that is live")


def main() -> int:
    tests = [
        test_live_rebuild_keeps_position_only_on_its_own_strip,
        test_internal_cycling_moves_to_the_live_league,
        test_switch_league_still_shows_when_another_scrolls,
        test_scroll_league_scrolls_only_its_own_games,
        test_shared_strip_is_rebuilt_when_its_league_comes_back,
        test_other_game_types_are_untouched,
        test_generic_mode_keeps_the_combined_strip,
    ]
    failed = 0
    for t in tests:
        try:
            t()
        except AssertionError as e:
            print(f"  [FAIL] {t.__name__}: {e}")
            failed += 1
    if failed:
        return 1
    print("All tests passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
