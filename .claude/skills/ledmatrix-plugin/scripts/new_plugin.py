#!/usr/bin/env python3
"""Create a working LEDMatrix plugin from the starter template.

    python new_plugin.py surf-report --name "Surf Report" --author "Your Name" \
        --description "Wave height and tide for your beach" --dest path/to/parent

Creates <dest>/<id>/. Standard library only.
"""

import argparse
import datetime
import json
import re
import sys
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parent.parent / "template"


def one_line(value: str) -> str:
    """Text that is safe inside a JSON string, a docstring and Markdown."""
    value = value.strip()
    if not value or re.search(r'["\\\x00-\x1f]', value):
        raise argparse.ArgumentTypeError(
            "must be one non-empty line without double quotes or backslashes")
    return value


def plugin_id(value: str) -> str:
    if not re.fullmatch(r"[a-z][a-z0-9]*(-[a-z0-9]+)*", value):
        raise argparse.ArgumentTypeError(
            "use lowercase letters, digits and single hyphens, starting with a letter")
    return value


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a LEDMatrix plugin from the template")
    parser.add_argument("id", type=plugin_id, help="e.g. surf-report")
    parser.add_argument("--name", type=one_line, required=True, help="name shown in the store")
    parser.add_argument("--author", type=one_line, required=True)
    parser.add_argument("--description", type=one_line, required=True)
    parser.add_argument("--category", type=one_line, default="custom")
    parser.add_argument("--dest", type=Path, default=Path("."), help="parent directory")
    args = parser.parse_args()

    target = args.dest / args.id
    if target.exists():
        print(f"{target} already exists; nothing was changed", file=sys.stderr)
        return 1

    module = args.id.replace("-", "_")
    class_name = "".join(part.capitalize() for part in args.id.split("-"))
    if not class_name.endswith("Plugin"):
        class_name += "Plugin"
    values = {
        "__PLUGIN_ID__": args.id,
        "__PLUGIN_NAME__": args.name,
        "__CLASS_NAME__": class_name,
        "__AUTHOR__": args.author,
        "__DESCRIPTION__": args.description,
        "__CATEGORY__": args.category,
        "__MODE__": module,
        "__MODULE__": module,
        "__TODAY__": datetime.date.today().isoformat(),
    }
    pattern = re.compile("|".join(map(re.escape, values)))

    def fill(text: str, as_json: bool = False) -> str:
        # Manifests must be ASCII, so JSON files get \\u escapes.
        return pattern.sub(
            lambda m: json.dumps(values[m[0]])[1:-1] if as_json else values[m[0]], text)

    for source in sorted(TEMPLATE.rglob("*")):
        if source.is_dir() or "__pycache__" in source.parts:
            continue
        relative = fill(source.relative_to(TEMPLATE).as_posix())
        if relative == "gitignore":
            relative = ".gitignore"
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        text = fill(source.read_text(encoding="utf-8"), as_json=source.suffix == ".json")
        destination.write_text(text, encoding="utf-8", newline="\n")

    print(f"Created {target} (class {class_name}, display mode {module})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
