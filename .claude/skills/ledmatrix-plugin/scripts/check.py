#!/usr/bin/env python3
"""Check a plugin at every panel size and put the renders on one image.

    <core python> check.py path/to/my-plugin --core path/to/LEDMatrix

Runs the core's scripts/check_plugin.py, then writes a contact sheet to look at.
Run it with the Python that has LEDMatrix's requirements installed. Extra
arguments go to check_plugin.py (for example --config '{"repo": "a/b"}').
Exits with check_plugin.py's status.
"""

import argparse
import json
import os
import subprocess  # nosec B404
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

MARGIN = 10
LABEL_HEIGHT = 14
SHEET_WIDTH = 1200


def find_core(explicit, plugin):
    candidates = [explicit] if explicit else [
        os.environ.get("LEDMATRIX_CORE"), Path.cwd(), Path.cwd() / "LEDMatrix",
        *(parent / "LEDMatrix" for parent in plugin.parents)]
    for candidate in filter(None, candidates):
        if (Path(candidate) / "scripts" / "check_plugin.py").is_file():
            return Path(candidate).resolve()
    sys.exit("LEDMatrix core not found. Clone https://github.com/ChuckBuilds/LEDMatrix "
             "and pass --core, or set LEDMATRIX_CORE.")


def contact_sheet(renders, output):
    """Lay the PNGs out in rows, enlarged with hard pixel edges."""
    tiles = []
    for path in renders:
        image = Image.open(path).convert("RGB")
        scale = max(2, min(4, 512 // image.width))
        image = image.resize((image.width * scale, image.height * scale), Image.Resampling.NEAREST)
        tiles.append((f"{path.parent.name}  {path.stem}", image))

    placed, x, y, row_height = [], MARGIN, MARGIN, 0
    for label, image in tiles:
        if x > MARGIN and x + image.width + MARGIN > SHEET_WIDTH:
            x, y, row_height = MARGIN, y + row_height + MARGIN, 0
        placed.append((label, image, x, y))
        x += max(image.width, 7 * len(label)) + MARGIN
        row_height = max(row_height, image.height + LABEL_HEIGHT)

    sheet = Image.new("RGB", (SHEET_WIDTH, y + row_height + MARGIN), (60, 60, 60))
    draw = ImageDraw.Draw(sheet)
    for label, image, x, y in placed:
        draw.text((x, y), label, fill=(255, 255, 255))
        sheet.paste(image, (x, y + LABEL_HEIGHT))
    sheet.save(output)


def main() -> int:
    parser = argparse.ArgumentParser(description="Check a plugin and render a contact sheet")
    parser.add_argument("plugin", type=Path, help="the plugin's directory")
    parser.add_argument("--core", help="LEDMatrix checkout (default: LEDMATRIX_CORE, or nearby)")
    parser.add_argument("--out", type=Path, help="where to put the renders (default: a new temp dir)")
    args, extra = parser.parse_known_args()

    plugin = args.plugin.resolve()
    if not (plugin / "manifest.json").is_file():
        sys.exit(f"No manifest.json in {plugin}")
    core = find_core(args.core, plugin)
    plugin_id = json.loads((plugin / "manifest.json").read_text(encoding="utf-8"))["id"]
    # A new directory per run, so an old render cannot pass for a current one.
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix=f"{plugin_id}-", dir=args.out)).resolve()

    status = subprocess.run(  # nosec B603 - no shell invoked (list-form argv)  # nosemgrep
        [sys.executable, str(core / "scripts" / "check_plugin.py"), "--plugin", plugin_id,  # nosemgrep
         "--plugin-dir", str(plugin.parent), "--out-dir", str(out), *extra],
        cwd=core).returncode

    renders = sorted(out.glob("*/*/*.png"),
                     key=lambda p: (p.stem, [int(n) for n in p.parent.name.split("x")]))
    if renders:
        contact_sheet(renders, out / "sheet.png")
        print(f"Contact sheet: {out / 'sheet.png'}")
    else:
        print("Nothing was rendered.")
    return status


if __name__ == "__main__":
    sys.exit(main())
