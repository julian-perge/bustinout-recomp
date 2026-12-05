#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

fail() { echo "FAIL: $*" >&2; exit 1; }

command -v uv >/dev/null 2>&1 || fail "uv is not installed (https://docs.astral.sh/uv/)"

scripts=$(git ls-files 'tools/*.py' ':!tools/windows_drive.py')

uvx ruff format --check tools || fail "ruff format --check"
uvx ruff check tools || fail "ruff check"
uvx --with numpy --with pillow ty check tools || fail "ty check"
# shellcheck disable=SC2086
uvx pylint --disable=all --enable=redefined-outer-name $scripts || fail "pylint redefined-outer-name"
for script in $scripts; do
    uv run --quiet "$script" --help >/dev/null || fail "uv run $script --help"
done
echo "PASS: ruff, ty and pylint report nothing, and each script starts with uv run"
