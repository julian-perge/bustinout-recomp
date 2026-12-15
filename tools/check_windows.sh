#!/usr/bin/env bash
# Proof that the native Windows build runs the owner's disc into a loaded household, and the
# frame times the game has there. Run it from MSYS2 or Git Bash after build.bat.
#
#   tools/check_windows.sh [build|household|display|launcher|perf|ab|all]     (default: all)
#
# build      out/build/release/SimsBustinOut.exe exists, was made from assets/default.xbe and
#            has its game code DLL beside it. The check does not build: run build.bat first.
# household  household [vulkan|d3d12|d3d11]. The built game boots that XBE in the named renderer
#            (without a name: vulkan, then d3d12) on an empty hard disk, and is walked from the
#            title into a loaded household through its bridge (XBE_BRIDGE): tools/household_walk.py
#            uses only xbe-drive press and wait on the states of tools/states.toml
#            ($SIMSBO_STATES names another file), then waits for the first message of the
#            household. The frame that xbe-drive frame takes there must not be black. It is
#            written to <evidence>/household-<renderer>.png, and each xbe-drive call and reply to
#            <evidence>/household-walk-<renderer>.log. One walk per run; a FAIL line names the
#            state that did not match. The walk saves the family, and that save stays in
#            out/check/household-<renderer>.
# display    The game starts in a 1280x720 window with aspect_ratio "auto" and hdr "on". In Vulkan
#            the intro movie and the loaded household must fill the window, and the aspect ratio,
#            ultrawide, resolution and display mode rows of the F1 panel are changed through
#            SIMSBO_PANEL. After each change the picture the game presents (XBE_CAPTURE_PRESENT)
#            must have the place and size that the settings give it. What the Ultrawide row says
#            decides what a shape wider than 16:9 must show. Then in Direct3D 12, on a display that
#            Windows runs in HDR when one is connected, the HDR rows are changed: the swap chain
#            line of the log and the status line of the HDR row must follow each change, and a
#            picture of the window must show the panel. On an HDR display the white level in that
#            log line must follow Paper white and Peak brightness. Save must write the rows to
#            settings.toml. The pictures go to <evidence>/display.
# launcher   The game starts as a fresh unzip does, with no settings.toml, and opens its launcher.
#            A script (--launcher-script) works it: the disc is taken away and chosen again, each
#            preset must set its values, the game's own settings must be on the Controls page, four
#            settings are changed, and PLAY comes from the virtual pad. The home page must change
#            when the disc is taken away, because the skin takes its art and its colours from the
#            disc, and launcher/ in the repository must hold style sheets, fonts and licence texts only. After
#            PLAY the settings.toml must hold what the launcher showed, and the game is walked into
#            a loaded household. The pictures go to <evidence>/launcher-*.png.
# perf       perf <renderer> <label> [options]. The game starts on a copy of the save that
#            "household vulkan" left, loads its family and waits for the first message of the
#            household.
#            The game waits behind that message, so every run draws the same scene. Two runs
#            do not draw the same frames: the Sims stand as they were when the message opened.
#            The check reads the lines the game logs once a second with XBE_PERF and writes
#            their median, lowest and highest value to <evidence>/perf-<label>.json.
#            Options: --seconds N (default 30), --uncapped (no frame cap and no vsync),
#            --draws N (fail when the scene does not have about N draws per frame, 2078 here),
#            --env NAME=VALUE (a switch for the game, can be given more than once).
#            $SIMSBO_SAVE_DIR names another stage folder with a save.
# ab         ab <renderer> <label> [options]. The same start as perf. Then the code from before
#            the two speed-ups of XboxXBERecomp#28 and the code with them run in turns in that
#            one game, so both draw the same frames. The medians of both go to
#            <evidence>/ab-<label>.json, with the first and the last captured frame as pictures.
#            The game captures a frame before the measurement and after each turn.
#            Options: --still (fail when a frame captured after a turn is not the frame from
#            before the measurement), --draws N (the reference draw count, 2078 here: a run on
#            another frame is kept, and its medians are also given scaled to N draws. More than
#            20 percent away from N fails), --uncapped (no frame cap and no
#            vsync, prints frames per second), --seconds N (the length of a turn, default 15),
#            --windows N (turns for each code, default 2), --switch no_state_dirty or --switch
#            no_draw_reuse (only that speed-up changes. The default is both in vulkan and
#            no_state_dirty in d3d12, which reused the state of the draw before already).
# all        build, then household in vulkan and in d3d12, then display, then launcher.
#
# Every mode that reaches a household walks there as household does, through the bridge and up
# to the first message, and writes the xbe-drive calls of the walk to <evidence>/<name>-walk.log
# (display: <evidence>/display/<renderer>-walk.log). perf, ab and the Direct3D 12 part of display
# load a family that a walk saved; the other walks make one. No walk presses a button for a set
# time.
#
# Each run mutes the sound (XBE_MUTE). Evidence goes to $SIMSBO_EVIDENCE_DIR, or out/evidence
# when that is unset. Each mode prints PASS or FAIL lines and exits 0 only when every
# criterion of the mode passed.
set -uo pipefail
SELF="$(cd "$(dirname "$0")" && pwd)/$(basename "$0")"
cd "$(dirname "$0")/.."

MODE="${1:-all}"
BIN="out/build/release/SimsBustinOut.exe"
XBE="assets/default.xbe"
# The redump USA disc. docs/xbe-redump.md explains why this is not the upstream hash.
WANT_SHA1="${SIMSBO_XBE_SHA1:-cd46fd3bf40471823076ca795fec9b1feda4f984}"
EVIDENCE="${SIMSBO_EVIDENCE_DIR:-out/evidence}"
SAVE="${SIMSBO_SAVE_DIR:-out/check/household-vulkan}"

fail() { echo "FAIL: $*"; exit 1; }
pass() { echo "PASS: $*"; }

need_xbe() {
    [ -f "$XBE" ] || fail "$XBE is missing"
    local got
    got="$(sha1sum "$XBE" | cut -d' ' -f1)"
    [ "$got" = "$WANT_SHA1" ] || fail "$XBE has SHA-1 $got, expected $WANT_SHA1"
    pass "$XBE has SHA-1 $got"
}

need_binary() {
    [ -f "$BIN" ] || fail "no built game at $BIN: run build.bat"
    LC_ALL=C grep -a -q -F "$WANT_SHA1" "$BIN" || fail "$BIN was not built from the XBE with SHA-1 $WANT_SHA1"
    pass "$BIN was built from the XBE with SHA-1 $WANT_SHA1"
    [ -f "${BIN%.exe}.dll" ] || fail "no game code at ${BIN%.exe}.dll: run build.bat"
    pass "${BIN%.exe}.dll is there"
}

check_build() {
    need_xbe
    need_binary
}

drive() {
    command -v uv >/dev/null || fail "uv is not on PATH"
    uv run --quiet tools/windows_drive.py "$@"
}

check_household() {
    local renderer="$1"
    need_xbe
    need_binary
    drive household --bin "$BIN" --stage "out/check/household-$renderer" --evidence "$EVIDENCE" --renderer "$renderer"
}

check_display() {
    need_xbe
    need_binary
    drive display --bin "$BIN" --stage out/check/display --evidence "$EVIDENCE" "$@"
}

check_launcher() {
    need_xbe
    need_binary
    drive launcher --bin "$BIN" --stage out/check/launcher --evidence "$EVIDENCE" "$@"
}

check_perf() {
    [ "$#" -ge 2 ] || { echo "usage: tools/check_windows.sh perf <renderer> <label> [options]" >&2; exit 2; }
    local renderer="$1" label="$2"
    shift 2
    need_xbe
    need_binary
    drive perf --bin "$BIN" --stage out/check/perf --evidence "$EVIDENCE" --renderer "$renderer" \
        --save "$SAVE" --label "$label" "$@"
}

check_ab() {
    [ "$#" -ge 2 ] || { echo "usage: tools/check_windows.sh ab <renderer> <label> [options]" >&2; exit 2; }
    local renderer="$1" label="$2"
    shift 2
    need_xbe
    need_binary
    drive ab --bin "$BIN" --stage out/check/perf --evidence "$EVIDENCE" --renderer "$renderer" \
        --save "$SAVE" --label "$label" "$@"
}

case "$MODE" in
    build) check_build ;;
    household)
        if [ "$#" -ge 2 ]; then
            check_household "$2"
        else
            rc=0
            for r in vulkan d3d12; do ( check_household "$r" ) || rc=1; done
            exit "$rc"
        fi
        ;;
    display) shift; check_display "$@" ;;
    launcher) shift; check_launcher "$@" ;;
    perf) shift; check_perf "$@" ;;
    ab) shift; check_ab "$@" ;;
    all)
        rc=0
        for m in build "household vulkan" "household d3d12" display launcher; do
            echo "=== tools/check_windows.sh $m ==="
            # shellcheck disable=SC2086
            ( "$SELF" $m ) || rc=1
            echo
        done
        if [ "$rc" -eq 0 ]; then echo "ALL PASS"; else echo "SOME CHECKS FAILED"; fi
        exit "$rc"
        ;;
    *) echo "usage: tools/check_windows.sh [build|household|display|launcher|perf|ab|all]" >&2; exit 2 ;;
esac
