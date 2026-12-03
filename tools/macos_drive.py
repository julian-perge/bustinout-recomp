#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.14"
# dependencies = ["numpy", "pillow"]
# ///
"""Drive the macOS build for tools/check_macos.sh and judge what it shows.

  macos_drive.py household --bin BIN --stage DIR --evidence DIR
  macos_drive.py pad       --bin BIN --stage DIR --evidence DIR
  macos_drive.py frame FILE

The game is its own camera and its own input device here: XBE_CAPTURE_EVERY writes a folder
for a frame (final.bmp, the picture it presents, and frame.txt, one line per draw), SIMSBO_STEP
sends pad pulses, XBE_VIRTUAL_PAD attaches a virtual SDL gamepad and XBE_PAD_TRACE logs the
XINPUT state the game reads. macOS asks the owner for Screen Recording and Accessibility
permission before screencapture or synthetic key events work, and this check must run unattended.

Each run uses a fresh stage folder: a copy of the binary with an empty hard disk beside it, so
the walk always starts with no save.
"""
import argparse
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

# A frame counts as a picture, not a black or flat screen, when all three hold.
MIN_LIT_FRACTION = 0.50   # share of pixels with luma above 24
MIN_MEAN_LUMA = 20.0
MIN_COLOURS = 1000
# docs/playtest.md: a movie is 1 draw per frame, the title 6 to 8, the main menu 55,
# Create-a-Sim 328 to 480 and a loaded household more than 2000.
TITLE_MAX_DRAWS = 25
MENU_MIN_DRAWS = 40
HOUSE_MIN_DRAWS = 1000

DRAW_RE = re.compile(r"^\d+ draw ", re.M)
TRAP_RE = re.compile(r"guest trap|signal \d+|failed to start|could not reserve")


def say(text):
    print(text, flush=True)


def load(path):
    return np.asarray(Image.open(path).convert("RGB")).astype(int)


def frame_stats(img):
    luma = img[:, :, 0] * 0.299 + img[:, :, 1] * 0.587 + img[:, :, 2] * 0.114
    packed = (img[::2, ::2, 0] << 16) | (img[::2, ::2, 1] << 8) | img[::2, ::2, 2]
    return {
        "lit": float((luma > 24).mean()),
        "mean": float(luma.mean()),
        "colours": int(len(np.unique(packed))),
        "size": f"{img.shape[1]}x{img.shape[0]}",
    }


def picture_verdict(img):
    """(True, text) when the frame is a picture, (False, reason) when it is black or flat."""
    s = frame_stats(img)
    text = f"{s['size']}, lit {s['lit']:.2f}, mean luma {s['mean']:.1f}, {s['colours']} colours"
    if s["lit"] < MIN_LIT_FRACTION:
        return False, f"black frame ({text}; lit must be at least {MIN_LIT_FRACTION})"
    if s["mean"] < MIN_MEAN_LUMA:
        return False, f"dark frame ({text}; mean luma must be at least {MIN_MEAN_LUMA})"
    if s["colours"] < MIN_COLOURS:
        return False, f"flat frame ({text}; needs at least {MIN_COLOURS} colours)"
    return True, text


def trim_bars(img):
    """The game picture without the black bars the present leaves around it, or None."""
    lit = img.sum(axis=2) > 60
    cols = np.where(lit.mean(axis=0) > 0.08)[0]
    rows = np.where(lit.mean(axis=1) > 0.08)[0]
    if len(cols) < 50 or len(rows) < 50:
        return None
    return img[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]


def classify(img):
    """One word for the screen: intro, blue, name, cas, question, house or dialogue.

    The colour facts are the ones tools/classify_screen.py measured on the Linux build.
    "intro" is any frame with no user interface: a movie, a black frame or a loading screen.
    "blue" is the title, the main menu and Select Save.
    """
    pic = trim_bars(img)
    if pic is None or pic.shape[0] < 50:
        return "intro"
    ph, pw, _ = pic.shape

    def reg(fx0, fy0, fx1, fy1):
        return pic[int(ph * fy0):int(ph * fy1), int(pw * fx0):int(pw * fx1)]

    def mean(r):
        return r.reshape(-1, 3).mean(axis=0)

    def bluefrac(r):
        return float(((r[:, :, 2] > 140) & (r[:, :, 2] > r[:, :, 0] + 40)).mean())

    def whitefrac(r):
        return float((r.min(axis=2) > 180).mean())

    centre = reg(0.35, 0.35, 0.65, 0.65)
    lowmid = reg(0.30, 0.60, 0.70, 0.95)
    clock = reg(0.84, 0.0, 0.99, 0.09)
    cm, pm = mean(centre), float(pic.reshape(-1, 3).mean())
    if cm[0] > cm[2] + 80 and cm[0] > 150:
        return "intro"
    left = mean(reg(0.02, 0.30, 0.20, 0.80))
    if pm < 100 and bluefrac(clock) > 0.015:
        return "dialogue" if bluefrac(centre) > 0.5 else "house"
    if left[0] > left[2] + 25:
        if bluefrac(centre) > 0.6:
            return "name" if whitefrac(lowmid) > 0.04 else "question"
        return "cas"
    if bluefrac(centre) > 0.6:
        return "dialogue" if pm < 100 else "blue"
    if cm[0] > cm[2] + 25:
        return "cas"
    if bluefrac(lowmid) > 0.5:
        return "blue"
    return "intro"


class Game:
    """One run of the built game in a fresh stage folder."""

    def __init__(self, binary, stage, extra_env):
        self.binary = Path(binary).resolve()
        self.stage = Path(stage).resolve()
        allowed = (Path(__file__).resolve().parent.parent / "out" / "check").resolve()
        if self.stage == allowed or not self.stage.is_relative_to(allowed):
            raise SystemExit(f"refusing to wipe a stage folder that is not inside {allowed}: {self.stage}")
        self.proc = self.awake = None
        shutil.rmtree(self.stage, ignore_errors=True)
        self.stage.mkdir(parents=True)
        self.exe = self.stage / self.binary.name
        # An APFS clone: the game looks for its hard disk, logs and settings beside the executable.
        if subprocess.run(["/bin/cp", "-c", str(self.binary), str(self.exe)]).returncode != 0:
            shutil.copy2(self.binary, self.exe)
        cache = self.binary.parent / "shadercache"
        cache.mkdir(exist_ok=True)
        (self.stage / "shadercache").symlink_to(cache)
        (self.stage / "settings.toml").write_text(
            'display_mode = "windowed"\nwidth = 1280\nheight = 960\nfps_cap = 60\nvsync = true\n')
        self.step = self.stage / "step.txt"
        self.step.write_text("NONE")
        self.vpad = self.stage / "vpad.txt"
        self.cap = self.stage / "cap"
        self.log = self.stage / "run.log"
        # Switches from the caller's shell that would press buttons, load the validation layer or flood the log.
        env = {k: v for k, v in os.environ.items()
               if k not in ("SIMSBO_AUTOSTART", "SIMSBO_STEP", "XBE_VK_DEBUG", "XBE_VK_DEBUG_DRAW", "XBE_VIRTUAL_PAD")}
        self.cap.mkdir()
        env.update({"XBE_MUTE": "1", "XBE_CAPTURE_DIR": str(self.cap), "XBE_CAPTURE_EVERY": "60"})
        env.update(extra_env)
        self.logf = open(self.log, "wb")
        self.proc = subprocess.Popen([str(self.exe)], cwd=self.stage, env=env, stdout=self.logf,
                                     stderr=subprocess.STDOUT)
        try:
            # The owner can be away: keep the display awake so the window server keeps presenting.
            self.awake = subprocess.Popen(["caffeinate", "-dimsu", "-w", str(self.proc.pid)])
        except BaseException:
            self.stop()
            raise
        self.started = time.time()
        say(f"launched {self.exe} (pid {self.proc.pid}), log {self.log}")

    def alive(self):
        return self.proc.poll() is None

    def text(self):
        try:
            return self.log.read_text(errors="replace")
        except OSError:
            return ""

    def lines(self):
        return self.text().splitlines()

    def trapped(self):
        for line in self.lines():
            if TRAP_RE.search(line):
                return line
        return None

    def captures(self):
        """The capture folders that are completely written, oldest first. Old ones are deleted."""
        dirs = sorted(d for d in self.cap.iterdir() if d.is_dir())
        # The game writes final.bmp last, so the newest folder can still be in writing.
        done = [d for d in dirs[:-1] if (d / "final.bmp").exists()]
        for old in done[:-12]:
            shutil.rmtree(old, ignore_errors=True)
        return done[-12:]

    def draws(self, last=1):
        """Draw calls of the newest captured frames, one number per frame."""
        found = []
        for d in self.captures()[-last:]:
            try:
                found.append(len(DRAW_RE.findall((d / "frame.txt").read_text(errors="replace"))))
            except OSError:
                pass
        return found

    def frame(self):
        """The newest captured picture, or None."""
        done = self.captures()
        return done[-1] / "final.bmp" if done else None

    def press(self, token, hold=2.0):
        self.step.write_text(token)
        time.sleep(hold)
        self.step.write_text("NONE")

    def stop(self):
        if self.alive():
            self.proc.send_signal(signal.SIGTERM)
            try:
                self.proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        if self.awake:
            self.awake.kill()
        self.logf.close()


def save_png(bmp, png):
    png.parent.mkdir(parents=True, exist_ok=True)
    Image.open(bmp).convert("RGB").save(png)
    return picture_verdict(load(png))


def observe(game):
    """(state, draws per frame, frame path). The state adds the draw count to the colour facts."""
    path = game.frame()
    draws = (game.draws() or [0])[-1]
    if path is None:
        return "noframe", draws, None
    try:
        state = classify(load(path))
    except OSError:
        return "noframe", draws, None
    if state == "blue":
        state = "title" if draws < TITLE_MAX_DRAWS else "menu"
    return state, draws, path


def walk_to_household(game, evidence, attempt):
    """True when the walk reached a loaded household and its frame was saved."""
    deadline = time.time() + 480
    last_press, last_state = 0.0, None
    past_menus = cas_right = False
    house_since = None
    while time.time() < deadline:
        if not game.alive():
            say(f"FAIL: the game exited with code {game.proc.returncode} during the walk")
            return False
        if line := game.trapped():
            say(f"FAIL: the game log reports a crash: {line.strip()}")
            return False
        state, draws, path = observe(game)
        if state != last_state:
            say(f"  [{time.time() - game.started:6.1f} s] screen: {state}, {draws} draws per frame")
            last_state = state
            if path is not None:
                shutil.copy2(path, game.stage / f"walk_{attempt}_{state}.bmp")
        now = time.time()
        if state == "house" and draws >= HOUSE_MIN_DRAWS:
            house_since = house_since or now
            recent = game.draws(5)
            if now - house_since >= 6 and len(recent) == 5 and min(recent) >= HOUSE_MIN_DRAWS:
                ok, text = save_png(path, evidence / "household.png")
                if not ok:
                    say(f"FAIL: the household frame is not a picture: {text}")
                    return False
                say(f"PASS: loaded household, {recent} draws in the last 5 captured frames")
                say(f"PASS: household frame is a picture ({text})")
                say(f"PASS: wrote {evidence / 'household.png'}")
                return True
        else:
            house_since = None
        if now - last_press < 4.0:
            time.sleep(0.5)
            continue
        if state in ("cas", "question", "name"):
            past_menus = True
        if state in ("intro", "title") and not past_menus:
            game.press("START")
        elif state in ("menu", "name", "question", "dialogue"):
            game.press("A")
        elif state == "cas":
            if not cas_right:
                game.press("RIGHTx3")
                cas_right = True
            else:
                game.press("A")
        else:
            time.sleep(0.5)
            continue
        last_press = time.time()
    say(f"FAIL: no loaded household after 480 s (last screen: {last_state})")
    return False


def household(args):
    evidence = Path(args.evidence).resolve()
    (evidence / "household.png").unlink(missing_ok=True)
    for attempt in (1, 2, 3):
        say(f"--- household walk, attempt {attempt} of 3 ---")
        game = Game(args.bin, args.stage, {"SIMSBO_STEP": "step.txt"})
        try:
            ok = walk_to_household(game, evidence, attempt)
        finally:
            game.stop()
        shutil.copy2(game.log, evidence / "household.log")
        if ok:
            return 0
    return 1


BUTTON_BITS = {"dpup": 0x01, "dpdown": 0x02, "dpleft": 0x04, "dpright": 0x08,
               "start": 0x10, "back": 0x20, "leftstick": 0x40, "rightstick": 0x80}
# The console pad has six analog buttons: A B X Y black white. SDL's shoulders stand in for the last two.
ANALOG_INDEX = {"a": 0, "b": 1, "x": 2, "y": 3, "rightshoulder": 4, "leftshoulder": 5}
NEUTRAL = {"buttons": [], "lx": 0, "ly": 0, "rx": 0, "ry": 0, "lt": 0, "rt": 0}
TRACE_RE = re.compile(r"xapi: pad port=(\d) packet=(\d+) wButtons=0x([0-9A-Fa-f]{4}) analog=((?:[0-9A-Fa-f]{2} ?){8})"
                      r" lx=(-?\d+) ly=(-?\d+) rx=(-?\d+) ry=(-?\d+)")


def pad_states():
    states = [dict(NEUTRAL, buttons=[b]) for b in list(ANALOG_INDEX) + list(BUTTON_BITS)]
    for axis in ("lx", "ly", "rx", "ry"):
        for value in (32767, -32768, 16384, -16384):
            states.append(dict(NEUTRAL, **{axis: value}))
    for trigger in ("lt", "rt"):
        for value in (32767, 16384):
            states.append(dict(NEUTRAL, **{trigger: value}))
    states.append({"buttons": ["a", "start", "dpleft"], "lx": -32768, "ly": 0, "rx": 0, "ry": 32767, "lt": 0, "rt": 32767})
    return states


def stick_ok(guest, sdl):
    if sdl == 0:
        return abs(guest) <= 1
    if sdl >= 32767:
        return guest >= 30000
    if sdl <= -32767:  # a y axis arrives here negated, so SDL's 32767 is -32767
        return guest <= -30000
    return 8000 <= guest <= 20000 if sdl > 0 else -20000 <= guest <= -8000


def trigger_ok(guest, sdl):
    if sdl == 0:
        return guest == 0
    if sdl >= 32767:
        return guest == 255
    return 100 <= guest <= 140


def report_matches(report, state):
    """The XINPUT report holds exactly what the SDL state says, and nothing else."""
    want_buttons = 0
    for b in state["buttons"]:
        want_buttons |= BUTTON_BITS.get(b, 0)
    if report["buttons"] != want_buttons:
        return False
    for name, index in ANALOG_INDEX.items():
        if report["analog"][index] != (0xFF if name in state["buttons"] else 0):
            return False
    # SDL's stick y grows downward and the console's grows upward.
    return (trigger_ok(report["analog"][6], state["lt"]) and trigger_ok(report["analog"][7], state["rt"])
            and stick_ok(report["lx"], state["lx"]) and stick_ok(report["ly"], -state["ly"] if state["ly"] != -32768 else 32767)
            and stick_ok(report["rx"], state["rx"]) and stick_ok(report["ry"], -state["ry"] if state["ry"] != -32768 else 32767))


def parse_trace(line):
    m = TRACE_RE.search(line)
    if not m:
        return None
    return {"port": int(m.group(1)), "buttons": int(m.group(3), 16),
            "analog": [int(x, 16) for x in m.group(4).split()],
            "lx": int(m.group(5)), "ly": int(m.group(6)), "rx": int(m.group(7)), "ry": int(m.group(8)),
            "line": line.strip()}


def describe(state):
    parts = list(state["buttons"]) + [f"{k}={state[k]}" for k in ("lx", "ly", "rx", "ry", "lt", "rt") if state[k]]
    return "+".join(parts) if parts else "neutral"


class VirtualPad:
    def __init__(self, game):
        self.game = game
        self.seq = 0

    def send(self, state, timeout=5.0):
        """Write one state and wait until the game says it applied it. Returns the log length then, or None."""
        self.seq += 1
        fields = " ".join(f"{k}={state[k]}" for k in ("lx", "ly", "rx", "ry", "lt", "rt"))
        tmp = self.game.vpad.with_suffix(".tmp")
        tmp.write_text(f"seq={self.seq} buttons={','.join(state['buttons'])} {fields}\n")
        tmp.replace(self.game.vpad)
        ack = f"input: virtual pad seq={self.seq} "
        end = time.time() + timeout
        while time.time() < end:
            lines = self.game.lines()
            for i, line in enumerate(lines):
                if ack in line:
                    return i
            time.sleep(0.05)
        return None

    def expect(self, state, port, timeout=5.0):
        """Send a state. Returns the trace line that shows it in the XINPUT report, or None."""
        if self.send(state) is None:
            return None
        # The game logs a report only when it differs from the one before, so the newest line of the port is the
        # report the game holds now. It can lag the state by a frame or two.
        end = time.time() + timeout
        while time.time() < end:
            time.sleep(0.05)
            reports = [r for r in map(parse_trace, self.game.lines()) if r and r["port"] == port]
            if reports and report_matches(reports[-1], state):
                return reports[-1]["line"]
        return None


def pad(args):
    evidence = Path(args.evidence).resolve()
    for name in ("pad-trace.txt", "pad-menu.png", "pad-real-seen.txt"):
        (evidence / name).unlink(missing_ok=True)
    game = Game(args.bin, args.stage, {"XBE_VIRTUAL_PAD": "vpad.txt", "XBE_PAD_TRACE": "1"})
    try:
        return pad_run(game, evidence)
    finally:
        game.stop()
        shutil.copy2(game.log, evidence / "pad.log")
        other_controllers(game, evidence)


def other_controllers(game, evidence):
    """A real controller that was awake during the run: say so, and keep its lines as evidence."""
    lines = game.lines()
    plugged = [l.strip() for l in lines if "input: controller" in l and "virtual" not in l]
    if not plugged:
        say("NOTE: no real controller was connected during this run")
        return
    ports = {int(m.group(1)) - 1 for l in plugged if (m := re.search(r"controller (\d) plugged in", l))}
    reports = [r for r in map(parse_trace, lines) if r and r["port"] in ports]
    active = [r["line"] for r in reports if r["buttons"] or any(r["analog"])]
    out = evidence / "pad-real-seen.txt"
    out.write_text("\n".join(plugged + [f"{len(reports)} XINPUT reports from it reached the game, {len(active)} with a button down:"]
                             + active[:40]) + "\n")
    say(f"NOTE: the game saw a real controller: {plugged[0]} ({len(reports)} reports, {len(active)} with a button down): {out}")


def other_buttons(game, port, since):
    """Reports from any other port with a button down, in the log lines from index since."""
    return [r["line"] for r in map(parse_trace, game.lines()[since:])
            if r and r["port"] != port and (r["buttons"] or any(r["analog"][:6]))]


def wait_for(game, pattern, timeout):
    end = time.time() + timeout
    rx = re.compile(pattern)
    while time.time() < end and game.alive():
        for line in game.lines():
            if m := rx.search(line):
                return m
        time.sleep(0.2)
    return None


def pad_run(game, evidence):
    vpad = VirtualPad(game)
    m = wait_for(game, r"input: controller (\d) plugged in: (.*virtual.*)", 60)
    if not m:
        say("FAIL: the game did not open a virtual SDL gamepad (no 'input: controller N plugged in' line for it)")
        return 1
    port = int(m.group(1)) - 1
    say(f"PASS: SDL gamepad opened on port {port}: {m.group(2).strip()}")
    if not wait_for(game, rf"xapi: pad port={port} ", 90):
        say(f"FAIL: the game never read port {port} through XInputGetState")
        return 1
    say(f"PASS: the game reads port {port} through XInputGetState")
    trace, failed = [], []
    for state in pad_states():
        name = describe(state)
        if vpad.expect(NEUTRAL, port) is None:
            failed.append(f"{name}: the pad did not return to neutral first")
            continue
        line = vpad.expect(state, port)
        if line is None:
            failed.append(name)
            trace.append(f"{name}: NOT SEEN")
        else:
            trace.append(f"{name}: {line}")
    vpad.expect(NEUTRAL, port)
    (evidence / "pad-trace.txt").write_text("\n".join(trace) + "\n")
    total = len(pad_states())
    if failed:
        say(f"FAIL: {len(failed)} of {total} pad states did not reach the XINPUT report: {'; '.join(failed)}")
        say("last pad lines of the game log:")
        for line in [l for l in game.lines() if "pad" in l][-8:]:
            say("  " + line.strip())
        return 1
    say(f"PASS: {total} of {total} pad states reached the XINPUT report (buttons, sticks, triggers): {evidence / 'pad-trace.txt'}")

    # The game acts on the pad: START from the virtual pad alone leaves the title for the main menu.
    deadline = time.time() + 240
    seen_title = False
    since = len(game.lines())
    while time.time() < deadline:
        if not game.alive():
            say(f"FAIL: the game exited with code {game.proc.returncode}")
            return 1
        state, draws, path = observe(game)
        recent = game.draws(3)
        if recent and recent[-1] < TITLE_MAX_DRAWS:
            seen_title = True
        if pressed := other_buttons(game, port, since):
            say(f"FAIL: another controller pressed a button during the START test, so the test proves nothing: {pressed[0]}")
            say("      Leave the real pad alone while this check runs, then run it again.")
            return 1
        if seen_title and len(recent) == 3 and min(recent) >= MENU_MIN_DRAWS and path is not None:
            ok, text = save_png(path, evidence / "pad-menu.png")
            if not ok:
                say(f"FAIL: the frame after START is not a picture: {text}")
                return 1
            say(f"PASS: START from the virtual pad took the game past the title: {recent} draws per frame, screen '{state}'")
            say(f"PASS: wrote {evidence / 'pad-menu.png'} ({text})")
            return 0
        if state in ("intro", "title", "noframe"):
            vpad.send(dict(NEUTRAL, buttons=["start"]))
            time.sleep(0.3)
            vpad.send(NEUTRAL)
        time.sleep(3)
    say("FAIL: START from the virtual pad did not take the game from the title to the main menu in 240 s")
    return 1


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="mode", required=True)
    for mode in ("household", "pad"):
        p = sub.add_parser(mode)
        p.add_argument("--bin", required=True)
        p.add_argument("--stage", required=True)
        p.add_argument("--evidence", required=True)
    f = sub.add_parser("frame")
    f.add_argument("file")
    args = ap.parse_args()
    # A kill or a closed terminal must run the finally blocks, which stop the game.
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda number, frame: sys.exit(128 + number))
    if args.mode == "frame":
        img = load(args.file)
        ok, text = picture_verdict(img)
        say(f"{classify(img)}: {'picture' if ok else 'NOT a picture'} ({text})")
        return 0 if ok else 1
    return household(args) if args.mode == "household" else pad(args)


if __name__ == "__main__":
    sys.exit(main())
