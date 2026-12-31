#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.15"
# dependencies = []
# ///
"""Measure if the camera and the menus of The Sims Bustin' Out keep their speed at a frame rate.

  camera_check.py --pid N --out 60.json
  camera_check.py --pid N --out 120.json --base 60.json

The game runs with XBE_BRIDGE=1 and XBE_VIRTUAL_PAD=<file>, and stands in the household after
household_walk.py --to-message. Set the frame limit before each call. The check holds the right
stick for the same real time and reads from the memory of the game how far the camera zoomed and
turned. Then it holds RIGHT in the pause menu and counts the moves. It talks through the bridge, and
holds the sticks through the file of the virtual pad, whose path it takes from the log of the game.

--out writes the numbers. --base compares them with the numbers of another run: each one must be
within the step of one frame of the slower run. A number that did not move fails too.
"""

import argparse
import importlib.util
import json
import re
import statistics
import struct
import sys
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

# The HUD at [0x310C54] (household_loaded in states.toml) holds the camera of player 1 at +0x130.
# sub_00015510 writes the distance and sub_00014230 the yaw in degrees.
HUD = 0x310C54
CAMERA = 0x130
DISTANCE = 0x3A0
YAW = 0x3A4
NEAREST = 0x308984
# The menus take a held direction in sub_000FD570, which stores the time of each move at +0x328 of
# the object at [0x310C28].
MENUS = 0x310C28
MOVED_AT = 0x328
# Slot 1 of the Flash handler stack (live_dialogue in states.toml): a message or the pause menu.
OVERLAY = 0x322E8C

ZOOM_S = 0.12
TURN_S = 0.5
# The menus repeat after 1.2 s and then each 0.16 s.
MENU_S = 2.0
MENU_HOLD_MAX_S = 2.1
# One hold can catch one frame more or less than its time, so the mean of these holds counts.
HOLDS = 5
WAIT_S = 10
CAMERA_FRAMES = 1

PATH_RE = re.compile(r"input: virtual pad attached, states come from (.+)")
STATE_RE = re.compile(r"\[\s*([\d.]+)\] input: virtual pad seq=(\d+) ")


class CheckError(Exception):
    """The game is not in a state that the check can measure."""


def load_drive() -> ModuleType:
    path = Path(__file__).resolve().parent.parent / "sdk" / "tools" / "xbe-drive.py"
    spec = importlib.util.spec_from_file_location("xbe_drive", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


drive = load_drive()


@dataclass(frozen=True)
class Numbers:
    fps: float
    zoom: float  # units of distance in ZOOM_S
    turn: float  # degrees in TURN_S
    menu_moves: float  # in MENU_S


class Game:
    def __init__(self, pid: int) -> None:
        self.session, _ = drive.choose(None, pid)
        log = Path(self.ask("status")["log"]).read_text(encoding="utf-8", errors="replace")
        if not (path := PATH_RE.search(log)):
            raise CheckError("the game has no virtual pad: start it with XBE_VIRTUAL_PAD=pad.txt")
        self.pad = Path(path[1].strip())
        self.seq = 0
        self.line = 0

    def ask(self, *words: str) -> dict[str, Any]:
        return drive.ask(self.session, list(words), WAIT_S)

    def u32(self, address: int) -> int:
        return struct.unpack("<I", self.read(address))[0]

    def f32(self, address: int) -> float:
        return struct.unpack("<f", self.read(address))[0]

    def read(self, address: int) -> bytes:
        return bytes.fromhex(self.ask("read", f"0x{address:x}", "4")["bytes"])

    def hold(self, state: str) -> float:
        """Give the virtual pad a state. Returns the time in the log at which the game took it."""
        # The game skips a state with the number of the one before, also from another run.
        self.seq = max(self.seq + 1, int(time.time() * 1000) % 10**9)
        self.pad.write_text(f"seq={self.seq} {state}\n", encoding="utf-8")
        end = time.monotonic() + WAIT_S
        while time.monotonic() < end:
            reply = self.ask("log", str(self.line))
            self.line = reply["next"]
            for line in reply["lines"]:
                if (taken := STATE_RE.match(line["text"])) and int(taken[2]) == self.seq:
                    return float(taken[1])
        raise CheckError(f"the game did not take a state from {self.pad}")

    def hold_for(self, state: str, seconds: float) -> float:
        """Hold a state for about that long. Returns how long the game held it."""
        began = self.hold(state)
        time.sleep(seconds)
        return self.hold("buttons=") - began

    def tap(self, button: str) -> None:
        self.ask("press", button, "8")
        self.ask("press", "none", "30")

    def fps(self) -> float:
        before = self.ask("status")
        time.sleep(1)
        after = self.ask("status")
        return (after["frames"] - before["frames"]) / (after["uptime_s"] - before["uptime_s"])


def overlay(game: Game, button: str, *, wanted: bool) -> None:
    """Press button until an overlay is open, or until none is."""
    end = time.monotonic() + WAIT_S
    while bool(game.u32(OVERLAY)) != wanted:
        if time.monotonic() > end:
            done = "open the pause menu" if wanted else "close the message or the pause menu"
            raise CheckError(f"{button} did not {done}")
        game.tap(button)


def zoomed(game: Game, camera: int) -> float:
    """How far the camera moves away from the nearest view while the stick is held for ZOOM_S."""
    nearest = game.f32(NEAREST)
    game.hold("ry=-32768")
    end = time.monotonic() + WAIT_S
    while game.f32(camera + DISTANCE) != nearest:
        if time.monotonic() > end:
            raise CheckError("the camera did not zoom in to its nearest view")
    game.hold("buttons=")
    game.ask("press", "none", "4")
    held = game.hold_for("ry=32767", ZOOM_S)
    game.ask("press", "none", "4")
    return (game.f32(camera + DISTANCE) - nearest) * ZOOM_S / held


def turned(game: Game, camera: int) -> float:
    """How many degrees the camera turns while the stick is held for TURN_S."""
    # The game drops the rest of the step that passes 0 or 360 degrees.
    before = game.f32(camera + YAW)
    way = 1 if before < 180 else -1
    held = game.hold_for(f"rx={32767 * way}", TURN_S)
    game.ask("press", "none", "4")
    return (game.f32(camera + YAW) - before) * way * TURN_S / held


def menu_moves(game: Game) -> int:
    """How many moves the pause menu makes while RIGHT is held for MENU_S. START is A in it."""
    overlay(game, "start", wanted=True)
    moved_at = game.u32(MENUS) + MOVED_AT
    last, moves = game.f32(moved_at), 0
    began = game.hold("buttons=dpright")
    end = time.monotonic() + MENU_S
    while time.monotonic() < end:
        now = game.f32(moved_at)
        moves += now != last
        last = now
        time.sleep(0.005)
    held = game.hold("buttons=") - began
    if held > MENU_HOLD_MAX_S:
        raise CheckError(f"RIGHT was held for {held:.2f} s and not for {MENU_S} s")
    overlay(game, "b", wanted=False)
    return moves


def measure(game: Game) -> Numbers:
    if not game.u32(HUD):
        raise CheckError("the game is not in a household")
    camera = game.u32(game.u32(HUD) + CAMERA)

    def mean_of(how_far: Callable[[Game, int], float]) -> float:
        moves = []
        while len(moves) < HOLDS:
            overlay(game, "a", wanted=False)
            move = how_far(game, camera)
            # A message that opened during the hold stops the game.
            if not game.u32(OVERLAY):
                moves.append(move)
        return statistics.fmean(moves)

    overlay(game, "a", wanted=False)
    return Numbers(game.fps(), mean_of(zoomed), mean_of(turned), menu_moves(game))


def compare(now: Numbers, base: Numbers) -> bool:
    """Each number is within the step of one frame of the slower run."""
    frame = 1 / min(now.fps, base.fps)
    same = True
    for name, here, there, step in (
        ("zoom", now.zoom, base.zoom, CAMERA_FRAMES * base.zoom / ZOOM_S * frame),
        ("turn", now.turn, base.turn, CAMERA_FRAMES * base.turn / TURN_S * frame),
        ("menu moves", now.menu_moves, base.menu_moves, 1),
    ):
        good = there > 0 and abs(here - there) <= step
        same &= good
        print(
            f"{'PASS' if good else 'FAIL'}: {name}: {here:.2f} at {now.fps:.0f} fps, {there:.2f} "
            f"at {base.fps:.0f} fps, one frame is {step:.2f}",
            flush=True,
        )
    return same


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--pid", type=int, required=True, help="the process of the game")
    parser.add_argument("--out", type=Path, help="write the numbers to this file")
    parser.add_argument("--base", type=Path, help="compare with the numbers in this file")
    args = parser.parse_args()
    try:
        numbers = measure(Game(args.pid))
    except (CheckError, drive.DriveError, OSError) as failure:
        print(f"FAIL: camera check: {failure}", flush=True)
        return 1
    text = json.dumps(asdict(numbers))
    print(text, flush=True)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
    if args.base:
        base = Numbers(**json.loads(args.base.read_text(encoding="utf-8")))
        return 0 if compare(numbers, base) else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
