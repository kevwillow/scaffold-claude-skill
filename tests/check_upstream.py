"""Check this skill against a checkout of the Scaffold repo.

    python3 tests/check_upstream.py <path-to-scaffold-checkout>

1. The mirrored files (schema.md, SCHEMA_PROMPT.txt, PRESET_PROMPT.txt) must be
   byte-identical to Scaffold's (line endings normalized to LF, as git stores
   them).
2. Every schema and default preset that ships with Scaffold must pass the
   validators in default mode, since default mode claims "Scaffold loads this".

Exit 0 when everything matches, 1 otherwise. Standard library only.
"""

import contextlib
import io
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent / "skills" / "scaffold-gui"
sys.path.insert(0, str(SKILL))

import validate_preset  # noqa: E402
import validate_schema  # noqa: E402

MIRRORS = {
    "schema.md": "schema.md",
    "SCHEMA_PROMPT.txt": "scaffold_data/SCHEMA_PROMPT.txt",
    "PRESET_PROMPT.txt": "scaffold_data/PRESET_PROMPT.txt",
}


def _lf(path):
    return path.read_bytes().replace(b"\r\n", b"\n")


def _quiet(fn, argv):
    with contextlib.redirect_stdout(io.StringIO()) as out:
        code = fn(argv)
    return code, out.getvalue()


def main(argv):
    if len(argv) != 2:
        print(__doc__.strip().splitlines()[2].strip(), file=sys.stderr)
        return 2
    root = Path(argv[1])
    problems = []

    for ours, theirs in MIRRORS.items():
        if _lf(SKILL / ours) != _lf(root / theirs):
            problems.append(f"{ours} differs from Scaffold's {theirs}; copy it over")

    data = root / "scaffold_data"
    schemas = {}
    for path in sorted((data / "tools").rglob("*.json")):
        code, out = _quiet(validate_schema.main, ["validate_schema.py", str(path)])
        if code != 0:
            problems.append(f"{path.relative_to(root)} fails default mode:\n{out}")
        try:
            schemas[json.loads(path.read_text(encoding="utf-8-sig"))["tool"]] = path
        except (ValueError, KeyError, TypeError):
            pass

    for folder in sorted(p for p in (data / "default_presets").iterdir() if p.is_dir()):
        schema = schemas.get(folder.name)
        if schema is None:
            problems.append(f"no bundled schema has tool {folder.name!r}")
            continue
        for path in sorted(folder.glob("*.json")):
            code, out = _quiet(validate_preset.main,
                               ["validate_preset.py", str(path), "--schema", str(schema)])
            if code != 0:
                problems.append(f"{path.relative_to(root)} fails default mode:\n{out}")

    for p in problems:
        print(p, end="\n\n")
    print(f"{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
