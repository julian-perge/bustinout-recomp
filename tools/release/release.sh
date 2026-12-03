#!/usr/bin/env bash
# Checks and publishes a release of this fork. The release holds only the Windows zip, which
# release.bat makes on a Windows PC and "./release.sh windows" makes on Linux after a build of
# the windows-cross preset. It carries no translated game code, because the exe builds that
# code from the player's own disc at first start. The macOS and Linux builds link the
# translated code into the executable, so they are not released until the first-start build
# works there too (TGP482/XboxXBERecomp#39).
#
#   tools/release/release.sh <tag> --windows-zip <path> [--no-publish] [--record]
#
# <tag>          v<major>.<minor>.<patch>-jp.<n>, e.g. v0.1.0-jp.1
# --no-publish   check only: no tag, no push, no GitHub release
# --record       write the expected file and import lists from this zip instead of comparing
#                against them. Review the diff of tools/release/*.txt before committing.
set -euo pipefail
cd "$(dirname "$0")/../.."

EXE="SimsBustinOut"
WIN_PKG="SimsBustinOut-win64.zip"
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

if [ "$PUBLISH" = 1 ]; then
    [ "$RECORD" = 0 ] || fail "--record only runs with --no-publish"
    [ -z "$(git status --porcelain --untracked-files=no)" ] || fail "the work tree has changes"
    git fetch -q origin
    [ "$(git rev-parse HEAD)" = "$(git rev-parse origin/master)" ] || fail "HEAD is not origin/master"
    if git rev-parse -q --verify "refs/tags/$TAG" >/dev/null; then fail "tag $TAG already exists"; fi
fi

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

zipinfo -1 "$WINZIP" | sort > "$WORK/files.txt"
# The game's files and its translated code never go in a release, whatever the lists say.
if grep -E -i '\.(xbe|iso)$|(^|/)generated/|x86_recomp|(^|/)work/' "$WORK/files.txt"; then
    fail "the zip holds game files or generated code (lines above)"
fi
pass "the zip holds no game files and no generated code"
compare "file list" "$WORK/files.txt" windows-files.txt

WIN_EXE="$(grep -E "(^|/)$EXE\.exe$" "$WORK/files.txt" | head -n 1)"
[ -n "$WIN_EXE" ] || fail "no $EXE.exe in $WINZIP"
unzip -q -o "$WINZIP" "$WIN_EXE" -d "$WORK/win"
BIN="$WORK/win/$WIN_EXE"
file -b "$BIN" | grep -q -E 'PE32\+ executable .*x86-64' || fail "$WIN_EXE is $(file -b "$BIN"), not PE32+ x86-64"
pass "$WIN_EXE: $(file -b "$BIN")"
LC_ALL=C grep -a -q -F "$XBE_SHA1" "$BIN" || fail "$WIN_EXE was not made for the XBE with SHA-1 $XBE_SHA1"
pass "$WIN_EXE was made for the XBE with SHA-1 $XBE_SHA1"
# llvm-objdump first, from PATH or from /usr/lib/llvm-<version>/bin, where Ubuntu installs it
# off PATH: GNU objdump reads a PE file only when it was built for that format, and Ubuntu's
# was not. On macOS objdump is llvm-objdump.
OBJDUMP="$(command -v llvm-objdump || true)"
[ -n "$OBJDUMP" ] || OBJDUMP="$(ls /usr/lib/llvm-*/bin/llvm-objdump 2>/dev/null | sort -V | tail -n 1 || true)"
[ -n "$OBJDUMP" ] || OBJDUMP="$(command -v objdump || true)"
[ -n "$OBJDUMP" ] || fail "no llvm-objdump and no objdump to read the DLL imports of $WIN_EXE"
"$OBJDUMP" -p "$BIN" | sed -n -E 's/^ *DLL Name: +//p' | sort -u > "$WORK/imports.txt"
compare "DLL imports" "$WORK/imports.txt" windows-imports.txt

if [ "$PUBLISH" = 0 ]; then
    echo "all checks passed; --no-publish, so no tag and no release"
    exit 0
fi

echo "== publish $TAG"
REPO="$(git remote get-url origin | sed -E 's#^(git@github.com:|https://github.com/)##; s#\.git$##')"
cp "$WINZIP" "$WORK/$WIN_PKG"
git tag -a "$TAG" -m "$TAG"
git push -q origin "$TAG"
gh release create "$TAG" --repo "$REPO" --draft --verify-tag --generate-notes --title "$TAG" "$WORK/$WIN_PKG"
gh release edit "$TAG" --repo "$REPO" --draft=false --latest
echo "published https://github.com/$REPO/releases/tag/$TAG"
