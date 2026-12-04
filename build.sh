#!/usr/bin/env bash
# The Sims: Bustin' Out - native Linux and macOS build (Vulkan + SDL3, no Wine),
# and the Windows build with MinGW in the MSYS2 UCRT64 shell.
# Mirrors build.bat: configure, build xbe_symbols and write config/game.toml
# on first run, then build the game. With no argument it takes the release
# preset of the host: macos-release on macOS, mingw-release in the UCRT64
# shell, linux-release elsewhere.
set -euo pipefail

case "$(uname -s)" in
    Darwin) HOST_PRESET="macos-release" ;;
    MINGW*|MSYS*) HOST_PRESET="mingw-release" ;;
    *) HOST_PRESET="linux-release" ;;
esac
PRESET="${1:-${HOST_PRESET}}"
cd "$(dirname "$0")"

GAME_XBE="default.xbe"
GAME_EXE="SimsBustinOut"
OUT="out/build/${PRESET}"
EXE_SUFFIX=""

echo
echo "  The Sims: Bustin' Out - build (${PRESET})"
echo "  ================================================"
echo

if [ ! -f "assets/${GAME_XBE}" ]; then
    echo "  Put the full game files in the assets folder first:" >&2
    echo "    $(pwd)/assets" >&2
    echo "  It needs ${GAME_XBE} with the game's folders beside it." >&2
    exit 1
fi

# toolchain
echo "[1/3] Toolchain"
TOOLS="clang clang++ cmake ninja"
INSTALL="Install clang, cmake and ninja, then run this again."
case "$(uname -s)" in
    MINGW*|MSYS*)
        # Another MSYS2 shell, such as CLANG64 or MSYS, finds another clang or none.
        if [ "${MSYSTEM:-}" != "UCRT64" ]; then
            echo "  Run this from the MSYS2 UCRT64 shell (MSYSTEM is '${MSYSTEM:-}')." >&2
            exit 1
        fi
        TOOLS="${TOOLS} ld.lld llvm-dlltool"
        INSTALL="Run: pacman -S --needed mingw-w64-ucrt-x86_64-clang mingw-w64-ucrt-x86_64-lld mingw-w64-ucrt-x86_64-cmake mingw-w64-ucrt-x86_64-ninja"
        EXE_SUFFIX=".exe"
        ;;
esac
MISSING=""
for tool in ${TOOLS}; do
    command -v "$tool" >/dev/null 2>&1 || MISSING="${MISSING} ${tool}"
done
if [ -n "$MISSING" ]; then
    echo "  missing:${MISSING}" >&2
    echo "  ${INSTALL}" >&2
    exit 1
fi
clang++ --version | head -n 1
# macOS: the Vulkan loader and MoltenVK come from Homebrew, and the game loads them at run time
if [ "$(uname -s)" = "Darwin" ]; then
    BREW_PREFIX="$(brew --prefix 2>/dev/null || true)"
    MISSING=""
    for lib in libvulkan.dylib libMoltenVK.dylib; do
        [ -n "$BREW_PREFIX" ] && [ -e "${BREW_PREFIX}/lib/${lib}" ] || MISSING="${MISSING} ${lib}"
    done
    if [ -n "$MISSING" ]; then
        echo "  missing:${MISSING}" >&2
        echo "  Run: brew install vulkan-loader molten-vk" >&2
        exit 1
    fi
fi

# symbols
echo "[2/3] XDK symbols"
cmake --preset "${PRESET}" > /dev/null
if [ -f config/game.toml ]; then
    echo "      config/game.toml already present"
else
    cmake --build --preset "${PRESET}" --target xbe_symbols > /dev/null
    mkdir -p config
    "${OUT}/xbe_symbols" "assets/${GAME_XBE}" sdk/xdk --out config/game.toml
fi

# game
echo "[3/3] Game code"
echo "      first build recompiles ${GAME_XBE}, expect a long build ..."
cmake --build --preset "${PRESET}"

echo
echo "  The Sims: Bustin' Out built."
echo "  ${OUT}/${GAME_EXE}${EXE_SUFFIX}"
echo
