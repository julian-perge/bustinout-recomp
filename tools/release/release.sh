#!/usr/bin/env bash
# Builds, checks and publishes a release of this fork from a Mac. Nothing here runs on GitHub's
# machines: the build needs the owner's default.xbe, which never leaves this Mac.
#
#   tools/release/release.sh <tag> --windows-zip <path> [--no-publish] [--record]
#
# <tag>          v<major>.<minor>.<patch>-jp.<n>, e.g. v0.1.0-jp.1
# --windows-zip  the zip that release.bat made on the Windows PC. windows-cross cannot make it,
#                because the current SDK ships a compiler folder with Windows clang and lld-link.
# --no-publish   build and check only: no tag, no push, no GitHub release
# --record       write the expected file and library lists from these packages instead of
#                comparing against them. Review the diff of tools/release/*.txt before committing.
#
# Steps: tools/check_macos.sh all (builds and plays the macOS build), the Linux build and package
# in an amd64 container on the podman machine, the macOS package, the checks of all three packages,
# then the tag, a draft release with generated notes, and the publish. A failed check stops the
# script before any tag or release exists.
set -euo pipefail
cd "$(dirname "$0")/../.."

EXE="SimsBustinOut"
LINUX_PKG="$EXE-linux-x64.tar.zst"
MACOS_PKG="$EXE-macos-arm64.zip"
WIN_PKG="$EXE-win64.zip"
IMAGE="localhost/recomp-release-linux:2"
# The oldest glibc the Linux package must run on: Ubuntu 22.04, the base of Containerfile.linux.
GLIBC_FLOOR="2.35"
LISTS="tools/release"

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

if [ "$PUBLISH" = 1 ]; then
    [ "$RECORD" = 0 ] || fail "--record only runs with --no-publish"
    [ -z "$(git status --porcelain --untracked-files=no)" ] || fail "the work tree has changes"
    git fetch -q origin
    [ "$(git rev-parse HEAD)" = "$(git rev-parse origin/master)" ] || fail "HEAD is not origin/master"
    if git rev-parse -q --verify "refs/tags/$TAG" >/dev/null; then fail "tag $TAG already exists"; fi
fi

echo "== macOS build and play check"
tools/check_macos.sh all

echo "== Linux build and package (amd64 container, emulated)"
podman image exists "$IMAGE" ||
    podman build --platform linux/amd64 -t "$IMAGE" -f "$LISTS/Containerfile.linux" "$LISTS"
podman run --rm --platform linux/amd64 -v "$PWD:$PWD" -v "$ASSETS_REAL:$ASSETS_REAL:ro" -w "$PWD" \
    "$IMAGE" bash -c 'cmake --preset linux-release --fresh >/dev/null && cmake --build --preset linux-release >/dev/null && ./release.sh'

echo "== macOS package"
STAGE="out/package/macos/$EXE-macos-arm64"
rm -rf "$(dirname "$STAGE")"
mkdir -p "$STAGE/assets"
cp "out/build/macos-release/$EXE" README.md sdk/THIRD_PARTY.txt "$STAGE/"
cat > "$STAGE/assets/PUT_YOUR_GAME_HERE.txt" <<'EOF'
Put your own copy of the game (original Xbox, USA) in this folder: either the extracted disc
files (including default.xbe) or the disc image itself as a .iso. Nothing from the game ships here.
EOF
cat > "$STAGE/READ_ME_FIRST.txt" <<'EOF'
Needs an Apple Silicon Mac and these Homebrew packages:

    brew install vulkan-loader molten-vk glslang

The build is not signed. After unpacking, clear the download flag once:

    xattr -dr com.apple.quarantine <this folder>

Put your own copy of the game in assets/ - see assets/PUT_YOUR_GAME_HERE.txt.
EOF
rm -f "$MACOS_PKG"
ditto -c -k --norsrc --noextattr --keepParent "$STAGE" "$MACOS_PKG"

echo "== package checks"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

# Each package's file list is compared with the committed list, and every package is also searched
# for game files, so --record cannot accept a package that carries the XBE or generated code.
check_list() {
    local name="$1" listing="$2"
    if grep -E -i '\.(xbe|iso)$|(^|/)generated/|x86_recomp|(^|/)work/' "$listing"; then
        fail "$name holds game files or generated code (lines above)"
    fi
    pass "$name holds no game files and no generated code"
    if [ "$RECORD" = 1 ]; then
        cp "$listing" "$LISTS/$name-files.txt"
        echo "recorded $LISTS/$name-files.txt"
    else
        [ -f "$LISTS/$name-files.txt" ] || fail "no $LISTS/$name-files.txt yet: run with --no-publish --record, review it and commit it"
        diff -u "$LISTS/$name-files.txt" "$listing" || fail "$name file list differs from $LISTS/$name-files.txt"
        pass "$name file list matches $LISTS/$name-files.txt"
    fi
}

# The libraries a binary loads, as llvm-objdump prints them for ELF (NEEDED) and PE (DLL Name).
check_libs() {
    local name="$1" bin="$2" want="$3"
    objdump -p "$bin" | sed -n -E 's/^ *NEEDED +//p; s/^ *DLL Name: +//p' | sort -u > "$WORK/$name-libs.txt"
    [ -s "$WORK/$name-libs.txt" ] || fail "$name: no libraries found in $bin"
    if [ "$RECORD" = 1 ]; then
        cp "$WORK/$name-libs.txt" "$LISTS/$want"
        echo "recorded $LISTS/$want"
    else
        [ -f "$LISTS/$want" ] || fail "no $LISTS/$want yet: run with --no-publish --record, review it and commit it"
        diff -u "$LISTS/$want" "$WORK/$name-libs.txt" || fail "$name libraries differ from $LISTS/$want"
        pass "$name libraries match $LISTS/$want"
    fi
}

check_binary() {
    local name="$1" bin="$2" kind="$3"
    file -b "$bin" | grep -q -E "$kind" || fail "$name: $bin is $(file -b "$bin"), not $kind"
    pass "$name: $(file -b "$bin")"
    LC_ALL=C grep -a -q -F "$XBE_SHA1" "$bin" || fail "$name: $bin was not built from the XBE with SHA-1 $XBE_SHA1"
    pass "$name: built from the XBE with SHA-1 $XBE_SHA1"
}

# Every ELF file in the unpacked Linux package asks for no glibc newer than GLIBC_FLOOR and for no
# libstdc++ at all, since the image links it statically. ldd -r in a plain image of the floor distro
# then shows that the system loader resolves every symbol.
check_glibc() {
    local dir="$1" f newest
    while IFS= read -r f; do
        file -b "$f" | grep -q '^ELF' || continue
        newest="$(objdump -T "$f" | grep -oE 'GLIBC_[0-9.]+' | sed 's/GLIBC_//' | sort -V | tail -n 1)"
        if [ -n "$newest" ] && [ "$(printf '%s\n%s\n' "$GLIBC_FLOOR" "$newest" | sort -V | tail -n 1)" != "$GLIBC_FLOOR" ]; then
            fail "linux: $f needs GLIBC_$newest, newer than the floor $GLIBC_FLOOR"
        fi
        if objdump -T "$f" | grep -q -E 'GLIBCXX_|CXXABI_'; then
            fail "linux: $f links libstdc++ dynamically"
        fi
    done < <(find "$dir" -type f)
    pass "linux: no file needs a glibc newer than $GLIBC_FLOOR or a shared libstdc++"
    local out
    out="$(podman run --rm --platform linux/amd64 -v "$dir:/pkg:ro" docker.io/library/ubuntu:22.04 ldd -r "/pkg/$EXE" 2>&1)"
    if echo "$out" | grep -q -E 'not found|undefined symbol'; then
        echo "$out"
        fail "linux: ldd -r on Ubuntu 22.04 found missing libraries or symbols (above)"
    fi
    pass "linux: ldd -r on Ubuntu 22.04 resolves every library and symbol"
}

tar --zstd -tf "$LINUX_PKG" | sort > "$WORK/linux.txt"
check_list linux "$WORK/linux.txt"
tar --zstd -xf "$LINUX_PKG" -C "$WORK"
check_binary linux "$WORK/$EXE-linux-x64/$EXE" 'ELF 64-bit LSB .*x86-64'
check_libs linux "$WORK/$EXE-linux-x64/$EXE" linux-needed.txt
check_glibc "$WORK/$EXE-linux-x64"

zipinfo -1 "$MACOS_PKG" | sort > "$WORK/macos.txt"
check_list macos "$WORK/macos.txt"
check_binary macos "$STAGE/$EXE" 'Mach-O 64-bit executable arm64'

zipinfo -1 "$WINZIP" | sort > "$WORK/windows.txt"
check_list windows "$WORK/windows.txt"
WIN_EXE="$(grep -E "(^|/)$EXE\.exe$" "$WORK/windows.txt" | head -n 1)"
[ -n "$WIN_EXE" ] || fail "windows: no $EXE.exe in $WINZIP"
unzip -q -o "$WINZIP" "$WIN_EXE" -d "$WORK/win"
check_binary windows "$WORK/win/$WIN_EXE" 'PE32\+ executable .*x86-64'
check_libs windows "$WORK/win/$WIN_EXE" windows-imports.txt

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
