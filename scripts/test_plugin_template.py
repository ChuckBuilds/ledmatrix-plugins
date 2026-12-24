#!/usr/bin/env python3
"""The plugin starter template must produce a plugin that passes our checks.

The template in .claude/skills/ledmatrix-plugin/ is what new plugins begin as,
and nothing else runs it: it is not under plugins/, so the harness and the
plugin tests never see it. This creates a plugin from it and runs the manifest
schema, the safety harness, the version-floor gates and the plugin's own tests.

Run: LEDMATRIX_CORE=/path/to/LEDMatrix python scripts/test_plugin_template.py
Exit 0 pass, 1 fail, 2 skip (no core checkout).
"""

import json
import os
import subprocess  # nosec B404
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL = REPO_ROOT / ".claude" / "skills" / "ledmatrix-plugin"
# Quotes, an accent and an ampersand: what a person's plugin name can contain.
NAME = "Ren\u00e9e's Demo & Test"


def main() -> int:
    core = Path(os.environ.get("LEDMATRIX_CORE") or REPO_ROOT.parent / "LEDMatrix").resolve()
    if not (core / "scripts" / "check_plugin.py").is_file():
        print(f"SKIP: no LEDMatrix core at {core} (set LEDMATRIX_CORE)")
        return 2

    failures = []

    def run(label, *command, cwd=REPO_ROOT):
        env = {**os.environ, "PYTHONPATH": str(core), "PYTHONDONTWRITEBYTECODE": "1"}
        result = subprocess.run(  # nosec B603 - no shell invoked (list-form argv)  # nosemgrep
            [sys.executable, *map(str, command)], cwd=cwd, env=env,  # nosemgrep
            capture_output=True, text=True)
        print(f"{'PASS' if result.returncode == 0 else 'FAIL'}: {label}")
        if result.returncode != 0:
            failures.append(label)
            print(result.stdout[-3000:], result.stderr[-3000:], sep="\n")
        return result

    with tempfile.TemporaryDirectory() as tmp:
        create = ("create a plugin", SKILL / "scripts" / "new_plugin.py", "template-demo",
                  "--name", NAME, "--author", "Test", "--description", "A test", "--dest", tmp)
        if run(*create).returncode != 0:
            return 1
        plugin = Path(tmp) / "template-demo"

        for path in plugin.rglob("*"):
            if path.is_file() and any(
                    token in path.read_text(encoding="utf-8") + path.name
                    for token in ("__PLUGIN_", "__CLASS_", "__MOD", "__AUTHOR", "__TODAY",
                                  "__DESCRIPTION", "__CATEGORY")):
                failures.append(f"placeholder left in {path.name}")
                print(f"FAIL: {failures[-1]}")

        manifest = json.loads((plugin / "manifest.json").read_text(encoding="utf-8"))
        import jsonschema
        schema = json.loads((core / "schema" / "manifest_schema.json").read_text(encoding="utf-8"))
        errors = [e.message for e in jsonschema.Draft7Validator(schema).iter_errors(manifest)]
        if manifest["name"] != NAME:
            errors.append(f"name became {manifest['name']!r}")
        print(f"{'FAIL' if errors else 'PASS'}: manifest {'; '.join(errors)}")
        failures += errors

        result = run("safety harness", core / "scripts" / "check_plugin.py",
                     "--plugin", "template-demo", "--plugin-dir", tmp, cwd=core)
        if result.returncode == 0 and result.stdout.count("[PASS]") < 8:
            failures.append("the harness rendered fewer than 8 sizes")
            print(f"FAIL: {failures[-1]}")
        run("the plugin's own tests", "-m", "pytest", "-q", "-p", "no:cacheprovider",
            "-c", os.devnull, "--rootdir", plugin, plugin / "test_template_demo.py", cwd=plugin)

    print(f"\n{len(failures)} problem(s)" if failures else "\nOK")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
