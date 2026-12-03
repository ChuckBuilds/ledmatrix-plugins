#!/usr/bin/env python3
"""live_priority_show_todays_finals: while a favourite's live game holds the
panel, today's finals follow the games in progress in the live scroll.

Run: <core-venv>/bin/python plugins/football-scoreboard/test_live_priority_todays_finals.py
"""

import sys
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytz

plugin_dir = Path(__file__).parent
sys.path.insert(0, str(plugin_dir))

from nfl_managers import NFLLiveManager  # noqa: E402

TZ = pytz.timezone("America/New_York")
results = []


def check(name, passed):
    results.append((name, passed))
    print(f"{'PASS' if passed else 'FAIL'}: {name}")


def make_live(enabled=True, exclude=None):
    live = NFLLiveManager.__new__(NFLLiveManager)
    live.show_todays_finals_in_live = enabled
    live.todays_finals = {}
    live._todays_finals_date = None
    live.exclude_teams = exclude or []
    live._games_lock = threading.RLock()
    live._get_timezone = lambda: TZ
    return live


def game(gid, home, away, start):
    return {"id": gid, "home_abbr": home, "away_abbr": away,
            "start_time_utc": start, "is_final": True}


now_local = datetime.now(TZ)
today_noon = TZ.localize(datetime(now_local.year, now_local.month, now_local.day, 13, 0)).astimezone(timezone.utc)
today_late = today_noon + timedelta(hours=3)
yesterday = today_noon - timedelta(days=1)

live = make_live()
live._note_todays_final(game("b", "DAL", "NYG", today_late))
live._note_todays_final(game("a", "BUF", "MIA", today_noon))
live._note_todays_final(game("y", "KC", "LV", yesterday))
finals = live.get_todays_finals()
check("only today's finals are kept", [g["id"] for g in finals] == ["a", "b"])
check("earliest kickoff first", finals[0]["id"] == "a")
check("returns copies", finals[0] is not live.todays_finals["a"])

live._note_todays_final(game("a", "BUF", "MIA", today_noon))
check("same game is not duplicated", len(live.get_todays_finals()) == 2)

live = make_live(exclude=["DAL"])
live._note_todays_final(game("b", "DAL", "NYG", today_late))
check("excluded teams stay hidden", live.get_todays_finals() == [])

live = make_live(enabled=False)
live._note_todays_final(game("a", "BUF", "MIA", today_noon))
check("setting off: nothing kept", live.get_todays_finals() == [])

live = make_live()
live._note_todays_final(game("a", "BUF", "MIA", today_noon))
live._todays_finals_date = now_local.date() - timedelta(days=1)
check("a new day starts empty", live.get_todays_finals() == [])

# Inferred over (Q4 0:00, unequal score) while the feed still says in play:
# stored as a final, so the card does not draw "Q4".
live = make_live()
live._note_todays_final(dict(game("q", "BUF", "MIA", today_noon), is_final=False,
                             is_live=True, period=4, period_text="Q4", clock="0:00",
                             home_score="27", away_score="28"))
q = live.get_todays_finals()[0]
check("inferred final is marked final", q["is_final"] is True and q["is_live"] is False)
check("inferred final reads Final, not Q4", q["period_text"] == "Final")
live._note_todays_final(dict(game("o", "DAL", "NYG", today_late), is_final=False,
                             period=5, period_text="OT", clock="0:00"))
check("inferred final past regulation reads Final/OT",
      live.todays_finals["o"]["period_text"] == "Final/OT")
live._note_todays_final(dict(game("f", "KC", "LV", today_late), period=5,
                             period_text="Final/2OT"))
check("explicit final keeps its own label",
      live.todays_finals["f"]["period_text"] == "Final/2OT")

# A recorded final whose game resumes is dropped; finals that are over stay.
live = make_live()
live._note_todays_final(game("a", "BUF", "MIA", today_noon))
live._note_todays_final(game("b", "DAL", "NYG", today_late))
live._forget_todays_final("b")
check("a resumed game leaves today's finals",
      [g["id"] for g in live.get_todays_finals()] == ["a"])
live._forget_todays_final("not-recorded")
check("forgetting an unknown game is harmless",
      [g["id"] for g in live.get_todays_finals()] == ["a"])

# The live strip's rebuild fingerprint sees finals come and go.
from manager import FootballScoreboardPlugin  # noqa: E402


class _Strip:
    LIVE_VOLATILE_FIELDS = FootballScoreboardPlugin.LIVE_VOLATILE_FIELDS
    _live_scroll_managers = FootballScoreboardPlugin._live_scroll_managers
    _live_scroll_fields = FootballScoreboardPlugin._live_scroll_fields
    _fingerprint_games = FootballScoreboardPlugin._fingerprint_games
    _live_scroll_fingerprint = FootballScoreboardPlugin._live_scroll_fingerprint

    def __init__(self, manager):
        self._league_registry = {"nfl": {"enabled": True,
                                         "managers": {"live": manager}}}


live = make_live()
live.live_games = [{"id": "fav", "home_abbr": "PIT", "away_abbr": "CLE",
                    "home_score": "7", "away_score": "3", "clock": "8:12"}]
strip = _Strip(live)
before = strip._live_scroll_fingerprint("nfl")
live.live_games[0]["clock"] = "8:11"
check("a clock tick alone still does not change the fingerprint",
      strip._live_scroll_fingerprint("nfl") == before)
live._note_todays_final(game("a", "BUF", "MIA", today_noon))
with_final = strip._live_scroll_fingerprint("nfl")
check("a new final changes the fingerprint", with_final != before)
live._note_todays_final(dict(game("a", "BUF", "MIA", today_noon), home_score="31"))
check("a changed final changes the fingerprint",
      strip._live_scroll_fingerprint("nfl") != with_final)
live._todays_finals_date = now_local.date() - timedelta(days=1)
check("finals clearing at midnight changes it back",
      strip._live_scroll_fingerprint("nfl") == before)
live.show_todays_finals_in_live = False
live._note_todays_final(game("a", "BUF", "MIA", today_noon))
check("setting off: same fingerprint as the core",
      strip._live_scroll_fingerprint("nfl") == before)

failed = [n for n, ok in results if not ok]
print(f"\n{len(results) - len(failed)}/{len(results)} passed")
sys.exit(1 if failed else 0)
