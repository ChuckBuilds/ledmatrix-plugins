#!/usr/bin/env python3
"""The full-screen scorebug honours the records and weight-class offsets.

config_schema.json offers customization.layout.records
({fighter1,fighter2}_x_offset, y_offset) and customization.layout.fight_class.
The scroll card (fight_renderer.py) reads them; the full-screen scorebug in
mma.py drew records and the upcoming weight class at fixed positions, so the
settings did nothing there.

Each offset is added on top of the old position, so with every offset at 0
nothing moves.

Run: LEDMATRIX_CORE=/path/to/LEDMatrix <core-venv>/bin/python \\
     plugins/ufc-scoreboard/test_fullscreen_layout_offsets.py
"""

import logging
import os
import sys
from pathlib import Path

PLUGIN_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(PLUGIN_DIR))

CORE = None
_core = os.environ.get("LEDMATRIX_CORE", "")
for _candidate in (_core, str(PLUGIN_DIR.parents[2] / "LEDMatrix")):
    if _candidate and (Path(_candidate) / "src" / "plugin_system").is_dir():
        CORE = Path(_candidate)
        sys.path.insert(0, _candidate)
        break
else:
    print("SKIP: no LEDMatrix core checkout found (set LEDMATRIX_CORE)")
    sys.exit(2)

logging.disable(logging.CRITICAL)

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from ufc_managers import UFCRecentManager, UFCUpcomingManager  # noqa: E402

FAILURES = []


def check(label, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + (f"  [{detail}]" if detail else ""))
    if not ok:
        FAILURES.append(label)


def font(name, size):
    try:
        return ImageFont.truetype(str(CORE / "assets" / "fonts" / name), size)
    except OSError:
        return ImageFont.load_default()


STATUS = font("4x6-font.ttf", 6)


def records_drawn(layout):
    mgr = UFCRecentManager.__new__(UFCRecentManager)
    mgr.logger = logging.getLogger("t")
    mgr.config = {"customization": {"layout": layout}}
    mgr.display_width, mgr.display_height = 128, 32
    mgr.fonts = {"status": STATUS}
    drawn = {}
    mgr._draw_text_with_outline = (
        lambda draw, text, pos, font, fill=None, outline_color=None: drawn.__setitem__(text, pos))
    draw = ImageDraw.Draw(Image.new("RGBA", (128, 32)))
    mgr._draw_fighter_records(draw, {"fighter1_record": "27-1-0", "fighter2_record": "19-3-0"})
    return drawn


base = records_drawn({})
check("both records are drawn", set(base) == {"27-1-0", "19-3-0"}, str(base))
check("zero offsets draw at the old positions",
      records_drawn({"records": {"y_offset": 0, "fighter1_x_offset": 0, "fighter2_x_offset": 0}}) == base)
moved = records_drawn({"records": {"y_offset": -2, "fighter1_x_offset": -3, "fighter2_x_offset": 4}})
check("moved records are still drawn", set(moved) == set(base), str(moved))
if set(moved) == set(base):
    d1 = (moved["27-1-0"][0] - base["27-1-0"][0], moved["27-1-0"][1] - base["27-1-0"][1])
    d2 = (moved["19-3-0"][0] - base["19-3-0"][0], moved["19-3-0"][1] - base["19-3-0"][1])
    check("fighter 1 (right) record moves by fighter1_x_offset and y_offset", d1 == (-3, -2), str(d1))
    check("fighter 2 (left) record moves by fighter2_x_offset and y_offset", d2 == (4, -2), str(d2))


def top_text_of_upcoming(layout, game):
    """Where the upcoming scorebug puts its top-centre text."""
    from unittest.mock import Mock

    dm = Mock()
    dm.display_width, dm.display_height = 128, 32
    dm.width, dm.height = 128, 32
    dm.matrix = None
    dm.image = Image.new("RGB", (128, 32))
    cache = Mock()
    cache.config_manager = Mock()
    cache.config_manager.load_config.return_value = {}
    cache.get = Mock(return_value=None)
    mgr = UFCUpcomingManager({"enabled": True, "customization": {"layout": layout},
                              "ufc": {"enabled": True}}, dm, cache)
    mgr.show_records = False
    blank = Image.new("RGBA", (1, 1), (0, 0, 0, 0))
    mgr._load_and_resize_headshot = lambda *a, **k: blank
    drawn = {}
    real = mgr._draw_text_with_outline

    def spy(draw_, text, pos, *a, **k):
        drawn.setdefault(text, tuple(pos))
        return real(draw_, text, pos, *a, **k)
    mgr._draw_text_with_outline = spy
    mgr._draw_scorebug_layout(game)
    return drawn


GAME = {
    "id": "1", "fighter1_id": "1", "fighter2_id": "2",
    "fighter1_name": "Jones", "fighter2_name": "Miocic",
    "fighter1_name_short": "Jones", "fighter2_name_short": "Miocic",
    "fighter1_image_path": Path("/nonexistent/1.png"), "fighter2_image_path": Path("/nonexistent/2.png"),
    "fighter1_image_url": "", "fighter2_image_url": "",
    "fighter1_record": "", "fighter2_record": "",
    "fight_class": "HW", "status_text": "Scheduled",
    "game_date": "11/16", "game_time": "10:00PM", "odds": None,
    "is_upcoming": True, "is_final": False, "is_live": False,
}
try:
    up = top_text_of_upcoming({}, dict(GAME))
    upm = top_text_of_upcoming({"fight_class": {"x_offset": 5, "y_offset": 1}}, dict(GAME))
    check("the upcoming scorebug draws the weight class", "HW" in up, str(up))
    check("a moved weight class is still drawn", "HW" in upm, str(upm))
    if "HW" in up and "HW" in upm:
        d = (upm["HW"][0] - up["HW"][0], upm["HW"][1] - up["HW"][1])
        check("the weight class moves by layout.fight_class", d == (5, 1), str(d))
        others = {t for t in up if t != "HW" and upm.get(t) != up[t]}
        check("nothing else moves", not others, str(others))
except Exception as e:  # noqa: BLE001 - report, don't hide
    check("upcoming scorebug renders", False, f"{type(e).__name__}: {e}")

print("\n" + "=" * 60)
if FAILURES:
    print(f"{len(FAILURES)} check(s) failed: {FAILURES}")
    sys.exit(1)
print("All checks passed.")
