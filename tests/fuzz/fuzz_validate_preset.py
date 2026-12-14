"""Atheris fuzz target: validate_preset.py on arbitrary preset bytes.

The preset is checked against a fixed, valid schema that uses every widget
type, a subcommand, a dependency and a mutually exclusive group, so the
fuzzer reaches the type, range, group, dependency and _extra_flags checks.
A ValueError from load_json is the expected rejection; any other exception
is a bug.

ClusterFuzzLite builds and runs this (.clusterfuzzlite/). Locally, on Linux
or macOS: pip install atheris, then python tests/fuzz/fuzz_validate_preset.py
"""

import os
import sys
import tempfile

import atheris

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "..", "skills", "scaffold-gui"))

with atheris.instrument_imports():
    import validate_preset
    import validate_schema


def _arg(name, flag, typ, **over):
    a = {
        "name": name, "flag": flag, "short_flag": None, "type": typ,
        "description": name, "required": False, "default": None,
        "choices": None, "group": None, "depends_on": None, "repeatable": False,
        "separator": "space", "positional": False, "validation": None,
        "examples": None, "display_group": None, "min": None, "max": None,
        "deprecated": None, "dangerous": False,
    }
    a.update(over)
    return a


SCHEMA = {
    "_format": "scaffold_schema", "tool": "demo", "binary": "demo",
    "description": "Fuzz fixture.", "elevated": None, "_coverage": "full",
    "arguments": [
        _arg("Verbose", "--verbose", "boolean", short_flag="-v", separator="none",
             repeatable=True),
        _arg("Name", "--name", "string", validation="^[a-z]+$"),
        _arg("Notes", "--notes", "text"),
        _arg("Count", "--count", "integer", min=1, max=10),
        _arg("Ratio", "--ratio", "float", min=0.0, max=1.0, separator="equals"),
        _arg("Mode", "--mode", "enum", choices=["a", "b"], group="m"),
        _arg("Other", "--other", "boolean", separator="none", group="m"),
        _arg("Tags", "--tags", "multi_enum", choices=["x", "y", "z"]),
        _arg("In", "--in", "file"),
        _arg("Dir", "--dir", "directory", depends_on="--in"),
        _arg("Token", "--token", "password", short_flag="-t"),
        _arg("Target", "TARGET", "string", positional=True),
    ],
    "subcommands": [
        {"name": "run", "description": "Run it.", "arguments": [
            _arg("Fast", "--fast", "boolean", separator="none")]},
    ],
}

_errors, _ = validate_schema.validate(SCHEMA, strict=True)
if _errors:
    raise SystemExit(f"fuzz fixture schema is invalid: {_errors}")

_fd, _PATH = tempfile.mkstemp(suffix=".json")
os.close(_fd)


def TestOneInput(data: bytes) -> None:
    with open(_PATH, "wb") as fh:
        fh.write(data)
    try:
        preset, _dups = validate_schema.load_json(_PATH)
    except ValueError:
        return
    if not isinstance(preset, dict):
        return  # main() rejects these before validate() sees them
    for strict in (False, True):
        errors, warnings = validate_preset.validate(preset, SCHEMA, strict)
        if not all(isinstance(m, str) for m in errors + warnings):
            raise AssertionError("validate() returned a non-string message")


def main() -> None:
    atheris.Setup(sys.argv, TestOneInput)
    atheris.Fuzz()


if __name__ == "__main__":
    main()
