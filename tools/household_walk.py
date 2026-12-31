#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.15"
# dependencies = []
# ///
"""Walk The Sims Bustin' Out from its start into a loaded household.

  household_walk.py --pid N [--saved] [--to-message] [--log FILE]

The walk talks to the game through its bridge (the game runs with XBE_BRIDGE=1) with
recomp bridge of the SDK, and only with press and wait on the named states of tools/states.toml, or
of the file SIMSBO_STATES names. START skips the intro movies to the title. Each press stops
at the frame its state holds, so the walk takes as long as the game does and has no timed press
and uses a deadline in seconds for each state. Without --saved the hard disk is empty
and the walk makes a family, which the game saves; with --saved it loads the family
such a walk saved. With --to-message it then waits for the first message of the household, the
dialog box the game stops behind, and for the scene behind it to stand still. Every bridge
call and its reply go to the log. The drive scripts import this module and stage and start the
game themselves. Run alone, it walks the game that already runs as process N.
"""

import argparse
import functools
import json
import math
import os
import re
import shutil
import statistics
import subprocess
import sys
import time
import tomllib
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from itertools import pairwise
from pathlib import Path
from typing import Any, TextIO

REPO = Path(__file__).resolve().parent.parent
STATES = Path(os.environ.get("SIMSBO_STATES") or REPO / "tools" / "states.toml").resolve()
# The bridge comes up a few frames after the game starts.
BRIDGE_SECONDS = 120
BRIDGE_POLL_SECONDS = 0.05
# How often a running bridge call looks whether the game stopped.
STOPPED_POLL_SECONDS = 0.5
PRESS_FRAMES = 8
GAP_SECONDS = 0.25
ICON_LINE = "icon: title image 128x128"
# A Linux desktop such as GNOME on Wayland does not let a window set its icon. The owner accepted
# this line there on 2026-12-29 (https://github.com/julian-perge/bustinout-recomp/issues/191).
NO_ICON_PROTOCOL_LINE = (
    "icon: none, wayland: cannot set icon; required xdg_toplevel_icon_v1 protocol not supported"
)
# These two limits belong to https://github.com/julian-perge/bustinout-recomp/issues/176.
CURSOR_SECONDS = 5
QUIT_SECONDS = 8


class WalkError(Exception):
    """The walk did not reach its state. The text says which state and why."""


@dataclass(frozen=True)
class Press:
    button: str
    state: str
    retry_seconds: float
    timeout_seconds: float


@dataclass(frozen=True)
class Wait:
    state: str
    seconds: float


@dataclass(frozen=True)
class Tap:
    button: str
    times: int


@dataclass(frozen=True)
class Delay:
    seconds: float


@dataclass(frozen=True)
class Hold:
    """Hold no button for frames."""

    frames: int


type Step = Press | Wait | Tap | Delay | Hold

# START skips each intro movie: the title shows after about 12 s instead of 54 s (measured on
# macOS; B, X and Y do not skip).
TO_TITLE = Press("start", "title", 22 / 60, 120)
# A on the last question (YES, or Select Save for a saved family) starts the load of the household.
TO_HOUSEHOLD = Press("a", "household_loaded", 2.5, 100)
# A press can be lost in a screen fade (the first A on the name keyboard always is, and so is the
# first START on the title after a skipped intro), so each step presses again until its state
# holds. A RIGHT before cas_ready is lost too. Three RIGHTs select the last icon of Create-a-Sim,
# and A on it confirms the Sim.
NEW_GAME: tuple[Step, ...] = (
    TO_TITLE,
    Press("start", "main_menu", 1.5, 30),
    Press("a", "save_select", 1.5, 30),
    Press("a", "name_keyboard", 2.5, 50),
    Press("a", "cas", 1.5, 30),
    Wait("cas_ready", 10),
    Tap("right", 3),
    Press("a", "question", 1.5, 30),
    TO_HOUSEHOLD,
    # The HUD exists under the loading screen. The loading screen leaves the Flash handler stack
    # about 0.7 s later.
    Wait("no_overlay", 10),
)
# A hard disk with the family that NEW_GAME saved. From the main menu A is the button of each
# screen up to the household: Select Save, the loading of the save, Create-a-Sim with its confirm
# icon already selected, "Are you sure?" (YES), the saving and the loading screen. That took 6
# presses on macOS. save_select does not hold on the way: the front-end field reads 2 on this Select
# Save (measured only).
SAVED_GAME: tuple[Step, ...] = (
    TO_TITLE,
    Press("start", "main_menu", 1.5, 30),
    TO_HOUSEHOLD,
    # As in NEW_GAME, the loading screen leaves the Flash handler stack after household_loaded.
    Wait("no_overlay", 10),
)
FIRST_MESSAGE: tuple[Step, ...] = (Wait("live_dialogue", 120), Delay(1))
# The icon row of the pause menu wraps, so one press of left goes from GOALS to QUIT, also while the
# game greys some of its icons out (#176).
TO_TRIP: tuple[Step, ...] = (
    Press("start", "pause_menu", 2.5, 30),
    Delay(3),
    Tap("left", 1),
    Delay(1),
    Press("a", "quit_question", 2.5, 30),
    Delay(3),
    Press("a", "main_menu", 30, 120),
    Delay(5),
    *(Tap("down", 1), Delay(1)) * 2,
    Press("a", "free_play_select", 2.5, 30),
    Delay(3),
    Press("a", "vehicle_trip", 10, 100),
)
# The game loads the chosen place and then opens a second menu, where A enters the house (#176).
TO_DESTINATION: tuple[Step, ...] = (Press("a", "trip_destination", 10, 100),)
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
# A call in the walk log, as Bridge.note writes it. An older log says xbe-drive.
CALL_RE = re.compile(
    r"\[\s*([\d.]+) s\] (?:recomp bridge|xbe-drive) (.*)  \(([\d.]+) s, exit \w+\)"
)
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
WAITS = 0


def finished_captures(cap: Path, *, delete_old: bool = True) -> list[Path]:
    """The last 12 capture folders in cap that are completely written, oldest first.

    delete_old deletes the finished folders before these 12.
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
    ahead = held = None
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
        elif "matched" in answer:
            # A match on the first frame can have held since the last frame of the call before, so
            # held stays there. After a late frame the game catches up by one frame at most, so one
            # is left out of the count.
            if answer["frames"] > 1:
                held = began + ahead + (answer["frames"] - 2) / FRAMES_PER_S
            if "--until no_overlay" in words and answer["matched"] is True:
                return held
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
    print_late_frame_counts(late)
    return late


def print_late_frame_counts(late: Sequence[LateFrame]) -> None:
    for part in LIMITS:
        inside = [f for f in late if f.part is part]
        longest = f", the longest {max(inside, key=lambda f: f.ms)}" if inside else ""
        print(f"late frames, {part}: {len(inside)}{longest}", flush=True)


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
    if (waits := counts[1]) > WAITS:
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

    There is no wait_rule: Direct3D 12 has no stand-in draws, so a draw waits for each pipeline that
    no earlier run made. A cold shader cache makes late frames (XboxXBERecomp#129), and a failure
    then says so.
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


@functools.cache
def client() -> Path:
    """The program recomp of the SDK, built once for each run of a check.

    A walk starts it for each step, and blood run looks at every source each time.
    """
    out = REPO / "out" / ("recomp.exe" if os.name == "nt" else "recomp")
    out.parent.mkdir(exist_ok=True)
    for command in (
        ["blood", "pkg", "fetch"],
        ["blood", "--frozen", "build", "recomp.main", "-o", str(out)],
    ):
        try:
            done = subprocess.run(
                command, cwd=REPO / "sdk", capture_output=True, text=True, check=False
            )
        except FileNotFoundError:
            raise WalkError("blood is not on PATH") from None
        if done.returncode != 0:
            if os.name == "nt" and "errno 13" in done.stderr:
                raise WalkError(f"{out} cannot be built, because another check runs it")
            raise WalkError(f"{' '.join(command)} failed: {done.stderr.strip()}")
    return out


def build_client_before_the_game() -> None:
    try:
        client()
    except WalkError as failure:
        raise SystemExit(f"FAIL: {failure}") from None


class Bridge:
    """recomp bridge for one game process. Every call and its reply go to log.

    stopped gives the reason when the game has exited or crashed, else None. It is asked while a
    call runs, so a crash fails the walk at once and not at the end of a long wait.
    """

    def __init__(self, pid: int, log: TextIO, stopped: Callable[[], str | None]) -> None:
        self.pid = pid
        self.log = log
        self.stopped = stopped
        self.started = time.monotonic()

    def run(self, *words: str) -> tuple[int, str]:
        """(exit code, reply) of one bridge call."""
        command = [str(client()), "bridge", *words, "--pid", str(self.pid)]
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
        self.log.write(
            f"[{at:7.2f} s] recomp bridge {' '.join(words)}  ({took:.2f} s, exit {code})\n"
        )
        self.log.write(f"  {reply}\n")
        self.log.flush()

    def call(self, *words: str) -> dict[str, Any]:
        code, reply = self.run(*words)
        if reason := self.stopped():
            raise WalkError(reason)
        if code != 0:
            raise WalkError(f"recomp bridge {' '.join(words)} failed: {reply}")
        return json.loads(reply)

    def matched(self, *words: str) -> bool:
        return self.call(*words).get("matched") is True

    def connect(self) -> None:
        """Poll status until the bridge answers."""
        client()
        end = time.monotonic() + BRIDGE_SECONDS
        while time.monotonic() < end:
            code, _ = self.run("status")
            if reason := self.stopped():
                raise WalkError(f"{reason} before its bridge answered")
            if code == 0:
                return
            time.sleep(BRIDGE_POLL_SECONDS)
        raise WalkError(f"the bridge of process {self.pid} did not answer in {BRIDGE_SECONDS} s")

    def frame(self, out: Path) -> dict[str, Any]:
        """Write the frame the game presents to out."""
        out.parent.mkdir(parents=True, exist_ok=True)
        return self.call("frame", str(out))


def wait_for_state(bridge: Bridge, state: str, end: float) -> bool:
    while (remaining := end - time.monotonic()) > 0:
        frames = math.ceil(min(remaining, 1) * FRAMES_PER_S)
        if bridge.matched("wait", "--until", state, "--frames", str(frames)):
            return True
    return False


def take(bridge: Bridge, step: Step) -> str:
    """Do one step. The text says how it went, a failure raises WalkError."""
    match step:
        case Wait(state, seconds):
            if not wait_for_state(bridge, state, time.monotonic() + seconds):
                raise WalkError(f"state {state} did not match in {seconds} s")
            return state
        case Press(button, state, retry_seconds, timeout_seconds):
            end = time.monotonic() + timeout_seconds
            presses = 0
            while time.monotonic() < end:
                presses += 1
                held = ("press", button, "--frames", str(PRESS_FRAMES), "--until", state)
                if bridge.matched(*held) or wait_for_state(
                    bridge, state, min(end, time.monotonic() + retry_seconds)
                ):
                    return f"{state} after {presses} presses of {button}"
            raise WalkError(f"state {state} did not match in {timeout_seconds} s")
        case Tap(button, times):
            for _ in range(times):
                bridge.call("press", button, "--frames", str(PRESS_FRAMES))
                time.sleep(GAP_SECONDS)
            return f"{times} presses of {button}"
        case Delay(seconds):
            time.sleep(seconds)
            return f"{seconds} s with no button"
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


HUD_HOUR = "u16@[0x3dce94]+0x420"
HUD_MINUTE = "u16@[0x3dce94]+0x42a"
SOUND_CLOCK = "u32@[0x3dfdc0]+0x14"
SHOT_HOLD = "u32@0x321810"
BRAKING_DISTANCE = "f32@0x309a04"
BRAKING_PART_LEFT = "f32@0x321824"
SPEED_RE = re.compile(r"speed: ([\d.]+) game seconds per second at ([\d.]+) fps")


def wait_for_morning(bridge: Bridge) -> None:
    print("Waiting for the first message at 6 AM after the dream", flush=True)
    end = time.monotonic() + 300
    while time.monotonic() < end:
        if bridge.matched("wait", "--until", "live_dialogue", "--frames", "60"):
            if bridge.matched("wait", "--until", f"{HUD_HOUR}==6", "--frames", "1"):
                return
            take(bridge, Tap("a", 1))
    raise WalkError("the dream did not reach the first morning message in 300 s")


def hud_rate(bridge: Bridge) -> float:
    elapsed = 0.0
    minutes = 0
    previous: int | None = None
    last_tick: float | None = None
    changed = time.monotonic()
    deadline = changed + 90
    while elapsed < 40:
        if time.monotonic() >= deadline:
            raise WalkError("the HUD clock did not run for 40 s in 90 s")
        if bridge.matched("wait", "--until", "live_dialogue", "--frames", "1"):
            take(bridge, Tap("a", 1))
            previous = last_tick = None
            continue
        if previous is None:
            previous = bridge.call("wait", "--until", f"{HUD_MINUTE}<60", "--frames", "1")["value"]
            if previous is None or not 0 <= previous < 60:
                raise WalkError(f"invalid HUD minute {previous}")
            changed = time.monotonic()
        reply = bridge.call("wait", "--until", f"{HUD_MINUTE}!={previous}", "--frames", "60")
        now = time.monotonic()
        if not reply["matched"]:
            if now - changed > 3 and not bridge.matched(
                "wait", "--until", "live_dialogue", "--frames", "1"
            ):
                raise WalkError(f"HUD clock stopped at minute {previous}")
            continue
        current = reply["value"]
        if last_tick is not None:
            minutes += (current - previous) % 60
            elapsed += now - last_tick
        last_tick = changed = now
        previous = current
    print(f"  HUD advanced {minutes} minutes in {elapsed:.2f} s", flush=True)
    return minutes / elapsed


def counter(bridge: Bridge, address: str) -> tuple[float, float]:
    value = bridge.call("wait", "--until", f"{address}>=0", "--frames", "1")["value"]
    if value is None:
        raise WalkError(f"the counter {address} has no value")
    return value, time.monotonic()


def sound_rate(bridge: Bridge) -> float:
    rates: list[float] = []
    ticks, at = counter(bridge, SOUND_CLOCK)
    for _ in range(5):
        time.sleep(1)
        next_ticks, next_at = counter(bridge, SOUND_CLOCK)
        rates.append((next_ticks - ticks) / (next_at - at))
        ticks, at = next_ticks, next_at
    return statistics.median(rates)


def shot_rate(bridge: Bridge) -> float:
    rates: list[float] = []
    for _ in range(5):
        if not bridge.matched("wait", "--until", f"{SHOT_HOLD}>=66", "--frames", "7200"):
            raise WalkError("the camera of the vehicle trip started no new shot in 7200 frames")
        first, first_at = counter(bridge, SHOT_HOLD)
        time.sleep(0.5)
        left, left_at = counter(bridge, SHOT_HOLD)
        rates.append((first - left) / (left_at - first_at))
    return statistics.median(rates)


def arrival_gap(bridge: Bridge) -> float:
    walk(bridge, TO_DESTINATION)
    if not bridge.matched("wait", "--until", "vehicle_arrived", "--frames", "14400"):
        raise WalkError("the vehicle of the trip did not arrive in 14400 frames")
    distance, _ = counter(bridge, BRAKING_DISTANCE)
    part, _ = counter(bridge, BRAKING_PART_LEFT)
    return distance * part


def set_limit(stage: Path, send: Callable[..., bool], cap: int) -> str:
    label = {1: "display", 0: "unlimited"}.get(cap, str(cap))
    print(f"Testing {label}", flush=True)
    if not send("open", f"fps_cap={cap}", "vsync=0", "save", "close"):
        raise WalkError(f"panel did not answer for {label}")
    with (stage / "settings.toml").open("rb") as file:
        saved = tomllib.load(file)
    if saved.get("fps_cap") != cap or saved.get("vsync") is not False:
        raise WalkError(f"panel did not set {label} with V-Sync off")
    return label


def check_rates(
    bridge: Bridge,
    stage: Path,
    lines: Callable[[], list[str]],
    send: Callable[..., bool],
    evidence: Path,
) -> bool:
    baseline = None
    passed = True
    for cap in (60, 30, 120, 144, 240, 1, 0):
        label = set_limit(stage, send, cap)
        mark = len(lines())
        rate = hud_rate(bridge)
        if baseline is None:
            baseline = rate
            bridge.frame(evidence / "speed-60.png")
        sound = sound_rate(bridge)
        samples = [m for line in lines()[mark:] if (m := SPEED_RE.search(line))][1:]
        if not samples:
            raise WalkError(f"no complete speed interval for {label}")
        speeds = [float(m[1]) for m in samples]
        fps = statistics.median(float(m[2]) for m in samples)
        console_fps = min(fps, 60)
        ok = (
            0.95 * baseline <= rate <= 1.05 * baseline
            and all(0.99 <= s <= 1.01 for s in speeds)
            # https://github.com/julian-perge/bustinout-recomp/issues/176
            and 0.95 * console_fps <= sound <= 1.05 * console_fps
        )
        print(
            f"{'PASS' if ok else 'FAIL'}: limit {label}, {fps:.1f} fps, "
            f"HUD {rate:.4f} min/s, game {min(speeds):.3f} to {max(speeds):.3f} s/s, "
            f"sound scripts {sound:.1f} ticks/s",
            flush=True,
        )
        passed &= ok
    return passed


def check_trip(bridge: Bridge, stage: Path, send: Callable[..., bool], evidence: Path) -> bool:
    set_limit(stage, send, 60)
    for _ in range(10):
        if not bridge.matched("wait", "--until", "live_dialogue", "--frames", "1"):
            break
        take(bridge, Tap("a", 1))
    try:
        walk(bridge, TO_TRIP)
    except WalkError as failure:
        raise WalkError(f"the vehicle trip of Free Play did not start: {failure}") from failure
    bridge.frame(evidence / "speed-trip.png")
    passed = True
    for cap in (60, 240):
        label = set_limit(stage, send, cap)
        rate = shot_rate(bridge)
        # https://github.com/julian-perge/bustinout-recomp/issues/176
        ok = 0.95 * 60 <= rate <= 1.05 * 60
        print(
            f"{'PASS' if ok else 'FAIL'}: limit {label}, "
            f"shot of the trip camera {rate:.1f} ticks/s",
            flush=True,
        )
        passed &= ok
    gap = arrival_gap(bridge)
    # https://github.com/julian-perge/bustinout-recomp/issues/176
    ok = 0 <= gap <= 0.025
    print(
        f"{'PASS' if ok else 'FAIL'}: limit {label}, the vehicle arrived {gap:.4f} units short",
        flush=True,
    )
    return passed and ok


def speed(
    pid: int,
    evidence: Path,
    stage: Path,
    lines: Callable[[], list[str]],
    send: Callable[..., bool],
    stopped: Callable[[], str | None],
) -> int:
    log = evidence / "speed-walk.log"
    note_walk(str(log))
    try:
        with log.open("w", encoding="utf-8") as out:
            bridge = Bridge(pid, out, stopped)
            walk(bridge, (*NEW_GAME, *FIRST_MESSAGE))
            wait_for_morning(bridge)
            bridge.frame(evidence / "speed-start.png")
            rates = check_rates(bridge, stage, lines, send, evidence)
            trip = check_trip(bridge, stage, send, evidence)
            return 0 if rates and trip else 1
    except WalkError as failure:
        print(f"FAIL: speed: {failure}", flush=True)
        return 1


def icon_logged(text: str) -> bool:
    found = re.findall(r"icon: .*", text)
    if sys.platform == "linux" and NO_ICON_PROTOCOL_LINE in found:
        print(
            f"PASS: this desktop lets no window set its icon: {NO_ICON_PROTOCOL_LINE}", flush=True
        )
        return True
    if ICON_LINE not in found:
        why = f"it says {found}" if found else "it has no icon line, so the SDK is too old"
        print(f"FAIL: the log does not say '{ICON_LINE}': {why}", flush=True)
        return False
    print(f"PASS: log line: {ICON_LINE}", flush=True)
    return True


def cursor_follows_panel(shown: Callable[[], bool | None], send: Callable[..., bool]) -> bool:
    says = {
        True: "shown",
        False: "hidden",
        None: "not in the bridge status, so the SDK is too old",
    }
    for command, want in (("close", False), ("open", True), ("close", False)):
        if not send(command):
            print(f"FAIL: the game did not take the panel command {command}", flush=True)
            return False
        end = time.monotonic() + CURSOR_SECONDS
        while (got := shown()) is not want and time.monotonic() < end:
            time.sleep(0.1)
        if got is not want:
            print(
                f"FAIL: after the panel command {command} the mouse cursor is {says[got]}, "
                f"expected {says[want]}",
                flush=True,
            )
            return False
    print("PASS: the mouse cursor shows only while the settings panel is open", flush=True)
    return True


def quits(
    process: subprocess.Popen[bytes], send: Callable[..., bool], text: Callable[[], str]
) -> bool:
    began = time.monotonic()
    send("quit")
    try:
        code = process.wait(timeout=max(0.0, began + QUIT_SECONDS - time.monotonic()))
    except subprocess.TimeoutExpired:
        print(
            f"FAIL: the game still runs {QUIT_SECONDS} s after the panel command quit", flush=True
        )
        return False
    seconds = time.monotonic() - began
    logged = "Exit (0)" in text()
    good = code == 0 and logged and seconds <= QUIT_SECONDS
    print(
        f"{'PASS' if good else 'FAIL'}: the panel command quit ended the game in {seconds:.1f} s "
        f"with exit code {code}, and the log {'has' if logged else 'does not have'} 'Exit (0)'",
        flush=True,
    )
    return good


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
    parser.add_argument("--log", type=Path, help="the file for the bridge calls (default stderr)")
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
