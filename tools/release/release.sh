#!/usr/bin/env bash
# Builds, checks and publishes a release of this fork from a Mac. Nothing here runs on GitHub's
# machines: the build needs the owner's default.xbe, which never leaves this Mac. No package
# carries translated game code, because each executable builds that code from the player's own
# disc at first start. The checks below prove it for every package.
#
#   tools/release/release.sh <tag> --windows-zip <path> [--no-publish] [--record]
#
# <tag>          v<major>.<minor>.<patch>-jp.<n>, e.g. v0.1.0-jp.1
# --windows-zip  the zip that release.bat makes on a Windows PC, and "./release.sh windows"
#                makes on Linux after a build of the windows-cross preset
# --no-publish   build and check only: no tag, no push, no GitHub release
# --record       write the expected file and library lists from these packages instead of
#                comparing against them. Review the diff of tools/release/*.txt before committing.
#
# Steps: tools/check_macos.sh all (builds the macOS build, plays it and runs its first start),
# the macOS package, the Linux build and package in an amd64 container on the podman machine,
# the checks of all three packages, then the tag, a draft release with generated notes, and the
# publish. A failed check stops the script before any tag or release exists.
set -euo pipefail
cd "$(dirname "$0")/../.."

EXE="SimsBustinOut"
LINUX_PKG="$EXE-linux-x64.tar.zst"
MACOS_PKG="$EXE-macos-arm64.zip"
WIN_PKG="SimsBustinOut-win64.zip"
IMAGE="localhost/recomp-release-linux:1"
LISTS="tools/release"
# An executable without the game's translated code is 8 to 11 MB. The code adds about 12 MB.
MAX_EXE_BYTES=16000000
# CMAKE_OSX_DEPLOYMENT_TARGET in CMakeLists.txt
WANT_MINOS="12.0"

fail() { echo "FAIL: $*" >&2; exit 1; }
pass() { echo "PASS: $*"; }

TAG="${1:-}"
[ -n "$TAG" ] || fail "usage: $0 <tag> --windows-zip <path> [--no-publish] [--record]"
shift
WINZIP=""
PUBLISH=1
RECORD=0
while [ $# -gt 0 ]; do
    case "$1" in
        --windows-zip) WINZIP="${2:-}"; shift 2 ;;
        --no-publish) PUBLISH=0; shift ;;
        --record) RECORD=1; shift ;;
        *) fail "unknown argument $1" ;;
    esac
done
[[ "$TAG" =~ ^v[0-9]+\.[0-9]+\.[0-9]+-jp\.[0-9]+$ ]] || fail "tag $TAG is not v<x>.<y>.<z>-jp.<n>"
[ -f "$WINZIP" ] || fail "--windows-zip $WINZIP is not a file"
[ -f assets/default.xbe ] || fail "assets/default.xbe is missing"
XBE_SHA1="$(shasum -a 1 assets/default.xbe | cut -d' ' -f1)"
ASSETS_REAL="$(cd assets && pwd -P)"
SDK_REAL="$(cd sdk && pwd -P)"

if [ "$PUBLISH" = 1 ]; then
    [ "$RECORD" = 0 ] || fail "--record only runs with --no-publish"
    [ -z "$(git status --porcelain --untracked-files=no)" ] || fail "the work tree has changes"
    git fetch -q origin
    [ "$(git rev-parse HEAD)" = "$(git rev-parse origin/master)" ] || fail "HEAD is not origin/master"
    if git rev-parse -q --verify "refs/tags/$TAG" >/dev/null; then fail "tag $TAG already exists"; fi
fi

echo "== macOS build, play check and first-start check"
tools/check_macos.sh all

echo "== macOS package"
./release.sh macos

echo "== Linux build and package (amd64 container, emulated)"
podman image exists "$IMAGE" ||
    podman build --platform linux/amd64 -t "$IMAGE" -f "$LISTS/Containerfile.linux" "$LISTS"
# The game files and the SDK are mounted too when assets or sdk is a link to a folder outside this one.
mkdir -p out
podman run --rm --platform linux/amd64 -v "$PWD:$PWD" -v "$ASSETS_REAL:$ASSETS_REAL:ro" -v "$SDK_REAL:$SDK_REAL:ro" \
    -w "$PWD" "$IMAGE" \
    bash -c 'cmake --preset linux-release && cmake --build --preset linux-release && ./release.sh' \
    > out/release-linux.log 2>&1 || { tail -n 40 out/release-linux.log; fail "the Linux build failed, see out/release-linux.log"; }
tail -n 3 out/release-linux.log

echo "== package checks"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

# Compares a generated list with the committed one, or writes it with --record.
compare() {
    local what="$1" got="$2" want="$LISTS/$3"
    if [ "$RECORD" = 1 ]; then
        cp "$got" "$want"
        echo "recorded $want"
        return
    fi
    [ -f "$want" ] || fail "no $want yet: run with --no-publish --record, review it and commit it"
    # Both sides in byte order: sort follows the locale, so the committed list has the order
    # of the machine that recorded it.
    diff -u <(LC_ALL=C sort "$want") <(LC_ALL=C sort "$got") || fail "$what differs from $want"
    pass "$what matches $want"
}

# The game's files, its translated code and the library built from that code never go in a
# release, whatever the lists say.
check_list() {
    local name="$1" listing="$2"
    if grep -E -i "\.(xbe|iso)$|(^|/)generated/|x86_recomp|(^|/)work/|(^|/)$EXE\.(dll|so|dylib)$" "$listing"; then
        fail "$name: the package holds game files or game code (lines above)"
    fi
    pass "$name: the package holds no game files and no game code"
    compare "$name file list" "$listing" "$name-files.txt"
}

check_binary() {
    local name="$1" bin="$2" kind="$3"
    file -b "$bin" | grep -q -E "$kind" || fail "$name: $bin is $(file -b "$bin"), not $kind"
    pass "$name: $(file -b "$bin")"
    LC_ALL=C grep -a -q -F "$XBE_SHA1" "$bin" || fail "$name: $bin was not made for the XBE with SHA-1 $XBE_SHA1"
    pass "$name: made for the XBE with SHA-1 $XBE_SHA1"
}

# Every function of the game's translated code is named sub_<address>, with or without the
# __imp__ prefix. An executable that held the code would show the names in its symbol table,
# and a stripped one would still show the size of the code. The Windows exe is not checked
# this way: it exports its own replacements of game functions by those names for the DLL.
check_no_code() {
    local name="$1" bin="$2" functions size
    functions="$( { nm "$bin" 2>/dev/null; nm -D "$bin" 2>/dev/null; } | grep -c -E ' _?(__imp__)?sub_[0-9A-Fa-f]{8}$' || true)"
    [ "$functions" -eq 0 ] || fail "$name: $bin holds $functions sub_ symbols of the game's translated code"
    size="$(wc -c < "$bin" | tr -d ' ')"
    [ "$size" -lt "$MAX_EXE_BYTES" ] || fail "$name: $bin is $size bytes, too large for an executable without the game's code"
    pass "$name: the executable holds no sub_ symbols and is $size bytes"
}

# On macOS objdump is llvm-objdump, which reads ELF and PE files. Elsewhere llvm-objdump can be
# off PATH, in /usr/lib/llvm-<version>/bin, where Ubuntu installs it.
OBJDUMP="$(command -v llvm-objdump || true)"
[ -n "$OBJDUMP" ] || OBJDUMP="$(ls /usr/lib/llvm-*/bin/llvm-objdump 2>/dev/null | sort -V | tail -n 1 || true)"
[ -n "$OBJDUMP" ] || OBJDUMP="$(command -v objdump || true)"
[ -n "$OBJDUMP" ] || fail "no llvm-objdump and no objdump to read the libraries of the executables"

zipinfo -1 "$MACOS_PKG" | sort > "$WORK/macos.txt"
check_list macos "$WORK/macos.txt"
unzip -q -o "$MACOS_PKG" "$EXE-macos-arm64/$EXE" -d "$WORK"
MAC_BIN="$WORK/$EXE-macos-arm64/$EXE"
check_binary macos "$MAC_BIN" 'Mach-O 64-bit executable arm64'
check_no_code macos "$MAC_BIN"
if otool -L "$MAC_BIN" | grep -E '/opt/homebrew|/usr/local'; then
    fail "macos: the executable loads a library from Homebrew (lines above)"
fi
pass "macos: the executable loads only libraries of macOS"
MINOS="$(otool -l "$MAC_BIN" | awk '/LC_BUILD_VERSION/{found=1} found && /minos/{print $2; exit}')"
[ "$MINOS" = "$WANT_MINOS" ] || fail "macos: the executable is built for macOS $MINOS, expected $WANT_MINOS"
pass "macos: the executable is built for macOS $MINOS and later"

tar --zstd -tf "$LINUX_PKG" | sort > "$WORK/linux.txt"
check_list linux "$WORK/linux.txt"
tar --zstd -xf "$LINUX_PKG" -C "$WORK" "$EXE-linux-x64/$EXE"
LINUX_BIN="$WORK/$EXE-linux-x64/$EXE"
check_binary linux "$LINUX_BIN" 'ELF 64-bit LSB .*x86-64'
check_no_code linux "$LINUX_BIN"
"$OBJDUMP" -p "$LINUX_BIN" | sed -n -E 's/^ *NEEDED +//p' | sort -u > "$WORK/linux-needed.txt"
compare "linux libraries" "$WORK/linux-needed.txt" linux-needed.txt

zipinfo -1 "$WINZIP" | sort > "$WORK/windows.txt"
check_list windows "$WORK/windows.txt"
WIN_EXE="$(grep -E "(^|/)$EXE\.exe$" "$WORK/windows.txt" | head -n 1)"
[ -n "$WIN_EXE" ] || fail "windows: no $EXE.exe in $WINZIP"
unzip -q -o "$WINZIP" "$WIN_EXE" -d "$WORK/win"
check_binary windows "$WORK/win/$WIN_EXE" 'PE32\+ executable .*x86-64'
"$OBJDUMP" -p "$WORK/win/$WIN_EXE" | sed -n -E 's/^ *DLL Name: +//p' | sort -u > "$WORK/windows-imports.txt"
compare "windows DLL imports" "$WORK/windows-imports.txt" windows-imports.txt

if [ "$PUBLISH" = 0 ]; then
    echo "all checks passed; --no-publish, so no tag and no release"
    exit 0
fi

echo "== publish $TAG"
REPO="$(git remote get-url origin | sed -E 's#^(git@github.com:|https://github.com/)##; s#\.git$##')"
cp "$WINZIP" "$WORK/$WIN_PKG"
git tag -a "$TAG" -m "$TAG"
git push -q origin "$TAG"
gh release create "$TAG" --repo "$REPO" --draft --verify-tag --generate-notes --title "$TAG" \
    "$MACOS_PKG" "$LINUX_PKG" "$WORK/$WIN_PKG"
gh release edit "$TAG" --repo "$REPO" --draft=false --latest
echo "published https://github.com/$REPO/releases/tag/$TAG"
