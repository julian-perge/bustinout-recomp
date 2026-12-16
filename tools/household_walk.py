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

# docs/playtest.md: a movie is 1 draw per frame, the title 6 to 8, the main menu 55,
# Create-a-Sim 328 to 480 and a loaded household more than 2000. The timed walk had this floor
# until #79.
HOUSE_MIN_DRAWS = 1000

# XBE_PERF logs each swap whose guest work and present take more than 25 ms at the frame cap of 60
# (sdk 05fb35f and later).
LATE_FRAME_RE = re.compile(r"perf: late frame (\d+): guest ([\d.]+) ms, present ([\d.]+) ms")
CACHE_RE = re.compile(
    r"since the start: (\d+) shaders compiled and (\d+) read from shadercache/ in (\d+) ms, "
    r"(\d+) pipelines made in (\d+) ms"
)
# The counts of one second. A wait is a draw whose pipeline the render thread built or waited for
# (sdk 18ca66d and later).
STAND_IN_RE = re.compile(r"perf: per frame .* (\d+) stand-in draws (\d+) waits")
COMPILED_RE = re.compile(r"perf: per frame .* (\d+) shaders \d+ psos this second")


# The late frames that a printed line names. The file of the run has all of them.
LISTED_MAX = 10


@dataclass(frozen=True)
class FrameLimits:
    """The load of the household: no frame of long_ms or more, at most short_max late ones under."""

    long_ms: float
    short_max: int


# The late frames of the load in 9 walks of the household check on macOS (M2 Pro, 1280x720 window,
# warm shader cache, frame captures paused): 0, 1, 1, 1, 2, 3, 2, 1 and 0, each 25.0 to 39.6 ms
# (#94, #102). Those of the first 5 walks fell in the loading screen. The 3 was seen once, its cause
# is not known, and the owner kept the limit at 2 (#102). With the game's vertex shader optimizer
# (SIMSBO_SPLICE_OPTIMIZE=1) the first frame of the household took 95.5 ms (one run). None in the
# 1200 frames after A closed the message. Frame 3 of every start is late, and frame 4 of most.
MACOS_LIMITS = FrameLimits(long_ms=50.0, short_max=2)
# The same in Vulkan on Windows (RTX 3090 Ti), 2 walks of a new game and 2 of a saved one: 1 late
# frame in each, 31.7 to 32.6 ms, in the loading screen (#97). A walk before them had 1 of 40.2 ms,
# and one with SIMSBO_SPLICE_OPTIMIZE=1 had 3: 41.1, 77.6 and 25.7 ms (#98). None in the 1200
# frames. Frame 3 of every start is late there. With sdk 18ca66d 3 walks on a kept shader cache and
# 2 on an empty one had 1 late frame each, 32.7 to 34.0 ms (#103).
WINDOWS_VULKAN_LIMITS = FrameLimits(long_ms=50.0, short_max=1)
# The same in Direct3D 12 (#97): a saved game on a warm shader cache with sdk 39923eb had 2 late
# frames, 41.1 and 43.8 ms. Vulkan has the first one too. The other falls in a second in which the
# render thread makes 42 pipelines. None in the 1200 frames.
WINDOWS_D3D12_LIMITS = FrameLimits(long_ms=50.0, short_max=2)


@dataclass(frozen=True)
class LateFrame:
    frame: int
    ms: float  # guest work and present


def late_frames(lines: Iterable[str]) -> list[LateFrame]:
    return [
        LateFrame(int(m[1]), round(float(m[2]) + float(m[3]), 1))
        for line in lines
        if (m := LATE_FRAME_RE.search(line))
    ]


def stand_in_counts(lines: Iterable[str]) -> tuple[int, int] | None:
    """The stand-in draws and the waits of the lines, None when no line counts them."""
    counts = [(int(m[1]), int(m[2])) for line in lines if (m := STAND_IN_RE.search(line))]
    return (sum(n for n, _ in counts), sum(n for _, n in counts)) if counts else None


def shaders_compiled(lines: Iterable[str]) -> int | None:
    """The shaders that the lines of each second count, None when no line counts them."""
    counts = [int(m[1]) for line in lines if (m := COMPILED_RE.search(line))]
    return sum(counts) if counts else None


def mark_of(marks: Sequence[tuple[Step, int]], step: Step) -> int:
    return next(at for taken, at in marks if taken == step)


def log_windows(
    marks: Sequence[tuple[Step, int]], end: int, rows: int | None = None
) -> tuple[slice, slice]:
    """The load and the settled window of the game log, as slices of its lines.

    marks holds each step of the walk with the number of log lines when it began (the before hook
    of walk), end the number after the walk. The load runs from TO_HOUSEHOLD to A on the first
    message, the settled window from that A to the end of CLOSE_MESSAGE. When the display rows
    ran before that A, rows is the number of log lines when they began, and the load ends there.
    """
    closed = mark_of(marks, CLOSE_MESSAGE[0])
    loaded = closed if rows is None else rows
    return slice(mark_of(marks, TO_HOUSEHOLD), loaded), slice(closed, end)


def frame_rule(log: Sequence[str], load: slice, settled: slice, limits: FrameLimits) -> list[str]:
    """A text for each rule that the late frames of the two windows break."""
    loading, still = late_frames(log[load]), late_frames(log[settled])
    failures = [
        f"frame {f.frame} took {f.ms} ms in the load of the household, none of "
        f"{limits.long_ms:g} ms or more allowed (#94)"
        for f in loading
        if f.ms >= limits.long_ms
    ]
    if (short := sum(f.ms < limits.long_ms for f in loading)) > limits.short_max:
        failures.append(
            f"{short} late frames under {limits.long_ms:g} ms in the load of the household, at "
            f"most {limits.short_max} (the loading screen)"
        )
    if still:
        failures.append(
            f"{len(still)} late frames from A on the first message to the end of the "
            f"{SETTLED_FRAMES} frames after it, none allowed"
        )
    return failures


def wait_rule(counts: tuple[int, int] | None) -> str | None:
    """A text when a draw waited, or when there is no count.

    counts is stand_in_counts from the start of the load to the end of the settled window. The sdk
    counts the waits once a second, so each end of that span is right to a second.
    """
    if counts is None:
        return (
            "the log has no 'stand-in draws ... waits' count from the load of the household to the "
            f"end of the {SETTLED_FRAMES} frames: the sdk does not count the draws that wait for "
            "their pipeline (it needs 18ca66d or later, with XBE_PERF=1, XboxXBERecomp#88)"
        )
    if waits := counts[1]:
        return (
            f"{waits} waits from the load of the household to the end of the {SETTLED_FRAMES} "
            "frames, none allowed: the render thread built or waited for the pipeline of a draw "
            "(XboxXBERecomp#88)"
        )
    return None


def list_late_frames(
    lines: Sequence[str],
    marks: Sequence[tuple[Step, int]],
    end: int,
    out: Path,
    rows: int | None,
) -> bool:
    """Write every late frame of the run to out, and print those of the two windows.

    marks, end and rows are those of log_windows. False, with a FAIL line, when the log has no late
    frame line, because then it proves nothing.
    """
    loading, settled = log_windows(marks, end, rows)
    parts = (
        ("the walk up to the load", slice(0, loading.start)),
        ("load of the household", loading),
        ("display rows", slice(loading.stop, settled.start)),
        (f"A on the first message and {SETTLED_FRAMES} frames after it", settled),
        ("display rows" if rows is None else "end of the run", slice(end, len(lines))),
    )
    out.write_text(
        "".join(
            f"frame {f.frame}\t{f.ms} ms\t{name}\n"
            for name, part in parts
            for f in late_frames(lines[part])
        ),
        encoding="utf-8",
    )

    def listed(part: slice) -> str:
        late = late_frames(lines[part])
        more = f" and {len(late) - LISTED_MAX} more" if len(late) > LISTED_MAX else ""
        return ", ".join(f"frame {f.frame} {f.ms} ms" for f in late[:LISTED_MAX]) + more or "none"

    print(f"late frames in the load of the household: {listed(loading)}", flush=True)
    print(
        f"late frames from A on the first message to the end of the {SETTLED_FRAMES} frames "
        f"after it: {listed(settled)}",
        flush=True,
    )
    if not late_frames(lines):
        print(
            "FAIL: frames on time: the log has no 'perf: late frame' line, though frame 3 of "
            "every start is late: the sdk does not log late frames (it needs 05fb35f or later, "
            "with XBE_PERF=1)",
            flush=True,
        )
        return False
    return True


def frames_on_time(
    lines: Sequence[str],
    marks: Sequence[tuple[Step, int]],
    end: int,
    out: Path,
    limits: FrameLimits,
    rows: int | None = None,
    *,
    d3d12: bool = False,
) -> bool:
    """list_late_frames, and then frame_rule and wait_rule, with the same limits on a cold cache.

    The sdk counts stand-in draws and waits in Vulkan only and logs 0 of both in Direct3D 12, so
    d3d12 leaves wait_rule out. A cold cache makes late frames there (XboxXBERecomp#89), and a
    failure then says so.
    """
    on_time = list_late_frames(lines, marks, end, out, rows)
    load, settled = log_windows(marks, end, rows)
    failures = frame_rule(lines, load, settled, limits)
    state = "the log has no line about it"
    compiled = None
    if d3d12:
        compiled = shaders_compiled(lines)
        if compiled is not None:
            state = f"{compiled} shaders compiled in this run"
    else:
        counts = stand_in_counts(lines[load.start : settled.stop])
        if failure := wait_rule(counts):
            failures.append(failure)
        if counts:
            print(
                f"from the load of the household to the end of the {SETTLED_FRAMES} frames: "
                f"{counts[0]} stand-in draws, {counts[1]} waits",
                flush=True,
            )
        if cache := CACHE_RE.findall("\n".join(lines)):
            state = (
                f"{cache[-1][0]} shaders compiled in this run and {cache[-1][1]} read from "
                "shadercache/"
            )
    print(f"shader cache (0 compiled is a warm one): {state}", flush=True)
    for failure in failures:
        print(f"FAIL: frames on time: {failure}", flush=True)
        on_time = False
    if failures and compiled:
        print(
            f"the shader cache was cold: Direct3D 12 compiled {compiled} shaders on the render "
            "thread, and the next start reads them from shadercache/. Run the mode again",
            flush=True,
        )
    if on_time:
        print(
            f"PASS: frames on time: in the load of the household none of {limits.long_ms:g} ms or "
            f"more and at most {limits.short_max} under it; none from A on the first message to "
            f"the end of the {SETTLED_FRAMES} frames after it"
            + ("" if d3d12 else ", and no draw waited for its pipeline"),
            flush=True,
        )
    print(f"PASS: wrote {out}", flush=True)
    return on_time


def scene_rule(draws: int, picture: tuple[bool, str]) -> bool:
    is_picture, text = picture
    if draws < HOUSE_MIN_DRAWS:
        print(
            f"FAIL: household scene: {draws} draws in a frame capture, at least "
            f"{HOUSE_MIN_DRAWS} needed",
            flush=True,
        )
    if not is_picture:
        print(f"FAIL: household scene: the frame capture is not a picture: {text}", flush=True)
    if draws < HOUSE_MIN_DRAWS or not is_picture:
        return False
    print(f"PASS: household scene: {draws} draws in a frame capture ({text})", flush=True)
    return True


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
