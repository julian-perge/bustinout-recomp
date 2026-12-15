#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.15"
# dependencies = []
# ///
"""Walk The Sims Bustin' Out from its start into a loaded household.

  household_walk.py --pid N [--saved] [--to-message] [--log FILE]

The walk talks to the game through its bridge (the game runs with XBE_BRIDGE=1) with
sdk/tools/xbe-drive.py, and only with press and wait on the named states of tools/states.toml,
or of the file SIMSBO_STATES names. START skips the intro movies to the title. Each press stops
at the frame its state holds, so the walk takes as long as the game does and has no timed press
and no sleep: the few fixed lengths are counted in frames of the game. Without --saved the hard
disk is empty and the walk makes a family, which the game saves; with --saved it loads the family
such a walk saved. With --to-message it then waits for the first message of the household, the
dialog box the game stops behind, and for the scene behind it to stand still. Every xbe-drive
call and its reply go to the log. The drive scripts import this module and stage and start the
game themselves. Run alone, it walks the game that already runs as process N.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO

REPO = Path(__file__).resolve().parent.parent
DRIVE = REPO / "sdk" / "tools" / "xbe-drive.py"
STATES = Path(os.environ.get("SIMSBO_STATES") or REPO / "tools" / "states.toml").resolve()
# The bridge comes up a few frames after the game starts. A status call takes about 0.05 s, so
# the calls themselves pace the polls.
BRIDGE_SECONDS = 120
# How often a running xbe-drive call looks whether the game stopped.
STOPPED_POLL_SECONDS = 0.5
PRESS_FRAMES = 8
GAP_FRAMES = 15


class WalkError(Exception):
    """The walk did not reach its state. The text says which state and why."""


@dataclass(frozen=True)
class Press:
    """Press button until state holds, and give the game frames more to get there, tries times."""

    button: str
    state: str
    frames: int
    tries: int


@dataclass(frozen=True)
class Wait:
    """Hold no button until state holds, for at most frames."""

    state: str
    frames: int


@dataclass(frozen=True)
class Tap:
    """Press button for PRESS_FRAMES and release it for GAP_FRAMES, times times.

    No state tells these presses apart, so they are counted.
    """

    button: str
    times: int


@dataclass(frozen=True)
class Hold:
    """Hold no button for frames."""

    frames: int


type Step = Press | Wait | Tap | Hold

# START skips each intro movie: the title shows after about 12 s instead of 54 s (measured on
# macOS; B, X and Y do not skip). 240 tries of 8 + 22 frames are the 7200 frames the walk waited
# for the title before.
TO_TITLE = Press("start", "title", 22, 240)
# A on the last question (YES, or Select Save for a saved family) starts the load of the household.
TO_HOUSEHOLD = Press("a", "household_loaded", 150, 40)
# A press can be lost in a screen fade (the first A on the name keyboard always is, and so is the
# first START on the title after a skipped intro), so each step presses again until its state
# holds. A RIGHT before cas_ready is lost too. Three RIGHTs select the last icon of Create-a-Sim,
# and A on it confirms the Sim.
NEW_GAME: tuple[Step, ...] = (
    TO_TITLE,
    Press("start", "main_menu", 90, 20),
    Press("a", "save_select", 90, 20),
    Press("a", "name_keyboard", 150, 20),
    Press("a", "cas", 90, 20),
    Wait("cas_ready", 600),
    Tap("right", 3),
    Press("a", "question", 90, 20),
    TO_HOUSEHOLD,
    # The HUD exists under the loading screen. The loading screen leaves the Flash handler stack
    # about 0.7 s later.
    Wait("no_overlay", 600),
)
# A hard disk with the family that NEW_GAME saved. From the main menu A is the button of each
# screen up to the household: Select Save, the loading of the save, Create-a-Sim with its confirm
# icon already selected, "Are you sure?" (YES), the saving and the loading screen. That took 6
# presses on macOS. save_select does not hold on the way: the front-end field reads 2 on this Select
# Save (measured only).
SAVED_GAME: tuple[Step, ...] = (
    TO_TITLE,
    Press("start", "main_menu", 90, 20),
    TO_HOUSEHOLD,
    # As in NEW_GAME, the loading screen leaves the Flash handler stack after household_loaded.
    Wait("no_overlay", 600),
)
# The first message of the household ("Hey Pat!"). The game waits behind it, so each frame from
# then on draws the same scene. The scene still changes for up to 26 frames after the message
# opens and differs in 0.02 percent of its pixels from then on (measured on macOS), so the walk
# holds no button for 60 frames more.
FIRST_MESSAGE: tuple[Step, ...] = (Wait("live_dialogue", 7200), Hold(60))
# 20 s at the frame cap of 60.
SETTLED_FRAMES = 1200
# A closes the first message, and the household runs on.
CLOSE_MESSAGE: tuple[Step, ...] = (Tap("a", 1), Hold(SETTLED_FRAMES))

# XBE_PERF logs each swap whose guest work and present take more than 25 ms at the frame cap of 60
# (sdk 05fb35f and later).
LATE_FRAME_RE = re.compile(r"perf: late frame (\d+): guest ([\d.]+) ms, present ([\d.]+) ms")
# The late frames of the load in 8 new game walks on macOS (M2 Pro, warm shader cache, frame
# captures paused): the loading screen 26 to 35 ms, and the first frame of the household, 82 to
# 85 ms in a 1280x960 window and 95 to 97 ms in the 1280x720 window of the check (16 vertex shader
# splices in one frame, accepted in #62). The 1280x960 walks had one more about 5 s later, before
# the first message, 27 to 30 ms. None in the 1200 frames after A closed the message (and none in
# 3600, one run). Frames 3 and 4 of every start are late. Windows is not checked: one walk there
# had 2 frames of 79 and 86 ms at the load (XboxXBERecomp#87).
LONG_MS = 50.0
LONG_MAX = 1
LONG_UNDER_MS = 110.0
SHORT_MAX = 2


@dataclass(frozen=True)
class LateFrame:
    frame: int
    ms: float  # guest work and present


@dataclass(frozen=True)
class FrameVerdict:
    load: list[LateFrame]
    settled: list[LateFrame]
    failures: list[str]


def late_frames(lines: Iterable[str]) -> list[LateFrame]:
    return [
        LateFrame(int(m[1]), round(float(m[2]) + float(m[3]), 1))
        for line in lines
        if (m := LATE_FRAME_RE.search(line))
    ]


def log_windows(marks: Sequence[tuple[Step, int]], end: int) -> tuple[slice, slice]:
    """The load and the settled window of the game log, as slices of its lines.

    marks holds each step of the walk with the number of log lines when it began (the before hook
    of walk), end the number after the walk. The load runs from TO_HOUSEHOLD to A on the first
    message, the settled window over the frames of CLOSE_MESSAGE after that A.
    """

    def began(step: Step) -> int:
        return next(at for taken, at in marks if taken == step)

    close, settle = CLOSE_MESSAGE
    return slice(began(TO_HOUSEHOLD), began(close)), slice(began(settle), end)


def frame_rule(log: Sequence[str], load: slice, settled: slice) -> FrameVerdict:
    """The late frames of the two windows of the game log, and a text for each rule they break."""
    loading, still = late_frames(log[load]), late_frames(log[settled])
    failures = []
    if not late_frames(log):
        failures.append(
            "the log has no 'perf: late frame' line, though frames 3 and 4 of every start are "
            "late: the sdk does not log late frames (it needs 05fb35f or later, with XBE_PERF=1)"
        )
    long = [f for f in loading if f.ms >= LONG_MS]
    if len(long) > LONG_MAX:
        failures.append(
            f"{len(long)} frames of {LONG_MS:g} ms or more in the load of the household, at most "
            f"{LONG_MAX} (its first frame, #62)"
        )
    failures += [
        f"frame {f.frame} took {f.ms} ms in the load of the household, the first frame of the "
        f"household takes under {LONG_UNDER_MS:g} ms"
        for f in long
        if f.ms >= LONG_UNDER_MS
    ]
    if (short := len(loading) - len(long)) > SHORT_MAX:
        failures.append(
            f"{short} late frames under {LONG_MS:g} ms in the load of the household, at most "
            f"{SHORT_MAX} (the loading screen and the one before the first message)"
        )
    if still:
        failures.append(
            f"{len(still)} late frames in the {SETTLED_FRAMES} frames after A closed the first "
            "message, none allowed"
        )
    return FrameVerdict(loading, still, failures)


def note_walk(name: str) -> None:
    """Add a line for one walk into the household to the file SIMSBO_WALKS names, if it is set.

    A round of checks counts these lines: each walk costs most of a minute.
    """
    if path := os.environ.get("SIMSBO_WALKS"):
        with Path(path).open("a", encoding="utf-8") as out:
            out.write(name + "\n")


class Bridge:
    """xbe-drive for one game process. Every call and its reply go to log.

    stopped gives the reason when the game has exited or crashed, else None. It is asked while a
    call runs, so a crash fails the walk at once and not at the end of a long wait.
    """

    def __init__(self, pid: int, log: TextIO, stopped: Callable[[], str | None]) -> None:
        self.pid = pid
        self.log = log
        self.stopped = stopped
        self.started = time.monotonic()

    def run(self, *words: str) -> tuple[int, str]:
        """(exit code, reply) of one xbe-drive call."""
        command = ["uv", "run", "--quiet", "--script", str(DRIVE), *words, "--pid", str(self.pid)]
        if words[0] in ("press", "wait"):
            command += ["--states", str(STATES)]
        began = time.monotonic()
        proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        while True:
            try:
                out, err = proc.communicate(timeout=STOPPED_POLL_SECONDS)
                break
            except subprocess.TimeoutExpired:
                if reason := self.stopped():
                    proc.kill()
                    proc.communicate()
                    self.note(words, began, None, reason)
                    raise WalkError(reason) from None
        reply = (out.strip() or err.strip()).replace("\n", " ")
        self.note(words, began, proc.returncode, reply)
        return proc.returncode, reply

    def note(self, words: tuple[str, ...], began: float, code: int | None, reply: str) -> None:
        at, took = began - self.started, time.monotonic() - began
        self.log.write(f"[{at:7.2f} s] xbe-drive {' '.join(words)}  ({took:.2f} s, exit {code})\n")
        self.log.write(f"  {reply}\n")
        self.log.flush()

    def call(self, *words: str) -> dict[str, Any]:
        code, reply = self.run(*words)
        if reason := self.stopped():
            raise WalkError(reason)
        if code != 0:
            raise WalkError(f"xbe-drive {' '.join(words)} failed: {reply}")
        return json.loads(reply)

    def matched(self, *words: str) -> bool:
        return self.call(*words).get("matched") is True

    def connect(self) -> None:
        """Poll status until the bridge answers."""
        end = time.monotonic() + BRIDGE_SECONDS
        while time.monotonic() < end:
            code, _ = self.run("status")
            if reason := self.stopped():
                raise WalkError(f"{reason} before its bridge answered")
            if code == 0:
                return
        raise WalkError(f"the bridge of process {self.pid} did not answer in {BRIDGE_SECONDS} s")

    def frame(self, out: Path) -> dict[str, Any]:
        """Write the frame the game presents to out."""
        out.parent.mkdir(parents=True, exist_ok=True)
        return self.call("frame", str(out))


def take(bridge: Bridge, step: Step) -> str:
    """Do one step. The text says how it went, a failure raises WalkError."""
    match step:
        case Wait(state, frames):
            reply = bridge.call("wait", "--until", state, "--frames", str(frames))
            if reply.get("matched") is not True:
                raise WalkError(f"state {state} did not match in {frames} frames")
            return f"{state} after {reply.get('frames')} frames"
        case Press(button, state, frames, tries):
            for n in range(1, tries + 1):
                held = ("press", button, "--frames", str(PRESS_FRAMES), "--until", state)
                if bridge.matched(*held) or bridge.matched(
                    "wait", "--until", state, "--frames", str(frames)
                ):
                    return f"{state} after {n} presses of {button}"
            raise WalkError(f"state {state} did not match after {tries} presses of {button}")
        case Tap(button, times):
            for _ in range(times):
                bridge.call("press", button, "--frames", str(PRESS_FRAMES))
                bridge.call("press", "none", "--frames", str(GAP_FRAMES))
            return f"{times} presses of {button}"
        case Hold(frames):
            bridge.call("press", "none", "--frames", str(frames))
            return f"{frames} frames with no button"


def walk(
    bridge: Bridge, steps: Iterable[Step], before: Callable[[Step], None] | None = None
) -> None:
    """Take the steps, such as NEW_GAME or SAVED_GAME and then FIRST_MESSAGE, in turn.

    before is called with each step before it is taken, so a caller can mark where the game log
    stood then.
    """
    bridge.connect()
    for step in steps:
        if before:
            before(step)
        done = take(bridge, step)
        print(f"  [{time.monotonic() - bridge.started:6.1f} s] {done}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--pid", type=int, required=True, help="the process of the game")
    parser.add_argument(
        "--saved", action="store_true", help="load the family that a walk saved on the hard disk"
    )
    parser.add_argument(
        "--to-message", action="store_true", help="wait for the first message of the household"
    )
    parser.add_argument("--log", type=Path, help="the file for xbe-drive calls (default stderr)")
    args = parser.parse_args()
    log = args.log.open("w") if args.log else sys.stderr
    try:
        steps = SAVED_GAME if args.saved else NEW_GAME
        walk(
            Bridge(args.pid, log, lambda: None),
            (*steps, *(FIRST_MESSAGE if args.to_message else ())),
        )
    except WalkError as failure:
        print(f"FAIL: household walk: {failure}", flush=True)
        return 1
    print("PASS: household walk", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
