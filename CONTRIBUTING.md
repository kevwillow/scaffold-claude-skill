# Contributing to scaffold-gui

Thanks for helping. The skill is maintained by one person, so small, focused changes are the easiest to review.

## Reporting a bug or asking for a feature

Open an issue at https://github.com/kevwillow/scaffold-claude-skill/issues. Include the schema or preset file involved, the validator output, and what you expected.

Security problems go through [SECURITY.md](SECURITY.md) instead, never a public issue.

## Proposing a change

1. Fork the repo and branch from `main`.
2. Make one change per pull request.
3. Open a pull request against `main`. CI runs the validator tests on Python 3.10 and the newest Python, Ruff, and CodeQL. A PR merges only when CI is green.

## Rules the code follows

- **Standard library only.** The validators never import a third-party package and never touch the network.
- **Python 3.10 or newer.**
- **Mirrored files stay mirrored.** `SCHEMA_PROMPT.txt`, `PRESET_PROMPT.txt` and `schema.md` are byte-for-byte copies from the [Scaffold repo](https://github.com/kevwillow/scaffold), which is the source of truth. Change them there first.
- **The validators follow Scaffold's rules.** A rule change in Scaffold's `validate_tool()` is mirrored here, and `tests/check_upstream.py` checks the bundled data still matches.
- `ruff check .` must pass.

## Tests

**Every bug fix comes with a test that fails without the fix, and every new validator rule comes with tests that cover it.** A PR without them needs a stated reason.

```bash
python3 -m unittest discover -s tests     # Windows: py -3 -m unittest discover -s tests
```

## License

By contributing, you agree that your contribution is licensed under the project's license, the [MIT License](LICENSE).
