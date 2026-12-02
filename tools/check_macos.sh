#!/usr/bin/env bash
# Proof that the native macOS build exists, runs the owner's disc and reads a gamepad.
#
#   tools/check_macos.sh [build|household|pad|all]     (default: all)
#
# build      ./build.sh with no argument exits 0, and the built SimsBustinOut is a Mach-O
#            executable that was made from assets/default.xbe.
# household  The built game boots that XBE, is walked from the title into a loaded household
#            with scripted pad pulses (SIMSBO_STEP), and the frame it presents there is not
#            black. The frame is written to <evidence>/household.png.
# pad        A virtual SDL gamepad (XBE_VIRTUAL_PAD) is attached inside the game. Each button,
#            stick and trigger must arrive in the XINPUT state the game reads (XBE_PAD_TRACE),
#            and START from that pad alone must take the game from the title to the main menu.
#
# Evidence goes to $SIMSBO_EVIDENCE_DIR, or out/evidence when that is unset. Each mode prints
# PASS or FAIL lines and exits 0 only when every criterion of the mode passed.
set -uo pipefail
SELF="$(cd "$(dirname "$0")" && pwd)/$(basename "$0")"
cd "$(dirname "$0")/.."

MODE="${1:-all}"
PRESET="macos-release"
BIN="out/build/${PRESET}/SimsBustinOut"
XBE="assets/default.xbe"
# The redump USA disc. docs/xbe-redump.md explains why this is not the upstream hash.
WANT_SHA1="${SIMSBO_XBE_SHA1:-cd46fd3bf40471823076ca795fec9b1feda4f984}"
EVIDENCE="${SIMSBO_EVIDENCE_DIR:-out/evidence}"

fail() { echo "FAIL: $*"; exit 1; }
pass() { echo "PASS: $*"; }

need_macos() {
    [ "$(uname -s)" = "Darwin" ] || fail "host is $(uname -s), this check is for macOS"
}

need_xbe() {
    [ -f "$XBE" ] || fail "$XBE is missing"
    local got
    got="$(shasum -a 1 "$XBE" | cut -d' ' -f1)"
    [ "$got" = "$WANT_SHA1" ] || fail "$XBE has SHA-1 $got, expected $WANT_SHA1"
    pass "$XBE has SHA-1 $got"
}

# The binary exists, is Mach-O, and carries the SHA-1 of the XBE it was recompiled from.
need_binary() {
    [ -f "$BIN" ] || fail "no built binary at $BIN"
    local kind
    kind="$(file -b "$BIN")"
    case "$kind" in
        *Mach-O*executable*) pass "$BIN: $kind" ;;
        *) fail "$BIN is not a Mach-O executable: $kind" ;;
    esac
    [ -x "$BIN" ] || fail "$BIN is not executable"
    LC_ALL=C grep -a -q -F "$WANT_SHA1" "$BIN" || fail "$BIN was not built from the XBE with SHA-1 $WANT_SHA1"
    pass "$BIN was built from the XBE with SHA-1 $WANT_SHA1"
}

check_build() {
    need_macos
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

run_driver() {
    local mode="$1"
    need_macos
    need_xbe
    need_binary
    command -v uv >/dev/null 2>&1 || fail "uv is not installed (tools/macos_drive.py runs through uv)"
    mkdir -p "$EVIDENCE"
    uv run --quiet --script tools/macos_drive.py "$mode" --bin "$BIN" --stage "out/check/$mode" --evidence "$EVIDENCE"
    local rc=$?
    [ "$rc" -eq 0 ] || fail "$mode (driver exited $rc)"
    pass "$mode"
}

case "$MODE" in
    build) check_build ;;
    household) run_driver household ;;
    pad) run_driver pad ;;
    all)
        rc=0
        for m in build household pad; do
            echo "=== tools/check_macos.sh $m ==="
            ( "$SELF" "$m" ) || rc=1
            echo
        done
        if [ "$rc" -eq 0 ]; then echo "ALL PASS"; else echo "SOME CHECKS FAILED"; fi
        exit "$rc"
        ;;
    *) echo "usage: tools/check_macos.sh [build|household|pad|all]" >&2; exit 2 ;;
esac
