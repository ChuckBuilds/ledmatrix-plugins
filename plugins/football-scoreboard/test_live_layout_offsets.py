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

Positions are checked exactly, in the classic and the adaptive layout: a wrong
sign, a doubled shift or a timeout group left behind all fail.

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
    from PIL import Image, ImageChops, ImageDraw
    import football as fb
    import game_renderer as gr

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

    drawn = {}
    real_ball, real_rect = gr.draw_possession_football, ImageDraw.ImageDraw.rectangle

    def ball(draw, box):
        drawn["possession"] = [tuple(int(v) for v in box)]
        real_ball(draw, box)

    def rectangle(self, xy, *a, **k):
        # The timeout bars are the only outlined boxes this short.
        if k.get("outline") == (0, 0, 0) and xy[3] - xy[1] <= 4:
            drawn.setdefault("timeouts", []).append(tuple(int(v) for v in xy))
        return real_rect(self, xy, *a, **k)

    fb.draw_possession_football = gr.draw_possession_football = ball
    ImageDraw.ImageDraw.rectangle = rectangle

    def render(layout, mode="classic", records=False, modes=None, **changes):
        drawn.clear()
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
        cfg = {"enabled": True, "layout_mode": mode,
               "customization": {"layout": layout, "modes": modes or {}},
               "nfl": {"enabled": True, "favorite_teams": [],
                       "display_options": {"show_records": False,
                                           "show_ranking": False,
                                           "show_odds": False}}}
        mgr = Harness(cfg, dm, cache, logging.getLogger("t"), "nfl")
        mgr.show_records, mgr.show_ranking = records, False
        mgr._load_and_resize_logo = blank
        text = mgr._draw_text_with_outline

        def spy(draw, string, position, *a, **k):
            drawn.setdefault("text", {})[string] = position
            return text(draw, string, position, *a, **k)
        mgr._draw_text_with_outline = spy
        mgr._draw_scorebug_layout({**game, **changes})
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

    def shift(boxes, dx, dy):
        return [(a + dx, b + dy, c + dx, d + dy) for a, b, c, d in boxes]

    def look(layout, mode="classic", **kw):
        render(layout, mode, **kw)
        return {"down_distance": drawn.get("text", {}).get("1st & 10"),
                "possession": drawn.get("possession"), "timeouts": drawn.get("timeouts")}

    def off(dx, dy):
        return {"x_offset": dx, "y_offset": dy}

    def overlap(a, b):
        return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]

    for mode in ("classic", "adaptive"):
        start = look({}, mode)
        check(f"{mode}: the ball and six bars are drawn",
              bool(start["possession"]) and len(start["timeouts"] or ()) == 6, str(start))
        for dx, dy in ((-3, 0), (0, -2), (2, -4)):
            now = look({"possession": off(dx, dy)}, mode)
            check(f"{mode}: possession {dx},{dy} moves only the ball, by that much",
                  now == {**start, "possession": shift(start["possession"], dx, dy)}, str(now))
            now = look({"timeouts": off(dx, dy)}, mode)
            if mode == "adaptive" and dx:
                # This layout centres the text between the bars, and the ball
                # goes with the text.
                now["possession"] = start["possession"]
            check(f"{mode}: timeouts {dx},{dy} moves only the bars, both teams' alike",
                  now == {**start, "timeouts": shift(start["timeouts"], dx, dy)}, str(now))

        # The ball never shares pixels with the bars, whichever of them moved.
        bx = start["possession"][0][0]
        clashes, hidden, shown = [], 0, 0
        for element in ("possession", "timeouts"):
            for dx in range(-W, W, 3):
                for dy in (0, -3, -12):
                    now = look({element: off(dx, dy)}, mode)
                    if not now["possession"]:
                        hidden += 1
                        continue
                    shown += 1
                    if any(overlap(now["possession"][0], bar) for bar in now["timeouts"]):
                        clashes.append((element, dx, dy))
        check(f"{mode}: the ball never lands on a timeout bar",
              not clashes and hidden and shown, f"{clashes[:3]} hidden={hidden} shown={shown}")
        record = {"records": True, "home_record": "10-2", "away_record": "9-3"}
        # With the bars out of the way, only the record can hide it.
        corner = {"possession": off(W - 16 - bx, 0), "timeouts": off(0, -14)}
        check(f"{mode}: the ball can sit in an empty corner",
              look(corner, mode)["possession"] is not None)
        check(f"{mode}: but not on a record",
              look(corner, mode, **record)["possession"] is None)

        check(f"{mode}: a position set for live games only is used",
              look({}, mode, modes={"live": {"layout": {"possession": off(2, -4)}}})
              == look({"possession": off(2, -4)}, mode))
        now = look({"down_distance": off(-4, -2)}, mode)
        check(f"{mode}: the ball follows down & distance",
              now["possession"] == shift(start["possession"], -4, -2), str(now))

    # Down & distance: the status line's offset, plus its own.
    x, y = look({})["down_distance"]
    for status, own in (((0, -2), (0, 0)), ((0, 0), (3, -1)), ((4, -2), (-1, -3))):
        now = look({"status_text": off(*status), "down_distance": off(*own)})
        want = (x + status[0] + own[0], y + status[1] + own[1])
        check(f"down & distance = status {status} + own {own}",
              now["down_distance"] == want, f"{now['down_distance']} != {want}")
        check("  the timeout bars stay put", now["timeouts"] == look({})["timeouts"])

    print(f"\n{'FAILED' if failures else 'OK'}: {len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
