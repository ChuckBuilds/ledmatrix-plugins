#!/usr/bin/env python3
"""Every scoreboard keeps a game's card when a team logo is missing, and the
ESPN scoreboards fetch a missing logo when the game is read.

Both rules live in copied files -- each scoreboard has its own
``game_renderer.py`` and ``sports.py`` -- so a fix made in one copy and missed
in another is the failure this guards against (LEDMatrix #808, #809):

* No ``game_renderer.py`` may drop a card because a logo is missing. Every
  copy used to replace the card with one line of text ("AWAY@HOME" or "Logo
  Error") when either logo was missing, hiding the score and clock with it.
  Each now draws ``_missing_logo`` (the abbreviation) in the logo's place.

* The ESPN scoreboards' game-detail extraction asks for a missing logo
  (``_ensure_team_logos``, from football-scoreboard). The scroll and Vegas
  cards never fetch one, so without this a board that only scrolls never got
  logos for teams LEDMatrix does not ship -- most of college hockey.
  soccer-scoreboard fetches its own (soccer_logo_files.py).

hockey-scoreboard/test_missing_logo_keeps_the_card.py renders a real card.

Run: python scripts/test_missing_logos_keep_the_card.py
"""

import ast
import sys
from pathlib import Path

PLUGINS = Path(__file__).resolve().parent.parent / "plugins"

RENDERERS = ["afl", "baseball", "basketball", "football", "hockey",
             "lacrosse", "nrl", "soccer"]

#: ESPN scoreboards whose extractor must request missing logos, and the file
#: holding that extractor.
EXTRACTORS = {
    "afl": "afl_managers.py",
    "baseball": "baseball.py",
    "basketball": "basketball.py",
    "football": "football.py",
    "hockey": "hockey.py",
    "lacrosse": "lacrosse.py",
    "nrl": "nrl_managers.py",
}

failures = []


def check(name, ok, detail=None):
    if ok:
        print("  PASS  %s" % name)
    else:
        print("  FAIL  %s%s" % (name, " -- %s" % detail if detail else ""))
        failures.append(name)


def drops_the_card(tree):
    """``if not home_logo or not away_logo:`` blocks that return."""
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.If):
            continue
        test = node.test
        if not (isinstance(test, ast.BoolOp) and isinstance(test.op, ast.Or)):
            continue
        names = {v.operand.id for v in test.values
                 if isinstance(v, ast.UnaryOp) and isinstance(v.op, ast.Not)
                 and isinstance(v.operand, ast.Name)}
        if {"home_logo", "away_logo"} <= names and any(
                isinstance(n, ast.Return) for n in ast.walk(node)):
            found.append(node.lineno)
    return found


def method(tree, cls_name, name):
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and (cls_name is None or node.name == cls_name):
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == name:
                    return item
    return None


def calls(func, attr):
    return any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
               and n.func.attr == attr for n in ast.walk(func))


def main():
    print("renderers keep the card")
    for plugin in RENDERERS:
        path = PLUGINS / f"{plugin}-scoreboard" / "game_renderer.py"
        tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
        dropped = drops_the_card(tree)
        check(f"{plugin}: no card is dropped for a missing logo", not dropped,
              f"line(s) {dropped}")
        check(f"{plugin}: draws a stand-in logo",
              method(tree, "GameRenderer", "_missing_logo") is not None)

    print("\nextractors fetch missing logos")
    for plugin, sport_file in EXTRACTORS.items():
        base = PLUGINS / f"{plugin}-scoreboard"
        sports = ast.parse((base / "sports.py").read_text(encoding="utf-8"))
        check(f"{plugin}: sports.py defines _ensure_team_logos",
              method(sports, "SportsCore", "_ensure_team_logos") is not None)
        check(f"{plugin}: sports.py has _LogoFetcher",
              any(isinstance(n, ast.ClassDef) and n.name == "_LogoFetcher"
                  for n in sports.body))
        tree = ast.parse((base / sport_file).read_text(encoding="utf-8"))
        extractors = [n for n in ast.walk(tree)
                      if isinstance(n, ast.FunctionDef) and n.name == "_extract_game_details"]
        check(f"{plugin}: {sport_file} _extract_game_details requests logos",
              bool(extractors) and all(calls(f, "_ensure_team_logos") for f in extractors))


if __name__ == "__main__":
    main()
    print()
    if failures:
        print("%d TEST(S) FAILED" % len(failures))
        sys.exit(1)
    print("ALL TESTS PASSED")
