"""Validate a workflow.json against the schema plus a few consistency rules.

Usage:
    python -m companybrain.validate path/to/workflow.json [more.json ...]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

from .config import SCHEMA_PATH

# Long base64-looking runs or data URLs suggest image data in the output, which is not allowed.
_BINARY_HINT = re.compile(r"data:image/|[A-Za-z0-9+/]{400,}={0,2}")


def _schema_validator() -> Draft202012Validator:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return Draft202012Validator(schema, format_checker=FormatChecker())


def validate_document(doc: dict) -> list[str]:
    """Return a list of human-readable problems. Empty list = valid."""
    problems: list[str] = []

    for err in sorted(_schema_validator().iter_errors(doc), key=lambda e: list(e.absolute_path)):
        location = "/".join(str(p) for p in err.absolute_path) or "(root)"
        problems.append(f"schema: {location}: {err.message}")
    if problems:
        return problems  # semantic checks assume a structurally valid document

    for wi, wf in enumerate(doc["workflows"]):
        orders = [s["order"] for s in wf["steps"]]
        if len(set(orders)) != len(orders):
            problems.append(f"workflows/{wi}: step 'order' values must be unique")
        for si, step in enumerate(wf["steps"]):
            if step["t_end"] < step["t_start"]:
                problems.append(f"workflows/{wi}/steps/{si}: t_end is before t_start")

    for i, seg in enumerate(doc["excluded_segments"]):
        if seg["t_end"] < seg["t_start"]:
            problems.append(f"excluded_segments/{i}: t_end is before t_start")

    if _BINARY_HINT.search(json.dumps(doc, ensure_ascii=False)):
        problems.append("output seems to contain image or base64 data; only text is allowed")

    return problems


def load_and_validate(path: Path) -> tuple[dict | None, list[str]]:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return None, [f"cannot read JSON: {exc}"]
    return doc, validate_document(doc)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args(argv)

    failed = False
    for path in args.files:
        _, problems = load_and_validate(path)
        if problems:
            failed = True
            print(f"INVALID  {path}")
            for p in problems:
                print(f"  - {p}")
        else:
            print(f"OK       {path}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
