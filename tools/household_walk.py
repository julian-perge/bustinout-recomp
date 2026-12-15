#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.15"
# dependencies = []
# ///
"""Walk a new game of The Sims Bustin' Out from the title into a loaded household.

  household_walk.py --pid N [--to-message] [--log FILE]

The walk talks to the game through its bridge (the game runs with XBE_BRIDGE=1) with
sdk/tools/xbe-drive.py, and only with press and wait on the named states of tools/states.toml,
or of the file SIMSBO_STATES names. Each press stops at the frame its state holds, so the walk
takes as long as the game does and has no timed press and no sleep: the few fixed lengths are
counted in frames of the game. With --to-message it then waits for the first message of the
household, the dialog box the game stops behind, and for the scene behind it to stand still. Every
xbe-drive call and its reply go to the log. The drive scripts import this module and stage and
start the game themselves. Run alone, it walks the game that already runs as process N.
"""

import argparse
import json
import os
import subprocess
import sys
import time
from collections.abc import Callable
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

# A press can be lost in a screen fade (the first A on the name keyboard always is), so each
# step presses again until its state holds. A RIGHT before cas_ready is lost too. Three RIGHTs
# select the last icon of Create-a-Sim, and A on it confirms the Sim.
NEW_GAME: tuple[Step, ...] = (
    Wait("title", 7200),
    Press("start", "main_menu", 90, 20),
    Press("a", "save_select", 90, 20),
    Press("a", "name_keyboard", 150, 20),
    Press("a", "cas", 90, 20),
    Wait("cas_ready", 600),
    Tap("right", 3),
    Press("a", "question", 90, 20),
    Press("a", "household_loaded", 150, 40),
    # The HUD exists under the loading screen. The loading screen leaves the Flash handler stack
    # about 0.7 s later.
    Wait("no_overlay", 600),
)
# The first message of the household ("Hey Pat!"). The game waits behind it, so each frame from
# then on draws the same scene. The scene still changes for up to 26 frames after the message
# opens and differs in 0.02 percent of its pixels from then on (measured on macOS), so the walk
# holds no button for 60 frames more.
FIRST_MESSAGE: tuple[Step, ...] = (Wait("live_dialogue", 7200), Hold(60))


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


def walk(bridge: Bridge, to_message: bool) -> None:
    """Walk a new game on an empty hard disk into a loaded household, which saves the family.

    to_message also waits for the first message of the household and leaves it open.
    """
    bridge.connect()
    steps = (*NEW_GAME, *FIRST_MESSAGE) if to_message else NEW_GAME
    for step in steps:
        done = take(bridge, step)
        print(f"  [{time.monotonic() - bridge.started:6.1f} s] {done}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--pid", type=int, required=True, help="the process of the game")
    parser.add_argument(
        "--to-message", action="store_true", help="wait for the first message of the household"
    )
    parser.add_argument("--log", type=Path, help="the file for xbe-drive calls (default stderr)")
    args = parser.parse_args()
    log = args.log.open("w") if args.log else sys.stderr
    try:
        walk(Bridge(args.pid, log, lambda: None), args.to_message)
    except WalkError as failure:
        print(f"FAIL: household walk: {failure}", flush=True)
        return 1
    print("PASS: household walk", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
