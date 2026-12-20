#!/usr/bin/env python3
"""NCAA basketball sees more than its favourites' own games.

Two fetch paths left the selection with nothing to choose from (reported
2026-12-20: "only pulling in my favorite team and not other ranked matchups",
favourites only OFF):

1. Recent/Upcoming read ONLY the favourite teams' schedules once any favourite
   was set; the league scoreboard was the fallback for no favourites at all. So
   every "other" game was the favourite's own, and the other-games / ranked
   settings had nothing to fill their slots with.
2. Live read ESPN's default college scoreboard, which lists only the day's
   featured games -- 5 of 37 men's games on 2026-12-20 -- so a favourite
   outside them was never seen live at all.

The checks drive the real methods with every network call replaced, so no
request is made.

Run: <core-venv>/bin/python plugins/basketball-scoreboard/test_ncaa_sees_the_whole_league.py
"""

import logging
import os
import sys
from pathlib import Path

PLUGIN_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(PLUGIN_DIR))
_core = os.environ.get("LEDMATRIX_CORE", "")
for _candidate in (_core, str(PLUGIN_DIR.parents[2] / "LEDMatrix")):
    if _candidate and (Path(_candidate) / "src" / "plugin_system").is_dir():
        sys.path.insert(0, _candidate)
        break

try:
    import ncaam_basketball_managers as ncaam  # noqa: E402
    import ncaaw_basketball_managers as ncaaw  # noqa: E402
except ImportError as exc:
    print(f"SKIP: cannot import the NCAA managers without a LEDMatrix core ({exc})")
    sys.exit(2)

FAILURES = []


def check(label, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + (f"  [{detail}]" if detail else ""))
    if not ok:
        FAILURES.append(label)


FAV_GAME = {"id": "1", "shortName": "TTU @ DUKE"}
RANKED_GAME = {"id": "2", "shortName": "CONN VS UVA"}


def make_stub(module, base_name, api_name, favorites, favorites_only, fav_events=True):
    base = getattr(module, base_name)

    class Stub:
        _season_year = base._season_year
        _fetch_api = getattr(base, api_name)
        _fetch_todays_games = base._fetch_todays_games

        def __init__(self):
            self.favorite_teams = favorites
            self.show_favorite_teams_only = favorites_only
            self.logger = logging.getLogger("test")
            self.session = None
            self.headers = {}
            self.league_window_asked = 0

        def _fetch_favorite_schedules(self, season_year, use_cache=True):
            return {"events": [dict(FAV_GAME)]} if fav_events else None

        def _fetch_league_window(self, use_cache=True):
            self.league_window_asked += 1
            return {"events": [dict(FAV_GAME), dict(RANKED_GAME)]}

        def _needs_previous_day(self, now):
            return False

    return Stub()


for module, base_name, api_name, label in (
    (ncaam, "BaseNCAAMBasketballManager", "_fetch_ncaam_api_data", "ncaam"),
    (ncaaw, "BaseNCAAWBasketballManager", "_fetch_ncaaw_api_data", "ncaaw"),
):
    # 1. Recent/Upcoming pool.
    stub = make_stub(module, base_name, api_name, ["DUKE"], favorites_only=False)
    ids = sorted(e["id"] for e in stub._fetch_api()["events"])
    check(f"{label}: favourites set, favourites-only off -> league games join the pool",
          ids == ["1", "2"], f"ids={ids}")

    stub = make_stub(module, base_name, api_name, ["DUKE"], favorites_only=True)
    ids = sorted(e["id"] for e in stub._fetch_api()["events"])
    check(f"{label}: favourites-only on -> favourites' schedules alone, no league fetch",
          ids == ["1"] and stub.league_window_asked == 0,
          f"ids={ids}, league fetches={stub.league_window_asked}")

    stub = make_stub(module, base_name, api_name, ["DUKE"], favorites_only=True,
                     fav_events=False)
    data = stub._fetch_api()
    check(f"{label}: favourites-only, favourite schedules empty -> None, no league fetch",
          data is None and stub.league_window_asked == 0,
          f"data={data}, league fetches={stub.league_window_asked}")

    stub = make_stub(module, base_name, api_name, ["DUKE"], favorites_only=False,
                     fav_events=False)
    ids = sorted(e["id"] for e in stub._fetch_api()["events"])
    check(f"{label}: favourites-only off, favourite schedules empty -> league window",
          ids == ["1", "2"], f"ids={ids}")

    stub = make_stub(module, base_name, api_name, [], favorites_only=False)
    ids = sorted(e["id"] for e in stub._fetch_api()["events"])
    check(f"{label}: no favourites -> the league window", ids == ["1", "2"], f"ids={ids}")

    # 2. Live poll asks for all of Division I once a favourite is set.
    asked = []

    def fake_fetch(session, url, params=None, **kwargs):
        asked.append(dict(params or {}))
        return {"events": [dict(RANKED_GAME)]}

    original = module.fetch_espn_scoreboard
    module.fetch_espn_scoreboard = fake_fetch
    try:
        stub = make_stub(module, base_name, api_name, ["MINN"], favorites_only=True)
        data = stub._fetch_todays_games()
    finally:
        module.fetch_espn_scoreboard = original
    check(f"{label}: live poll with favourites asks ESPN for Division I (groups=50)",
          bool(asked) and asked[0].get("groups") == "50" and bool(data and data["events"]),
          f"params={asked}")

print("\n" + "=" * 62)
if FAILURES:
    print(f"{len(FAILURES)} check(s) failed: {FAILURES}")
    sys.exit(1)
print("All checks passed.")
