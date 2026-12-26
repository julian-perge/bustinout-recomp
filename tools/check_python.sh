#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

fail() { echo "FAIL: $*" >&2; exit 1; }

command -v uv >/dev/null 2>&1 || fail "uv is not installed (https://docs.astral.sh/uv/)"

scripts=$(git ls-files 'tools/*.py')

uvx ruff format --check tools || fail "ruff format --check"
uvx ruff check tools || fail "ruff check"
uvx --with numpy --with pillow ty check tools || fail "ty check"
# shellcheck disable=SC2086
uvx pylint --disable=all --enable=redefined-outer-name $scripts || fail "pylint redefined-outer-name"
for script in $scripts; do
    uv run --quiet "$script" --help >/dev/null || fail "uv run $script --help"
done
uv run --quiet tools/test_household_walk.py || fail "uv run tools/test_household_walk.py"
uv run --quiet tools/test_release_hashes.py || fail "uv run tools/test_release_hashes.py"
uv run --quiet tools/test_release_macos.py || fail "uv run tools/test_release_macos.py"
echo "PASS: ruff, ty and pylint report nothing, each script starts with uv run, and the tests pass"
