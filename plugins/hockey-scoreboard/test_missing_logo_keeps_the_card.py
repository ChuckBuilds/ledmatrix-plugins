#!/usr/bin/env python3
"""A team without a logo file still gets a full scroll/Vegas card.

The scroll and Vegas cards never fetch a logo themselves, and most college
hockey teams ship without one, so on a board that only scrolls those games
were common -- and a single missing logo replaced the whole card with an
"AWAY@HOME" line: no score, no period, no clock (LEDMatrix #808). The card
now draws as usual with the team's abbreviation where its logo would be.

Run: <core-venv>/bin/python plugins/hockey-scoreboard/test_missing_logo_keeps_the_card.py
"""

import sys
import tempfile
from pathlib import Path

from PIL import Image

plugin_dir = Path(__file__).parent
sys.path.insert(0, str(plugin_dir))

try:
    import game_renderer  # noqa: E402
except ImportError as exc:
    print("SKIP: cannot import game_renderer.py (%s)" % exc)
    sys.exit(2)

GameRenderer = game_renderer.GameRenderer
failures = []


def check(name, ok, detail=None):
    if ok:
        print("  PASS  %s" % name)
    else:
        print("  FAIL  %s%s" % (name, " -- %r" % (detail,) if detail is not None else ""))
        failures.append(name)


def lit(img, box):
    """Pixels in ``box`` that are not black."""
    return sum(1 for px in img.crop(box).getdata() if px != (0, 0, 0))


def game(away, home):
    return {
        "league": "ncaam_hockey",
        "home_team": {"abbrev": home, "score": "3"},
        "away_team": {"abbrev": away, "score": "1"},
        "status": {"state": "post"},
        "period_text": "Final",
        "is_final": True,
    }


def main():
    with tempfile.TemporaryDirectory() as tmp:
        # Only the home team has a logo on disk; the away team (an exhibition
        # opponent ESPN has no logo for) does not.
        Image.new("RGBA", (40, 40), (200, 0, 0, 255)).save(Path(tmp) / "BU.png")
        width, height = 128, 32
        renderer = GameRenderer(width, height, {"ncaa_mens": {"logo_dir": tmp}}, logo_cache={})

        def no_error_card(message):
            raise AssertionError("drew the error card: %r" % message)

        renderer._render_error_card = no_error_card

        try:
            card = renderer.render_game_card(game("ADR", "BU"), "recent")
        except AssertionError as exc:
            check("a missing logo keeps the card", False, str(exc))
            return
        check("a missing logo keeps the card", card.size == (width, height), card.size)

        slot = renderer._logo_slot_width()
        check("the missing team's abbreviation is drawn in its logo slot",
              lit(card, (0, 0, slot, height)) > 0)
        check("the other team's logo is still drawn",
              lit(card, (width - slot, 0, width, height)) > 0)
        check("the score is still drawn",
              lit(card, (slot, 0, width - slot, height)) > 0)

        stand_in = renderer._missing_logo("ADR")
        alpha = stand_in.getchannel("A")
        check("the stand-in fits the card height", stand_in.height <= height, stand_in.size)
        check("the stand-in is transparent around its text",
              alpha.getextrema() == (0, 255), alpha.getextrema())
        check("the stand-in draws lit text",
              any(px[3] == 255 and px[:3] != (0, 0, 0) for px in stand_in.getdata()))

        both = renderer.render_game_card(game("ADR", "XYZ"), "recent")
        check("both logos missing still draws a card", both.size == (width, height))
        check("both logos missing: the away abbreviation is drawn",
              lit(both, (0, 0, slot, height)) > 0)
        check("both logos missing: the home abbreviation is drawn",
              lit(both, (width - slot, 0, width, height)) > 0)
        check("both logos missing: the score is drawn",
              lit(both, (slot, 0, width - slot, height)) > 0)

        # A 64px card's logo slot is about 8px: the stand-in must stay inside it
        # (stacked letters) rather than run off the panel and into the score.
        small = GameRenderer(64, 32, {"ncaa_mens": {"logo_dir": tmp}}, logo_cache={})
        small_slot = small._logo_slot_width()
        tiny = small._missing_logo("ADR")
        check("on a 64px card the stand-in fits its slot",
              tiny.width <= small_slot and tiny.height <= 32, (tiny.size, small_slot))
        small.render_game_card(game("ADR", "XYZ"), "recent")

if __name__ == "__main__":
    main()
    print()
    if failures:
        print("%d TEST(S) FAILED" % len(failures))
        sys.exit(1)
    print("ALL TESTS PASSED")
