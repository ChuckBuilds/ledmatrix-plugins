#!/usr/bin/env python3
"""Regression test: Live Priority interrupts the rotation only for the leagues
that turned it on.

has_live_priority() used to ask only whether ANY enabled league had the
setting on, while has_live_content() and get_live_modes() counted every
league's live game. The core interrupts when both are true and, when the
suggested modes list is empty, falls back to every registered *_live mode. So
Premier League with Live Priority on and MLS with it off: an MLS game took
the panel whenever it was live.

Expected: has_live_priority() and get_live_modes() look only at leagues with
Live Priority on. has_live_content() still sees every league's live game,
because the rotation uses it to put live screens first.

Run standalone from the plugin directory:

    cd plugins/soccer-scoreboard
    python test_live_priority_is_per_league.py
"""

from __future__ import annotations

import logging
import sys
import threading
from pathlib import Path

PLUGIN_DIR = Path(__file__).resolve().parent
if str(PLUGIN_DIR) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR))

import test_per_league_mode_scope as scope  # noqa: E402  (installs host stubs)

manager = scope.manager


class LiveManager:
    def __init__(self, live_games=(), favorite_teams=(), show_all_live=True):
        self.live_games = list(live_games)
        self.favorite_teams = list(favorite_teams)
        self.show_all_live = show_all_live

    def has_active_celebration(self):
        return False


def _make_plugin(leagues):
    """leagues: {key: (live_priority, LiveManager)}"""
    plugin = manager.SoccerScoreboardPlugin.__new__(manager.SoccerScoreboardPlugin)
    plugin.is_enabled = True
    plugin._config_lock = threading.RLock()
    plugin._league_registry = {
        key: {"enabled": True, "live_priority": prio, "show_all_live": False}
        for key, (prio, _mgr) in leagues.items()
    }
    plugin._get_league_manager_for_mode = (
        lambda key, mode_type: leagues[key][1] if mode_type == "live" else None
    )
    return plugin


GAME = {"id": "1", "home_abbr": "MIA", "away_abbr": "LA"}


def test_other_leagues_live_game_does_not_interrupt():
    plugin = _make_plugin({
        "eng.1": (True, LiveManager()),
        "usa.1": (False, LiveManager([GAME])),
    })
    assert plugin.has_live_content() is True, "the MLS game is still live content"
    assert plugin.has_live_priority() is False, "no league with Live Priority on is live"
    assert plugin.get_live_modes() == [], plugin.get_live_modes()


def test_priority_league_interrupts_with_its_own_mode():
    plugin = _make_plugin({
        "eng.1": (True, LiveManager([dict(GAME, home_abbr="LIV", away_abbr="ARS")])),
        "usa.1": (False, LiveManager([GAME])),
    })
    assert plugin.has_live_priority() is True
    assert plugin.get_live_modes() == ["soccer_eng.1_live"], plugin.get_live_modes()


def test_no_league_opted_in():
    plugin = _make_plugin({"usa.1": (False, LiveManager([GAME]))})
    assert plugin.has_live_priority() is False


def test_favourites_filter_still_applies():
    plugin = _make_plugin({
        "eng.1": (True, LiveManager([GAME], favorite_teams=["LIV"], show_all_live=False)),
    })
    assert plugin.has_live_priority() is False, "only a favourite's game counts"
    plugin = _make_plugin({
        "eng.1": (True, LiveManager([dict(GAME, home_abbr="LIV")], favorite_teams=["LIV"],
                                    show_all_live=False)),
    })
    assert plugin.has_live_priority() is True


class CelebratingManager(LiveManager):
    def __init__(self, celebrating):
        super().__init__()
        self.celebrating = celebrating
        self.shown = 0

    def has_active_celebration(self):
        return self.celebrating

    def display(self, force_clear=False):
        self.shown += 1
        return True


def test_per_league_live_screen_shows_only_its_own_celebration():
    epl, mls = CelebratingManager(False), CelebratingManager(True)
    plugin = _make_plugin({"eng.1": (True, epl), "usa.1": (False, mls)})
    plugin._current_display_league = None
    plugin._current_display_mode_type = None
    assert plugin._get_active_celebration_manager(only_league="eng.1") is None
    assert plugin._get_active_celebration_manager(only_league="usa.1")[0] == "usa.1"
    assert plugin._get_active_celebration_manager()[0] == "usa.1", "generic: any league"
    # The stand-in has no switch-mode state, so display() logs the failure
    # past the celebration step and returns False; only the routing matters.
    plugin.logger = logging.getLogger("test")
    plugin.display("soccer_eng.1_live")
    assert mls.shown == 0, "eng.1's live screen drew usa.1's celebration"


def main() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for test in tests:
        try:
            test()
            print(f"  [PASS] {test.__name__}")
        except AssertionError as exc:
            failed += 1
            print(f"  [FAIL] {test.__name__}: {exc}")
    print("All tests passed." if not failed else f"{failed} test(s) failed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
