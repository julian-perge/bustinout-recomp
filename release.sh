#!/usr/bin/env bash
# Package the native Linux build for release, the native macOS build, the Windows build
# of the windows-cross preset, and the Windows build of the mingw-release preset. The Windows
# counterpart of the windows-cross package is release.bat. No package holds the
# game's translated code: each has the compiler folder, and the first start builds the code
# from the player's own game files.
#
#   ./release.sh           on Linux: SimsBustinOut-linux-x64.tar.zst, and SimsBustinOut.zip
#                          too when out/build/windows-cross holds a build
#                          on macOS: the same as "./release.sh macos"
#   ./release.sh windows   SimsBustinOut.zip alone, on a machine that built only the
#                          windows-cross preset
#   ./release.sh macos     SimsBustinOut-macos-arm64.zip from out/build/macos-release
#   ./release.sh mingw     SimsBustinOut-win64-mingw.zip from out/build/mingw-release, in the
#                          MSYS2 UCRT64 shell; the same as "./release.sh" there
#
#   tools: 7z for the Windows zips; nothing else beyond the build itself; run from the repo root
#
# The binary needs a shader compiler at run time: the Vulkan backend translates the
# title's shaders to SPIR-V through glslang (sdk/runtime/gpu/spirv.cpp), so glslang,
# SPIRV and SPIRV-Tools are real runtime dependencies. Arch ships no static
# SPIRV-Tools, so they cannot be linked in; they travel in lib/ beside the binary and
# are found through an $ORIGIN rpath. Everything else the binary needs (SDL3, toml++,
# Dear ImGui) is already static, and the Vulkan loader itself is expected from the
# system like any other Vulkan application.
set -euo pipefail

EXE="SimsBustinOut"
WINEXE="out/build/windows-cross/$EXE.exe"

# The Windows zip from the windows-cross preset, with the files of the zip that release.bat
# makes on a Windows PC (tools/release/windows-files.txt). The cross build has already put
# the DXC and Visual C++ runtime DLLs beside the exe and filled the compiler folder.
package_windows() {
    local build="out/build/windows-cross" stage="out/package/windows"
    command -v 7z >/dev/null || { echo "7z not found - install it (Ubuntu: sudo apt install 7zip)"; exit 1; }
    rm -rf "$stage"
    # an empty assets folder beside the exe, where the game (files or .iso) goes
    mkdir -p "$stage/assets"
    cp "$build/$EXE.exe" "$build/dxcompiler.dll" "$build/dxil.dll" "$build/msvcp140.dll" \
       "$build/vcruntime140.dll" "$build/vcruntime140_1.dll" README.md "$stage/"
    cp tools/release/recomplauncher-windows.json "$stage/recomplauncher.json"
    # the configure step writes where the SDK is
    cp "$(cat "$build/sdk_dir.txt")/THIRD_PARTY.txt" "$stage/"
    # the compiler folder without its work folder: no game code goes in the zip, the
    # first start builds it
    cp -r "$build/compiler" "$stage/"
    rm -rf "$stage/compiler/work"
    rm -f "$EXE.zip"
    (cd "$stage" && 7z a -tzip -bso0 -bsp0 "../../../$EXE.zip" ./* >/dev/null)
    echo "wrote $EXE.zip ($(du -h "$EXE.zip" | cut -f1))"
}

# The MinGW zip from the mingw-release preset. Its exe links the C++ runtime statically, so the
# zip has no runtime DLLs. The compiler folder holds clang.exe and ld.lld.exe of MSYS2 and the
# MSYS2 DLLs that they load.
package_mingw() {
    local build="out/build/mingw-release" stage="out/package/mingw" zip="$EXE-win64-mingw.zip"
    command -v 7z >/dev/null || { echo "7z not found - install it (UCRT64: pacman -S mingw-w64-ucrt-x86_64-7zip)"; exit 1; }
    [ -f "$build/$EXE.exe" ] && [ -f "$build/compiler/ld.lld.exe" ] ||
        { echo "no MinGW build in $build - build first: ./build.sh"; exit 1; }
    rm -rf "$stage"
    mkdir -p "$stage/assets"
    cp "$build/$EXE.exe" "$build/dxcompiler.dll" "$build/dxil.dll" README.md "$stage/"
    cp "$(cat "$build/sdk_dir.txt")/THIRD_PARTY.txt" "$stage/"
    # the compiler folder without its work folder: no game code goes in the zip
    cp -r "$build/compiler" "$stage/"
    rm -rf "$stage/compiler/work"
    rm -f "$zip"
    (cd "$stage" && 7z a -tzip -bso0 -bsp0 "../../../$zip" ./* >/dev/null)
    echo "wrote $zip ($(du -h "$zip" | cut -f1))"
}

# The macOS zip from the macos-release preset. Its compiler folder holds no compiler: the
# first start uses Apple's Command Line Tools.
package_macos() {
    local build="out/build/macos-release" name="$EXE-macos-arm64"
    local stage="out/package/macos/$name"
    [ -x "$build/$EXE" ] || { echo "no $build/$EXE - build first: ./build.sh"; exit 1; }
    rm -rf out/package/macos
    mkdir -p "$stage/assets"
    cp "$build/$EXE" README.md "$stage/"
    cp "$(cat "$build/sdk_dir.txt")/THIRD_PARTY.txt" "$stage/"
    # the compiler folder without its work folder: no game code goes in the zip
    cp -R "$build/compiler" "$stage/"
    rm -rf "$stage/compiler/work"
    cat > "$stage/assets/PUT_YOUR_GAME_HERE.txt" <<'EOF'
Put your own legally acquired copy of The Sims: Bustin' Out (original Xbox, USA)
in this folder: either the extracted disc files (including default.xbe) or the
disc image itself as a .iso. The game ships no data of its own.
EOF
    cat > "$stage/READ_ME_FIRST.txt" <<'EOF'
Needs an Apple Silicon Mac. The game is built for macOS 12 and later, and was tested on
macOS 27. It needs these Homebrew packages:

    brew install vulkan-loader molten-vk

The build is not signed. After unpacking, clear the download flag once:

    xattr -dr com.apple.quarantine <this folder>

Put your own copy of the game in assets/ - see assets/PUT_YOUR_GAME_HERE.txt.

The game opens its launcher. Choose a preset or change a setting, then press PLAY.
The first PLAY prepares the game for this Mac. It translates the game's code from your
copy and compiles it, and the launcher shows the progress. This needs Apple's Command Line Tools.
When they are missing, macOS offers to install them, and the game waits for the install.
EOF
    rm -f "$name.zip"
    ditto -c -k --norsrc --noextattr --keepParent "$stage" "$name.zip"
    echo "wrote $name.zip ($(du -h "$name.zip" | cut -f1))"
}

if [ "${1:-}" = "macos" ] || { [ $# -eq 0 ] && [ "$(uname -s)" = "Darwin" ]; }; then
    package_macos
    exit 0
fi
if [ "${1:-}" = "mingw" ] || { [ $# -eq 0 ] && [ "${MSYSTEM:-}" = "UCRT64" ]; }; then
    package_mingw
    exit 0
fi
if [ "${1:-}" = "windows" ]; then
    [ -f "$WINEXE" ] || { echo "no $WINEXE - build first: cmake --preset windows-cross && cmake --build --preset windows-cross"; exit 1; }
    package_windows
    exit 0
fi
if [ $# -gt 0 ] && [ ! -d "$1" ]; then
    echo "usage: ./release.sh [windows | mingw | macos | <folder of a linux-release build>]"
    exit 1
fi

BUILD="${1:-out/build/linux-release}"
STAGE="out/package/linux"
TARBALL="$EXE-linux-x64.tar.zst"

[ -x "$BUILD/$EXE" ] || { echo "no $BUILD/$EXE - build first: cmake --build --preset linux-release"; exit 1; }

# Relink with an rpath that looks beside the binary. Only the link step reruns.
# CMAKE_BUILD_RPATH, not a raw -Wl,-rpath in CMAKE_EXE_LINKER_FLAGS: Ninja treats
# $ as its own escape character, so a literal $ORIGIN in a flag string reaches the
# linker as an empty string and the rpath silently becomes "/lib", which resolves
# against the system libraries and defeats the whole point. CMake's own rpath
# variables are escaped by the generator, so $ORIGIN survives into the ELF.
# CMAKE_EXE_LINKER_FLAGS carries --disable-new-dtags and is otherwise reset. Two
# reasons. A previous configure of this build directory may have left a stale
# -Wl,-rpath in it, and rpath entries concatenate, so it would sit in front of
# $ORIGIN/lib and keep winning. And the default new-style RUNPATH applies ONLY to
# the binary's own direct dependencies, not to theirs: libglslang pulls in
# libSPIRV-Tools, and with RUNPATH that lookup skips $ORIGIN/lib and falls through
# to the system copy, so the package breaks on any machine that lacks it.
# --disable-new-dtags emits the old DT_RPATH, which the whole dependency chain
# inherits.
cmake --preset linux-release -DCMAKE_BUILD_RPATH='$ORIGIN/lib' \
      -DCMAKE_EXE_LINKER_FLAGS=-Wl,--disable-new-dtags >/dev/null
cmake --build --preset linux-release >/dev/null

rm -rf "$STAGE"
mkdir -p "$STAGE/lib" "$STAGE/assets"
cp "$BUILD/$EXE" "$STAGE/"
# the compiler folder without its work folder: no game code goes in the tarball, the first
# start builds it with the clang and ld.lld in that folder
cp -r "$BUILD/compiler" "$STAGE/"
rm -rf "$STAGE/compiler/work"

# every non-system shared object the binary resolves, by what it actually links
ldd "$BUILD/$EXE" | awk '/=> \// && $3 ~ /glslang|SPIRV/ {print $3}' |
    while read -r so; do cp -L "$so" "$STAGE/lib/"; done

cp README.md "$STAGE/"
cp tools/release/recomplauncher-linux.json "$STAGE/recomplauncher.json"
[ -f sdk/THIRD_PARTY.txt ] && cp sdk/THIRD_PARTY.txt "$STAGE/"
cat > "$STAGE/assets/PUT_YOUR_GAME_HERE.txt" <<'EOF'
Put your own legally acquired copy of The Sims: Bustin' Out (original Xbox, USA)
in this folder: either the extracted disc files (including default.xbe) or the
disc image itself as a .iso. The game ships no data of its own.
EOF

rm -f "$TARBALL"
tar --zstd -C "$STAGE/.." -cf "$TARBALL" linux --transform "s,^linux,$EXE-linux-x64,"
echo "wrote $TARBALL ($(du -h "$TARBALL" | cut -f1))"
echo "contents:"
tar --zstd -tf "$TARBALL" | sed 's/^/  /'

# compiler/xbe_recomp.exe tells this SDK's cross build from one of an older SDK, which has no compiler folder to pack
if [ -f "$WINEXE" ] && [ -f "out/build/windows-cross/compiler/xbe_recomp.exe" ]; then
    if command -v 7z >/dev/null; then
        package_windows
    else
        echo "7z not found: $EXE.zip is not packed (./release.sh windows packs it)"
    fi
fi
