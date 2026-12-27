#!/usr/bin/env python3
"""World Juniors: the IIHF feed reshaped into ESPN events, end to end.

ESPN has no World Juniors, so the managers read the IIHF's Game Center API.
Checked against samples saved 2026-12-24 (test/fixtures/iihf_wjc.json): the
finished 2025 tournament, the 2027 one before its first game, and two
play-by-plays. No sample was live, so live games are those with the status the
IIHF's own site uses ("inPlay") put on them.

No network: IIHFDataSource._get is replaced.

Run: <core-venv>/bin/python plugins/hockey-scoreboard/test_wjc_feed.py
"""

import json
import logging
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
logging.disable(logging.CRITICAL)

try:
    from PIL import Image
    import sports
    from data_sources import IIHFDataSource, WJC_TEAM_NAMES, WJC_TOURNAMENTS
    from wjc_managers import WJC_LOGO_DIR
except ImportError as e:  # no core on the path
    print(f"SKIP: core modules unavailable ({e})")
    sys.exit(2)

with open(HERE / "test" / "fixtures" / "iihf_wjc.json", encoding="utf-8") as fh:
    SAMPLES = json.load(fh)
DONE = SAMPLES["schedule_2025"]["games"]
COMING = SAMPLES["schedule_2027"]["games"]
failures = []


def check(name, ok, detail=None):
    print(f"  {'PASS' if ok else 'FAIL'}  {name}" + ("" if ok or detail is None else f"  -- {detail!r}"))
    if not ok:
        failures.append(name)


def _status(game, plays=None):
    return IIHFDataSource.to_espn_event(1, game, {}, plays)["competitions"][0]["status"]


def _until(plays, period, elapsed):
    """The play-by-play as it stood ``elapsed`` ("MM:SS") into the game."""
    order = ("1", "2", "3", "OT", "GWS")
    return [p for p in plays
            if order.index(p["period"]) < order.index(period)
            or (p["period"] == period and p.get("time", "00:00") <= elapsed)]


def check_adapter():
    print("finished and scheduled games")
    game = {g["number"]: g for g in DONE}
    check("all 29 finished games adapt",
          all(IIHFDataSource.to_espn_event(1, g, {}) for g in DONE))
    for number, period, what in ((1, 3, "regulation"), (29, 4, "overtime"), (8, 5, "shootout")):
        st = _status(game[number])
        check(f"{what} final is final, period {period}",
              st["period"] == period and sports.SportsCore._status_is_final(st["type"]), st)
    check("a scheduled game is pre", _status(COMING[0])["type"]["state"] == "pre")
    adapted = [IIHFDataSource.to_espn_event(1, g, {}) for g in COMING]
    check("the 20 games with teams adapt, the 9 undecided slots are held back",
          [bool(e) for e in adapted] == [True] * 20 + [False] * 9)
    records = IIHFDataSource._records(DONE[:20])
    check("a shootout loss counts as an overtime loss", records["CAN"] == "2-1-1", records)
    check("every game has one winner and one loser",
          sum(int(r.split("-")[0]) for r in records.values()) == 20)
    st = _status(dict(COMING[0], status="postponed"))
    check("postponed is not a result", st["type"]["state"] == "post"
          and not sports.SportsCore._status_is_final(st["type"]), st)

    print("\nperiod and clock from the play-by-play")
    ot, so = SAMPLES["events_ot"], SAMPLES["events_so"]
    read = IIHFDataSource.period_and_clock
    check("no plays yet is period 0", read([]) == (0, ""), read([]))
    for plays, period, at, want in (
            (ot, "1", "15:59", (1, "4:01")), (ot, "2", "24:52", (2, "15:08")),
            (so, "3", "44:50", (3, "15:10")), (ot, "OT", "68:04", (4, "")),
            (so, "GWS", "65:00", (5, ""))):
        got = read(_until(plays, period, at))
        check(f"{at} elapsed in {period} reads {want}", got == want, got)
    check("the end of the first is P1 0:00",
          read([{"period": "1", "time": "20:00"}]) == (1, "0:00"))
    check("the end of the third shows no clock, so core does not call it over",
          read([{"period": "3", "time": "60:00"}]) == (3, ""))
    check("a play with no time or a null one is ignored",
          read([{"period": "2"}, {"period": "2", "time": None}, {"period": None}]) == (2, "20:00"))

    print("\nintermissions, as the feed worded them on 2026-12-27")
    live = dict(COMING[5], status="inPlay")
    first = [{"period": "1", "time": "19:44"}]
    for text, plays, want in (
            ("Period 1 Ended", first, ("STATUS_END_PERIOD", 1, "", "INT 1")),
            ("Period 1 Ended", None, ("STATUS_END_PERIOD", 1, "", "INT 1")),
            ("Period 3 Ended", first, ("STATUS_END_PERIOD", 3, "", "End P3")),
            ("Overtime Ended", [{"period": "OT"}], ("STATUS_END_PERIOD", 4, "", "End OT")),
            ("Period 1", first, ("STATUS_IN_PROGRESS", 1, "0:16", "Period 1")),
            ("Pre Game Ended", first, ("STATUS_IN_PROGRESS", 1, "0:16", "Pre Game Ended"))):
        st = _status(dict(live, statusText=text), plays)
        got = (st["type"]["name"], st["period"], st["displayClock"], st["type"]["shortDetail"])
        check(f"{text!r} reads {want[3]!r}", got == want, got)

    print("\nassets and ids")
    check("every named country ships its flag",
          all((WJC_LOGO_DIR / f"{c}.png").is_file() for c in WJC_TEAM_NAMES))
    check("flags are square, so none scales up to cover the panel",
          all(len(set(Image.open(p).size)) == 1 for p in WJC_LOGO_DIR.glob("*.png")))
    with open(HERE / "config_schema.json", encoding="utf-8") as fh:
        block = json.load(fh)["properties"]["wjc"]["properties"]
    picker = set(block["teams"]["properties"]["favorite_teams"]["items"]["enum"])
    field = {g[k] for g in COMING[:20] for k in ("homeTeamCode", "guestTeamCode")}
    check("the picker is the 2027 field", picker == field, picker ^ field)
    source = IIHFDataSource(logging.getLogger("t"))
    check("December and January are one season",
          source.tournament_id(datetime(2026, 12, 26)) == source.tournament_id(datetime(2027, 1, 5))
          == WJC_TOURNAMENTS[2027])
    check("an unknown season is None, not an error",
          source.tournament_id(datetime(2040, 1, 1)) is None)


class _Cache:
    def __init__(self):
        self.store = {}

    def get(self, key, max_age=300, **_):
        return self.store.get(key)

    def set(self, key, data, ttl=None):
        self.store[key] = data

    def delete(self, key):
        self.store.pop(key, None)

    clear_cache = delete


class _Display:
    def __init__(self):
        self.matrix = MagicMock(width=128, height=32)
        self.width, self.height = 128, 32
        self.clear()

    def clear(self):
        self.image = Image.new("RGB", (128, 32))

    def update_display(self):
        pass

    def format_date_with_ordinal(self, dt):
        return dt.strftime("%b %d")


def check_plugin():
    print("\nthe plugin shows the tournament")
    import manager as mod

    now = datetime.now(timezone(timedelta(hours=-6))).replace(microsecond=0)
    final = dict(DONE[0], dateTime=(now - timedelta(days=1)).isoformat())
    live = dict(COMING[2], status="inPlay", homeScore=2, guestScore=1,
                dateTime=(now - timedelta(hours=1)).isoformat())
    later = dict(COMING[3], dateTime=(now + timedelta(days=1)).isoformat())
    slot = dict(COMING[28], dateTime=(now + timedelta(days=2)).isoformat())
    feed = {"plays": _until(SAMPLES["events_ot"], "2", "24:52"), "games": [final, live, later, slot]}
    asked = []

    def fake_get(self, path, timeout=15):
        asked.append(path)
        if path.endswith("/schedule"):
            return {"games": feed["games"]}
        if feed["plays"] is None:
            raise OSError("down")
        return {"events": feed["plays"]}

    IIHFDataSource._get = fake_get
    IIHFDataSource.tournament_id = lambda self, now=None: 781
    config = {"enabled": True, "nhl": {"enabled": False},
              "wjc": {"enabled": True, "teams": {"favorite_teams": ["CAN"]}}}
    display = _Display()
    plugin = mod.HockeyScoreboardPlugin("hockey-scoreboard", config, display, _Cache(), MagicMock())
    plugin.update()

    pairs = {m: [(g["away_abbr"], g["home_abbr"]) for g in
                 (getattr(getattr(plugin, f"wjc_{m}"), "live_games" if m == "live" else "games_list"))]
             for m in ("live", "recent", "upcoming")}
    check("each game is in its own mode, the undecided slot in none",
          pairs == {"live": [("SUI", "CAN")], "recent": [("SWE", "SVK")],
                    "upcoming": [("GER", "USA")]}, pairs)
    for mode in ("live", "recent", "upcoming"):
        display.clear()
        shown = plugin.display(display_mode=f"wjc_{mode}", force_clear=True)
        check(f"wjc_{mode} draws", shown is True and display.image.getbbox() is not None, shown)
    game = plugin.wjc_live.live_games[0]
    check("the live game has its period and clock",
          (game["period_text"], game["clock"]) == ("P2", "15:08"), (game["period_text"], game["clock"]))
    check("flags come from the plugin's own folder",
          Path(game["home_logo_path"]) == WJC_LOGO_DIR / "CAN.png", game["home_logo_path"])
    mgr = plugin.wjc_upcoming
    mgr.display_height, mgr._logo_cache = 64, type(mgr._logo_cache)()
    flag = mgr._load_and_resize_logo("GER", "GER", WJC_LOGO_DIR / "GER.png", None)
    check("on 128x64 a flag stays in its own half",
          flag.width <= 64 + mgr._LOGO_EDGE_BLEED_PX, flag.size)
    check("live content is offered", plugin.has_live_content() and "wjc_live" in plugin.get_live_modes())
    check("scroll and Vegas collect it", plugin._collect_games_for_scroll()[1] == ["wjc"])
    check("only the live game's plays are asked for",
          {p for p in asked if "events" in p} == {f"781/games/{live['number']}/events"}, asked)

    source = plugin.wjc_live.data_source
    feed["plays"] = None
    st = source.todays_events()
    st = next(e for e in st if e["status"]["type"]["state"] == "in")["status"]
    check("a failed play-by-play keeps the last period", st["period"] == 2, st)
    source._last_plays.clear()
    st = next(e for e in source.todays_events() if e["status"]["type"]["state"] == "in")["status"]
    details = plugin.wjc_live._extract_game_details(
        next(e for e in source.todays_events() if e["status"]["type"]["state"] == "in"))
    check("with none ever read it says Live",
          details["is_live"] and details["is_period_break"] and details["status_text"] == "Live", st)

    card = plugin.wjc_live._extract_game_details(
        next(e for e in source.todays_events() if e["status"]["type"]["state"] == "in"))
    from game_renderer import GameRenderer
    renderer, drawn = GameRenderer(128, 32, config), []
    renderer._draw_text_with_outline = lambda d, text, *a, **k: drawn.append(text)
    renderer.render_game_card(dict(card, league="wjc", status={"state": "in"}), "live")
    check("and so does the scroll card", "Live" in drawn and not any("P0" in t for t in drawn), drawn)
    feed["games"] = [final, dict(live, statusText="Period 1 Ended")]
    card = plugin.wjc_live._extract_game_details(
        next(e for e in source.todays_events() if e["status"]["type"]["state"] == "in"))
    drawn.clear()
    renderer.render_game_card(dict(card, league="wjc", status={"state": "in"}), "live")
    check("the intermission shows on both cards", card["is_period_break"]
          and card["status_text"] == "INT 1" and "INT 1" in drawn, (card["status_text"], drawn))
    check("records are not displaced by the hidden rankings setting",
          not any(getattr(plugin, f"wjc_{m}").show_ranking for m in ("live", "recent", "upcoming")))
    feed["games"] = None
    try:
        source.todays_events()
        check("an answer with no game list is an error, not an empty schedule", False)
    except ValueError:
        check("an answer with no game list is an error, not an empty schedule", True)
    info = plugin.get_info()["managers_initialized"]
    check("status info tells built managers from absent ones",
          info["wjc_live"] is True and info["nhl_live"] is False, info)

    feed["games"] = [final, dict(live, homeScore=3)]
    plugin.wjc_live.last_update = 0
    plugin.wjc_live.update()
    check("a favorite's goal is celebrated", plugin.wjc_live.has_active_celebration())


if __name__ == "__main__":
    check_adapter()
    check_plugin()
    print("\n%s" % (f"FAILED: {len(failures)}" if failures else "All checks passed"))
    sys.exit(1 if failures else 0)
