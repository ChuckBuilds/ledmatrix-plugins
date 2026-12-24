#!/usr/bin/env python3
"""The ranking, date and time offsets the schema offers move what they name.

config_schema.json has offered customization.layout.ranking and
customization.layout.{date,time} on the upcoming scorebug, but:

  * a team's "#N" ranking is drawn in the records slot at the records
    offsets, and nothing read the ranking offsets;
  * the upcoming scorebug passed 'status' as the element for both its date
    and time rows, so only the status line's offsets moved them.

Each offset now adds on top of the position the text already had, so with
every offset at 0 the frame is unchanged, a status-line nudge still carries
the date and time, and records and seeds ignore the ranking offsets.

Run: LEDMATRIX_CORE=/path/to/LEDMatrix <core-venv>/bin/python \\
     plugins/basketball-scoreboard/test_layout_offsets_reach_the_scorebug.py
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
results = []


def check(case, passed, detail=""):
    results.append((case, passed))
    print("  [%s] %s%s" % ("pass" if passed else "FAIL", case,
                           (" -- " + detail) if detail and not passed else ""))


def main():
    os.chdir(str(CORE))
    from unittest.mock import Mock
    from PIL import Image, ImageChops
    import nba_managers as nba

    blank = lambda *a, **k: Image.new("RGBA", (1, 1), (0, 0, 0, 0))  # noqa: E731

    def game(**extra):
        g = {
            "id": "1", "home_id": "1", "away_id": "2",
            "home_abbr": "BOS", "away_abbr": "LAL",
            "home_logo_path": "", "away_logo_path": "",
            "home_logo_url": "", "away_logo_url": "",
            "home_score": "101", "away_score": "99",
            "home_record": "28-4", "away_record": "20-12",
            "period_text": "Final", "status_text": "Final", "clock": "",
            "period": 4, "is_live": False, "is_final": True, "is_upcoming": False,
            "is_halftime": False, "is_period_break": False,
            "game_date": "Jan 14", "game_time": "7:30PM",
            "start_time_utc": None, "odds": None, "league": "nba",
        }
        g.update(extra)
        return g

    def draw(cls, layout, g, ranking=False, records=True):
        dm = Mock()
        dm.display_width, dm.display_height = W, H
        dm.width, dm.height = W, H
        dm.matrix = None
        dm.image = Image.new("RGB", (W, H), (0, 0, 0))
        dm.update_display = Mock()
        cache = Mock()
        cache.config_manager = Mock()
        cache.config_manager.load_config.return_value = {}
        cache.get = Mock(return_value=None)
        cache.set = Mock()
        cfg = {"enabled": True, "customization": {"layout": layout},
               "nba": {"enabled": True, "favorite_teams": [],
                       "display_options": {"show_records": records,
                                           "show_ranking": ranking,
                                           "show_odds": False}}}

        class Harness(cls):
            def _fetch_data(self, *a, **kw):
                return None

        mgr = Harness(cfg, dm, cache)
        mgr.show_records, mgr.show_ranking = records, ranking
        mgr._team_rankings_cache = {"BOS": 5, "LAL": 12}
        mgr._load_and_resize_logo = blank
        drawn = {}
        real = mgr._draw_text_with_outline

        def spy(draw_, text, position, *a, **k):
            drawn.setdefault(text, []).append(tuple(position))
            return real(draw_, text, position, *a, **k)
        mgr._draw_text_with_outline = spy
        mgr._draw_scorebug_layout(g)
        return drawn, dm.image.convert("RGB")

    recent, upcoming = nba.NBARecentManager, nba.NBAUpcomingManager

    # Rankings: drawn in the records slot, moved by the ranking offsets too.
    base, base_img = draw(recent, {}, game(), ranking=True)
    zero, zero_img = draw(recent, {"ranking": {"x_offset": 0, "y_offset": 0}}, game(), ranking=True)
    check("ranked teams are drawn as #N", "#5" in base and "#12" in base, str(sorted(base)))
    check("ranking offsets of 0 draw the untouched frame",
          ImageChops.difference(base_img, zero_img).getbbox() is None)
    moved, _ = draw(recent, {"ranking": {"x_offset": 3, "y_offset": -2}}, game(), ranking=True)
    # A drawing error is caught by the renderer: the text is then just missing.
    check("moved rankings are still drawn", {"#5", "#12"} <= set(moved), str(sorted(moved)))
    for text in ("#5", "#12"):
        if text in base and text in moved:
            (bx, by), (mx, my) = base[text][0], moved[text][0]
            check(f"{text} moves by the ranking offsets", (mx - bx, my - by) == (3, -2),
                  f"moved by {(mx - bx, my - by)}")
    both, _ = draw(recent, {"ranking": {"x_offset": 3}, "record": {"away_x_offset": 2}},
                   game(), ranking=True)
    check("a ranking with both offsets is still drawn", "#12" in both, str(sorted(both)))
    if "#12" in base and "#12" in both:
        check("the ranking offset adds to the records offset",
              both["#12"][0][0] - base["#12"][0][0] == 5)

    rec, _ = draw(recent, {}, game())
    rec_moved, _ = draw(recent, {"ranking": {"x_offset": 3, "y_offset": -2}}, game())
    check("records are drawn when rankings are off", "28-4" in rec, str(sorted(rec)))
    check("records ignore the ranking offsets", rec.get("28-4") == rec_moved.get("28-4"))

    # Upcoming: date and time rows follow status, plus their own offsets.
    up = game(is_final=False, is_upcoming=True, status_text="", period_text="")
    ub, _ = draw(upcoming, {}, up, records=False)
    check("upcoming draws the date and time", "7:30PM" in ub, str(sorted(ub)))
    rows = {"time": "7:30PM", "date": "Jan 14"}
    for element, dx in (("time", 4), ("date", -3)):
        um, _ = draw(upcoming, {element: {"x_offset": dx}}, up, records=False)
        changed = {t: (um[t][0][0] - p[0][0]) for t, p in ub.items() if t in um and um[t] != p}
        check(f"upcoming {element}.x_offset moves exactly one row by {dx}",
              changed == {rows[element]: dx}, str(changed))
    us, _ = draw(upcoming, {"status": {"x_offset": 2}}, up, records=False)
    shifted = {t for t, p in ub.items() if t in us and us[t][0][0] - p[0][0] == 2}
    check("a status x nudge still carries the date and time rows", len(shifted) >= 2, str(shifted))

    failed = [c for c, ok in results if not ok]
    print("\n%d checks, %d failed" % (len(results), len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
