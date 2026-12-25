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
of household_walk.py were accepted for other computers. The start of the game, the walk and the
picture test are those of macos_drive.py.
"""

import argparse
import contextlib
import shutil
import signal
import subprocess
import sys
from pathlib import Path

import household_walk
from macos_drive import Game, say, walk_household, why_stopped


def show_late_frames(
    lines: list[str], marks: list[tuple[household_walk.Step, int]], walk_log: Path
) -> None:
    play_from = household_walk.play_begins(walk_log.read_text(encoding="utf-8"))
    if play_from is None:
        say(f"late frames: not counted, {walk_log} does not say when play began")
        return
    say("late frames, for information (this check has no limit for them):")
    household_walk.count_late_frames(
        household_walk.late_frames(lines, marks, len(lines), play_from, None)
    )


def household(args: argparse.Namespace) -> int:
    evidence = Path(args.evidence).resolve()
    walk_log = evidence / "household-walk.log"
    shot = evidence / "household.png"
    shot.unlink(missing_ok=True)
    game = Game(args.bin, args.stage, {"XBE_BRIDGE": "1", "XBE_PERF": "1"})
    marks: list[tuple[household_walk.Step, int]] = []
    try:
        # A frame capture makes a late frame of its own.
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
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("mode", choices=("household",))
    parser.add_argument("--bin", required=True)
    parser.add_argument("--stage", required=True, help="a folder inside out/check, which is wiped")
    parser.add_argument("--evidence", required=True)
    args = parser.parse_args()
    if sys.platform != "linux":
        sys.exit("linux_drive.py runs on Linux only")
    # A kill or a closed terminal must run the finally block, which stops the game.
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda number, frame: sys.exit(128 + number))
    return household(args)


if __name__ == "__main__":
    sys.exit(main())
