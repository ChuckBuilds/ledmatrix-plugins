#!/usr/bin/env python3
"""Regression test: favorite/exclude lists accept a club name or any-case code.

Every match is ``home_abbr in favorite_teams``, so "Liverpool" or "liv" in a
list never matched and the team silently never counted as a favourite (or was
never hidden). soccer_team_aliases.normalize_team_list now maps each entry to
the ESPN abbreviation before the managers see it.

Run standalone from the plugin directory:

    cd plugins/soccer-scoreboard
    python test_team_names_match.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

PLUGIN_DIR = Path(__file__).resolve().parent
if str(PLUGIN_DIR) not in sys.path:
    sys.path.insert(0, str(PLUGIN_DIR))

import soccer_team_aliases as aliases  # noqa: E402


def test_names_and_lowercase_codes_become_abbreviations():
    got = aliases.normalize_team_list(
        ["Liverpool", "liv", "Atlético Madrid", "atletico madrid", " Inter Miami CF ", "MUN", "usa"])
    assert got == ["LIV", "ATM", "MIA", "MUN", "USA"], got


def test_unknown_entries_pass_through_upper_cased():
    assert aliases.normalize_team_list(["xyz", "ABC"]) == ["XYZ", "ABC"]
    assert aliases.normalize_team_list(None) == []


def test_table_matches_teams_md():
    """Every club in TEAMS.md maps to the code TEAMS.md gives it, and nothing else."""
    rows = {}
    for line in (PLUGIN_DIR / "TEAMS.md").read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\|\s*([^|]+?)\s*\|\s*`?([A-Za-z0-9]{2,5})`?\s*\|\s*$", line)
        if m and m.group(1) not in ("Club", "Team", "Country", "Code") \
                and not set(m.group(1)) <= set("-: "):
            rows[aliases._key(m.group(1))] = m.group(2)
    assert rows, "TEAMS.md table not found"
    assert rows == aliases.NAME_TO_ABBR, sorted(set(rows.items()) ^ set(aliases.NAME_TO_ABBR.items()))[:5]


def test_manager_config_is_normalised():
    import importlib
    importlib.import_module("test_per_league_mode_scope")  # installs host stubs
    import manager
    src = (PLUGIN_DIR / "manager.py").read_text(encoding="utf-8")
    for key in ("favorite_teams", "exclude_teams"):
        assert src.count(f'"{key}": normalize_team_list(') == 2, key
    assert manager.normalize_team_list is aliases.normalize_team_list


def main() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for test in tests:
        try:
            test()
            print(f"  [PASS] {test.__name__}")
        except AssertionError as exc:
            failed += 1
            print(f"  [FAIL] {test.__name__}: {exc}")
    print("All tests passed." if not failed else f"{failed} test(s) failed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
