#!/usr/bin/env python3
"""Validator for Scaffold presets (``_format == "scaffold_preset"``).

Python standard library only. No third-party dependencies, no network.

A preset is a saved form configuration: a flat JSON object mapping argument
flags to values. Almost every rule is a *cross-check against the tool schema*
the preset was made for, so this validator REQUIRES both files:

    python3 validate_preset.py <preset.json> --schema <tool_schema.json> [--strict]
    (on Windows: py -3 validate_preset.py ...)

Grounded in the files bundled alongside this script, and in how scaffold.py
loads a preset (validate_preset, apply_values):
  * ``schema.md``         -- the preset contract scaffold.py loads (validity).
  * ``PRESET_PROMPT.txt`` -- the generation prompt (completeness contract).
  * the referenced tool schema -- source of flags, scopes, types, choices,
    min/max, mutual-exclusivity groups, and depends_on chains. It is checked
    with validate_schema.py first; a broken schema makes every other check moot.

Exit codes:
    0  valid   (zero errors)
    1  invalid (one or more errors, or a file can't be read or parsed)
    2  usage error (bad command line)

Two modes
---------
DEFAULT mode enforces *load-time validity*: what Scaffold needs to load the
preset and apply every value. Meta keys are optional (a missing ``_format``
makes Scaffold ask "Load anyway?", a missing ``_tool`` is allowed for legacy
presets) and are reported as WARNINGS. The presets that ship with Scaffold
(scaffold_data/default_presets/ in the Scaffold repo) validate in default mode.

--strict mode adds the PRESET_PROMPT.txt generation contract: the meta keys it
says to "always include", an integer count for repeatable booleans, and an
explicit ``_subcommand`` whenever subcommand flags are set. Run it on freshly
*generated* presets.

In BOTH modes, a flag key or value that IS present is fully cross-checked
against the schema (it must exist at the right scope, enum values must be in
choices, and so on): a wrong one is silently ignored or mis-set on load.
"""

import argparse
import shlex
import sys

import validate_schema

KNOWN_META = {
    "_format", "_tool", "_schema_hash", "_subcommand", "_description",
    "_elevated", "_extra_flags",
}
# PRESET_PROMPT.txt: "always include these" meta keys (generation contract).
ALWAYS_META = ("_format", "_tool", "_schema_hash", "_subcommand", "_description")
# scaffold.py PRESET_META_KEY_TYPES. None counts as absent there.
META_TYPES = {
    "_format": (str,), "_tool": (str,), "_subcommand": (str,), "_schema_hash": (str,),
    "_elevated": (bool,), "_extra_flags": (str,), "_description": (str,),
}


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def build_schema_index(schema):
    """Map every preset key Scaffold understands to its argument.

    Scaffold keys a global flag by its bare "flag" and a subcommand flag by
    "<subcommand>:<flag>" (scaffold.py serialize_values). Keys are matched
    exactly, so flags and subcommand names that contain ':' work. short_flag is
    never a key. Returns (index, short_index, subcommand_names) where index maps
    key -> (scope, argdef) and short_index maps a would-be short_flag key to
    the key Scaffold expects instead.
    """
    index, short_index, subnames = {}, {}, []

    def add_args(scope, args):
        prefix = f"{scope}:" if scope else ""
        for arg in args if isinstance(args, list) else []:
            if not isinstance(arg, dict) or not isinstance(arg.get("flag"), str):
                continue
            index[prefix + arg["flag"]] = (scope, arg)
            sf = arg.get("short_flag")
            if isinstance(sf, str) and sf:
                short_index[prefix + sf] = prefix + arg["flag"]

    add_args("", schema.get("arguments"))
    subs = schema.get("subcommands")
    if isinstance(subs, list):
        for sc in subs:
            if isinstance(sc, dict) and isinstance(sc.get("name"), str):
                subnames.append(sc["name"])
                add_args(sc["name"], sc.get("arguments"))
    return index, short_index, subnames


def _is_active(argdef, value):
    """True if Scaffold would show this value as set (scaffold.py _is_field_active).

    false, a repeat count of 0, "" / whitespace and [] all leave the field empty.
    """
    if value is None or value is False:
        return False
    if argdef.get("type") == "boolean" and _is_number(value):
        return value > 0
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, list):
        return bool(value)
    return True


def validate_meta(preset, schema, strict, errors, warnings):
    def strict_rule(msg):
        (errors if strict else warnings).append(("[strict] " if strict else "") + msg)

    if preset.get("_format") is None:
        strict_rule('_format is absent; Scaffold asks "Load anyway?" before loading it')
    elif preset["_format"] != "scaffold_preset":
        errors.append(f'_format must be "scaffold_preset" (got {preset["_format"]!r})')

    for mk in ALWAYS_META[1:]:
        if mk not in preset:
            strict_rule(f"{mk} is absent (PRESET_PROMPT.txt says always include it)")

    for mk, types in META_TYPES.items():
        v = preset.get(mk)
        if v is not None and not isinstance(v, types):
            errors.append(f"{mk} must be a {types[0].__name__}, got {type(v).__name__}")

    tool = preset.get("_tool")
    if isinstance(tool, str) and tool != schema.get("tool"):
        errors.append(f"_tool {tool!r} does not match the schema's tool field "
                      f"{schema.get('tool')!r}")

    if preset.get("_elevated") is True:
        warnings.append("_elevated is true: the preset turns on elevated runs (Scaffold "
                        "asks before keeping it on). Set it only if the user asked for an "
                        "elevated run")

    if "_extra_flags" in preset and strict:
        warnings.append("_extra_flags is set; PRESET_PROMPT.txt says to omit it unless "
                        "the user asked for flags the schema doesn't have")

    for k in preset:
        if k.startswith("_") and ":" not in k and k not in KNOWN_META:
            warnings.append(f"unknown meta key {k!r} (not defined in schema.md)")


def _check_extra_flags(preset, index, errors):
    """A password flag must not ride in through _extra_flags either."""
    text = preset.get("_extra_flags")
    if not isinstance(text, str) or not text.strip():
        return
    secret = set()     # flags that take a password
    attached = set()   # ...of which a value can be glued on: -psecret
    for _scope, argdef in index.values():
        if argdef.get("type") == "password":
            for f in (argdef.get("flag"), argdef.get("short_flag")):
                if isinstance(f, str) and f:
                    secret.add(f)
                    # A one-letter short flag takes its value glued on
                    # (getopt), as does any flag with separator "none".
                    if (len(f) == 2 and f[0] == "-" and f[1] != "-") \
                            or argdef.get("separator") == "none":
                        attached.add(f)
    try:
        tokens = shlex.split(text)
    except ValueError:
        errors.append("_extra_flags does not parse (unbalanced quotes); Scaffold "
                      "won't run the command")
        return
    for tok in tokens:
        flag = tok.split("=", 1)[0]
        glued = next((f for f in attached if tok.startswith(f) and tok != f), None)
        if flag in secret or glued:
            errors.append(f"_extra_flags sets the password flag {flag if flag in secret else glued!r} "
                          "-- secrets must NEVER be stored in presets")
            return


def validate_flags(preset, index, short_index, subnames, strict, errors, warnings):
    sub = preset.get("_subcommand")
    if sub is not None and isinstance(sub, str):
        if not subnames:
            errors.append(f"_subcommand is {sub!r} but the schema declares no subcommands")
        elif sub not in subnames:
            errors.append(f"_subcommand {sub!r} is not a real subcommand "
                          f"(schema has: {', '.join(subnames)})")
    # With subcommands, Scaffold selects _subcommand, or the first one if it's null.
    selected = sub if isinstance(sub, str) else (subnames[0] if subnames else None)

    resolved = []  # (key, scope, argdef, value) for flags that are set
    for key, value in preset.items():
        if key.startswith("__global__:"):
            errors.append(f"key {key!r} uses the internal '__global__:' prefix -- global "
                          "flags must use the bare flag name (e.g. \"--verbose\")")
            continue
        if key.startswith("_") and ":" not in key:
            continue  # meta key

        if key not in index:
            if key in short_index:
                errors.append(f"key {key!r} is a short_flag; Scaffold only reads the "
                              f"'flag' form, so use {short_index[key]!r}")
            else:
                scope = next((s for s in sorted(subnames, key=len, reverse=True)
                              if key.startswith(s + ":")), None)
                where = f"subcommand {scope!r}" if scope else "the schema's global flags"
                errors.append(f"key {key!r} does not exist in {where}")
            continue

        scope, argdef = index[key]
        if scope and scope != selected:
            errors.append(f"key {key!r} belongs to subcommand {scope!r}, but the preset "
                          f"selects {selected!r}; Scaffold only runs the selected "
                          "subcommand's flags, so this value has no effect "
                          f"(set \"_subcommand\": {scope!r})")
        elif scope and sub is None and strict:
            errors.append(f"[strict] key {key!r} is a subcommand flag but _subcommand "
                          f"is null -- set \"_subcommand\": {scope!r}")
        _check_value(key, argdef, value, strict, errors)
        if _is_active(argdef, value):
            resolved.append((key, scope, argdef, value))
        else:
            warnings.append(f"key {key!r} is set to an inactive value ({value!r}); omit "
                            "flags you don't want set")

    if not resolved:
        warnings.append("the preset sets no flag")
    _check_groups(resolved, errors)
    _check_depends_on(resolved, errors)


def _check_value(key, argdef, value, strict, errors):
    t = argdef.get("type")
    choices = argdef.get("choices") if isinstance(argdef.get("choices"), list) else []

    if t == "password":
        errors.append(f"key {key!r}: type is 'password' -- secrets must NEVER be stored "
                      "in presets (PRESET_PROMPT.txt)")
        return
    if value is None:
        return  # Scaffold treats null as "use the schema default"

    if t == "enum":
        if not isinstance(value, str) or value not in choices:
            errors.append(f"key {key!r}: value {value!r} is not one of the enum choices "
                          f"{choices!r}")
    elif t == "multi_enum":
        if not isinstance(value, list):
            errors.append(f"key {key!r}: multi_enum value must be a JSON array")
        elif any(not isinstance(v, str) or v not in choices for v in value):
            errors.append(f"key {key!r}: value {value!r} contains items not in the choices "
                          f"{choices!r}")
    elif t == "boolean":
        if argdef.get("repeatable"):
            if isinstance(value, bool):
                if strict and value:
                    errors.append(f"[strict] key {key!r}: repeatable boolean should use an "
                                  "integer count (e.g. 3), not true")
            elif not isinstance(value, int) or value < 0:
                errors.append(f"key {key!r}: repeatable boolean must be a count of 0 or "
                              f"more, got {value!r}")
        elif not isinstance(value, bool):
            errors.append(f"key {key!r}: boolean value must be true/false, got {value!r}")
    elif t == "integer":
        if not isinstance(value, int) or isinstance(value, bool):
            errors.append(f"key {key!r}: integer value expected, got {value!r}")
        else:
            _check_range(key, argdef, value, errors)
    elif t == "float":
        if not _is_number(value):
            errors.append(f"key {key!r}: float value expected, got {value!r}")
        else:
            _check_range(key, argdef, value, errors)
    elif t in ("string", "text", "file", "directory"):
        if not isinstance(value, str):
            errors.append(f"key {key!r}: {t} value must be a string, got {value!r}")


def _check_range(key, argdef, value, errors):
    mn, mx = argdef.get("min"), argdef.get("max")
    if _is_number(mn) and value < mn:
        errors.append(f"key {key!r}: value {value} is below the schema minimum {mn}")
    if _is_number(mx) and value > mx:
        errors.append(f"key {key!r}: value {value} is above the schema maximum {mx}")


def _check_groups(resolved, errors):
    seen = {}  # (scope, group) -> first key
    for key, scope, argdef, _value in resolved:
        grp = argdef.get("group")
        if not isinstance(grp, str) or not grp:
            continue
        sig = (scope, grp)
        if sig in seen:
            errors.append(f"mutual-exclusivity group {grp!r}: both {seen[sig]!r} and "
                          f"{key!r} are set -- only one flag per group may be active")
        else:
            seen[sig] = key


def _check_depends_on(resolved, errors):
    # Active flags per scope. Scaffold looks for the parent in the same scope
    # first, then in the global scope (scaffold.py _apply_dependencies).
    active = {}
    for _key, scope, argdef, _value in resolved:
        active.setdefault(scope, set()).add(argdef.get("flag"))
    for key, scope, argdef, _value in resolved:
        parent = argdef.get("depends_on")
        if not isinstance(parent, str) or not parent:
            continue
        if parent in active.get(scope, set()) or parent in active.get("", set()):
            continue
        errors.append(f"key {key!r}: depends_on {parent!r} is not satisfied -- the parent "
                      "flag must also be set (to an active value) in the preset")


def validate(preset, schema, strict):
    errors, warnings = [], []
    index, short_index, subnames = build_schema_index(schema)
    validate_meta(preset, schema, strict, errors, warnings)
    validate_flags(preset, index, short_index, subnames, strict, errors, warnings)
    _check_extra_flags(preset, index, errors)
    return errors, warnings


def main(argv):
    ap = argparse.ArgumentParser(prog="validate_preset.py",
                                 description="Validate a Scaffold preset against its schema.")
    ap.add_argument("preset", help="path to the preset .json file")
    ap.add_argument("--schema", required=True, help="path to the tool schema the preset is for")
    ap.add_argument("--strict", action="store_true",
                    help="also enforce the PRESET_PROMPT.txt generation contract")
    opts = ap.parse_args(argv[1:])  # unknown options exit with status 2

    header = (f"VALIDATING: {opts.preset}  (schema: {opts.schema}, mode: "
              f"{'strict' if opts.strict else 'default'})")
    report = validate_schema.report

    try:
        schema, schema_dups = validate_schema.load_json(opts.schema)
    except ValueError as exc:
        return report(header, [f"schema {opts.schema}: {exc}"], [])
    schema_errors, _ = validate_schema.validate(schema, strict=False)
    if schema_dups:
        schema_errors.insert(0, "duplicate JSON keys: " + ", ".join(sorted(set(schema_dups))))
    if schema_errors:
        return report(header, [f"schema {opts.schema} is invalid (run validate_schema.py "
                               f"on it first): {e}" for e in schema_errors], [])

    try:
        preset, preset_dups = validate_schema.load_json(opts.preset)
    except ValueError as exc:
        return report(header, [str(exc)], [])
    if not isinstance(preset, dict):
        return report(header, ["top-level preset must be a JSON object"], [])

    errors, warnings = validate(preset, schema, opts.strict)
    if preset_dups:
        errors.insert(0, f"duplicate keys in preset: {', '.join(sorted(set(preset_dups)))}")
    return report(header, errors, warnings)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
