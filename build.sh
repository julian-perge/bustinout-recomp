#!/usr/bin/env bash
set -euo pipefail
GAME_EXE="SimsBustinOut"
GAME_TITLE="The Sims: Bustin' Out"
CONFIG_RULE="keep"

GAME="$(cd "$(dirname "$0")" && pwd)"
for SDK in "$GAME/sdk" "$GAME/../.." "$GAME/../XboxXBERecomp" "$GAME/../XboxXBE-Recomp"; do
    if [ -f "$SDK/cmake/XbeRecomp.cmake" ]; then
        exec bash "$SDK/build.sh" "$GAME" "$GAME_EXE" "$GAME_TITLE" "$CONFIG_RULE" "$@"
    fi
done
echo "  The SDK is not in $GAME/sdk. Run: git submodule update --init" >&2
exit 1
