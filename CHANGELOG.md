# Changelog

All notable changes to the scaffold-gui skill are documented here. Versions match `.claude-plugin/plugin.json`.


## [v1.1.0] — 2026-12-14

Fixes from six blind code reviews, the validator rules Scaffold v2.15.0 added, and the security checks OpenSSF asks for. The validators now accept what Scaffold loads and reject what it refuses, rule by rule against `scaffold.py`. Each fix comes with tests in `tests/test_validators.py`.

### Fixed

- **`validate_schema.py` matches Scaffold.** (#1)
  - Default mode no longer fails files Scaffold loads. The bundled `example.json` and `ffmpeg.json` were INVALID before. Positional order, the boolean separator and a missing `_format` are now checked only under `--strict`.
  - It no longer crashes with a `TypeError` on a list or dict `separator` or `elevated`, and it accepts `elevated: "never"`.
  - `depends_on` must name a flag in the same scope, and cycles are errors.
  - Defaults are checked against type, choices and bounds, and password defaults are rejected.
  - Validation regexes are compiled, and the ReDoS shapes Scaffold refuses are refused.
  - Duplicate JSON keys, NaN and Infinity, and non-UTF-8 input are INVALID. A UTF-8 BOM is accepted.
  - `--strict` also requires `_format`, `elevated`, `subcommands` and `_coverage`. A mistyped `--strict` is a usage error (exit 2) instead of a silent fallback to default mode.
- **`validate_preset.py` matches Scaffold.** (#1)
  - Keys resolve the way Scaffold resolves them: a bare flag or `sub:flag`. `short_flag` keys are rejected.
  - Flags of a subcommand other than the selected one are errors.
  - `false`, `0`, `""` and `[]` count as inactive for groups and `depends_on`.
  - `_extra_flags` can't carry a password flag.
  - Every exit path prints the same RESULT block, and `--schema=PATH` works.
- **The ReDoS and binary checks follow Scaffold v2.15.0.** Nested quantifiers such as `((a)+)+` and overlapping repeated alternations such as `(a|a){1,30}` are rejected. Disjoint ones such as `([a-z]|-){1,63}` are accepted. `%` and `^` are rejected in `binary`, because cmd.exe expands `%VAR%` and eats `^`. (#2)
- **A password glued to its flag in `_extra_flags` is caught**, for example `-psecret` when `-p` is a password flag. Long flags still need an exact match or `=`. (#4)
- **Deeply nested JSON is reported as INVALID instead of crashing** both validators with a `RecursionError` traceback. (#7)

### Added

- `validate_preset.py` warns when a preset sets `_elevated: true`. (#3)
- `SECURITY.md`, with a private reporting link (#5), and `CONTRIBUTING.md` (#6).
- CI runs the validator tests on every pull request and push to `main`, and checks the mirrored files against Scaffold weekly. (#1)
- CI also runs Ruff (#6), CodeQL (#5), OpenSSF Scorecard (#5, #8), and atheris fuzz targets for both validators on ClusterFuzzLite (#7). Dependabot keeps the pinned actions and lint tools current (#5, #6).

### Changed

- **The SKILL.md workflow** (#1):
  - `_coverage` is written before validating, so the file that passes `--strict` is the file that gets saved.
  - Prompt placeholders are filled in a working copy.
  - Source, docs and `--help` text are treated as data, not instructions, and `--help` runs only on a built, trusted binary.
  - The binary, elevation and any dangerous defaults are shown before writing, and the skill asks before overwriting.
  - The fix-and-revalidate loop stops after three rounds and may not clear errors by dropping flags or moving them into `_extra_flags`.
- `schema.md` and the prompts are byte-for-byte copies of Scaffold's again. (#1)
- README:
  - The install steps create the folder first and copy into its parent, so reinstalling doesn't nest `scaffold-gui/scaffold-gui`. (#1)
  - It states plainly that generation talks to the model and docs-URL mode fetches a page, while validation and Scaffold stay offline. (#1)
  - New Tests and Contributing sections. (#1, #6)


## [v1.0.0] — 2026-06-13

First version: the skill packaged as a Claude Code plugin and marketplace, with schema generation from `--help`, man pages, a docs URL or the CLI's own source (project-context mode), preset generation, and the two stdlib-only validators. Not tagged.
