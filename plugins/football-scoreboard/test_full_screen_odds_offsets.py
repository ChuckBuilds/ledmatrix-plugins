#!/usr/bin/env python3
"""The Betting Odds offsets must move the odds on the full-screen scorebug.

layout.odds.x_offset / y_offset are in the settings form, but only the scroll
cards read them; the full-screen _draw_dynamic_odds ignored both.

Offsets are added to the position the odds already had, so 0 (the default)
draws exactly where it always did, including the step down a row when the odds
would run through the status text.

Run: <core-venv>/bin/python plugins/football-scoreboard/test_full_screen_odds_offsets.py
"""

import json
import logging
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

plugin_dir = Path(__file__).parent
sys.path.insert(0, str(plugin_dir))

try:
    import sports  # noqa: E402
except ImportError as exc:
    print("SKIP: cannot import sports.py (%s)" % exc)
    sys.exit(2)

failures = []


def check(name, ok, detail=None):
    if ok:
        print("  PASS  %s" % name)
    else:
        print("  FAIL  %s%s" % (name, " -- %r" % (detail,) if detail is not None else ""))
        failures.append(name)


class _Scorebug(sports.SportsCore):
    """The real drawing and offset code, without a manager's network setup."""

    def __init__(self, offsets):  # pylint: disable=super-init-not-called
        self.logger = logging.getLogger("odds_probe")
        self.config = {"customization": {"layout": {"odds": offsets}}}
        self.fonts = {k: ImageFont.load_default() for k in ("odds", "detail", "time")}
        self.drawn = []

    # Abstract on SportsCore; nothing here fetches.
    def _fetch_data(self):
        return None

    def _extract_game_details(self, game_event):
        return None

    def _odds_color(self):
        return (0, 255, 0)

    def _draw_text_with_outline(self, draw, text, position, font, fill=None, **_):
        self.drawn.append((text, position))


def _drawn(odds, width, offsets, top_span=None):
    bug = _Scorebug(offsets)
    draw = ImageDraw.Draw(Image.new("RGB", (width, 32)))
    bug._draw_dynamic_odds(draw, odds, width, 32, top_span=top_span)
    return bug.drawn


def main():
    home = {"over_under": 5.5, "home_team_odds": {"spread_odds": -1.5}, "away_team_odds": {}}
    away = {"over_under": 5.5, "home_team_odds": {}, "away_team_odds": {"spread_odds": -1.5}}
    total = {"over_under": 5.5, "home_team_odds": {}, "away_team_odds": {}}
    cases = [("home favourite", home, 192, None), ("away favourite", away, 192, None),
             ("total only", total, 192, None),
             ("stepped down under the status", total, 64, (0, 64))]

    for label, odds, width, span in cases:
        print("\n%s" % label)
        base = _drawn(odds, width, {}, span)
        check("odds are drawn", bool(base), base)
        check("zero offsets change nothing",
              _drawn(odds, width, {"x_offset": 0, "y_offset": 0}, span) == base)
        down = _drawn(odds, width, {"y_offset": 6}, span)
        check("y_offset moves every label down",
              down == [(t, (x, y + 6)) for t, (x, y) in base], (base, down))

    print("\nx_offset")
    base = _drawn(home, 192, {})
    moved = _drawn(home, 192, {"x_offset": -4})
    check("moves every label sideways",
          moved == [(t, (x - 4, y)) for t, (x, y) in base], (base, moved))

    print("\nschema")
    schema = json.loads((plugin_dir / "config_schema.json").read_text(encoding="utf-8"))
    layout = schema["properties"]["customization"]["properties"]["layout"]["properties"]
    check("declares odds x_offset and y_offset",
          {"x_offset", "y_offset"} <= set(layout.get("odds", {}).get("properties", {})))

    if failures:
        print("\n%d check(s) failed" % len(failures))
        return 1
    print("\nall checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
