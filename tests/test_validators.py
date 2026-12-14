"""Tests for the bundled validators. Standard library only.

Run from the repo root:  python3 -m unittest discover -s tests
(on Windows: py -3 -m unittest discover -s tests)

Each rule here mirrors what Scaffold itself does when it loads a file
(scaffold.py: validate_tool, validate_preset, apply_values), so a file that
passes these validators loads in Scaffold the way the user expects.
"""

import contextlib
import copy
import io
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.join(HERE, "..", "skills", "scaffold-gui")
sys.path.insert(0, SKILL_DIR)

import validate_preset as vp  # noqa: E402
import validate_schema as vs  # noqa: E402


def arg(**over):
    """A full 20-field argument (the SCHEMA_PROMPT.txt contract)."""
    a = {
        "name": "Opt", "flag": "--opt", "short_flag": None, "type": "string",
        "description": "An option", "required": False, "default": None,
        "choices": None, "group": None, "depends_on": None, "repeatable": False,
        "separator": "space", "positional": False, "validation": None,
        "examples": None, "display_group": None, "min": None, "max": None,
        "deprecated": None, "dangerous": False,
    }
    a.update(over)
    return a


def schema(args=None, subs=None, **over):
    s = {
        "_format": "scaffold_schema", "tool": "greet", "binary": "greet",
        "description": "Print a greeting.", "elevated": None,
        "subcommands": subs, "_coverage": "full",
        "arguments": args if args is not None else [],
    }
    s.update(over)
    return s


GREET = schema([
    arg(name="Uppercase", flag="--uppercase", short_flag="-u", type="boolean",
        separator="none"),
    arg(name="Repeat", flag="--repeat", short_flag="-r", type="integer", min=1, max=10),
    arg(name="Language", flag="--lang", short_flag="-l", type="enum",
        choices=["en", "es", "fr"]),
    arg(name="Name", flag="NAME", required=True, positional=True),
])


def errs(s, strict=True):
    return vs.validate(s, strict)[0]


def has(msgs, text):
    return any(text in m for m in msgs)


class SchemaValidatorTests(unittest.TestCase):

    def test_greet_example_is_valid_strict(self):
        self.assertEqual(errs(GREET), [])

    # --- crashes on unhashable values (codex #4, sonnet #1) ---
    def test_list_separator_is_an_error_not_a_crash(self):
        self.assertTrue(has(errs(schema([arg(separator=[])])), "separator"))

    def test_dict_elevated_is_an_error_not_a_crash(self):
        self.assertTrue(has(errs(schema([arg()], elevated={})), "elevated"))

    def test_elevated_never_is_accepted(self):
        # scaffold.py VALID_ELEVATED = {"never", "optional", "always"}
        self.assertEqual(errs(schema([arg()], elevated="never")), [])

    # --- depends_on (codex #1, opus #8) ---
    def test_depends_on_missing_target(self):
        self.assertTrue(has(errs(schema([arg(depends_on="--nope")])), "depends on"))

    def test_depends_on_cycle(self):
        s = schema([arg(name="A", flag="--a", depends_on="--b"),
                    arg(name="B", flag="--b", depends_on="--a")])
        self.assertTrue(has(errs(s), "circular"))

    def test_depends_on_self(self):
        self.assertTrue(has(errs(schema([arg(depends_on="--opt")])), "circular"))

    def test_depends_on_global_from_subcommand(self):
        # scaffold.py wires a subcommand argument to a global parent
        sub = {"name": "run", "description": "d",
               "arguments": [arg(name="B", flag="--b", depends_on="--a")]}
        s = schema([arg(name="A", flag="--a")], subs=[sub])
        self.assertFalse(has(errs(s), "depends on"))

    def test_depends_on_subcommand_missing_everywhere(self):
        sub = {"name": "run", "description": "d",
               "arguments": [arg(name="B", flag="--b", depends_on="--nope")]}
        self.assertTrue(has(errs(schema([arg(name="A", flag="--a")], subs=[sub])), "depends on"))

    def test_depends_on_valid(self):
        s = schema([arg(name="A", flag="--a"), arg(name="B", flag="--b", depends_on="--a")])
        self.assertEqual(errs(s), [])

    # --- field types and values ---
    def test_deprecated_true_is_an_error(self):
        self.assertTrue(has(errs(schema([arg(deprecated=True)])), "deprecated"))

    def test_deprecated_empty_is_an_error(self):
        self.assertTrue(has(errs(schema([arg(deprecated="")])), "deprecated"))

    def test_default_wrong_type(self):
        self.assertTrue(has(errs(schema([arg(type="integer", default="4")])), "default"))

    def test_enum_default_not_in_choices(self):
        a = arg(type="enum", choices=["a", "b"], default="c")
        self.assertTrue(has(errs(schema([a])), "default"))

    def test_default_out_of_range(self):
        a = arg(type="integer", min=1, max=5, default=9)
        self.assertTrue(has(errs(schema([a])), "default"))

    def test_password_default_is_an_error(self):
        a = arg(type="password", default="hunter2")
        self.assertTrue(has(errs(schema([a])), "password"))

    def test_validation_regex_must_compile(self):
        self.assertTrue(has(errs(schema([arg(validation="[unclosed")])), "validation"))

    def test_validation_redos_pattern_rejected(self):
        # scaffold.py rejects these at load time (_pattern_is_redos_prone)
        self.assertTrue(has(errs(schema([arg(validation="^(a+)+$")])), "validation"))

    def test_validation_redos_alternation_shapes_rejected(self):
        # scaffold.py also flags repeated alternations via {n,} and extra parens
        for pat in ("^(a|a){2,}$", "^((a|a))+$"):
            self.assertTrue(has(errs(schema([arg(validation=pat)])), "validation"), pat)

    def test_validation_disjoint_alternation_accepted(self):
        # Only overlapping branches are exponential; a hostname label is fine.
        for pat in ("^([a-z]|-){1,63}$", "^([a-z]|-)+$", "^(cat|dog)+$"):
            self.assertFalse(has(errs(schema([arg(validation=pat)])), "validation"), pat)
        for pat in ("^([a-z]|a)+$", "^(a?b|b)+$", r"^(\d|\w){1,40}$"):
            self.assertTrue(has(errs(schema([arg(validation=pat)])), "validation"), pat)

    def test_validation_redos_shapes_from_second_review(self):
        # scaffold.py flags these too: each grows exponentially (measured)
        for pat in ("^((a)+)+$", "^((ab)+)+$", "^(a|a){1,30}$", "^(a|a){20}$", "^(a|aa){1,50}$"):
            self.assertTrue(has(errs(schema([arg(validation=pat)])), "validation"), pat)
        for pat in ("^(a+a)+$", "^(a|a){1,9}$", r"^(\d{1,3}\.){3}\d{1,3}$"):
            self.assertFalse(has(errs(schema([arg(validation=pat)])), "validation"), pat)

    def test_binary_rejects_percent_and_caret(self):
        # cmd.exe expands %VAR% and eats ^ in a batch file's path
        for b in ("C:/tools/a%OS%b/t.bat", "C:/tools/c^d/t.bat", "tool%X%"):
            self.assertTrue(has(errs(schema([arg()], binary=b)), "binary"), b)

    def test_choices_items_must_be_strings(self):
        a = arg(type="enum", choices=["a", 1])
        self.assertTrue(has(errs(schema([a])), "choices"))

    def test_non_string_fields(self):
        for field in ("short_flag", "description", "group", "display_group"):
            with self.subTest(field=field):
                self.assertTrue(has(errs(schema([arg(**{field: 123})])), field))

    def test_short_flag_holding_long_form(self):
        a = arg(flag="-a", short_flag="--alpha")
        self.assertTrue(has(errs(schema([a])), "short_flag"))

    def test_examples_items_must_be_strings(self):
        self.assertTrue(has(errs(schema([arg(examples=[1])])), "examples"))

    def test_single_member_group_rejected(self):
        # scaffold.py _check_groups: a group needs at least 2 members
        self.assertTrue(has(errs(schema([arg(group="g")])), "group"))

    def test_required_enum_needs_default(self):
        a = arg(type="enum", choices=["a"], required=True)
        self.assertTrue(has(errs(schema([a])), "default"))

    def test_flag_whitespace_and_underscore(self):
        self.assertTrue(has(errs(schema([arg(flag=" --x")])), "whitespace"))
        self.assertTrue(has(errs(schema([arg(flag="_x")])), "_"))

    def test_bad_binary(self):
        self.assertTrue(has(errs(schema([arg()], binary="nmap; rm")), "binary"))
        self.assertTrue(has(errs(schema([arg()], binary="./tool")), "binary"))

    def test_bad_tool_name(self):
        self.assertTrue(has(errs(schema([arg()], tool="../x")), "tool"))

    # --- top level ---
    def test_unknown_top_level_key_warns(self):
        w = vs.validate(schema([arg()], subcommand=None), True)[1]
        self.assertTrue(has(w, "subcommand"))

    def test_strict_requires_elevated_subcommands_and_coverage(self):
        for key in ("elevated", "subcommands", "_coverage"):
            s = schema([arg()])
            del s[key]
            with self.subTest(key=key):
                self.assertTrue(has(errs(s), key))
                self.assertFalse(has(errs(s, strict=False), key))

    def test_coverage_shape(self):
        self.assertTrue(has(errs(schema([arg()], _coverage="partial")), "_coverage"))
        self.assertEqual(errs(schema([arg()], _coverage="partial: [--x]")), [])

    def test_bad_subcommands_still_checks_arguments(self):
        s = schema([arg(type="nope")], subs="oops")
        self.assertTrue(has(errs(s), "invalid type"))

    def test_subcommand_name_rules(self):
        for name in ("a\tb", "__global__", "-x"):
            with self.subTest(name=name):
                s = schema([], subs=[{"name": name, "description": "d", "arguments": []}])
                self.assertTrue(has(errs(s), "subcommand"))

    def test_subcommand_description_must_be_string(self):
        s = schema([], subs=[{"name": "go", "description": 5, "arguments": []}])
        self.assertTrue(has(errs(s), "description"))

    # --- default mode matches what Scaffold loads ---
    def test_positional_order_is_strict_only(self):
        s = schema([arg(name="P", flag="P", positional=True), arg()])
        self.assertTrue(has(errs(s), "positional"))
        self.assertEqual(errs(s, strict=False), [])

    def test_positional_order_reported_once_per_scope(self):
        s = schema([arg(name="P", flag="P", positional=True),
                    arg(flag="--a"), arg(flag="--b"), arg(flag="--c")])
        self.assertEqual(len([e for e in errs(s) if "positional" in e]), 1)

    def test_boolean_separator_space_is_strict_only(self):
        s = schema([arg(type="boolean", separator="space")])
        self.assertTrue(has(errs(s), "separator"))
        self.assertEqual(errs(s, strict=False), [])

    def test_missing_format_is_strict_only(self):
        s = schema([arg()])
        del s["_format"]
        self.assertTrue(has(errs(s), "_format"))
        self.assertEqual(errs(s, strict=False), [])

    def test_wrong_format_is_always_an_error(self):
        self.assertTrue(has(errs(schema([arg()], _format="scaffold_preset"), False), "_format"))


def run_main(module, argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = module.main(argv)
        except SystemExit as e:  # argparse usage errors
            code = e.code
    return code, out.getvalue(), err.getvalue()


class FileTests(unittest.TestCase):
    """Loading and the command line."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, name, data, raw=None, encoding="utf-8"):
        path = os.path.join(self.tmp.name, name)
        with open(path, "wb") as fh:
            fh.write(raw if raw is not None else json.dumps(data).encode(encoding))
        return path

    def test_strict_typo_is_a_usage_error(self):
        p = self.write("s.json", schema([arg()]))
        code, _, _ = run_main(vs, ["validate_schema.py", p, "--strcit"])
        self.assertNotEqual(code, 0)

    def test_bom_is_accepted(self):
        # Scaffold strips a UTF-8 BOM (scaffold.py _read_json_file)
        p = self.write("s.json", None, raw=b"\xef\xbb\xbf" + json.dumps(GREET).encode())
        code, out, _ = run_main(vs, ["validate_schema.py", p, "--strict"])
        self.assertEqual(code, 0, out)

    def test_non_utf8_is_invalid_not_a_crash(self):
        p = self.write("s.json", None, raw='{"tool": "caf\xe9"}'.encode("latin-1"))
        code, out, _ = run_main(vs, ["validate_schema.py", p])
        self.assertEqual(code, 1)
        self.assertIn("RESULT: INVALID", out)

    def test_deeply_nested_json_is_invalid_not_a_crash(self):
        # json.loads raises RecursionError, not JSONDecodeError, on deep
        # nesting (about 1,000 levels on 3.11, about 20,000 on 3.14). It used
        # to escape load_json and crash both validators with a traceback.
        p = self.write("s.json", None, raw=b"[" * 100_000 + b"]" * 100_000)
        code, out, _ = run_main(vs, ["validate_schema.py", p])
        self.assertEqual(code, 1)
        self.assertIn("RESULT: INVALID", out)
        s = self.write("g.json", GREET)
        code, out, _ = run_main(vp, ["validate_preset.py", p, "--schema", s])
        self.assertEqual(code, 1)
        self.assertIn("RESULT: INVALID", out)

    def test_nan_is_rejected(self):
        # NaN slips past min <= max (every NaN comparison is False)
        raw = json.dumps(GREET).replace('"min": 1', '"min": NaN')
        self.assertIn("NaN", raw)
        p = self.write("s.json", None, raw=raw.encode())
        code, out, _ = run_main(vs, ["validate_schema.py", p, "--strict"])
        self.assertEqual(code, 1)
        self.assertIn("RESULT: INVALID", out)

    def test_duplicate_keys_in_schema(self):
        raw = json.dumps(GREET)[:-1] + ', "tool": "other"}'
        p = self.write("s.json", None, raw=raw.encode())
        code, out, _ = run_main(vs, ["validate_schema.py", p, "--strict"])
        self.assertEqual(code, 1)
        self.assertIn("duplicate", out)

    def test_preset_schema_equals_syntax_and_dup_schema_keys(self):
        raw = json.dumps(GREET)[:-1] + ', "tool": "greet"}'
        sp = self.write("s.json", None, raw=raw.encode())
        pp = self.write("p.json", {"_format": "scaffold_preset", "--uppercase": True})
        code, out, _ = run_main(vp, ["validate_preset.py", pp, f"--schema={sp}"])
        self.assertEqual(code, 1)
        self.assertIn("duplicate", out)

    def test_preset_rejects_a_non_schema(self):
        sp = self.write("s.json", {"_format": "scaffold_preset", "--x": True})
        pp = self.write("p.json", {"_format": "scaffold_preset"})
        code, out, _ = run_main(vp, ["validate_preset.py", pp, "--schema", sp])
        self.assertEqual(code, 1)
        self.assertIn("RESULT: INVALID", out)

    def test_preset_bad_json_reports_result_line(self):
        sp = self.write("s.json", GREET)
        pp = self.write("p.json", None, raw=b"{,}")
        code, out, _ = run_main(vp, ["validate_preset.py", pp, "--schema", sp])
        self.assertEqual(code, 1)
        self.assertIn("RESULT: INVALID", out)
        self.assertIn("ERRORS (1)", out)


GIT = schema(
    [arg(name="Verbose", flag="--verbose", short_flag="-v", type="boolean",
         separator="none", repeatable=True),
     arg(name="Codec", flag="-c:v", type="string")],
    subs=[
        {"name": "clone", "description": "c", "arguments": [
            arg(name="Depth", flag="--depth", type="integer")]},
        {"name": "db:migrate", "description": "m", "arguments": [
            arg(name="Force", flag="--force", type="boolean", separator="none")]},
    ],
    tool="git", binary="git",
)

DEPS = schema([
    arg(name="Log", flag="--log", type="boolean", separator="none"),
    arg(name="Detail", flag="--detail", type="boolean", separator="none",
        depends_on="--log"),
    arg(name="A", flag="--mode-a", type="boolean", separator="none", group="mode"),
    arg(name="B", flag="--mode-b", type="boolean", separator="none", group="mode"),
    arg(name="Token", flag="--token", short_flag="-t", type="password"),
])


def perrs(preset, sch, strict=True):
    base = {"_format": "scaffold_preset", "_tool": sch["tool"],
            "_schema_hash": "00000000", "_subcommand": None, "_description": "d"}
    base.update(preset)
    return vp.validate(base, sch, strict)


class PresetValidatorTests(unittest.TestCase):

    def test_valid_preset(self):
        self.assertEqual(perrs({"--uppercase": True, "--lang": "en", "NAME": "x"}, GREET)[0], [])

    def test_short_flag_key_rejected(self):
        # Scaffold keys presets by "flag" only; a short_flag key is ignored on load.
        self.assertTrue(has(perrs({"-u": True}, GREET)[0], "-u"))

    def test_colon_in_global_flag(self):
        self.assertEqual(perrs({"-c:v": "h264"}, GIT)[0], [])

    def test_colon_in_subcommand_name(self):
        e = perrs({"_subcommand": "db:migrate", "db:migrate:--force": True}, GIT)[0]
        self.assertEqual(e, [])

    def test_scoped_key_must_match_subcommand(self):
        e = perrs({"_subcommand": "db:migrate", "clone:--depth": 1}, GIT)[0]
        self.assertTrue(has(e, "clone"))

    def test_scoped_key_with_null_subcommand_strict(self):
        e = perrs({"clone:--depth": 1}, GIT)[0]
        self.assertTrue(has(e, "_subcommand"))

    def test_false_does_not_conflict_in_group(self):
        e, w = perrs({"--mode-a": True, "--mode-b": False}, DEPS)
        self.assertEqual(e, [])
        self.assertTrue(has(w, "--mode-b"))

    def test_both_group_members_active(self):
        self.assertTrue(has(perrs({"--mode-a": True, "--mode-b": True}, DEPS)[0], "group"))

    def test_inactive_parent_does_not_satisfy_depends_on(self):
        e = perrs({"--log": False, "--detail": True}, DEPS)[0]
        self.assertTrue(has(e, "depends_on"))

    def test_inactive_child_needs_no_parent(self):
        self.assertEqual(perrs({"--detail": False}, DEPS)[0], [])

    def test_negative_repeat_count(self):
        self.assertTrue(has(perrs({"--verbose": -3}, GIT)[0], "--verbose"))

    def test_repeatable_true_is_strict_only(self):
        # Scaffold accepts true for a repeatable boolean (scaffold.py
        # _check_preset_value_type); PRESET_PROMPT.txt asks for a count.
        self.assertTrue(has(perrs({"--verbose": True}, GIT)[0], "--verbose"))
        self.assertEqual(perrs({"--verbose": True}, GIT, strict=False)[0], [])

    def test_enum_value_must_be_string(self):
        sch = schema([arg(name="N", flag="--n", type="enum", choices=["1", "2"])])
        self.assertTrue(has(perrs({"--n": 1}, sch)[0], "--n"))

    def test_multi_enum_items(self):
        sch = schema([arg(name="N", flag="--n", type="multi_enum", choices=["a"])])
        self.assertTrue(has(perrs({"--n": ["a", 1]}, sch)[0], "--n"))

    def test_elevated_true_warns(self):
        # Scaffold asks before a preset turns elevation on; generated presets
        # shouldn't request it unless the user did.
        _, w = perrs({"_elevated": True, "--uppercase": True}, GREET)
        self.assertTrue(has(w, "_elevated"))
        _, w = perrs({"_elevated": False, "--uppercase": True}, GREET)
        self.assertFalse(has(w, "_elevated"))

    def test_password_in_extra_flags(self):
        e = perrs({"_extra_flags": "--token abc123"}, DEPS)[0]
        self.assertTrue(has(e, "_extra_flags"))
        e = perrs({"_extra_flags": "-t=abc123"}, DEPS)[0]
        self.assertTrue(has(e, "_extra_flags"))

    def test_password_glued_to_flag_in_extra_flags(self):
        # A one-letter short flag takes its value glued on: -tabc123
        e = perrs({"_extra_flags": "-tabc123"}, DEPS)[0]
        self.assertTrue(has(e, "_extra_flags"))
        e = perrs({"_extra_flags": "--verbose -tabc123"}, DEPS)[0]
        self.assertTrue(has(e, "_extra_flags"))
        # ...and so does any flag with separator "none"
        sch = schema([arg(name="P", flag="--pass", type="password", separator="none")])
        self.assertTrue(has(perrs({"_extra_flags": "--passhunter2"}, sch)[0], "_extra_flags"))
        # A different long flag that only shares a prefix is not a password
        self.assertFalse(has(perrs({"_extra_flags": "--token-file x"}, DEPS)[0], "_extra_flags"))

    def test_missing_format_is_strict_only(self):
        p = {"_tool": "greet", "_schema_hash": "00000000", "_subcommand": None,
             "_description": "d", "--uppercase": True}
        self.assertTrue(has(vp.validate(p, GREET, True)[0], "_format"))
        self.assertEqual(vp.validate(p, GREET, False)[0], [])

    def test_meta_types(self):
        self.assertTrue(has(perrs({"_subcommand": 5}, GIT)[0], "_subcommand"))

    def test_internal_global_prefix_rejected(self):
        self.assertTrue(has(perrs({"__global__:--uppercase": True}, GREET)[0], "__global__"))

    def test_empty_preset_warns(self):
        self.assertTrue(has(perrs({}, GREET)[1], "no flag"))


if __name__ == "__main__":
    unittest.main()
