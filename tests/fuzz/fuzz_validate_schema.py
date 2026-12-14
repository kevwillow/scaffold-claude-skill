"""Atheris fuzz target: validate_schema.py on arbitrary file bytes.

Feeds raw bytes through load_json (the same path the CLI reads a file with)
and then validate() in both modes. Anything other than a ValueError from
load_json, or a crash in validate(), is a bug: the validator must turn any
input into a list of errors.

ClusterFuzzLite builds and runs this (.clusterfuzzlite/). Locally, on Linux
or macOS: pip install atheris, then python tests/fuzz/fuzz_validate_schema.py
"""

import os
import sys
import tempfile

import atheris

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "..", "skills", "scaffold-gui"))

with atheris.instrument_imports():
    import validate_schema

_fd, _PATH = tempfile.mkstemp(suffix=".json")
os.close(_fd)


def TestOneInput(data: bytes) -> None:
    with open(_PATH, "wb") as fh:
        fh.write(data)
    try:
        schema, _dups = validate_schema.load_json(_PATH)
    except ValueError:
        return
    for strict in (False, True):
        errors, warnings = validate_schema.validate(schema, strict)
        if not all(isinstance(m, str) for m in errors + warnings):
            raise AssertionError("validate() returned a non-string message")


def main() -> None:
    atheris.Setup(sys.argv, TestOneInput)
    atheris.Fuzz()


if __name__ == "__main__":
    main()
