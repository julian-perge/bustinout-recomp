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
import math
import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from itertools import pairwise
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
FRAMES_PER_S = 60  # the frame cap
# 20 s at the frame cap.
SETTLED_FRAMES = 1200
# A closes the first message, and the household runs on.
CLOSE_MESSAGE: tuple[Step, ...] = (Tap("a", 1), Hold(SETTLED_FRAMES))

# docs/playtest.md: a movie is 1 draw per frame, the title 6 to 8, the main menu 55,
# Create-a-Sim 328 to 480. The household had 2025 to 2045 in all good runs on both systems (#109),
# and the owner set the floor to 1800.
HOUSE_MIN_DRAWS = 1800

# XBE_PERF logs each swap whose guest work and present take more than 25 ms at the frame cap of 60
# (sdk 05fb35f and later).
LATE_FRAME_RE = re.compile(
    r"\[\s*([\d.]+)\] perf: late frame (\d+): guest ([\d.]+) ms, present ([\d.]+) ms"
)
# A call in the walk log, as Bridge.note writes it.
CALL_RE = re.compile(r"\[\s*([\d.]+) s\] xbe-drive (.*)  \(([\d.]+) s, exit \w+\)")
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
START_FRAMES = 60
STUTTER_SPAN = 60


def finished_captures(cap: Path, *, delete_old: bool = True) -> list[Path]:
    """The last 12 capture folders in cap that are completely written, oldest first.

    The game names a folder after the time of day without the date, so 000000 is newer than 235959
    in a run over midnight, and only the time of the last write gives the order. delete_old deletes
    the finished folders before these 12.
    """
    dirs = sorted((d for d in cap.iterdir() if d.is_dir()), key=lambda d: d.stat().st_mtime_ns)
    # The game writes final.bmp last, so the newest folder can still be in writing.
    done = [d for d in dirs[:-1] if (d / "final.bmp").exists()]
    if delete_old:
        for old in done[:-12]:
            shutil.rmtree(old, ignore_errors=True)
    return done[-12:]


class Part(StrEnum):
    """A part of a run, as household-frames.txt and the printed lines name it."""

    START = f"first {START_FRAMES} frames"
    MENUS = "menus"
    LOADING = "loading screen"
    PLAY = "play"
    ROWS = "display rows"
    END = "end of the run"


@dataclass(frozen=True)
class PartLimits:
    """A part fails with stutter late frames in any STUTTER_SPAN, total in all, or one of long_ms.

    A late frame of warn_ms or more that fails nothing is a warning.
    """

    stutter: int
    total: float
    long_ms: float
    warn_ms: float


# One table for macOS and Windows, Vulkan and Direct3D 12, a cold and a warm shader cache, accepted
# on 2026-12-15 (#97). It was replayed on 110 saved walks of 2026-12-14 and 2026-12-15:
# - 5 in 60: 9 walks with the 40 fps lock (XboxXBERecomp#91) reach it, and 3 other bad ones. The
#   walks that do not fail have at most 2.
# - 6 in play: the walks that do not fail have at most 3, the two bad ones on macOS 15 and 65.
# - 66.7 ms, 4 frames at 60 fps: warm walks end at 52.7 ms, the stutter of #94 starts at 89.2 ms.
# - 1000 ms on the loading screen looks like a hang. No walk failed on it alone.
# A part that is not in the table is listed and not judged.
LIMITS = {
    Part.MENUS: PartLimits(stutter=5, total=math.inf, long_ms=math.inf, warn_ms=66.7),
    Part.LOADING: PartLimits(stutter=5, total=math.inf, long_ms=1000.0, warn_ms=66.7),
    Part.PLAY: PartLimits(stutter=5, total=6, long_ms=66.7, warn_ms=0.0),
}


@dataclass(frozen=True)
class LateFrame:
    frame: int
    ms: float  # guest work and present
    part: Part

    def __str__(self) -> str:
        return f"frame {self.frame} {self.ms} ms"


def named(late: Sequence[LateFrame]) -> str:
    more = f" and {len(late) - LISTED_MAX} more" if len(late) > LISTED_MAX else ""
    return ", ".join(str(f) for f in late[:LISTED_MAX]) + more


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


def play_begins(walk_text: str) -> float | None:
    """The earliest time at which no_overlay can have held, on the clock of the game log.

    None when the walk log does not say it. The uptime_s of a status reply is on that clock. A wait
    began at a known time, and its reply has the number of frames that the game counted until the
    state held. The time of its return is no border: beside a build the call returned 0.1 s later
    than on a quiet PC, and a frame of 91 ms in play passed as loading screen (#129). The border is
    early, by up to 0.9 s in the saved walks, so a late frame at the end of the loading screen can
    count as play.
    """
    ahead = loaded = None
    for call, reply in pairwise(walk_text.splitlines()):
        if not (m := CALL_RE.match(call)):
            continue
        try:
            answer = json.loads(reply)
        except ValueError:
            continue
        began, words, took = float(m[1]), m[2], float(m[3])
        if ahead is None:
            if words == "status" and "uptime_s" in answer:
                ahead = answer["uptime_s"] - (began + took)
        elif answer.get("matched") is True:
            # After a late frame the game catches up by one frame at most, so one is left out.
            held = began + ahead + max(answer["frames"] - 2, 0) / FRAMES_PER_S
            if "--until household_loaded" in words:
                loaded = held
            elif "--until no_overlay" in words:
                # A match on the first frame: it held before the wait, but after household_loaded.
                return loaded if answer["frames"] == 1 else held
    return None


def late_frames(
    lines: Sequence[str],
    marks: Sequence[tuple[Step, int]],
    end: int,
    play_from: float,
    rows: int | None,
) -> list[LateFrame]:
    load, closed = mark_of(marks, TO_HOUSEHOLD), mark_of(marks, CLOSE_MESSAGE[0])

    def part_of(frame: int, seconds: float, line: int) -> Part:
        if frame <= START_FRAMES:
            return Part.START
        if line >= end:
            return Part.ROWS if rows is None else Part.END
        if rows is not None and rows <= line < closed:
            return Part.ROWS
        if line < load:
            return Part.MENUS
        return Part.LOADING if seconds < play_from else Part.PLAY

    return [
        LateFrame(
            frame := int(m[2]),
            round(float(m[3]) + float(m[4]), 1),
            part_of(frame, float(m[1]), line),
        )
        for line, text in enumerate(lines)
        if (m := LATE_FRAME_RE.match(text))
    ]


def list_late_frames(
    lines: Sequence[str],
    marks: Sequence[tuple[Step, int]],
    end: int,
    walk_log: Path,
    out: Path,
    rows: int | None = None,
) -> list[LateFrame] | None:
    """Write every late frame of the run to out, and print the count of each judged part.

    marks holds each step of the walk with the number of log lines when it began (the before hook
    of walk), end the number after the walk. The game takes frame captures after end, and each one
    makes a late frame. When the display rows ran before A closed the first message, rows is the
    number of log lines when they began. None, with a FAIL
    line, when walk_log does not say when play began or the log has no late frame line, because
    then the run proves nothing.
    """
    play_from = play_begins(walk_log.read_text(encoding="utf-8"))
    if play_from is None:
        print(
            f"FAIL: frames on time: {walk_log} does not say when play began: it needs a status "
            "reply with uptime_s and after it a wait for no_overlay that matched",
            flush=True,
        )
        return None
    late = late_frames(lines, marks, end, play_from, rows)
    out.write_text(
        "".join(f"frame {f.frame}\t{f.ms} ms\t{f.part}\n" for f in late), encoding="utf-8"
    )
    print(f"PASS: wrote {out}", flush=True)
    if not late:
        print(
            "FAIL: frames on time: the log has no 'perf: late frame' line, though frame 3 of "
            "every start is late: the sdk does not log late frames (it needs 05fb35f or later, "
            "with XBE_PERF=1)",
            flush=True,
        )
        return None
    for part in LIMITS:
        inside = [f for f in late if f.part is part]
        longest = f", the longest {max(inside, key=lambda f: f.ms)}" if inside else ""
        print(f"late frames, {part}: {len(inside)}{longest}", flush=True)
    return late


def judge_late_frames(late: Sequence[LateFrame]) -> bool:
    """Hold each part to its LIMITS, with a FAIL line for each limit that it breaks."""
    on_time = True
    for part, limits in LIMITS.items():
        inside = [f for f in late if f.part is part]
        dense = max(
            ([f for f in inside if 0 <= f.frame - a.frame < STUTTER_SPAN] for a in inside),
            key=len,
            default=[],
        )
        long = [f for f in inside if f.ms >= limits.long_ms]
        broken = []
        if len(dense) >= limits.stutter:
            rule = f"{len(dense)} late frames in {STUTTER_SPAN} frames, {limits.stutter} fail"
            broken.append((rule, dense))
        if len(inside) >= limits.total:
            broken.append((f"{len(inside)} late frames, {limits.total} fail", inside))
        if long:
            broken.append((f"a frame of {limits.long_ms:g} ms or more", long))
        for rule, frames in broken:
            print(f"FAIL: frames on time: {part}: {rule}: {named(frames)}", flush=True)
            on_time = False
        failed = {f for _, frames in broken for f in frames}
        if warned := [f for f in inside if f.ms >= limits.warn_ms and f not in failed]:
            print(f"WARN: frames on time: {part}: {named(warned)}", flush=True)
    return on_time


def wait_rule(counts: tuple[int, int] | None) -> str | None:
    """A text when a draw waited for its pipeline, or when the log has no count of them."""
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


def frames_on_time(
    lines: Sequence[str],
    marks: Sequence[tuple[Step, int]],
    end: int,
    walk_log: Path,
    out: Path,
) -> bool:
    """list_late_frames, judge_late_frames and wait_rule, the same on a cold and a warm cache.

    The waits count from the start of the load to end. The sdk counts them once a second, so each
    end of that span is right to a second.
    """
    late = list_late_frames(lines, marks, end, walk_log, out)
    on_time = late is not None and judge_late_frames(late)
    counts = stand_in_counts(lines[mark_of(marks, TO_HOUSEHOLD) : end])
    if counts:
        print(
            f"from the load of the household to the end of the {SETTLED_FRAMES} frames: "
            f"{counts[0]} stand-in draws, {counts[1]} waits",
            flush=True,
        )
    cache = CACHE_RE.findall("\n".join(lines))
    state = (
        f"{cache[-1][0]} shaders compiled in this run and {cache[-1][1]} read from shadercache/"
        if cache
        else "the log has no line about it"
    )
    print(f"shader cache (0 compiled is a warm one): {state}", flush=True)
    if failure := wait_rule(counts):
        print(f"FAIL: frames on time: {failure}", flush=True)
        on_time = False
    if on_time:
        print(
            "PASS: frames on time: the menus, the loading screen and play keep to their limits, "
            "and no draw waited for its pipeline",
            flush=True,
        )
    return on_time


def d3d12_frames_on_time(
    lines: Sequence[str],
    marks: Sequence[tuple[Step, int]],
    end: int,
    walk_log: Path,
    out: Path,
    rows: int,
) -> bool:
    """list_late_frames and judge_late_frames.

    There is no wait_rule: the sdk counts stand-in draws and waits in Vulkan only and logs 0 of both
    here. A cold shader cache makes late frames (XboxXBERecomp#89), and a failure then says so.
    """
    late = list_late_frames(lines, marks, end, walk_log, out, rows)
    on_time = late is not None and judge_late_frames(late)
    compiled = shaders_compiled(lines)
    state = "the log has no line about it" if compiled is None else f"{compiled} shaders compiled"
    print(f"shader cache (0 compiled is a warm one): {state}", flush=True)
    if on_time:
        print(
            "PASS: frames on time: the menus, the loading screen and play keep to their limits",
            flush=True,
        )
    elif compiled:
        print(
            f"the shader cache was cold: Direct3D 12 compiled {compiled} shaders on the render "
            "thread, and the next start reads them from shadercache/. Run the mode again",
            flush=True,
        )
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
