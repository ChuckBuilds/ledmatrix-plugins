#!/usr/bin/env python3
"""
The live scorebug honours the layout offsets its schema declares for the
down & distance text, the possession ball and the timeout bars.

config_schema.json has offered customization.layout.{down_distance,
possession, timeouts}.{x,y}_offset since before the monorepo, but football.py
never read them: the settings page and the core's Layout Editor showed the
fields and nothing moved.

Each offset is added on top of the position those elements already had, so
an untouched config (every offset 0, which is what the save flow writes)
draws exactly the same frame as before. Down & distance still follows the
status line's offsets first, as it always has, so moving the status line
still carries it along.

Run: LEDMATRIX_CORE=/path/to/LEDMatrix <core-venv>/bin/python \\
     plugins/football-scoreboard/test_live_layout_offsets.py
"""

import os
import sys
from pathlib import Path

plugin_dir = Path(__file__).parent
sys.path.insert(0, str(plugin_dir))

REPO = Path(__file__).resolve().parents[2]
CORE = None
for _c in (os.environ.get("LEDMATRIX_CORE", ""),
           str(REPO.parent / "LEDMatrix"),
           str(Path.home() / "projects" / "LEDMatrix")):
    if _c and (Path(_c) / "assets" / "fonts").is_dir():
        CORE = Path(_c)
        break
if CORE is None:
    print("SKIP: no LEDMatrix core checkout found (set LEDMATRIX_CORE)")
    sys.exit(2)
sys.path.insert(0, str(CORE))

import logging  # noqa: E402
logging.disable(logging.CRITICAL)

W, H = 128, 32


def main():
    os.chdir(str(CORE))
    from unittest.mock import Mock
    from PIL import Image, ImageChops
    import football as fb

    logos = str(plugin_dir / "assets" / "sports" / "nfl_logos")
    blank = lambda *a, **k: Image.new("RGBA", (1, 1), (0, 0, 0, 0))  # noqa: E731

    game = {
        "home_id": "1", "home_abbr": "KC",
        "home_logo_path": os.path.join(logos, "KC.png"),
        "away_id": "2", "away_abbr": "GB",
        "away_logo_path": os.path.join(logos, "GB.png"),
        "home_score": "21", "away_score": "17",
        "period_text": "Q3", "clock": "8:42",
        "is_live": True, "is_final": False, "is_upcoming": False,
        "down_distance_text": "1st & 10", "down_distance_text_long": "1st & 10",
        "possession_indicator": "home", "home_timeouts": 2, "away_timeouts": 3,
        "league": "nfl", "home_record": "", "away_record": "",
        "is_redzone": False, "scoring_event": "", "odds": {},
    }

    class Harness(fb.FootballLive):
        def _fetch_data(self, *a, **kw):
            return None

    def render(layout):
        dm = Mock()
        dm.display_width, dm.display_height = W, H
        dm.width, dm.height = W, H
        dm.matrix = None
        dm.image = Image.new("RGB", (W, H), (0, 0, 0))
        dm.update_display = Mock()
        cache = Mock()
        cm = Mock()
        cm.load_config.return_value = {}
        cache.config_manager = cm
        cache.get = Mock(return_value=None)
        cache.set = Mock()
        cfg = {"enabled": True,
               "customization": {"layout": layout},
               "nfl": {"enabled": True, "favorite_teams": [],
                       "display_options": {"show_records": False,
                                           "show_ranking": False,
                                           "show_odds": False}}}
        mgr = Harness(cfg, dm, cache, logging.getLogger("t"), "nfl")
        mgr.show_records, mgr.show_ranking = False, False
        mgr._load_and_resize_logo = blank
        mgr._draw_scorebug_layout(dict(game))
        return dm.image.convert("RGB")

    def changed(a, b):
        return ImageChops.difference(a, b).getbbox()

    failures = []

    def check(name, ok, detail=""):
        print(f"  [{'pass' if ok else 'FAIL'}] {name}{(' -- ' + detail) if detail and not ok else ''}")
        if not ok:
            failures.append(name)

    base = render({})
    zeros = render({k: {"x_offset": 0, "y_offset": 0}
                    for k in ("down_distance", "possession", "timeouts")})
    check("explicit zero offsets draw the untouched frame", changed(base, zeros) is None)

    # Each offset moves only the bottom band its element lives in.
    for element in ("down_distance", "possession", "timeouts"):
        for axis in ("x_offset", "y_offset"):
            moved = render({element: {axis: -2}})
            box = changed(base, moved)
            check(f"{element}.{axis} moves the frame", box is not None)
            if box:
                check(f"{element}.{axis} leaves the top of the panel alone",
                      box[1] >= H // 2, f"changed region {box}")

    # The status line still carries down & distance with it, and the new
    # offset adds on top rather than replacing it.
    status_only = render({"status_text": {"y_offset": -2}})
    both = render({"status_text": {"y_offset": -2},
                   "down_distance": {"y_offset": -2}})
    check("down_distance adds to the status line's offset",
          changed(status_only, both) is not None)

    print(f"\n{'FAILED' if failures else 'OK'}: {len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
