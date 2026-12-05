#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.15"
# dependencies = ["evdev; sys_platform == 'linux'"]
# ///
"""Drive the running port with a virtual keyboard, so a test can reach real gameplay.

There is no ydotool/wtype/xdotool on this box, and the game takes focus when it is
launched, so keys sent through a /dev/uinput virtual keyboard land in it. The host
sees them both as ImGui keys (F1/F2/F3) and through SDL_GetKeyboardState, which is
the keyboard-as-pad layer in src/common/input_kbm.cpp.

    tools/drive_keys.py START START A A RIGHT RIGHT RIGHT A A
    tools/drive_keys.py --delay 1.2 F1
    tools/drive_keys.py --wait 12 START           # wait before the first press

Token names are the pad actions, not key names: START ENTER A B UP DOWN LEFT RIGHT
F1 F2 F3 ESC TAB, plus SLEEP:<seconds>. The mapping is the one input_kbm.cpp
implements: Enter = Start, Space = A, Escape = B, arrows = D-pad, Tab = Back.
"""

import argparse
import importlib
import sys
import time
from types import ModuleType


def key_codes(e: ModuleType) -> dict[str, int]:
    return {
        "START": e.KEY_ENTER,
        "ENTER": e.KEY_ENTER,
        "A": e.KEY_SPACE,
        "B": e.KEY_ESC,
        "ESC": e.KEY_ESC,
        "BACK": e.KEY_TAB,
        "TAB": e.KEY_TAB,
        "UP": e.KEY_UP,
        "DOWN": e.KEY_DOWN,
        "LEFT": e.KEY_LEFT,
        "RIGHT": e.KEY_RIGHT,
        "F1": e.KEY_F1,
        "F2": e.KEY_F2,
        "F3": e.KEY_F3,
    }


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="press pad actions in the running port with a virtual keyboard (Linux only)",
        allow_abbrev=False,
    )
    parser.add_argument("--delay", type=float, default=0.9)
    parser.add_argument("--wait", type=float, default=0.0)
    parser.add_argument("tokens", nargs="*", metavar="TOKEN")
    args = parser.parse_intermixed_args(argv)
    delay: float = args.delay
    wait: float = args.wait
    tokens = [t.upper() for t in args.tokens]
    if not tokens:
        print(__doc__, file=sys.stderr)
        return 2
    if sys.platform != "linux":
        print("drive_keys.py works on Linux only: it needs evdev and /dev/uinput", file=sys.stderr)
        return 1

    evdev = importlib.import_module("evdev")
    e = evdev.ecodes
    keys = key_codes(e)

    unknown = [t for t in tokens if t not in keys and not t.startswith("SLEEP:")]
    if unknown:
        print(f"unknown token(s): {' '.join(unknown)}", file=sys.stderr)
        return 2

    with evdev.UInput({e.EV_KEY: sorted(set(keys.values()))}, name="simsbo-drive-kbd") as ui:
        time.sleep(max(wait, 1.0))  # the device needs a moment to be picked up
        for t in tokens:
            if t.startswith("SLEEP:"):
                time.sleep(float(t.split(":", 1)[1]))
                continue
            code = keys[t]
            ui.write(e.EV_KEY, code, 1)
            ui.syn()
            time.sleep(0.13)  # a real press, not a glitch
            ui.write(e.EV_KEY, code, 0)
            ui.syn()
            print(f"pressed {t}", flush=True)
            time.sleep(delay)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
