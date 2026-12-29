#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.15"
# dependencies = ["numpy", "pillow"]
# ///
"""Drive the native Linux build for tools/check_linux.sh and judge what it shows.

  linux_drive.py household --bin BIN --stage DIR --evidence DIR

household starts the game once on an empty hard disk and walks a new game to the first message of
its household through the bridge (XBE_BRIDGE). The frame there must not be black. Then A closes the
message and the household runs 1200 frames. The late frames are counted and not judged: the limits
of household_walk.py were accepted for other computers. Then the settings panel opens for a picture,
the mouse cursor must show only while the panel is open, the log must name the icon of the disc, and
the panel command quit must end the game. The start of the game, the walk, the picture test and the
checks of the cursor, the icon and the exit are those of macos_drive.py.
"""

import argparse
import contextlib
import shutil
import subprocess
import sys
from pathlib import Path

import household_walk
from macos_drive import (
    Game,
    Panel,
    cursor_and_quit,
    exit_on_signals,
    fresh_present,
    save_png,
    say,
    speed,
    walk_household,
    why_stopped,
)


def show_late_frames(
    lines: list[str], marks: list[tuple[household_walk.Step, int]], walk_log: Path
) -> None:
    play_from = household_walk.play_begins(walk_log.read_text(encoding="utf-8"))
    if play_from is None:
        say(f"late frames: not counted, {walk_log} does not say when play began")
        return
    say("late frames, for information (this check has no limit for them):")
    household_walk.print_late_frame_counts(
        household_walk.late_frames(lines, marks, len(lines), play_from, None)
    )


def panel_picture(game: Game, panel: Panel, png: Path) -> bool:
    game.pause_captures(False)
    shot = fresh_present(game) if panel.send("open") else None
    game.pause_captures(True)
    if shot is None:
        say("FAIL: no capture of the window with the settings panel")
        return False
    save_png(shot, png)
    say(f"PASS: wrote {png}")
    return True


def household(args: argparse.Namespace) -> int:
    evidence = Path(args.evidence).resolve()
    walk_log = evidence / "household-walk.log"
    shot = evidence / "household.png"
    shot.unlink(missing_ok=True)
    (evidence / "panel.png").unlink(missing_ok=True)
    env = {
        "XBE_BRIDGE": "1",
        "XBE_PERF": "1",
        "SIMSBO_PANEL": "panel.txt",
        "XBE_CAPTURE_PRESENT": "1",
    }
    game = Game(args.bin, args.stage, env)
    marks: list[tuple[household_walk.Step, int]] = []
    left = False
    try:
        game.pause_captures(True)
        walked = walk_household(
            game,
            walk_log,
            shot,
            close=True,
            before=lambda step: marks.append((step, len(game.lines()))),
        )
        if not walked:
            # The bridge of a killed game is gone a moment before its process is.
            with contextlib.suppress(subprocess.TimeoutExpired):
                game.proc.wait(timeout=2)
        stopped = why_stopped(game)
        lines = game.lines()
        if walked and not stopped:
            panel = Panel(game)
            pictured = panel_picture(game, panel, evidence / "panel.png")
            left = cursor_and_quit(game, panel, evidence / "household-cursor.log") and pictured
    finally:
        game.stop()
        shutil.copy2(game.log, evidence / "household.log")
    if stopped:
        say(f"FAIL: {stopped}")
        say(f"the last line of its log: {lines[-1] if lines else '(the log is empty)'}")
        return 1
    if not walked:
        return 1
    show_late_frames(lines, marks, walk_log)
    return 0 if left else 1


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("mode", choices=("household", "speed"))
    parser.add_argument("--bin", required=True)
    parser.add_argument("--stage", required=True, help="a folder inside out/check, which is wiped")
    parser.add_argument("--evidence", required=True)
    args = parser.parse_args()
    if sys.platform != "linux":
        sys.exit("linux_drive.py runs on Linux only")
    exit_on_signals()
    return speed(args) if args.mode == "speed" else household(args)


if __name__ == "__main__":
    sys.exit(main())
