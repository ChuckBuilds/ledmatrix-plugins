#!/usr/bin/env python3
"""The live scorebug follows the position offsets, and offsets of 0 change nothing.

BasketballLive draws its own scorebug, which read none of the offsets
customization.layout offers; only Recent and Upcoming did.

Run: LEDMATRIX_CORE=/path/to/LEDMatrix <core-venv>/bin/python \\
     plugins/basketball-scoreboard/test_live_layout_offsets.py
"""

import os
import sys
from pathlib import Path

plugin_dir = Path(__file__).resolve().parent
REPO = plugin_dir.parents[1]
CORE = None
for _c in (os.environ.get("LEDMATRIX_CORE", ""),
           str(REPO.parent / "LEDMatrix"),
           str(Path.home() / "projects" / "LEDMatrix")):
    if _c and (Path(_c) / "src" / "plugin_system" / "testing").is_dir():
        CORE = Path(_c)
        break
if CORE is None:
    print("SKIP: no LEDMatrix core checkout found (set LEDMATRIX_CORE)")
    sys.exit(2)
sys.path.insert(0, str(CORE))
os.environ.setdefault("EMULATOR", "true")

import logging  # noqa: E402
logging.disable(logging.CRITICAL)

MODE = "nba_live"
ELEMENTS = ["home_logo", "away_logo", "status", "score"]


def main():
    os.chdir(str(CORE))
    from PIL import ImageChops
    from src.plugin_system.testing import MockCacheManager
    from src.plugin_system.testing.harness import _freeze, _instantiate, _render_mode
    from src.plugin_system.testing.loading import (
        build_full_config, load_harness_spec, load_manifest)
    from src.plugin_system.testing.visual_display_manager import VisualTestDisplayManager

    spec, manifest = load_harness_spec(plugin_dir), load_manifest(plugin_dir)

    def draw(layout):
        cache = MockCacheManager()
        for k, v in (spec.get("mock_data_contents") or {}).items():
            cache.set(k, v)
        config = build_full_config(plugin_dir, spec, {})
        custom = config.setdefault("customization", {}).setdefault("layout", {})
        for key, value in layout.items():
            custom[key] = {**(custom.get(key) or {}), **value}
        dm = VisualTestDisplayManager(width=128, height=32)
        plugin = _instantiate(plugin_dir.name, manifest, plugin_dir, config, {}, dm, cache)
        plugin.update()
        _render_mode(plugin, MODE)
        return dm.get_image().convert("RGB")

    failed = 0

    def check(case, ok):
        nonlocal failed
        failed += not ok
        print("  [%s] %s" % ("pass" if ok else "FAIL", case))

    with _freeze(spec.get("freeze_time")):
        base = draw({})
        check("the live game is drawn", base.getbbox() is not None)
        check("offsets of 0 draw the untouched frame", ImageChops.difference(
            base, draw({e: {"x_offset": 0, "y_offset": 0} for e in ELEMENTS})).getbbox() is None)
        for element in ELEMENTS:
            for axis in ("x_offset", "y_offset"):
                moved = draw({element: {axis: 3}})
                check("%s.%s moves it" % (element, axis),
                      ImageChops.difference(base, moved).getbbox() is not None)
    print("%d failed" % failed)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
