#!/bin/bash -eu
# Build every atheris target in tests/fuzz. The validators are stdlib-only,
# so nothing is installed; --paths lets PyInstaller find them.
cd "$SRC/scaffold-claude-skill"
for fuzzer in tests/fuzz/fuzz_*.py; do
  compile_python_fuzzer "$fuzzer" --paths skills/scaffold-gui
done
zip -j "$OUT/fuzz_validate_schema_seed_corpus.zip" tests/fuzz/seeds/schema/*.json
zip -j "$OUT/fuzz_validate_preset_seed_corpus.zip" tests/fuzz/seeds/preset/*.json
