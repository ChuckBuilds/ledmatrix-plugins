#!/usr/bin/env python3
"""The plugins in docs/LLM_PLUGIN_GUIDE.md must work.

People paste that file into a chat assistant, which copies its examples. This
takes the files out of the guide and runs the core's safety harness on them, and
checks that every widget the guide names exists.

Run: LEDMATRIX_CORE=/path/to/LEDMatrix python scripts/test_llm_plugin_guide.py
Exit 0 pass, 1 fail, 2 skip (no core checkout).
"""

import json
import os
import re
import subprocess  # nosec B404
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
GUIDE = REPO_ROOT / "docs" / "LLM_PLUGIN_GUIDE.md"
FILE_BLOCK = re.compile(r"^`([a-z-]+/[\w.]+)`\n\n```\w+\n(.*?)^```$", re.MULTILINE | re.DOTALL)
STRICT = {"fill_check": "strict", "empty_check": "strict"}
HARNESS = {
    "trip-countdown": {
        **STRICT, "config": {"trip_date": "2026-08-31"}, "freeze_time": "2026-08-01 15:25:00"},
    "outside-temperature": {**STRICT, "mock_data": "test/mock.json"},
}
MOCK = {"outside-temperature_40.71_-74.01_fahrenheit": {"degrees": 72}}


def main() -> int:
    core = Path(os.environ.get("LEDMATRIX_CORE") or REPO_ROOT.parent / "LEDMatrix").resolve()
    if not (core / "scripts" / "check_plugin.py").is_file():
        print(f"SKIP: no LEDMatrix core at {core} (set LEDMATRIX_CORE)")
        return 2

    text = GUIDE.read_text(encoding="utf-8")
    files = dict(FILE_BLOCK.findall(text))
    failures = []

    widgets = (core / "web_interface/static/v3/js/widgets/README.md").read_text(encoding="utf-8")
    sentence = re.search(r"`x-widget` that work: (.*?)\. Don't", text, re.DOTALL).group(1)
    used = set(re.findall(r'"x-widget": "([\w-]+)"', text)) | set(re.findall(r"`([\w-]+)`", sentence))
    for name in sorted(used):
        if f"| `{name}` |" not in widgets:
            failures.append(f"widget {name} is not in the core's list")

    with tempfile.TemporaryDirectory() as tmp:
        for path, content in files.items():
            target = Path(tmp) / path
            target.parent.mkdir(exist_ok=True)
            target.write_text(content, encoding="utf-8")

        # The guide shows one manifest and says how the other one differs.
        manifest = json.loads(files["trip-countdown/manifest.json"])
        manifest.update(id="outside-temperature", name="Outside Temperature",
                        class_name="OutsideTemperaturePlugin", display_modes=["outside_temperature"])
        (Path(tmp) / "outside-temperature/manifest.json").write_text(json.dumps(manifest))

        for plugin_id, harness in HARNESS.items():
            test_dir = Path(tmp) / plugin_id / "test"
            test_dir.mkdir()
            (test_dir / "harness.json").write_text(json.dumps(harness))
            (test_dir / "mock.json").write_text(json.dumps(MOCK))
            result = subprocess.run(  # nosec B603 - no shell invoked (list-form argv)  # nosemgrep
                [sys.executable, "scripts/check_plugin.py", "--plugin", plugin_id,
                 "--plugin-dir", tmp, "--out-dir",
                 os.environ.get("GUIDE_RENDERS") or str(Path(tmp) / "out")],
                cwd=core, capture_output=True, text=True)
            if result.returncode != 0:
                failures.append(f"{plugin_id} fails the safety harness")
                print(result.stdout[-3000:], result.stderr[-3000:], sep="\n")

    for failure in failures:
        print(f"FAIL: {failure}")
    if not failures:
        print(f"PASS: {len(HARNESS)} example plugins and {len(used)} widget names")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
