#!/usr/bin/env bash
# Proof that the native Linux build exists and draws a loaded household of the owner's disc.
#
#   tools/check_linux.sh [build|household|all]     (default: all)
#
# build      ./build.sh exits 0, and the built SimsBustinOut is an x86-64 ELF executable that was
#            made from assets/default.xbe. It holds none of the game's translated code.
# household  The built game boots that XBE on an empty hard disk with its bridge on (XBE_BRIDGE).
#            tools/household_walk.py walks it into a loaded household up to its first message. The
#            frame that xbe-drive frame takes there must not be black (<evidence>/household.png).
#            A then closes the message and the household runs 1200 frames. A game that stops or
#            crashes ends the check at once. The late frames are printed and fail nothing: the
#            limits of household_walk.py were accepted for other computers.
# all        build and household.
#
# household needs uv and a desktop session. It writes the xbe-drive calls of the walk to
# <evidence>/household-walk.log and the game log to <evidence>/household.log.
#
# Evidence goes to $SIMSBO_EVIDENCE_DIR, or out/evidence when that is unset. Each mode prints
# PASS or FAIL lines and exits 0 only when every criterion of the mode passed.
set -uo pipefail
SELF="$(cd "$(dirname "$0")" && pwd)/$(basename "$0")"
cd "$(dirname "$0")/.."

MODE="${1:-all}"
BIN="out/build/linux-release/SimsBustinOut"
XBE="assets/default.xbe"
# The redump USA disc. docs/xbe-redump.md explains why this is not the upstream hash.
WANT_SHA1="${SIMSBO_XBE_SHA1:-cd46fd3bf40471823076ca795fec9b1feda4f984}"
EVIDENCE="${SIMSBO_EVIDENCE_DIR:-out/evidence}"

fail() { echo "FAIL: $*"; exit 1; }
pass() { echo "PASS: $*"; }

need_xbe() {
    [ "$(uname -s)" = "Linux" ] || fail "host is $(uname -s), this check is for Linux"
    [ -f "$XBE" ] || fail "$XBE is missing"
    local got
    got="$(sha1sum "$XBE" | cut -d' ' -f1)"
    [ "$got" = "$WANT_SHA1" ] || fail "$XBE has SHA-1 $got, expected $WANT_SHA1"
    pass "$XBE has SHA-1 $got"
}

# How many object files of the game's translated code the link of a build target takes.
linked_code() {
    ninja -C "$(dirname "$BIN")" -t commands -s "$1" | tr ' ' '\n' | grep -c '/x86_recomp[^/]*\.o$'
}

need_binary() {
    [ -f "$BIN" ] || fail "no built binary at $BIN: run tools/check_linux.sh build"
    [ -x "$BIN" ] || fail "$BIN is not executable"
    local kind
    kind="$(file -b "$BIN")"
    case "$kind" in
        ELF\ 64-bit*executable*x86-64*) pass "$BIN: ${kind%%, dynamically*}" ;;
        *) fail "$BIN is not an x86-64 ELF executable: $kind" ;;
    esac
    LC_ALL=C grep -a -q -F "$WANT_SHA1" "$BIN" || fail "$BIN was not built from the XBE with SHA-1 $WANT_SHA1"
    pass "$BIN was built from the XBE with SHA-1 $WANT_SHA1"
    # Every function of the game's translated code is named sub_<address>. The release link strips
    # the names, so the list of what was linked is tested too. The library beside the executable
    # has the code, which shows that the test finds it.
    local functions code
    functions="$({ nm "$BIN"; nm -D "$BIN"; } 2>/dev/null | grep -c -E ' (__imp__)?sub_[0-9A-Fa-f]{8}$')"
    [ "$functions" -eq 0 ] || fail "$BIN holds $functions sub_ symbols of the game's translated code"
    code="$(linked_code SimsBustinOut.so)"
    [ "$code" -gt 0 ] || fail "the build files name no game code in $BIN.so, so they prove nothing about $BIN"
    code="$(linked_code SimsBustinOut)"
    [ "$code" -eq 0 ] || fail "$BIN is linked with $code files of the game's translated code"
    pass "$BIN holds no sub_ symbols and is linked with none of the game's translated code"
}

check_build() {
    need_xbe
    mkdir -p out/check
    echo "--- ./build.sh (log: out/check/build.log) ---"
    ./build.sh > out/check/build.log 2>&1
    local rc=$?
    tail -n 12 out/check/build.log
    [ "$rc" -eq 0 ] || fail "./build.sh exited $rc"
    pass "./build.sh exited 0"
    need_binary
    pass "build"
}

check_household() {
    need_xbe
    need_binary
    command -v uv >/dev/null 2>&1 || fail "uv is not installed (tools/linux_drive.py runs through uv)"
    mkdir -p "$EVIDENCE"
    uv run --quiet --script tools/linux_drive.py household --bin "$BIN" --stage out/check/household --evidence "$EVIDENCE"
    local rc=$?
    [ "$rc" -eq 0 ] || fail "household (driver exited $rc)"
    pass "household"
}

case "$MODE" in
    build) check_build ;;
    household) check_household ;;
    all)
        rc=0
        for m in build household; do
            echo "=== tools/check_linux.sh $m ==="
            ( "$SELF" "$m" ) || rc=1
            echo
        done
        if [ "$rc" -eq 0 ]; then echo "ALL PASS"; else echo "SOME CHECKS FAILED"; fi
        exit "$rc"
        ;;
    *) echo "usage: tools/check_linux.sh [build|household|all]" >&2; exit 2 ;;
esac
