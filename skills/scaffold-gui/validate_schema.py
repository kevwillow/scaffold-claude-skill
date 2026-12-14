#!/usr/bin/env python3
"""Validator for Scaffold tool schemas (``_format == "scaffold_schema"``).

Python standard library only. No third-party dependencies, no network.

Grounded in the two files bundled alongside this script, and in what
scaffold.py's validate_tool() actually accepts:
  * ``schema.md``         -- the JSON contract that scaffold.py loads (validity).
  * ``SCHEMA_PROMPT.txt`` -- the generation prompt (completeness contract).

Usage:
    python3 validate_schema.py <schema.json> [--strict]
    (on Windows: py -3 validate_schema.py ...)

Exit codes:
    0  valid   (zero errors)
    1  invalid (one or more errors, or the file can't be read or parsed)
    2  usage error (bad command line)

Two modes
---------
DEFAULT mode enforces *load-time validity*: what Scaffold needs to load the
schema and build a working form. Only ``name``, ``flag`` and ``type`` are
required per argument; the other 17 fields default as documented, so omitting
them is a WARNING. The schemas that ship with Scaffold (for example
scaffold_data/tools/nmap.json in the Scaffold repo) validate in default mode.

--strict mode adds the SCHEMA_PROMPT.txt generation contract on top: every
argument carries all 20 fields, positional arguments come last, booleans use
separator "none", short_flag holds the short form, and the top level carries
``_format``, ``elevated``, ``subcommands`` and ``_coverage``. Run --strict on
freshly *generated* output.
"""

import argparse
import json
import re
import sys

# --- The 20 argument fields, in canonical order (schema.md / SCHEMA_PROMPT.txt) ---
ARG_FIELDS = [
    "name", "flag", "short_flag", "type", "description", "required", "default",
    "choices", "group", "depends_on", "repeatable", "separator", "positional",
    "validation", "examples", "display_group", "min", "max", "deprecated",
    "dangerous",
]
ARG_FIELD_SET = set(ARG_FIELDS)

# schema.md marks only these three as Required = yes; the rest have defaults.
REQUIRED_FIELDS = ("name", "flag", "type")

# Documented defaults, used only for readable "missing field" messages.
DEFAULTS = {
    "short_flag": "null", "description": '""', "required": "false", "default": "null",
    "choices": "null", "group": "null", "depends_on": "null", "repeatable": "false",
    "separator": '"space"', "positional": "false", "validation": "null",
    "examples": "null", "display_group": "null", "min": "null", "max": "null",
    "deprecated": "null", "dangerous": "false",
}

# The 10 valid types from schema.md's "Valid Types and Widget Mappings" table.
VALID_TYPES = {
    "boolean", "string", "text", "integer", "float", "enum", "multi_enum",
    "password", "file", "directory",
}
STRING_TYPES = ("string", "text", "file", "directory", "password")

VALID_SEPARATORS = ("space", "equals", "none")
# scaffold.py accepts "never" too; it behaves like null (no elevation box).
VALID_ELEVATED = ("never", "optional", "always")

TOP_LEVEL_KEYS = {
    "_format", "tool", "binary", "description", "subcommands", "arguments",
    "elevated", "_coverage",
}

# Copied from scaffold.py so a schema that passes here also loads there.
SHELL_METACHAR = frozenset("|;&$`(){}<>!~\x00#\\'\"")
TOOL_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.() -]{0,63}$")
# scaffold.py _pattern_is_redos_prone: Scaffold refuses these validation regexes.
REDOS_NESTED_QUANT_RE = re.compile(r"\((?:[^()]|\([^()]*\))*[+*?}]\)+(?:[+*]|\{\d*,)")
REDOS_ALT_QUANT_RE = re.compile(
    r"\([^|)]+\|[^)]+\)+(?:[+*]|\{\d*,(?:[2-9]\d|\d{3,})?\}|\{(?:[2-9]\d|\d{3,})\})")
REGEX_SPECIAL_START = frozenset(".^$*+?{}[]\\|()")
PROBE_STRINGS = tuple(
    [chr(c) for c in range(32, 127)]
    + [chr(a) + chr(b) for a in range(32, 127) for b in range(32, 127)]
)


def alternation_overlaps(group):
    """scaffold.py _alternation_overlaps: a repeated alternation is only
    flagged when two branches can start the same way (a|a), (a|aa),
    ([a-z]|a). Disjoint branches like ([a-z]|-) match one way."""
    inner = group.split(")", 1)[0].lstrip("(")
    if inner.startswith("?:"):
        inner = inner[2:]
    firsts = []
    for branch in inner.split("|"):
        try:
            rx = re.compile(branch)
        except re.error:
            return True
        if branch and branch[0] not in REGEX_SPECIAL_START and branch[1:2] not in ("?", "*", "{"):
            starts = {branch[0]}
        else:
            starts = {t[0] for t in PROBE_STRINGS if rx.fullmatch(t)}
        if not starts:
            return True
        firsts.append(starts)
    return any(firsts[i] & firsts[j]
               for i in range(len(firsts)) for j in range(i + 1, len(firsts)))


def redos_prone(pattern):
    """scaffold.py _pattern_is_redos_prone."""
    if REDOS_NESTED_QUANT_RE.search(pattern):
        return True
    return any(alternation_overlaps(m.group(0)) for m in REDOS_ALT_QUANT_RE.finditer(pattern))


# Qt spin boxes are 32-bit; scaffold.py rejects integer bounds past these.
INT_MIN_SAFE, INT_MAX_SAFE = -2147483647, 2147483646

COVERAGE_RE = re.compile(r"^partial: \[.+\]$", re.DOTALL)


def _is_number(v):
    # bool is a subclass of int -- exclude it.
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _str_or_null(v):
    return v is None or isinstance(v, str)


def load_json(path):
    """Read a JSON file the way Scaffold does (UTF-8, BOM allowed).

    Returns (data, duplicate_keys). Raises ValueError with a readable reason
    for unreadable, non-UTF-8 or non-JSON input. NaN/Infinity are rejected:
    they are not JSON, and NaN slips past every min/max comparison.
    """
    dups = []

    def pairs_hook(pairs):
        d = {}
        for k, v in pairs:
            if k in d:
                dups.append(k)
            d[k] = v
        return d

    def no_constants(name):
        raise ValueError(f"{name} is not valid JSON")

    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError as exc:
        raise ValueError(f"cannot read file: {exc}") from exc
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(
            f"file is not UTF-8 ({exc.reason}); re-save it as UTF-8"
        ) from exc
    try:
        data = json.loads(text, object_pairs_hook=pairs_hook, parse_constant=no_constants)
    except json.JSONDecodeError as exc:
        # Catches trailing commas, comments, and markdown fences.
        raise ValueError(f"not valid JSON: {exc}") from exc
    except RecursionError as exc:
        # json raises this, not JSONDecodeError, on very deep nesting.
        raise ValueError("JSON is nested too deeply to read") from exc
    return data, dups


def _check_default(p, arg, typ, errors):
    if "default" not in arg or arg["default"] is None or typ not in VALID_TYPES:
        return
    d = arg["default"]
    if typ == "password":
        errors.append(f"{p}: a password field must not have a default "
                      "(the schema is committed; secrets don't belong in it)")
        return
    choices = arg.get("choices") if isinstance(arg.get("choices"), list) else []
    ok = {
        "boolean": isinstance(d, bool),
        "integer": isinstance(d, int) and not isinstance(d, bool),
        "float": _is_number(d),
        "enum": isinstance(d, str) and d in choices,
        "multi_enum": isinstance(d, list) and all(isinstance(x, str) and x in choices for x in d),
    }.get(typ, isinstance(d, str))
    if not ok:
        want = "one of its choices" if typ in ("enum", "multi_enum") else f"a {typ} value"
        errors.append(f"{p}: default {d!r} must be {want}")
    elif typ in ("integer", "float"):
        mn, mx = arg.get("min"), arg.get("max")
        if (_is_number(mn) and d < mn) or (_is_number(mx) and d > mx):
            errors.append(f"{p}: default {d} is outside min/max")


def _flag_deps(args):
    """Map each argument's flag to its depends_on value."""
    return {a["flag"]: a.get("depends_on") for a in args or []
            if isinstance(a, dict) and isinstance(a.get("flag"), str) and a["flag"]}


def _check_dependencies(args, scope, errors, global_args=None):
    """depends_on must name a flag in this scope, or (for a subcommand) a
    global flag, with no cycles. Mirrors scaffold.py's _check_dependencies.
    """
    deps = _flag_deps(args)
    global_flags = _flag_deps(global_args) if global_args is not None else {}
    for flag, dep in deps.items():
        if dep is None or not isinstance(dep, str) or not dep:
            continue  # non-string depends_on is reported per argument
        if dep not in deps and dep not in global_flags:
            where = "this scope or the global arguments" if global_args is not None else "this scope"
            errors.append(f"{scope}: {flag!r} depends on {dep!r}, which does not "
                          f"exist in {where}")
            continue
        seen, cur = [flag], dep
        while isinstance(cur, str) and cur in deps:
            if cur == flag:
                chain = " -> ".join(seen + [flag])
                errors.append(f"{scope}: circular depends_on: {chain}")
                break
            if cur in seen:
                break  # a cycle that doesn't include this flag; reported from its members
            seen.append(cur)
            cur = deps[cur]


def validate_arguments(args, scope, strict, errors, warnings, global_args=None):
    """Validate one argument-array scope (top-level, global, or a subcommand)."""
    if not isinstance(args, list):
        errors.append(f"{scope}: 'arguments' must be an array")
        return

    def strict_rule(msg):
        (errors if strict else warnings).append(("[strict] " if strict else "") + msg)

    flags_seen = {}                       # flag/short_flag value -> [locations]
    missing = {f: [] for f in ARG_FIELDS}  # field -> [arg indices missing it]
    groups = {}                            # group -> [arg indices]
    first_positional_idx = None
    order_reported = False

    for idx, arg in enumerate(args):
        label = arg.get("name") if isinstance(arg, dict) else None
        p = f"{scope} arg[{idx}]"
        if isinstance(label, str) and label.strip():
            p += f' "{label}"'

        if not isinstance(arg, dict):
            errors.append(f"{p}: argument must be a JSON object")
            continue

        for rf in REQUIRED_FIELDS:
            if rf not in arg:
                errors.append(f"{p}: missing required field '{rf}'")
        for f in ARG_FIELDS:
            if f not in arg:
                missing[f].append(idx)
        for k in arg:
            if k not in ARG_FIELD_SET:
                warnings.append(f"{p}: unknown field '{k}' (not one of the 20 schema fields)")

        name = arg.get("name")
        if "name" in arg and (not isinstance(name, str) or not name.strip()):
            errors.append(f"{p}: 'name' must be a non-empty string")

        flag = arg.get("flag")
        if "flag" in arg:
            if not isinstance(flag, str) or not flag.strip():
                errors.append(f"{p}: 'flag' must be a non-empty string")
            else:
                if flag != flag.strip():
                    errors.append(f"{p}: flag {flag!r} has leading/trailing whitespace")
                if flag.startswith("_"):
                    errors.append(f"{p}: flag {flag!r} starts with '_', which is "
                                  "reserved for meta keys")

        typ = arg.get("type")
        if "type" in arg and (not isinstance(typ, str) or typ not in VALID_TYPES):
            errors.append(
                f"{p}: invalid type {typ!r} -- must be one of: "
                + ", ".join(sorted(VALID_TYPES))
            )

        for sf in ("short_flag", "description", "group", "depends_on",
                   "display_group", "validation"):
            if not _str_or_null(arg.get(sf)):
                errors.append(f"{p}: '{sf}' must be a string or null")

        short = arg.get("short_flag")
        if isinstance(short, str) and short.startswith("--"):
            strict_rule(f"{p}: short_flag {short!r} holds the long form -- put the "
                        "long form in 'flag' and the short form in 'short_flag'")

        # choices <-> type.
        choices = arg.get("choices")
        if typ in ("enum", "multi_enum"):
            if not isinstance(choices, list) or len(choices) == 0:
                errors.append(f"{p}: type {typ!r} requires a non-empty 'choices' array")
            elif not all(isinstance(c, str) and c for c in choices):
                errors.append(f"{p}: 'choices' items must be non-empty strings")
            elif len(set(choices)) != len(choices):
                warnings.append(f"{p}: 'choices' has duplicate values")
            if arg.get("required") is True and arg.get("default") is None:
                errors.append(f"{p}: a required {typ} must have a non-null 'default'")
        elif choices is not None:
            errors.append(
                f"{p}: 'choices' must be null for type {typ!r} "
                "(only enum/multi_enum use choices)"
            )

        _check_default(p, arg, typ, errors)

        # separator value + boolean rule.
        sep = arg.get("separator")
        if "separator" in arg and (not isinstance(sep, str) or sep not in VALID_SEPARATORS):
            errors.append(f"{p}: invalid separator {sep!r} "
                          "(must be \"space\", \"equals\", or \"none\")")
        elif typ == "boolean":
            if "separator" not in arg:
                warnings.append(f"{p}: boolean should set separator \"none\" "
                                "(absent; defaults to \"space\")")
            elif sep != "none":
                strict_rule(f"{p}: boolean must use separator \"none\", got {sep!r}")

        # min / max -- integer/float only, numeric, min <= max, Qt-safe.
        for bound in ("min", "max"):
            if arg.get(bound) is not None:
                if typ not in ("integer", "float"):
                    errors.append(
                        f"{p}: '{bound}' is only valid for integer/float types, not {typ!r}"
                    )
                elif not _is_number(arg[bound]):
                    errors.append(f"{p}: '{bound}' must be a number")
        mn, mx = arg.get("min"), arg.get("max")
        if _is_number(mn) and _is_number(mx) and mn > mx:
            errors.append(f"{p}: min ({mn}) must be <= max ({mx})")
        if typ == "integer":
            if _is_number(mn) and mn <= INT_MIN_SAFE:
                errors.append(f"{p}: integer min ({mn}) is below {INT_MIN_SAFE}, "
                              "which Scaffold's spin box can't represent")
            if _is_number(mx) and mx >= INT_MAX_SAFE:
                errors.append(f"{p}: integer max ({mx}) is above {INT_MAX_SAFE}, "
                              "which Scaffold's spin box can't represent")

        # examples -- array of strings, and not valid with enum/password.
        ex = arg.get("examples")
        if ex is not None:
            if not isinstance(ex, list) or not all(isinstance(e, str) for e in ex):
                errors.append(f"{p}: 'examples' must be an array of strings or null")
            if typ in ("enum", "password"):
                errors.append(f"{p}: 'examples' is not valid with type {typ!r} (schema.md)")

        # validation -- must compile, and not a shape Scaffold refuses.
        rx = arg.get("validation")
        if isinstance(rx, str) and rx:
            try:
                re.compile(rx)
            except re.error as exc:
                errors.append(f"{p}: 'validation' is not a valid regex: {exc}")
            else:
                if redos_prone(rx):
                    errors.append(f"{p}: 'validation' regex has a nested or alternated "
                                  "quantifier, which Scaffold rejects (catastrophic "
                                  "backtracking risk)")

        dep = arg.get("deprecated")
        if dep is not None and (not isinstance(dep, str) or not dep.strip()):
            errors.append(f"{p}: 'deprecated' must be null or a non-empty string")

        for bf in ("required", "repeatable", "positional", "dangerous"):
            if bf in arg and not isinstance(arg[bf], bool):
                errors.append(f"{p}: '{bf}' must be a boolean")
        if arg.get("repeatable") is True and typ != "boolean":
            warnings.append(f"{p}: 'repeatable' only has an effect on boolean arguments")

        grp = arg.get("group")
        if isinstance(grp, str) and grp:
            groups.setdefault(grp, []).append(idx)

        # Positional-last ordering (a SCHEMA_PROMPT.txt rule; Scaffold appends
        # positionals after the flags whatever their order). Reported once.
        is_pos = arg.get("positional") is True
        if is_pos and first_positional_idx is None:
            first_positional_idx = idx
        if not is_pos and first_positional_idx is not None and not order_reported:
            order_reported = True
            strict_rule(f"{p}: non-positional argument after positional "
                        f"arg[{first_positional_idx}] -- positional args must be "
                        "LAST in the array")

        for key in ("flag", "short_flag"):
            v = arg.get(key)
            if isinstance(v, str) and v.strip():
                flags_seen.setdefault(v.strip(), []).append(f"arg[{idx}].{key}")

    for v, locs in flags_seen.items():
        if len(locs) > 1:
            errors.append(f"{scope}: duplicate flag {v!r} used by {', '.join(locs)}")

    for g, members in groups.items():
        if len(members) < 2:
            errors.append(f"{scope}: group {g!r} has only one member (arg[{members[0]}]) "
                          "-- mutual exclusivity needs at least 2")

    _check_dependencies(args, scope, errors, global_args)

    total = len(args)
    for f in ARG_FIELDS:
        miss = missing[f]
        if not miss or f in REQUIRED_FIELDS:
            continue  # required fields already raised per-argument errors above
        sample = ", ".join(f"arg[{i}]" for i in miss[:5]) + (" ..." if len(miss) > 5 else "")
        strict_rule(
            f"{scope}: optional field '{f}' missing from {len(miss)}/{total} "
            f"arguments (defaults to {DEFAULTS.get(f, 'null')}) [{sample}]"
        )


def _check_binary(binary, errors):
    if not isinstance(binary, str) or not binary.strip():
        return  # reported as a missing/empty top-level string
    # scaffold.py also refuses % and ^ in a binary (cmd.exe expands/eats them)
    bad = sorted(set(binary) & ((SHELL_METACHAR | {"%", "^"}) - {"\\"}))
    if bad:
        errors.append(f"'binary' contains shell metacharacters: {' '.join(bad)}")
    if any(c.isspace() for c in binary):
        errors.append("'binary' contains whitespace")
    if binary.startswith("-"):
        errors.append("'binary' cannot start with '-'")
    if len(binary) > 256:
        errors.append("'binary' is longer than 256 characters")
    if ("/" in binary or "\\" in binary) and not (
        binary.startswith("/")
        or (len(binary) >= 3 and binary[1] == ":" and binary[2] in "/\\")
    ):
        errors.append("'binary' has a path separator but is not an absolute path "
                      "(use a bare executable name or an absolute path)")


def _check_subcommand_name(i, nm, errors):
    p = f"subcommands[{i}]"
    if nm != nm.strip() or "  " in nm or any(c in nm for c in "\t\r\n"):
        errors.append(f"{p}: name {nm!r} has stray, double or non-space whitespace")
    elif nm == "__global__":
        errors.append(f"{p}: subcommand name '__global__' is reserved")
    else:
        for tok in nm.split():
            if tok.startswith("-") or set(tok) & SHELL_METACHAR:
                errors.append(f"{p}: subcommand name {nm!r}: token {tok!r} cannot start "
                              "with '-' or contain shell metacharacters")
                break


def validate(schema, strict):
    errors, warnings = [], []

    if not isinstance(schema, dict):
        return ["top-level JSON must be an object"], []

    def strict_rule(msg):
        (errors if strict else warnings).append(("[strict] " if strict else "") + msg)

    fmt = schema.get("_format")
    if "_format" not in schema:
        strict_rule('_format is absent; Scaffold asks "Load anyway?" before opening it')
    elif fmt != "scaffold_schema":
        errors.append(f'_format must be "scaffold_schema" (got {fmt!r})')
    elif list(schema)[0] != "_format":
        warnings.append("_format should be the first key in the file (schema.md)")

    for k in ("tool", "binary", "description"):
        v = schema.get(k)
        if not isinstance(v, str) or not v.strip():
            errors.append(f"top-level '{k}' must be a non-empty string")
    tool = schema.get("tool")
    if isinstance(tool, str) and tool.strip():
        if not TOOL_NAME_RE.match(tool) or ".." in tool or tool != tool.strip():
            errors.append("'tool' must be 1-64 letters, digits, spaces or \"_.()-\", "
                          "start with a letter or digit, and not contain \"..\"")
    _check_binary(schema.get("binary"), errors)

    if "arguments" not in schema:
        errors.append("top-level 'arguments' array is required")

    for k in ("elevated", "subcommands"):
        if k not in schema:
            strict_rule(f"top-level '{k}' is absent (SCHEMA_PROMPT.txt always includes it)")
    elev = schema.get("elevated")
    if elev is not None and (not isinstance(elev, str) or elev not in VALID_ELEVATED):
        errors.append(f"'elevated' must be null, \"never\", \"optional\", or \"always\" "
                      f"(got {elev!r})")

    for k in schema:
        if k not in TOP_LEVEL_KEYS:
            warnings.append(f"unknown top-level key {k!r}")

    cov = schema.get("_coverage")
    if cov is None:
        strict_rule("'_coverage' is absent -- emit \"full\" or \"partial: [...]\"")
    elif not (cov == "full" or (isinstance(cov, str) and COVERAGE_RE.match(cov))):
        strict_rule(f"'_coverage' must be \"full\" or \"partial: [omitted flags]\" "
                    f"(got {cov!r})")

    subs = schema.get("subcommands")
    if "arguments" in schema:
        where = "arguments" if subs is None else "arguments (global)"
        validate_arguments(schema["arguments"], where, strict, errors, warnings)
        if subs is None and schema["arguments"] == []:
            warnings.append("'arguments' is empty and there are no subcommands")
    if subs is not None and not isinstance(subs, list):
        errors.append("'subcommands' must be an array or null")
    elif isinstance(subs, list):
        names = set()
        for i, sc in enumerate(subs):
            if not isinstance(sc, dict):
                errors.append(f"subcommands[{i}] must be a JSON object")
                continue
            nm = sc.get("name")
            if not isinstance(nm, str) or not nm.strip():
                errors.append(f"subcommands[{i}]: 'name' must be a non-empty string")
            else:
                _check_subcommand_name(i, nm, errors)
                if nm in names:
                    errors.append(f"subcommands: duplicate subcommand name {nm!r}")
                names.add(nm)
            if not _str_or_null(sc.get("description")):
                errors.append(f"subcommands[{i}]: 'description' must be a string")
            for k in sc:
                if k not in ("name", "description", "arguments"):
                    warnings.append(f"subcommands[{i}]: unknown key {k!r}")
            if not isinstance(sc.get("arguments"), list):
                errors.append(f"subcommands[{i}] ({nm!r}): 'arguments' array is required")
            else:
                top = schema.get("arguments")
                validate_arguments(sc["arguments"], f"subcommand {nm!r}", strict,
                                   errors, warnings,
                                   global_args=top if isinstance(top, list) else [])

    return errors, warnings


def report(header, errors, warnings):
    """Print the result block every run ends with, and return the exit code."""
    print(header)
    print("-" * 60)
    print(f"ERRORS ({len(errors)}):")
    for e in errors:
        print(f"  - {e}")
    print(f"WARNINGS ({len(warnings)}):")
    for w in warnings:
        print(f"  - {w}")
    print("-" * 60)
    verdict = "VALID" if not errors else "INVALID"
    print(f"RESULT: {verdict}  ({len(errors)} errors, {len(warnings)} warnings)")
    return 0 if not errors else 1


def main(argv):
    ap = argparse.ArgumentParser(prog="validate_schema.py",
                                 description="Validate a Scaffold tool schema.")
    ap.add_argument("schema", help="path to the schema .json file")
    ap.add_argument("--strict", action="store_true",
                    help="also enforce the SCHEMA_PROMPT.txt 20-field generation contract")
    opts = ap.parse_args(argv[1:])  # unknown options exit with status 2

    header = f"VALIDATING: {opts.schema}  (mode: {'strict' if opts.strict else 'default'})"
    try:
        schema, dups = load_json(opts.schema)
    except ValueError as exc:
        return report(header, [str(exc)], [])

    errors, warnings = validate(schema, opts.strict)
    if dups:
        errors.insert(0, f"duplicate JSON keys (the last one silently wins): "
                         f"{', '.join(sorted(set(dups)))}")
    return report(header, errors, warnings)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
