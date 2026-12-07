#!/usr/bin/env python3
"""Regression test: background_service.enabled turns the background service off.

The setting was never read: the league managers set background_enabled = True
whenever the core provided the service, so turning it off in the web UI did
nothing. Off now means the season fetch runs on the manager's own thread
(the same path used when the core has no background service).

Builds a real AflRecentManager with mocked display and cache managers; no
network is touched by the constructor.

Run: <core-venv>/bin/python plugins/afl-scoreboard/test_background_service_switch.py
"""

import os
import sys
from pathlib import Path
from unittest.mock import MagicMock

plugin_dir = Path(__file__).resolve().parent
sys.path.insert(0, str(plugin_dir))
_core = os.environ.get("LEDMATRIX_CORE")
_candidates = [Path(_core)] if _core else []
_candidates.append(plugin_dir.parents[2] / "LEDMatrix")
for candidate in _candidates:
    if (candidate / "src" / "plugin_system" / "base_plugin.py").exists():
        sys.path.insert(0, str(candidate))
        os.chdir(str(candidate))
        break

from afl_managers import AflRecentManager, AFL_LEAGUE_KEY  # noqa: E402


def _manager(background_service):
    display = MagicMock()
    display.matrix.width, display.matrix.height = 128, 32
    display.width, display.height = 128, 32
    config = {f"{AFL_LEAGUE_KEY}_scoreboard": {
        "enabled": True, "background_service": background_service}}
    return AflRecentManager(config, display, MagicMock())


def main():
    cases = [
        ("unset -> on (schema default)", {}, True),
        ("enabled: true -> on", {"enabled": True}, True),
        ("enabled: false -> off", {"enabled": False}, False),
    ]
    failed = 0
    for label, block, want in cases:
        got = _manager(block).background_enabled
        ok = got == want
        failed += not ok
        print(f"  [{'PASS' if ok else 'FAIL'}] {label}: background_enabled={got}")
    print("All tests passed." if not failed else f"{failed} test(s) failed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
