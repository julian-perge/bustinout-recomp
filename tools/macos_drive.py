#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.15"
# dependencies = ["numpy", "pillow", "pyobjc-framework-Quartz; sys_platform == 'darwin'"]
# ///
"""Drive the macOS build for tools/check_macos.sh and judge what it shows.

  macos_drive.py household  --bin BIN --stage DIR --evidence DIR
  macos_drive.py pad        --bin BIN --stage DIR --evidence DIR
  macos_drive.py firststart --bin BIN --stage DIR --evidence DIR
  macos_drive.py interrupt  --bin BIN --stage DIR --evidence DIR
  macos_drive.py quarantine --bin BIN --stage DIR --evidence DIR
  macos_drive.py tools      --bin BIN --stage DIR --evidence DIR
  macos_drive.py update     --bin BIN --stage DIR --evidence DIR
  macos_drive.py display    --bin BIN --stage DIR --evidence DIR
  macos_drive.py frame FILE

household and pad run the game with the game code library that build.sh made. firststart,
interrupt and quarantine run it as a player gets it: the executable and the compiler folder,
no library, so the first start builds the game code from the disc files. quarantine marks
those files as a browser download does. tools hides the compiler of the Mac from the game at
first, as on a Mac without Apple's Command Line Tools, and then has the game delete its compiler
folder from the ready page. update changes files of the compiler folder after a first start, as
a newer release does when it is unpacked over the game. display walks into a loaded household
and changes the aspect ratio, ultrawide and resolution rows of the F1 panel there (SIMSBO_PANEL).
It checks the place and size of the picture in the window after each change (XBE_CAPTURE_PRESENT),
that the panel has no HDR row, that an hdr setting is logged as without effect, and that Save
writes the rows to settings.toml and keeps the HDR keys.

household walks with household_walk.py, through the bridge of the game (XBE_BRIDGE): xbe-drive
presses that stop when a state of tools/states.toml holds (SIMSBO_STATES names another file),
then the first message of the household, then xbe-drive frame. The xbe-drive calls and replies
go to <evidence>/household-walk.log. The other modes walk with the pad pulses below.

SIMSBO_SETTINGS holds lines that every mode but display adds to the settings.toml of its runs, for
example SIMSBO_SETTINGS='aspect_ratio = "21:9"'.

The game is its own camera and its own input device here: XBE_CAPTURE_EVERY writes a folder
for a frame (final.bmp, the picture it presents, and frame.txt, one line per draw), SIMSBO_STEP
sends pad pulses, XBE_VIRTUAL_PAD attaches a virtual SDL gamepad and XBE_PAD_TRACE logs the
XINPUT state the game reads. macOS asks the owner for Screen Recording and Accessibility
permission before screencapture or synthetic key events work, and this check must run unattended.

Each run uses a fresh stage folder: a copy of the binary with an empty hard disk beside it, so
the walk always starts with no save.
"""

import argparse
import contextlib
import importlib
import itertools
import json
import os
import re
import shutil
import signal
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, TypedDict

import household_walk
import numpy as np
from numpy.typing import NDArray
from PIL import Image

type Picture = NDArray[np.int_]
type PerfSample = dict[str, float]


class FrameStats(TypedDict):
    lit: float
    mean: float
    colours: int
    size: str


class PadState(TypedDict):
    buttons: list[str]
    lx: int
    ly: int
    rx: int
    ry: int
    lt: int
    rt: int


class PadReport(TypedDict):
    port: int
    buttons: int
    analog: list[int]
    lx: int
    ly: int
    rx: int
    ry: int
    line: str


# A frame counts as a picture, not a black or flat screen, when all three hold.
MIN_LIT_FRACTION = 0.50  # share of pixels with luma above 24
MIN_MEAN_LUMA = 20.0
MIN_COLOURS = 1000
# docs/playtest.md: a movie is 1 draw per frame, the title 6 to 8, the main menu 55,
# Create-a-Sim 328 to 480 and a loaded household more than 2000.
TITLE_MAX_DRAWS = 25
MENU_MIN_DRAWS = 40
HOUSE_MIN_DRAWS = 1000

DRAW_RE = re.compile(r"^\d+ draw ", re.MULTILINE)
TRAP_RE = re.compile(r"guest trap|signal \d+|failed to start|could not reserve")
CAPTURED_RE = re.compile(r"\[\s*([\d.]+)\] \w+: frame captured to (\S+)")
CAPTURE_SETTLE_SECONDS = 0.7
# The colours of the first-start window (sdk/runtime/app/game_code_sdl.cpp).
BAR_FULL = (145, 158, 130)
BAR_EMPTY = (28, 33, 26)


WINDOW_SETTINGS = (
    'display_mode = "windowed"\nwidth = {width}\nheight = {height}\nfps_cap = 60\nvsync = true\n'
)


def say(text: str) -> None:
    print(text, flush=True)


def load(path: Path) -> Picture:
    return np.asarray(Image.open(path).convert("RGB")).astype(int)


def frame_stats(img: Picture) -> FrameStats:
    luma = img[:, :, 0] * 0.299 + img[:, :, 1] * 0.587 + img[:, :, 2] * 0.114
    packed = (img[::2, ::2, 0] << 16) | (img[::2, ::2, 1] << 8) | img[::2, ::2, 2]
    return {
        "lit": float((luma > 24).mean()),
        "mean": float(luma.mean()),
        "colours": len(np.unique(packed)),
        "size": f"{img.shape[1]}x{img.shape[0]}",
    }


def picture_verdict(img: Picture) -> tuple[bool, str]:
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


def trim_bars(img: Picture) -> Picture | None:
    """The game picture without the black bars the present leaves around it, or None."""
    lit = img.sum(axis=2) > 60
    cols = np.where(lit.mean(axis=0) > 0.08)[0]
    rows = np.where(lit.mean(axis=1) > 0.08)[0]
    if len(cols) < 50 or len(rows) < 50:
        return None
    return img[rows[0] : rows[-1] + 1, cols[0] : cols[-1] + 1]


def classify(img: Picture) -> str:
    """One word for the screen: intro, blue, name, cas, question, house or dialogue.

    The colour facts are the ones tools/classify_screen.py measured on the Linux build.
    "intro" is any frame with no user interface: a movie, a black frame or a loading screen.
    "blue" is the title, the main menu and Select Save.
    """
    pic = trim_bars(img)
    if pic is None or pic.shape[0] < 50:
        return "intro"
    ph, pw, _ = pic.shape

    def reg(fx0: float, fy0: float, fx1: float, fy1: float) -> Picture:
        return pic[int(ph * fy0) : int(ph * fy1), int(pw * fx0) : int(pw * fx1)]

    def mean(r: Picture) -> NDArray[np.float64]:
        return r.reshape(-1, 3).mean(axis=0)

    def bluefrac(r: Picture) -> float:
        return float(((r[:, :, 2] > 140) & (r[:, :, 2] > r[:, :, 0] + 40)).mean())

    def whitefrac(r: Picture) -> float:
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


def clone(source: Path, target: Path) -> None:
    """An APFS clone, which takes no disk space and keeps the file's time, else a copy."""
    if subprocess.run(["/bin/cp", "-cR", str(source), str(target)], check=False).returncode != 0:
        if source.is_dir():
            shutil.copytree(source, target, symlinks=True)
        else:
            shutil.copy2(source, target)


class Game:
    """One run of the built game in a stage folder.

    code says where the game code comes from: "library" stages the library that build.sh made,
    "compiler" stages the compiler folder alone, so the game builds the library at its start.
    keep runs the game again in the folder of an earlier run, with what that run left there.
    xbe puts these bytes in the stage as assets/default.xbe, in place of the owner's game files.
    quarantined gives the staged files the mark that macOS puts on a download.
    ready_page keeps the ready page of the first-start build: settings.toml skips the launcher with
    skip_launcher, because XBE_SKIP_LAUNCHER also starts the game at once after that build.
    """

    def __init__(
        self,
        binary: str | Path,
        stage: str | Path,
        extra_env: dict[str, str],
        code: str = "library",
        keep: bool = False,
        log: str = "run.log",
        xbe: bytes | None = None,
        quarantined: bool = False,
        settings: str | None = None,
        launcher_script: str | None = None,
        hdd: Path | None = None,
        keep_captures: bool = False,
        ready_page: bool = False,
    ) -> None:
        self.keep_captures = keep_captures
        self.binary = Path(binary).resolve()
        self.stage = Path(stage).resolve()
        allowed = (Path(__file__).resolve().parent.parent / "out" / "check").resolve()
        if self.stage == allowed or not self.stage.is_relative_to(allowed):
            raise SystemExit(
                f"refusing to wipe a stage folder that is not inside {allowed}: {self.stage}"
            )
        self.awake: subprocess.Popen[bytes] | None = None
        self.exe = self.stage / self.binary.name
        self.library = self.exe.with_name(self.exe.name + ".dylib")
        self.stamp = self.exe.with_name(self.exe.name + "_built.txt")
        self.work = self.stage / "compiler" / "work" / self.exe.name
        if not keep:
            self.fill(code, xbe, settings, ready_page)
        if hdd is not None:
            shutil.copytree(hdd, self.stage / "hdd")
        if quarantined:
            subprocess.run(
                [
                    "xattr",
                    "-rw",
                    "com.apple.quarantine",
                    "0083;00000000;Safari;",
                    str(self.exe),
                    str(self.stage / "compiler"),
                ],
                check=True,
            )
        self.step = self.stage / "step.txt"
        self.step.write_text("NONE")
        self.vpad = self.stage / "vpad.txt"
        self.cap = self.stage / "cap"
        self.log = self.stage / log
        env = {
            k: v
            for k, v in os.environ.items()
            if k
            not in (
                "SIMSBO_AUTOSTART",
                "SIMSBO_STEP",
                "XBE_VK_DEBUG",
                "XBE_VK_DEBUG_DRAW",
                "XBE_VIRTUAL_PAD",
                "XBE_NO_STATE_DIRTY",
                "XBE_NO_DRAW_REUSE",
                "XBE_STATE_VERIFY",
            )
        }
        self.cap.mkdir(exist_ok=True)
        env.update(
            {
                "XBE_MUTE": "1",
                "XBE_CAPTURE_DIR": str(self.cap),
                "XBE_CAPTURE_EVERY": "60",
                "SDL_MAC_BACKGROUND_APP": "1",
                "SDL_WINDOW_ACTIVATE_WHEN_SHOWN": "0",
            }
        )
        command = [str(self.exe)]
        if launcher_script is None and not ready_page:
            env["XBE_SKIP_LAUNCHER"] = "1"
        else:
            env.pop("XBE_SKIP_LAUNCHER", None)
        if launcher_script is not None:
            script = self.stage / "launcher.txt"
            script.write_text(launcher_script)
            env["XBE_LAUNCHER_SHOTS"] = str(self.stage)
            command += ["--launcher-script", str(script)]
        env.update(extra_env)
        self.logf = self.log.open("wb")
        self.proc = subprocess.Popen(
            command, cwd=self.stage, env=env, stdout=self.logf, stderr=subprocess.STDOUT
        )
        try:
            # The owner can be away: keep the display awake so the window server keeps presenting.
            self.awake = subprocess.Popen(["caffeinate", "-dimsu", "-w", str(self.proc.pid)])
        except BaseException:
            self.stop()
            raise
        self.started = time.time()
        say(f"launched {self.exe} (pid {self.proc.pid}), log {self.log}")

    def fill(self, code: str, xbe: bytes | None, settings: str | None, ready_page: bool) -> None:
        """A fresh stage folder.

        The game looks for its hard disk, logs and settings beside the executable.
        """
        shutil.rmtree(self.stage, ignore_errors=True)
        self.stage.mkdir(parents=True)
        clone(self.binary, self.exe)
        built = self.binary.with_name(self.binary.name + ".dylib")
        if code == "library":
            if not built.exists():
                raise SystemExit(f"FAIL: no game code library at {built}: run ./build.sh")
            # After the executable: a library without a stamp is current only when it is the newer
            # of the two.
            clone(built, self.library)
        else:
            compiler = self.binary.parent / "compiler"
            if not (compiler / "xbe_recomp").exists():
                raise SystemExit(f"FAIL: no compiler folder at {compiler}: run ./build.sh")
            clone(compiler, self.stage / "compiler")
            # what a first start of the built game itself left there
            shutil.rmtree(self.stage / "compiler" / "work", ignore_errors=True)
        if xbe is not None:
            (self.stage / "assets").mkdir()
            (self.stage / "assets" / "default.xbe").write_bytes(xbe)
        cache = self.binary.parent / "shadercache"
        cache.mkdir(exist_ok=True)
        (self.stage / "shadercache").symlink_to(cache)
        if settings is None:
            settings = (
                WINDOW_SETTINGS.format(width=1280, height=960)
                + os.environ.get("SIMSBO_SETTINGS", "")
                + "\n"
            )
        if ready_page:
            settings += "skip_launcher = true\n"
        (self.stage / "settings.toml").write_text(settings)

    def alive(self) -> bool:
        return self.proc.poll() is None

    def objects(self) -> list[Path]:
        """The compiled files the first-start build has kept."""
        return sorted(self.work.glob("*.o")) if self.work.is_dir() else []

    def windows(self) -> list[tuple[int, int]]:
        """(width, height) of each window of the game that macOS lists as on screen."""
        quartz = importlib.import_module("Quartz")
        listed: Any = quartz.CGWindowListCopyWindowInfo(
            quartz.kCGWindowListOptionOnScreenOnly, quartz.kCGNullWindowID
        )
        return [
            (int(w["kCGWindowBounds"]["Width"]), int(w["kCGWindowBounds"]["Height"]))
            for w in listed or []
            if w.get("kCGWindowOwnerPID") == self.proc.pid
        ]

    def text(self) -> str:
        try:
            return self.log.read_text(errors="replace")
        except OSError:
            return ""

    def lines(self) -> list[str]:
        return self.text().splitlines()

    def trapped(self) -> str | None:
        for line in self.lines():
            if TRAP_RE.search(line):
                return line
        return None

    def captures(self) -> list[Path]:
        dirs = sorted(d for d in self.cap.iterdir() if d.is_dir())
        # The game writes final.bmp last, so the newest folder can still be in writing.
        done = [d for d in dirs[:-1] if (d / "final.bmp").exists()]
        if self.keep_captures:
            return done[-12:]
        for old in done[:-12]:
            shutil.rmtree(old, ignore_errors=True)
        return done[-12:]

    def draws(self, last: int = 1) -> list[int]:
        """Draw calls of the newest captured frames, one number per frame."""
        found = []
        for d in self.captures()[-last:]:
            with contextlib.suppress(OSError):
                found.append(len(DRAW_RE.findall((d / "frame.txt").read_text(errors="replace"))))
        return found

    def frame(self) -> Path | None:
        """The newest captured picture, or None."""
        done = self.captures()
        return done[-1] / "final.bmp" if done else None

    def pause_captures(self, paused: bool) -> None:
        if paused:
            (self.cap / "pause").write_text("")
        else:
            (self.cap / "pause").unlink(missing_ok=True)

    def capture_now(self, timeout: float = 30.0) -> Path | None:
        if not (self.cap / "pause").exists():
            self.pause_captures(True)
            time.sleep(CAPTURE_SETTLE_SECONDS)
        mark = len(self.lines())
        self.pause_captures(False)
        end = time.time() + timeout
        try:
            while not any(CAPTURED_RE.search(line) for line in self.lines()[mark:]):
                if time.time() > end or not self.alive():
                    return None
                time.sleep(0.1)
        finally:
            self.pause_captures(True)
        time.sleep(CAPTURE_SETTLE_SECONDS)
        taken = [m.group(2) for line in self.lines()[mark:] if (m := CAPTURED_RE.search(line))]
        folder = Path(taken[-1])
        if not (folder / "final.bmp").exists() or not (folder / "frame.txt").exists():
            return None
        return folder

    def press(self, token: str, hold: float = 2.0) -> None:
        self.step.write_text(token)
        time.sleep(hold)
        self.step.write_text("NONE")

    def stop(self) -> None:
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


def save_png(bmp: Path, png: Path) -> tuple[bool, str]:
    png.parent.mkdir(parents=True, exist_ok=True)
    Image.open(bmp).convert("RGB").save(png)
    return picture_verdict(load(png))


def observe(game: Game) -> tuple[str, int, Path | None]:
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


def count_draws(folder: Path) -> int:
    try:
        return len(DRAW_RE.findall((folder / "frame.txt").read_text(errors="replace")))
    except OSError:
        return 0


def walk_to_household(
    game: Game,
    evidence: Path,
    attempt: int,
    shot: str = "household.png",
    to_message: bool = False,
) -> bool:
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
        if to_message and state in ("house", "dialogue") and draws >= HOUSE_MIN_DRAWS:
            house_since = house_since or now
            recent = game.draws(5)
            if (
                state == "dialogue"
                and path is not None
                and len(recent) == 5
                and min(recent) >= HOUSE_MIN_DRAWS
            ):
                save_png(path, evidence / shot)
                say(
                    "PASS: loaded household with its first message open, "
                    f"{recent} draws in the last 5 captured frames"
                )
                return True
            if now - house_since > 120:
                say("FAIL: the household showed no message in 120 s")
                return False
            time.sleep(0.5)
            continue
        if state == "house" and draws >= HOUSE_MIN_DRAWS and path is not None:
            house_since = house_since or now
            recent = game.draws(5)
            if now - house_since >= 6 and len(recent) == 5 and min(recent) >= HOUSE_MIN_DRAWS:
                ok, text = save_png(path, evidence / shot)
                if not ok:
                    say(f"FAIL: the household frame is not a picture: {text}")
                    return False
                say(f"PASS: loaded household, {recent} draws in the last 5 captured frames")
                say(f"PASS: household frame is a picture ({text})")
                say(f"PASS: wrote {evidence / shot}")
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


def why_stopped(game: Game) -> str | None:
    """Why the game cannot go on: it exited, or its log reports a crash. None while it runs."""
    if not game.alive():
        return f"the game exited with code {game.proc.returncode}"
    if line := game.trapped():
        return f"the game log reports a crash: {line.strip()}"
    return None


def household(args: argparse.Namespace) -> int:
    evidence = Path(args.evidence).resolve()
    evidence.mkdir(parents=True, exist_ok=True)
    shot = evidence / "household.png"
    shot.unlink(missing_ok=True)
    game = Game(args.bin, args.stage, {"XBE_BRIDGE": "1"})
    try:
        with (evidence / "household-walk.log").open("w") as log:
            bridge = household_walk.Bridge(game.proc.pid, log, lambda: why_stopped(game))
            household_walk.walk(bridge, to_message=True)
            bridge.frame(shot)
    except household_walk.WalkError as failure:
        say(f"FAIL: household walk: {failure}")
        return 1
    finally:
        game.stop()
        shutil.copy2(game.log, evidence / "household.log")
    say("PASS: loaded household with its first message open")
    ok, text = picture_verdict(load(shot))
    if not ok:
        say(f"FAIL: the household frame is not a picture: {text}")
        return 1
    say(f"PASS: household frame is a picture ({text})")
    say(f"PASS: wrote {shot}")
    return 0


PERF_FRAME_RE = re.compile(
    r"\[\s*(?P<t>[\d.]+)\] perf: (?P<fps>[\d.]+) fps (?P<frame>[\d.]+) ms/frame \| host "
    r"(?P<host>[\d.]+) \(draw (?P<draw>[\d.]+): assemble (?P<assemble>[\d.]+) bind "
    r"(?P<bind>[\d.]+) \[check (?P<check>[\d.]+), upload (?P<upload>[\d.]+)\] compile "
    r"(?P<compile>[\d.]+); clear (?P<clear>[\d.]+) copy (?P<copy>[\d.]+) sync "
    r"(?P<sync>[\d.]+) present (?P<present>[\d.]+) \[swap (?P<swap>[\d.]+) wait "
    r"(?P<gpu_wait>[\d.]+)\]\)"
)
PERF_TITLE_RE = re.compile(
    r"perf: title thread per frame: recording (?P<recording>[\d.]+) ms \(state "
    r"(?P<state>[\d.]+)\), waiting (?P<waiting>[\d.]+) ms .* next frame "
    r"(?P<next_frame>[\d.]+)\)"
)
PERF_COUNT_RE = re.compile(
    r"perf: per frame (?P<draws>\d+) draws .* \| (?P<shaders>\d+) shaders (?P<psos>\d+) psos "
    r"this second"
)
SWITCH_RE = re.compile(
    r"perf: from here XBE_NO_STATE_DIRTY is (on|off) and XBE_NO_DRAW_REUSE is (on|off)"
)
DEVICE_RE = re.compile(r"Vulkan device: (.*)")
DRAW_LINE_RE = re.compile(r"\d+ (draw|clear) ")
STILL_MAX_CHANGE = 0.02
STEADY_MS = 0.2
STEADY_PART = 0.15
PERF_COLUMNS = (
    "frame",
    "recording",
    "state",
    "waiting",
    "host",
    "draw",
    "assemble",
    "bind",
    "present",
    "draws",
)


def perf_samples(lines: list[str]) -> list[PerfSample]:
    samples: list[PerfSample] = []
    cur: PerfSample | None = None
    for line in lines:
        if m := PERF_FRAME_RE.search(line):
            cur = {k: float(v) for k, v in m.groupdict().items()}
        elif cur is not None and (m := PERF_TITLE_RE.search(line)):
            cur.update({k: float(v) for k, v in m.groupdict().items()})
        elif cur is not None and "recording" in cur and (m := PERF_COUNT_RE.search(line)):
            cur.update({k: float(v) for k, v in m.groupdict().items()})
            samples.append(cur)
            cur = None
    return samples


def draw_list(folder: Path) -> list[str]:
    text = (folder / "frame.txt").read_text(errors="replace")
    return [line.rstrip() for line in text.splitlines() if DRAW_LINE_RE.match(line)]


def vulkan_device(game: Game) -> str | None:
    m = DEVICE_RE.search(game.text())
    return m.group(1).strip() if m else None


def switch_line(lines: list[str], want: tuple[str, ...]) -> int | None:
    for index, line in enumerate(lines):
        found = SWITCH_RE.search(line)
        if found and found.groups() == want:
            return index
    return None


def measure_turns(
    game: Game, switch: list[str], turns: int, seconds: int
) -> tuple[list[tuple[str, list[PerfSample]]], list[Path]] | None:
    windows: list[tuple[str, list[PerfSample]]] = []
    shots: list[Path] = []
    for turn in range(turns):
        old = turn % 2 == 0
        mark = len(game.lines())
        for name in switch:
            if old:
                (game.cap / name).write_text("")
            else:
                (game.cap / name).unlink(missing_ok=True)
        want = tuple(
            "on" if old and name in switch else "off"
            for name in ("no_state_dirty", "no_draw_reuse")
        )
        end = time.time() + 10
        while (switched := switch_line(game.lines()[mark:], want)) is None:
            if time.time() > end or not game.alive():
                say(
                    f"FAIL: the game did not log the switches as {want[0]} and {want[1]}: "
                    "it stopped, or its SDK is older than this mode"
                )
                return None
            time.sleep(0.2)
        mark += switched
        end = time.time() + 3 * (seconds + 1) + 10
        while len(perf_samples(game.lines()[mark:])) < 1 + seconds:
            if not game.alive() or game.trapped():
                say("FAIL: the game stopped or crashed while it was measured")
                return None
            if time.time() > end:
                found = len(perf_samples(game.lines()[mark:]))
                say(f"FAIL: the game logged {found} of {1 + seconds} perf seconds in a turn")
                return None
            time.sleep(0.5)
        windows.append(
            ("old" if old else "new", perf_samples(game.lines()[mark:])[1 : 1 + seconds])
        )
        shot = game.capture_now()
        if shot is None:
            say("FAIL: no frame capture after a turn")
            return None
        shots.append(shot)
    return windows, shots


def ab(args: argparse.Namespace) -> int:
    switch = args.switch or ["no_state_dirty", "no_draw_reuse"]
    evidence = Path(args.evidence).resolve()
    evidence.mkdir(parents=True, exist_ok=True)
    (evidence / f"ab-{args.label}.json").unlink(missing_ok=True)
    save = Path(args.save).resolve()
    if not (save / "hdd" / "E" / "UDATA").is_dir():
        say(f"FAIL: no hard disk with a save at {save / 'hdd'}: run the household check first")
        return 1
    settings = None
    if args.uncapped:
        capped = WINDOW_SETTINGS.format(width=1280, height=960)
        more = os.environ.get("SIMSBO_SETTINGS", "")
        if "fps_cap = 60" not in capped or "vsync = true" not in capped or "fps_cap" in more:
            say("FAIL: --uncapped cannot take the frame cap and vsync out of the settings")
            return 1
        settings = (
            capped.replace("fps_cap = 60", "fps_cap = 0").replace("vsync = true", "vsync = false")
            + more
            + "\n"
        )
    game = Game(
        args.bin,
        args.stage,
        {"SIMSBO_STEP": "step.txt", "XBE_PERF": "1"},
        hdd=save / "hdd",
        settings=settings,
        keep_captures=True,
    )
    try:
        if not walk_to_household(
            game, evidence, 1, shot=f"ab-{args.label}-walk.png", to_message=True
        ):
            return 1
        first = game.capture_now()
        if first is None:
            say("FAIL: no frame capture before the measurement")
            return 1
        save_png(first / "final.bmp", evidence / f"ab-{args.label}-frame-0.png")
        if args.draws and abs(count_draws(first) - args.draws) > 0.01 * args.draws:
            say(
                f"FAIL: the scene has {count_draws(first)} draws per frame, not {args.draws}: "
                "start the run again"
            )
            return 1
        measured = measure_turns(game, switch, 2 * args.windows, args.seconds)
        if measured is None:
            return 1
        windows, later = measured
        shots = [first, *later]
        for name in switch:
            (game.cap / name).unlink(missing_ok=True)
        for number, shot in enumerate(shots):
            save_png(shot / "final.bmp", evidence / f"ab-{args.label}-frame-{number}.png")
        lists = [draw_list(shot) for shot in shots]
        pictures = [load(shot / "final.bmp") for shot in shots]
    finally:
        game.stop()
        shutil.copy2(game.log, evidence / f"ab-{args.label}.log")
    failed = False
    rate = ("fps_cap = 0", "vsync = false") if args.uncapped else ("fps_cap = 60", "vsync = true")
    if any(
        not re.search(rf"\]\s+{re.escape(line)}\s*$", game.text(), re.MULTILINE) for line in rate
    ):
        say(f"FAIL: the game did not log {rate[0]} and {rate[1]} at its start")
        failed = True
    device = vulkan_device(game)
    if device is None:
        say("FAIL: the game log does not name the Vulkan device it draws with")
        failed = True
    every = [s for _, samples in windows for s in samples]
    counts = sorted(s["draws"] for s in every)
    if counts[0] < HOUSE_MIN_DRAWS or counts[-1] - counts[0] > 0.02 * counts[0]:
        say(f"FAIL: the scene did not hold: {counts[0]:.0f} to {counts[-1]:.0f} draws per frame")
        failed = True
    built = sum(s["shaders"] + s["psos"] for s in every)
    if built:
        say(f"FAIL: the game built {built:.0f} shaders or pipelines in the measured seconds")
        failed = True
    captured = [float(m.group(1)) for m in CAPTURED_RE.finditer(game.text())]
    if any(part[0]["t"] - 1.5 <= t <= part[-1]["t"] for _, part in windows for t in captured):
        say("FAIL: the game took a frame capture in a measured second")
        failed = True
    for code in ("old", "new"):
        for column in ("state", "draw"):
            middles = [
                statistics.median(s[column] for s in part) for c, part in windows if c == code
            ]
            low, high = min(middles), max(middles)
            if high - low > max(STEADY_MS, STEADY_PART * low):
                say(
                    f"FAIL: the machine was not quiet: the windows of the {code} code have "
                    f"{column} medians from {low:.2f} to {high:.2f} ms"
                )
                failed = True
    middle = statistics.median(counts)
    if args.draws and abs(middle - args.draws) > 0.01 * args.draws:
        say(
            f"FAIL: the scene has {middle:.0f} draws per frame, not {args.draws}: "
            "another run to compare with drew other frames"
        )
        failed = True
    moved = [
        float((np.abs(picture - pictures[0]).sum(axis=2) > 0).mean()) for picture in pictures[1:]
    ]
    other = [
        sum(a != b for a, b in zip(lists[0], two, strict=False)) + abs(len(lists[0]) - len(two))
        for two in lists[1:]
    ]
    say(
        f"{len(moved)} frames, one after each turn, against the frame before the measurement: "
        f"at most {max(moved):.4f} of the pixels changed, "
        f"at most {max(other)} of {len(lists[0])} draw lines changed"
    )
    ok, text = picture_verdict(pictures[-1])
    if not ok or len(lists[-1]) < HOUSE_MIN_DRAWS or classify(pictures[-1]) != "dialogue":
        say(f"FAIL: the frame after the measurement is not the household with its message ({text})")
        failed = True
    if args.still and (max(moved) > STILL_MAX_CHANGE or max(other)):
        say("FAIL: --still: the scene moved while it was measured")
        failed = True
    stats: dict[str, PerfSample] = {}
    for code in ("old", "new"):
        samples = [s for c, part in windows if c == code for s in part]
        stats[code] = {
            name: statistics.median(s[name] for s in samples) for name in sorted(samples[0])
        }
    result = {
        "label": args.label,
        "renderer": "vulkan",
        "device": device,
        "switches": switch,
        "seconds": args.seconds,
        "uncapped": args.uncapped,
        "passed": not failed,
        "draws": [counts[0], counts[-1]],
        "median": stats,
        "median_of_each_window": [
            {
                "code": code,
                "state": statistics.median(s["state"] for s in samples),
                "draw": statistics.median(s["draw"] for s in samples),
            }
            for code, samples in windows
        ],
        "frames": {
            "captures": len(shots),
            "draw_lines": len(lists[0]),
            "pixels_changed": moved,
            "draw_lines_changed": other,
        },
        "windows": [{"code": code, "samples": samples} for code, samples in windows],
    }
    (evidence / f"ab-{args.label}.json").write_text(json.dumps(result, indent=1))
    say(
        f"ab {args.label}: Vulkan on {device}, {' and '.join(switch)}, "
        f"{args.windows} windows of {args.seconds} s for each code"
    )
    say("  per frame, ms    " + " ".join(f"{c:>9}" for c in PERF_COLUMNS))
    for code in ("old", "new"):
        say(
            f"  {code + ' code, median':<16} "
            + " ".join(f"{stats[code][c]:9.2f}" for c in PERF_COLUMNS)
        )
    say(
        "  frames per second, median: "
        f"old code {stats['old']['fps']:.1f}, new code {stats['new']['fps']:.1f}"
    )
    say(
        f"{'FAIL' if failed else 'PASS'}: ab {args.label}, "
        f"wrote {evidence / f'ab-{args.label}.json'}"
    )
    return 1 if failed else 0


VERIFY_ON = "render thread: XBE_STATE_VERIFY"
UNMARKED = "changed with no mark"
VERIFY_STAY_SECONDS = 20


def verify(args: argparse.Namespace) -> int:
    evidence = Path(args.evidence).resolve()
    evidence.mkdir(parents=True, exist_ok=True)
    game = Game(args.bin, args.stage, {"SIMSBO_STEP": "step.txt", "XBE_STATE_VERIFY": "1"})
    try:
        walked = walk_to_household(game, evidence, 1, shot=f"verify-{args.label}.png")
        if walked:
            time.sleep(VERIFY_STAY_SECONDS)
        stopped = not game.alive() or game.trapped() is not None
    finally:
        game.stop()
        shutil.copy2(game.log, evidence / f"verify-{args.label}.log")
    if not walked:
        return 1
    if stopped:
        say("FAIL: the game stopped or its log reports a crash")
        return 1
    lines = game.lines()
    if not any(VERIFY_ON in line for line in lines):
        say("FAIL: the log does not show that the game read XBE_STATE_VERIFY")
        return 1
    say(f"PASS: log line: {next(line for line in lines if VERIFY_ON in line).strip()}")
    unmarked = [line.strip() for line in lines if UNMARKED in line]
    if unmarked:
        say(f"FAIL: {len(unmarked)} log lines name a change of draw state with no mark:")
        for line in unmarked[:10]:
            say(f"  {line}")
        return 1
    say(
        f"PASS: no line with '{UNMARKED}' in {len(lines)} log lines of a new game walk into the "
        f"household and {VERIFY_STAY_SECONDS} s there"
    )
    say(f"PASS: wrote {evidence / f'verify-{args.label}.log'}")
    return 0


CACHE_RE = re.compile(
    r"since the start: (\d+) shaders compiled and (\d+) read from shadercache/ in (\d+) ms, "
    r"(\d+) pipelines made in (\d+) ms"
)
LOADING_MAX_DRAWS = 100
HOUSE_SETTLE_CAPTURES = 2


class Capture(TypedDict):
    t: float
    gap: float
    draws: int
    phase: str


class WalkGaps(TypedDict):
    warm: bool
    load: float
    rest: float


def capture_timeline(game: Game) -> list[Capture]:
    found = [(float(m.group(1)), Path(m.group(2))) for m in CAPTURED_RE.finditer(game.text())]
    rows: list[Capture] = []
    for (before, _), (t, folder) in itertools.pairwise(found):
        rows.append({"t": t, "gap": t - before, "draws": count_draws(folder), "phase": "walk"})
    house = next((i for i, row in enumerate(rows) if row["draws"] >= HOUSE_MIN_DRAWS), None)
    if house is None:
        return rows
    start = house
    while start > 0 and rows[start - 1]["draws"] < LOADING_MAX_DRAWS:
        start -= 1
    for i, row in enumerate(rows):
        if start <= i < house:
            row["phase"] = "load: loading screen"
        elif house <= i < house + HOUSE_SETTLE_CAPTURES:
            row["phase"] = "load: first household frames"
        elif i >= house:
            row["phase"] = "household"
    return rows


def gaps_of_one_walk(args: argparse.Namespace, number: int, out: list[str]) -> WalkGaps | None:
    evidence = Path(args.evidence).resolve()
    game = Game(
        args.bin,
        args.stage,
        {"SIMSBO_STEP": "step.txt", "XBE_PERF": "1"},
        keep_captures=True,
    )
    try:
        walked = walk_to_household(game, evidence, number, shot=f"gaps-{args.label}-{number}.png")
        rows = capture_timeline(game) if walked else []
    finally:
        game.stop()
        shutil.copy2(game.log, evidence / f"gaps-{args.label}-{number}.log")
    if not walked:
        return None
    cache = CACHE_RE.findall(game.text())
    if not cache:
        say("FAIL: the log has no shader cache line")
        return None
    compiled, read, shader_ms, pipelines, pipeline_ms = (int(n) for n in cache[-1])
    loading = [row for row in rows if row["phase"].startswith("load")]
    rest = [row for row in rows if not row["phase"].startswith("load")]
    if not loading or not rest:
        say("FAIL: the frame captures do not show the load of the household")
        return None
    worst_load = max(loading, key=lambda row: row["gap"])
    worst_rest = max(rest, key=lambda row: row["gap"])
    seconds = perf_samples(game.lines())
    first, last = loading[0]["t"] - loading[0]["gap"], loading[-1]["t"]
    at_load = [first < s["t"] and s["t"] - 1 < last for s in seconds]
    fps_load = [s["fps"] for s, inside in zip(seconds, at_load, strict=True) if inside]
    fps_rest = [s["fps"] for s, inside in zip(seconds, at_load, strict=True) if not inside]
    compiled = max(compiled, int(sum(s["shaders"] for s in seconds)))
    warm = compiled == 0
    out.append(f"## Walk {number}")
    out.append("")
    out.append(
        f"Shader cache: {compiled} shaders compiled and {read} read from shadercache/ in "
        f"{shader_ms} ms, {pipelines} pipelines made in {pipeline_ms} ms "
        f"({'warm' if warm else 'NOT warm'})."
    )
    out.append(
        f"Worst gap at the load of the household: {worst_load['gap']:.3f} s "
        f"(capture at {worst_load['t']:.1f} s, {worst_load['phase']}, "
        f"{worst_load['draws']} draws)."
    )
    out.append(
        f"Worst gap in the rest of the walk: {worst_rest['gap']:.3f} s "
        f"(capture at {worst_rest['t']:.1f} s, {worst_rest['draws']} draws)."
    )
    screen = [row for row in loading if row["phase"] == "load: loading screen"]
    if screen:
        start = screen[0]["t"] - screen[0]["gap"]
        out.append(
            f"The loading screen: {len(screen)} captures, from {start:.1f} s "
            f"to {screen[-1]['t']:.1f} s of the walk."
        )
    if fps_load and fps_rest:
        out.append(
            f"Slowest second (XBE_PERF) at the load: {min(fps_load):.1f} frames per second. "
            f"In the rest of the walk: {min(fps_rest):.1f}."
        )
    out.append("")
    out.append("| capture at, s | gap, s | draws | part of the walk |")
    out.append("|---|---|---|---|")
    out.extend(
        f"| {row['t']:.3f} | {row['gap']:.3f} | {row['draws']} | {row['phase']} |" for row in rows
    )
    out.append("")
    say(
        f"walk {number}: worst gap at the load {worst_load['gap']:.3f} s, "
        f"in the rest of the walk {worst_rest['gap']:.3f} s, "
        f"{compiled} shaders compiled, {read} read"
    )
    if not warm:
        say(f"FAIL: walk {number}: the shader cache was not warm, {compiled} shaders compiled")
    if worst_load["gap"] > worst_rest["gap"]:
        say(f"FAIL: walk {number}: the gap at the load is longer than the worst of the rest")
    return {"warm": warm, "load": worst_load["gap"], "rest": worst_rest["gap"]}


def gaps(args: argparse.Namespace) -> int:
    evidence = Path(args.evidence).resolve()
    evidence.mkdir(parents=True, exist_ok=True)
    out: list[str] = []
    walks = []
    for number in range(1, args.runs + 1):
        say(f"--- household walk {number} of {args.runs} ---")
        walks.append(gaps_of_one_walk(args, number, out))
    done = [walk for walk in walks if walk is not None]
    passed = len(done) == args.runs and all(
        walk["warm"] and walk["load"] <= walk["rest"] for walk in done
    )
    head = [
        f"# Capture gaps of the household walk ({args.label})",
        "",
        "The game captures every 60th frame at a cap of 60 frames per second, so a gap of more",
        "than one second between two captures means frames that came late. A gap also holds the",
        "time the capture itself takes, which grows with the draws of the frame.",
        (
            "The load of the household is the loading screen (the captures with fewer than "
            f"{LOADING_MAX_DRAWS} draws directly before the household) and the first "
            f"{HOUSE_SETTLE_CAPTURES} captures of the household."
        ),
        "",
    ]
    if done:
        head += [
            (
                f"Worst gap at the load of the household, {len(done)} walks: "
                f"{max(walk['load'] for walk in done):.3f} s (each walk: "
                f"{', '.join(format(walk['load'], '.3f') for walk in done)})."
            ),
            (
                f"Worst gap in the rest of the walk, {len(done)} walks: "
                f"{max(walk['rest'] for walk in done):.3f} s (each walk: "
                f"{', '.join(format(walk['rest'], '.3f') for walk in done)})."
            ),
        ]
    head += [
        "Verdict: "
        + (
            "in every walk the shader cache was warm and the gap at the load was no longer "
            "than the worst gap of the rest of the walk."
            if passed
            else "FAIL, see the walks below."
        ),
        "",
    ]
    target = evidence / f"gaps-{args.label}.txt"
    target.write_text("\n".join(head + out))
    say(f"{'PASS' if passed else 'FAIL'}: gaps {args.label}, wrote {target}")
    return 0 if passed else 1


BUTTON_BITS = {
    "dpup": 0x01,
    "dpdown": 0x02,
    "dpleft": 0x04,
    "dpright": 0x08,
    "start": 0x10,
    "back": 0x20,
    "leftstick": 0x40,
    "rightstick": 0x80,
}
# The console pad has six analog buttons: A B X Y black white. SDL's shoulders stand in for the last
# two.
ANALOG_INDEX = {"a": 0, "b": 1, "x": 2, "y": 3, "rightshoulder": 4, "leftshoulder": 5}
NEUTRAL: PadState = {"buttons": [], "lx": 0, "ly": 0, "rx": 0, "ry": 0, "lt": 0, "rt": 0}
TRACE_RE = re.compile(
    r"xapi: pad port=(\d) packet=(\d+) wButtons=0x([0-9A-Fa-f]{4}) analog=((?:[0-9A-Fa-f]{2} ?){8})"
    r" lx=(-?\d+) ly=(-?\d+) rx=(-?\d+) ry=(-?\d+)"
)


def pad_states() -> list[PadState]:
    states: list[PadState] = [
        {**NEUTRAL, "buttons": [b]} for b in list(ANALOG_INDEX) + list(BUTTON_BITS)
    ]
    for axis in ("lx", "ly", "rx", "ry"):
        states.extend({**NEUTRAL, axis: value} for value in (32767, -32768, 16384, -16384))
    for trigger in ("lt", "rt"):
        states.extend({**NEUTRAL, trigger: value} for value in (32767, 16384))
    states.append(
        {
            "buttons": ["a", "start", "dpleft"],
            "lx": -32768,
            "ly": 0,
            "rx": 0,
            "ry": 32767,
            "lt": 0,
            "rt": 32767,
        }
    )
    return states


def stick_ok(guest: int, sdl: int) -> bool:
    if sdl == 0:
        return abs(guest) <= 1
    if sdl >= 32767:
        return guest >= 30000
    if sdl <= -32767:  # a y axis arrives here negated, so SDL's 32767 is -32767
        return guest <= -30000
    return 8000 <= guest <= 20000 if sdl > 0 else -20000 <= guest <= -8000


def trigger_ok(guest: int, sdl: int) -> bool:
    if sdl == 0:
        return guest == 0
    if sdl >= 32767:
        return guest == 255
    return 100 <= guest <= 140


def report_matches(report: PadReport, state: PadState) -> bool:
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
    return (
        trigger_ok(report["analog"][6], state["lt"])
        and trigger_ok(report["analog"][7], state["rt"])
        and stick_ok(report["lx"], state["lx"])
        and stick_ok(report["ly"], -state["ly"] if state["ly"] != -32768 else 32767)
        and stick_ok(report["rx"], state["rx"])
        and stick_ok(report["ry"], -state["ry"] if state["ry"] != -32768 else 32767)
    )


def parse_trace(line: str) -> PadReport | None:
    m = TRACE_RE.search(line)
    if not m:
        return None
    return {
        "port": int(m.group(1)),
        "buttons": int(m.group(3), 16),
        "analog": [int(x, 16) for x in m.group(4).split()],
        "lx": int(m.group(5)),
        "ly": int(m.group(6)),
        "rx": int(m.group(7)),
        "ry": int(m.group(8)),
        "line": line.strip(),
    }


def describe(state: PadState) -> str:
    parts = list(state["buttons"]) + [
        f"{k}={state[k]}" for k in ("lx", "ly", "rx", "ry", "lt", "rt") if state[k]
    ]
    return "+".join(parts) if parts else "neutral"


class VirtualPad:
    def __init__(self, game: Game) -> None:
        self.game = game
        self.seq = 0

    def send(self, state: PadState, timeout: float = 5.0) -> int | None:
        """Write one state and wait until the game says it applied it.

        Returns the log length then, or None.
        """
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

    def expect(self, state: PadState, port: int, timeout: float = 5.0) -> str | None:
        """Send a state. Returns the trace line that shows it in the XINPUT report, or None."""
        if self.send(state) is None:
            return None
        # The game logs a report only when it differs from the one before, so the newest line of the
        # port is the report the game holds now. It can lag the state by a frame or two.
        end = time.time() + timeout
        while time.time() < end:
            time.sleep(0.05)
            reports = [r for r in map(parse_trace, self.game.lines()) if r and r["port"] == port]
            if reports and report_matches(reports[-1], state):
                return reports[-1]["line"]
        return None


def pad(args: argparse.Namespace) -> int:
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


def other_controllers(game: Game, evidence: Path) -> None:
    """A real controller that was awake during the run: say so, and keep its lines as evidence."""
    lines = game.lines()
    plugged = [
        line.strip() for line in lines if "input: controller" in line and "virtual" not in line
    ]
    if not plugged:
        say("NOTE: no real controller was connected during this run")
        return
    ports = {
        int(m.group(1)) - 1
        for line in plugged
        if (m := re.search(r"controller (\d) plugged in", line))
    }
    reports = [r for r in map(parse_trace, lines) if r and r["port"] in ports]
    active = [r["line"] for r in reports if r["buttons"] or any(r["analog"])]
    out = evidence / "pad-real-seen.txt"
    out.write_text(
        "\n".join(
            [
                *plugged,
                (
                    f"{len(reports)} XINPUT reports from it reached the game, {len(active)} with a "
                    "button down:"
                ),
                *active[:40],
            ]
        )
        + "\n"
    )
    say(
        f"NOTE: the game saw a real controller: {plugged[0]} ({len(reports)} reports, "
        f"{len(active)} with a button down): {out}"
    )


def other_buttons(game: Game, port: int, since: int) -> list[str]:
    """Reports from any other port with a button down, in the log lines from index since."""
    return [
        r["line"]
        for r in map(parse_trace, game.lines()[since:])
        if r and r["port"] != port and (r["buttons"] or any(r["analog"][:6]))
    ]


def wait_for(game: Game, pattern: str, timeout: float) -> re.Match[str] | None:
    end = time.time() + timeout
    rx = re.compile(pattern)
    while time.time() < end and game.alive():
        for line in game.lines():
            if m := rx.search(line):
                return m
        time.sleep(0.2)
    return None


def pad_run(game: Game, evidence: Path) -> int:
    vpad = VirtualPad(game)
    m = wait_for(game, r"input: controller (\d) plugged in: (.*virtual.*)", 60)
    if not m:
        say(
            "FAIL: the game did not open a virtual SDL gamepad (no 'input: controller N plugged "
            "in' line for it)"
        )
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
        say(
            f"FAIL: {len(failed)} of {total} pad states did not reach the XINPUT report: "
            f"{'; '.join(failed)}"
        )
        say("last pad lines of the game log:")
        for line in [entry for entry in game.lines() if "pad" in entry][-8:]:
            say("  " + line.strip())
        return 1
    say(
        f"PASS: {total} of {total} pad states reached the XINPUT report (buttons, sticks, "
        f"triggers): {evidence / 'pad-trace.txt'}"
    )

    # The game acts on the pad: START from the virtual pad alone leaves the title for the main menu.
    deadline = time.time() + 240
    seen_title = False
    since = len(game.lines())
    while time.time() < deadline:
        if not game.alive():
            say(f"FAIL: the game exited with code {game.proc.returncode}")
            return 1
        state, _draws, path = observe(game)
        recent = game.draws(3)
        if recent and recent[-1] < TITLE_MAX_DRAWS:
            seen_title = True
        if pressed := other_buttons(game, port, since):
            say(
                "FAIL: another controller pressed a button during the START test, so the test "
                f"proves nothing: {pressed[0]}"
            )
            say("      Leave the real pad alone while this check runs, then run it again.")
            return 1
        if seen_title and len(recent) == 3 and min(recent) >= MENU_MIN_DRAWS and path is not None:
            ok, text = save_png(path, evidence / "pad-menu.png")
            if not ok:
                say(f"FAIL: the frame after START is not a picture: {text}")
                return 1
            say(
                f"PASS: START from the virtual pad took the game past the title: {recent} draws "
                f"per frame, screen '{state}'"
            )
            say(f"PASS: wrote {evidence / 'pad-menu.png'} ({text})")
            return 0
        if state in ("intro", "title", "noframe"):
            vpad.send({**NEUTRAL, "buttons": ["start"]})
            time.sleep(0.3)
            vpad.send(NEUTRAL)
        time.sleep(3)
    say(
        "FAIL: START from the virtual pad did not take the game from the title to the main menu "
        "in 240 s"
    )
    return 1


def progress_verdict(bmp: Path) -> tuple[bool, str]:
    """(True, text) when the picture is the first-start window with part of its bar filled."""
    img = load(bmp)

    def share(colour: tuple[int, int, int]) -> float:
        return float((np.abs(img - np.array(colour)).max(axis=2) <= 3).mean())

    full, empty = share(BAR_FULL), share(BAR_EMPTY)
    luma = img[:, :, 0] * 0.299 + img[:, :, 1] * 0.587 + img[:, :, 2] * 0.114
    text_pixels = int((luma > 170).sum())
    text = (
        f"{img.shape[1]}x{img.shape[0]}, bar {full / (full + empty):.2f} full, {text_pixels} "
        "text pixels"
        if full + empty
        else "no bar"
    )
    return full > 0.005 and empty > 0.005 and text_pixels > 200, text


def log_tail(game: Game, name: str = "compile.log", lines: int = 15) -> str:
    try:
        return "\n".join(
            (game.stage / "logs" / name).read_text(errors="replace").splitlines()[-lines:]
        )
    except OSError:
        return ""


def wait_ready(game: Game, timeout: float = 3600) -> bool:
    """True when the first-start build finished. Says why when it did not."""
    end = time.time() + timeout
    while time.time() < end:
        if "Game code: ready" in game.text():
            return True
        if not game.alive():
            say(
                f"FAIL: the game exited with code {game.proc.returncode} during the game code build"
            )
            say(log_tail(game))
            return False
        time.sleep(0.5)
    say(f"FAIL: the game code build was not done after {timeout} s")
    return False


def firststart(args: argparse.Namespace) -> int:
    evidence = Path(args.evidence).resolve()
    for name in ("firststart-compiling.png", "firststart-ready.png", "firststart-household.png"):
        (evidence / name).unlink(missing_ok=True)
    game = Game(
        args.bin,
        args.stage,
        {"SIMSBO_STEP": "step.txt", "XBE_VIRTUAL_PAD": "vpad.txt"},
        code="compiler",
        ready_page=True,
    )
    ok = False
    try:
        m = wait_for(game, r"Game code: compiling (\d+) files", 300)
        if not m:
            say("FAIL: the game did not start to build its code")
            say(log_tail(game))
            return 1
        say(
            f"PASS: with no game code library beside it, the game builds one: {m.group(1)} files "
            "to compile"
        )
        sizes = game.windows()
        if not sizes:
            say("FAIL: macOS lists no window of the game on screen while it compiles")
            return 1
        say(
            "PASS: macOS lists a window of the game on screen while it compiles: "
            f"{sizes[0][0]}x{sizes[0][1]}"
        )
        if not wait_ready(game):
            return 1
        took = re.search(r"\[\s*([\d.]+)\] Game code: ready", game.text())
        if not took:
            say("FAIL: the game log gives no time for 'Game code: ready'")
            return 1
        say(f"PASS: the game code was built {took.group(1)} s after the start")
        for stage_name, png in (
            ("compiling_half", "firststart-compiling.png"),
            ("ready", "firststart-ready.png"),
        ):
            bmp = game.cap / f"game_code_{stage_name}.bmp"
            if not bmp.exists():
                say(f"FAIL: the window saved no picture of its {stage_name} stage")
                return 1
            Image.open(bmp).convert("RGB").save(evidence / png)
        good, text = progress_verdict(game.cap / "game_code_compiling_half.bmp")
        if not good:
            say(
                "FAIL: the picture of the window halfway through the compile shows no progress "
                f"bar: {text}"
            )
            return 1
        say(
            f"PASS: the window showed a progress bar halfway through the compile ({text}): "
            f"{evidence / 'firststart-compiling.png'}"
        )
        if not game.library.exists() or not game.stamp.exists():
            say(f"FAIL: the build left no {game.library.name} with its {game.stamp.name}")
            return 1
        say(
            f"PASS: {game.library.name} is beside the executable, {game.library.stat().st_size} "
            "bytes"
        )
        if "Vulkan device" in game.text():
            say("FAIL: the game started before Start was pressed in the window")
            return 1
        vpad = VirtualPad(game)
        if vpad.send({**NEUTRAL, "buttons": ["a"]}) is None:
            say("FAIL: the window did not read the virtual gamepad")
            return 1
        time.sleep(0.3)
        vpad.send(NEUTRAL)
        if not wait_for(game, r"Vulkan device", 60):
            say("FAIL: A on the gamepad did not start the game from the ready page")
            return 1
        say("PASS: A on the gamepad started the game from the ready page")
        ok = walk_to_household(game, evidence, 1, shot="firststart-household.png")
    finally:
        game.stop()
        shutil.copy2(game.log, evidence / "firststart.log")
    # The walk can miss a screen. The game code is built by now, so a new try only walks again.
    for attempt in (2, 3):
        if ok:
            break
        say(f"--- household walk, attempt {attempt} of 3 ---")
        shutil.rmtree(game.stage / "hdd", ignore_errors=True)
        game = Game(
            args.bin, args.stage, {"SIMSBO_STEP": "step.txt"}, keep=True, log=f"walk{attempt}.log"
        )
        try:
            ok = walk_to_household(game, evidence, attempt, shot="firststart-household.png")
        finally:
            game.stop()
    if not ok:
        return 1
    game = Game(args.bin, args.stage, {}, keep=True, log="second.log")
    try:
        if not wait_for(game, r"Vulkan device", 60):
            say("FAIL: the second start did not reach the renderer in 60 s")
            return 1
        if "Game code: building" in game.text():
            say("FAIL: the second start built the game code again")
            return 1
        say("PASS: the second start used the library of the first and built nothing")
    finally:
        game.stop()
        shutil.copy2(game.log, evidence / "firststart-second.log")
    return 0


LAUNCHER_FIRST_PLAY = (
    "wait 800\nexpect play on\nshot launcher-home\npad start\nwait 1500\nshot launcher-build\n"
)
LAUNCHER_PLAY = "wait 800\nexpect play on\npad start\n"
LAUNCHER_TIME_RE = r"\[\s*([\d.]+)\] launcher: {}$"


def wait_play(game: Game, timeout: float = 3600) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if re.search(LAUNCHER_TIME_RE.format("PLAY"), game.text(), re.MULTILINE):
            return True
        if not game.alive():
            say(
                f"FAIL: the game exited with code {game.proc.returncode}"
                " before the launcher started it"
            )
            say(log_tail(game))
            return False
        time.sleep(0.5)
    say(f"FAIL: the launcher did not start the game after {timeout} s")
    return False


def launcher_script_passed(game: Game) -> bool:
    failures = [line for line in game.lines() if "launcher-script: FAIL" in line]
    for line in failures:
        say(line)
    return not failures and "launcher-script: finished with 0 failures" in game.text()


def launcherstart(args: argparse.Namespace) -> int:
    evidence = Path(args.evidence).resolve()
    shots = ("launcher-home.png", "launcher-build.png")
    for name in (*shots, "launcher-household.png"):
        (evidence / name).unlink(missing_ok=True)
    game = Game(
        args.bin,
        args.stage,
        {"SIMSBO_STEP": "step.txt"},
        code="compiler",
        launcher_script=LAUNCHER_FIRST_PLAY,
    )
    ok = False
    try:
        m = wait_for(game, r"launcher: open, (.*)", 60)
        if not m:
            say("FAIL: the game did not open its launcher")
            return 1
        say(f"PASS: the game opens its launcher: {m.group(1)}")
        if not wait_for(game, r"launcher: the game code is built first", 60):
            launcher_script_passed(game)
            say("FAIL: PLAY in the launcher did not start to build the game code")
            return 1
        say("PASS: with no game code library beside it, PLAY in the launcher builds one")
        if not wait_play(game):
            return 1
        if not launcher_script_passed(game):
            say("FAIL: the launcher script did not finish with 0 failures")
            return 1
        began = re.search(
            LAUNCHER_TIME_RE.format("the game code is built first"), game.text(), re.MULTILINE
        )
        played = re.search(LAUNCHER_TIME_RE.format("PLAY"), game.text(), re.MULTILINE)
        if not began or not played:
            say("FAIL: the game log gives no time for the build or for PLAY in the launcher")
            return 1
        seconds = float(played.group(1)) - float(began.group(1))
        say(f"PASS: the launcher built the game code in {seconds:.1f} s")
        for name in shots:
            if not (game.stage / name).exists():
                say(f"FAIL: the launcher saved no picture {name}")
                return 1
            shutil.copy2(game.stage / name, evidence / name)
        say(f"PASS: the launcher saved its home page and its build page: {evidence / shots[1]}")
        if not game.library.exists() or not game.stamp.exists():
            say(f"FAIL: the build left no {game.library.name} with its {game.stamp.name}")
            return 1
        say(
            f"PASS: {game.library.name} is beside the executable,"
            f" {game.library.stat().st_size} bytes"
        )
        if not wait_for(game, r"Vulkan device", 60):
            say("FAIL: PLAY did not start the game after the build")
            return 1
        say("PASS: PLAY started the game after the build")
        ok = walk_to_household(game, evidence, 1, shot="launcher-household.png")
    finally:
        game.stop()
        shutil.copy2(game.log, evidence / "launcher.log")
    for attempt in (2, 3):
        if ok:
            break
        say(f"--- household walk, attempt {attempt} of 3 ---")
        shutil.rmtree(game.stage / "hdd", ignore_errors=True)
        game = Game(
            args.bin, args.stage, {"SIMSBO_STEP": "step.txt"}, keep=True, log=f"walk{attempt}.log"
        )
        try:
            ok = walk_to_household(game, evidence, attempt, shot="launcher-household.png")
        finally:
            game.stop()
    if not ok:
        return 1
    game = Game(
        args.bin, args.stage, {}, keep=True, log="second.log", launcher_script=LAUNCHER_PLAY
    )
    try:
        if not wait_play(game, 120) or not wait_for(game, r"Vulkan device", 60):
            say("FAIL: the second PLAY did not reach the renderer")
            return 1
        if "launcher: the game code is built first" in game.text():
            say("FAIL: the second PLAY built the game code again")
            return 1
        say("PASS: the second PLAY used the library of the first and built nothing")
    finally:
        game.stop()
        shutil.copy2(game.log, evidence / "launcher-second.log")
    return 0


def quarantine(args: argparse.Namespace) -> int:
    evidence = Path(args.evidence).resolve()
    game = Game(args.bin, args.stage, {}, code="compiler", quarantined=True)
    try:
        if not wait_for(game, r"macOS still marks the game's files as downloaded", 30):
            say(
                "FAIL: with the download mark on its files, the game did not tell the player "
                "how to clear it"
            )
            return 1
        if game.library.exists() or game.work.exists():
            say("FAIL: the game started to build its code with the download mark on its files")
            return 1
        say(
            "PASS: with the download mark on its files, the game names the xattr command that "
            "clears it, and builds nothing"
        )
        return 0
    finally:
        game.stop()
        shutil.copy2(game.log, evidence / "quarantine.log")


def tools(args: argparse.Namespace) -> int:
    """A Mac with no compiler: the game asks macOS for the Command Line Tools and waits for them."""
    real = Path("/Library/Developer/CommandLineTools")
    if not (real / "usr/bin/clang++").exists():
        # Without them the game's request would open the install window of macOS on this Mac.
        say(f"FAIL: this check needs the Command Line Tools in {real}")
        return 1
    # XBE_DEVELOPER_DIR makes the game look for its compiler in this folder alone, which does not
    # exist yet.
    absent = Path(args.stage).resolve().parent / "tools-developer-dir"
    absent.unlink(missing_ok=True)
    game = Game(
        args.bin,
        args.stage,
        {"XBE_DEVELOPER_DIR": str(absent), "XBE_VIRTUAL_PAD": "vpad.txt"},
        code="compiler",
        ready_page=True,
    )
    try:
        if not wait_for(game, r"Game code: no Command Line Tools on this Mac", 60):
            say(
                "FAIL: with no compiler on the Mac, the game did not ask for the Command Line Tools"
            )
            return 1
        time.sleep(8)
        if "Game code: translating" in game.text() or not game.alive():
            say("FAIL: with no compiler on the Mac, the game did not wait")
            return 1
        if not (game.stage / "cap" / "game_code_tools.bmp").exists():
            say("FAIL: the window saved no picture of its wait for the Command Line Tools")
            return 1
        Image.open(game.stage / "cap" / "game_code_tools.bmp").convert("RGB").save(
            Path(args.evidence).resolve() / "tools-waiting.png"
        )
        say(
            "PASS: with no compiler on the Mac, the game asks for the Command Line Tools and "
            "waits in its window"
        )
        absent.symlink_to(real)
        if not wait_for(game, r"Game code: Command Line Tools found", 20) or not wait_for(
            game, r"Game code: compiling \d+ files", 300
        ):
            say("FAIL: the game did not carry on within 20 s of the Command Line Tools being there")
            return 1
        say(
            "PASS: the game found the Command Line Tools once they were there, and compiles "
            "with them"
        )
        if not wait_ready(game):
            return 1
        # X ticks "Delete the compiler files" on the ready page, then A starts the game.
        vpad = VirtualPad(game)
        for buttons in (["x"], [], ["a"], []):
            if vpad.send({**NEUTRAL, "buttons": buttons}) is None:
                say("FAIL: the window did not read the virtual gamepad")
                return 1
            time.sleep(0.3)
        if not wait_for(game, r"Vulkan device", 60):
            say("FAIL: A on the gamepad did not start the game from the ready page")
            return 1
        if (
            game.stage / "compiler"
        ).exists() or "Game code: compiler folder deleted" not in game.text():
            say("FAIL: with the delete box ticked, the compiler folder is still there")
            return 1
        say(
            "PASS: with the delete box ticked on the ready page, the game deleted its compiler "
            "folder and started"
        )
    finally:
        game.stop()
        absent.unlink(missing_ok=True)
        shutil.copy2(game.log, Path(args.evidence).resolve() / "tools.log")
    game = Game(args.bin, args.stage, {}, keep=True, log="second.log")
    try:
        if not wait_for(game, r"Vulkan device", 60) or "Game code: building" in game.text():
            say(
                "FAIL: without the compiler folder, the next start did not run from the library "
                "it has"
            )
            return 1
        say("PASS: without the compiler folder, the next start runs from the library it has")
        return 0
    finally:
        game.stop()
        shutil.copy2(game.log, Path(args.evidence).resolve() / "tools-second.log")


def update(args: argparse.Namespace) -> int:
    """A release unpacked over an older one.

    Its files carry the day they were packed, which can be before the day the player's objects
    were built. The game must still build again what the release changed.
    """
    evidence = Path(args.evidence).resolve()
    old = (1577880000, 1577880000)  # 2020, before any object of this run

    def release(*changed: Path) -> None:
        for path in changed:
            with path.open("a", encoding="utf-8") as f:
                f.write("\n// changed by the update check\n")
            os.utime(path, old)

    game = Game(args.bin, args.stage, {}, code="compiler")
    host = game.stage / "compiler" / (game.exe.name + "_host.cpp")
    try:
        m = wait_for(game, r"Game code: compiling (\d+) files", 300)
        if not m or not wait_ready(game):
            say("FAIL: the first start did not build the game code")
            return 1
        total = int(m.group(1))
    finally:
        game.stop()
        shutil.copy2(game.log, evidence / "update-first.log")
    # 1. A release with another build of the executable and the same headers and flags.
    release(host)
    game = Game(args.bin, args.stage, {}, keep=True, log="run2.log")
    try:
        m = wait_for(game, r"Game code: compiling (\d+) files", 300)
        if not m or int(m.group(1)) != 1 or not wait_ready(game):
            say(
                f"FAIL: after a release that changed only {host.name}: "
                f"{m.group(0) if m else 'no build'}, expected 1 file"
            )
            return 1
        say(
            f"PASS: after a release that changed only {host.name}, the game compiled that file "
            "and linked again"
        )
    finally:
        game.stop()
        shutil.copy2(game.log, evidence / "update-host.log")
    # 2. A release that also changed a header of the compiler folder.
    release(host, game.stage / "compiler" / "include" / "cpu" / "x86_ops.h")
    game = Game(args.bin, args.stage, {}, keep=True, log="run3.log")
    try:
        m = wait_for(game, r"Game code: compiling (\d+) files", 300)
        if not m or int(m.group(1)) != total:
            say(
                "FAIL: after a release that changed a header: "
                f"{m.group(0) if m else 'no build'}, expected {total} files"
            )
            return 1
        say(
            f"PASS: after a release that changed a header, the game compiles all {total} files "
            "again"
        )
        return 0
    finally:
        game.stop()
        shutil.copy2(game.log, evidence / "update-header.log")


def interrupt(args: argparse.Namespace) -> int:
    evidence = Path(args.evidence).resolve()
    # 1. The player quits in the middle of the compile.
    game = Game(args.bin, args.stage, {}, code="compiler")
    try:
        m = wait_for(game, r"Game code: compiling (\d+) files", 300)
        if not m or not wait_for(game, r"Game code: compiled \d+ of", 900):
            say("FAIL: the game did not start to compile its code")
            return 1
        total = int(m.group(1))
        game.proc.send_signal(signal.SIGTERM)
        try:
            game.proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            say("FAIL: the game did not end within 20 s of a quit in the middle of the compile")
            return 1
        kept = len(game.objects())
        if (
            "Game code: stopped before it was done" not in game.text()
            or game.library.exists()
            or not kept
        ):
            say(
                f"FAIL: after a quit in the middle of the compile: {kept} compiled files kept, "
                f"library present: {game.library.exists()}"
            )
            return 1
        left = subprocess.run(
            ["pgrep", "-f", str(game.work)], capture_output=True, text=True, check=False
        ).stdout.split()
        if left:
            say(f"FAIL: {len(left)} compilers still run after the game ended")
            return 1
        say(
            "PASS: a quit in the middle of the compile ended the game and its compilers, and "
            f"kept {kept} of {total} compiled files"
        )
    finally:
        game.stop()
        shutil.copy2(game.log, evidence / "interrupt-quit.log")
    # 2. The next start carries on, and this time the game is killed.
    game = Game(args.bin, args.stage, {}, keep=True, log="run2.log")
    try:
        m = wait_for(game, r"Game code: compiling (\d+) files", 300)
        if not m or int(m.group(1)) >= total:
            say(
                f"FAIL: the next start did not carry on: {m.group(0) if m else 'no compile'}, "
                f"the first start had {total} files"
            )
            return 1
        say(f"PASS: the next start carried on with {m.group(1)} of {total} files")
        wait_for(game, r"Game code: compiled \d+ of", 900)
        game.proc.kill()
        game.proc.wait()
        # Nothing of the game is left to end its compilers: they must end on their own.
        end = time.time() + 10
        left = ["?"]
        while left and time.time() < end:
            time.sleep(0.5)
            left = subprocess.run(
                ["pgrep", "-f", str(game.work)], capture_output=True, text=True, check=False
            ).stdout.split()
        if left:
            say(f"FAIL: {len(left)} compilers still run 10 s after the game was killed")
            return 1
        say("PASS: a kill of the game in the middle of the compile ended its compilers too")
    finally:
        game.stop()
        shutil.copy2(game.log, evidence / "interrupt-kill.log")
    # 3. The start after a kill finishes the build.
    game = Game(args.bin, args.stage, {}, keep=True, log="run3.log")
    try:
        m = wait_for(game, r"Game code: compiling (\d+) files", 300)
        if not m or int(m.group(1)) >= total:
            say(
                "FAIL: the start after a kill did not carry on: "
                f"{m.group(0) if m else 'no compile'}"
            )
            return 1
        if not wait_ready(game):
            return 1
        half_written = [p.name for p in game.work.glob("*.tmp")]
        if not game.library.exists() or half_written:
            say(
                f"FAIL: after the build: library present: {game.library.exists()}, half-written "
                f"files left: {half_written}"
            )
            return 1
        say(
            f"PASS: the start after a kill compiled the last {m.group(1)} of {total} files and "
            f"linked {game.library.name}"
        )
    finally:
        game.stop()
        shutil.copy2(game.log, evidence / "interrupt-finish.log")
    # 4. Another release of the game in assets: the game asks, and builds nothing until it has an
    # answer.
    xbe = bytearray(
        (Path(__file__).resolve().parent.parent / "assets" / "default.xbe").read_bytes()
    )
    xbe[-1] ^= 0xFF
    other = Path(args.stage).resolve()
    game = Game(
        args.bin, other.with_name(other.name + "-other-xbe"), {}, code="compiler", xbe=bytes(xbe)
    )
    try:
        if not wait_for(game, r"Game: .* another release", 30):
            say("FAIL: the game did not report a default.xbe that is not the one it was made from")
            return 1
        time.sleep(5)
        if not game.alive() or not game.windows():
            say("FAIL: the game shows no question about the different release")
            return 1
        if "Game code:" in game.text() or game.library.exists() or game.work.exists():
            say("FAIL: the game built code from a default.xbe that is not the one it was made from")
            return 1
        say(
            "PASS: with a different default.xbe the game asks before it does anything, and "
            "builds no code"
        )
    finally:
        game.stop()
        shutil.copy2(game.log, evidence / "interrupt-other-xbe.log")
        shutil.rmtree(game.stage, ignore_errors=True)
    return 0


def picture_box(setting: str, width: int, height: int) -> tuple[int, int, int, int]:
    wide = width * 2 >= height * 3 if setting == "auto" else setting != "4:3"
    aspect = 16 / 9 if wide else 4 / 3
    w = min(width, height * aspect)
    h = w / aspect
    return round((width - w) / 2), round((height - h) / 2), round(w), round(h)


def lit_box(bmp: Path) -> tuple[int, int, int, int] | None:
    box = Image.open(bmp).convert("L").point(lambda v: 255 if v > 24 else 0).getbbox()
    return (box[0], box[1], box[2] - box[0], box[3] - box[1]) if box else None


class Panel:
    def __init__(self, game: Game) -> None:
        self.game = game
        self.path = game.stage / "panel.txt"
        self.sent = 0

    def send(self, *commands: str) -> bool:
        with self.path.open("a", encoding="utf-8") as f:
            f.writelines(c + "\n" for c in commands)
        self.sent += len(commands)
        end = time.time() + 10
        while time.time() < end:
            if len(re.findall(r"overlay: panel command ", self.game.text())) >= self.sent:
                return True
            time.sleep(0.1)
        return False


def fresh_present(game: Game, timeout: float = 15) -> Path | None:
    seen = set(game.captures())
    end = time.time() + timeout
    while time.time() < end and game.alive():
        new = [d for d in game.captures() if d not in seen]
        if len(new) >= 3 and (new[1] / "present.bmp").exists():
            return new[1] / "present.bmp"
        time.sleep(0.2)
    return None


def measure(game: Game, setting: str, width: int, height: int, png: Path) -> bool:
    want = picture_box(setting, width, height)
    got = None
    for _ in range(4):
        bmp = fresh_present(game)
        if bmp is None:
            break
        img = Image.open(bmp)
        img.convert("RGB").save(png)
        if img.size != (width, height):
            say(
                f"FAIL: the window picture is {img.size[0]}x{img.size[1]},"
                f" the window was set to {width}x{height}"
            )
            return False
        got = lit_box(bmp)
        if (
            got
            and all(0 <= g - w <= 2 for g, w in zip(got[:2], want[:2], strict=True))
            and all(0 <= w - g <= 4 for g, w in zip(got[2:], want[2:], strict=True))
        ):
            say(
                f"PASS: {width}x{height} window, aspect_ratio {setting}:"
                f" picture {got[2]}x{got[3]} at x={got[0]} y={got[1]}"
                f" (expected {want[2]}x{want[3]} at x={want[0]} y={want[1]})"
            )
            return True
    say(
        f"FAIL: {width}x{height} window, aspect_ratio {setting}:"
        f" picture {got}, expected {want} (x, y, width, height)"
    )
    return False


OLD_KEYS = (
    'aspect_ratio = "21:9"\nultrawide = false\nhdr = "on"\nhdr_paper_white = 250\nhdr_peak = 600\n'
)
DISPLAY_CHANGES = [
    "aspect_ratio=4:3",
    "aspect_ratio=16:10",
    "aspect_ratio=16:9",
    "aspect_ratio=32:9",
    "ultrawide=1",
    "aspect_ratio=auto",
    "resolution=1680x720",
    "ultrawide=0",
    "aspect_ratio=4:3",
    "aspect_ratio=21:9",
    "resolution=1280x960",
    "aspect_ratio=auto",
    "aspect_ratio=16:9",
    "aspect_ratio=4:3",
]


def display_rows(game: Game, panel: Panel, evidence: Path) -> bool:
    width, height, setting, ultrawide = 1280, 720, "21:9", "false"
    for line in OLD_KEYS.splitlines():
        logged = line.replace('"', "'")
        if logged not in game.text():
            say(f"FAIL: the log does not show the loaded setting {logged}")
            return False
    say(f"PASS: the game loaded {', '.join(OLD_KEYS.splitlines())}")
    if not (m := re.search(r"vulkan: hdr = on has no effect.*", game.text())):
        say("FAIL: the log does not say that hdr = on has no effect")
        return False
    say(f"PASS: log line: {m.group(0)}")
    if not measure(game, setting, width, height, evidence / "01-start.png"):
        return False

    if not panel.send("open"):
        say("FAIL: the game did not open the settings panel")
        return False
    rows = None
    end = time.time() + 5
    while rows is None and time.time() < end:
        rows = re.search(r"overlay: the settings panel draws the rows (.*)", game.text())
        time.sleep(0.2)
    labels = rows.group(1).split(", ") if rows else []
    if "Aspect ratio" not in labels or "Ultrawide" not in labels:
        say(f"FAIL: the settings panel has no Aspect ratio or no Ultrawide row: {labels}")
        return False
    if hdr := [
        label for label in labels if "HDR" in label or label in ("Paper white", "Peak brightness")
    ]:
        say(f"FAIL: the settings panel draws HDR rows on macOS: {hdr}")
        return False
    say(
        "PASS: the settings panel draws Aspect ratio and Ultrawide and no HDR row:"
        f" {', '.join(labels)}"
    )
    if (shot := fresh_present(game)) is None:
        say("FAIL: no capture of the window with the settings panel")
        return False
    Image.open(shot).convert("RGB").save(evidence / "02-panel.png")
    say(f"PASS: wrote {evidence / '02-panel.png'}")

    for number, command in enumerate(DISPLAY_CHANGES, 3):
        key, value = command.split("=")
        if key == "aspect_ratio":
            setting = value
        elif key == "ultrawide":
            ultrawide = "true" if value == "1" else "false"
        else:
            width, height = (int(n) for n in value.split("x"))
        if not panel.send("open", command, "apply", "close"):
            say(f"FAIL: the game did not take the panel command {command}")
            return False
        say(f"  panel: {command}, Apply")
        label = command.replace("=", "-").replace(":", "x")
        if not measure(game, setting, width, height, evidence / f"{number:02d}-{label}.png"):
            return False

    if not panel.send("open", "save", "close"):
        say("FAIL: the game did not save the settings")
        return False
    time.sleep(0.5)
    saved = (game.stage / "settings.toml").read_text().splitlines()
    want = [
        f"aspect_ratio = '{setting}'",
        f"ultrawide = {ultrawide}",
        f"width = {width}",
        f"height = {height}",
        "hdr = 'on'",
        "hdr_paper_white = 250",
        "hdr_peak = 600",
    ]
    if missing := [line for line in want if line not in saved]:
        say(f"FAIL: settings.toml after Save has no line {missing}")
        return False
    say(f"PASS: Save wrote {', '.join(want)}")
    if not game.alive() or game.trapped():
        say("FAIL: the game stopped or its log reports a crash")
        return False
    return True


def display(args: argparse.Namespace) -> int:
    evidence = Path(args.evidence).resolve() / "display"
    evidence.mkdir(parents=True, exist_ok=True)
    env = {"SIMSBO_STEP": "step.txt", "SIMSBO_PANEL": "panel.txt", "XBE_CAPTURE_PRESENT": "1"}
    for attempt in (1, 2, 3):
        say(f"--- household walk, attempt {attempt} of 3 ---")
        game = Game(
            args.bin,
            args.stage,
            env,
            settings=WINDOW_SETTINGS.format(width=1280, height=720) + OLD_KEYS,
        )
        try:
            walked = walk_to_household(game, evidence, attempt)
            ok = walked and display_rows(game, Panel(game), evidence)
        finally:
            game.stop()
        shutil.copy2(game.log, evidence / "display.log")
        if walked:
            return 0 if ok else 1
    return 1


def at_least_one(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="mode", required=True)
    for mode in (
        "household",
        "pad",
        "firststart",
        "launcherstart",
        "interrupt",
        "quarantine",
        "tools",
        "update",
        "display",
    ):
        p = sub.add_parser(mode)
        p.add_argument("--bin", required=True)
        p.add_argument("--stage", required=True)
        p.add_argument("--evidence", required=True)
    measurements = {
        "ab": (
            "Compares the code from before the two speed-ups of XboxXBERecomp#28 with the code "
            "that has them, on the same frames. The game starts on a copy of the hard disk that "
            "the household mode left (--save), goes into the saved household and waits there "
            "for the first message of the game, which stops the scene. Then the files "
            "no_state_dirty and no_draw_reuse in the capture folder turn the old code on and off "
            "in turns, and the mode gives the median of each code from the XBE_PERF lines. It "
            "captures a frame before the measurement and after each turn, and none in a "
            "measured second."
        ),
        "verify": (
            "Walks a new game into a loaded household with XBE_STATE_VERIFY=1 and fails when "
            "the log names a change of draw state that no mark covered."
        ),
        "gaps": (
            "Walks a new game into a loaded household and reads the time between two frame "
            "captures from the log. The game captures every 60th frame, so a gap over one "
            "second means frames that came late. Fails when the shader cache was not warm, or "
            "when the worst gap at the load of the household is longer than the worst gap of "
            "the rest of the walk."
        ),
    }
    for mode, text in measurements.items():
        p = sub.add_parser(mode, help=text, description=text)
        p.add_argument("--bin", required=True)
        p.add_argument("--stage", required=True)
        p.add_argument("--evidence", required=True)
        p.add_argument("--label", default="run", help="the name in the evidence file names")
        if mode == "gaps":
            p.add_argument(
                "--runs", type=at_least_one, default=3, help="walks, one after the other"
            )
        if mode == "ab":
            p.add_argument("--save", required=True, help="a stage folder with a saved family")
            p.add_argument(
                "--switch",
                action="append",
                choices=("no_state_dirty", "no_draw_reuse"),
                help="only this speed-up changes (default: both)",
            )
            p.add_argument("--seconds", type=at_least_one, default=15, help="the length of a turn")
            p.add_argument("--windows", type=at_least_one, default=2, help="turns for each code")
            p.add_argument(
                "--still",
                action="store_true",
                help=(
                    "fail when a frame after a turn differs from the first in more than 2 "
                    "percent of its pixels or in one line of its draw list"
                ),
            )
            p.add_argument(
                "--draws",
                type=int,
                default=0,
                help="fail when the scene is more than 1 percent away from this draw count",
            )
            p.add_argument(
                "--uncapped",
                action="store_true",
                help="no frame cap and no vsync, to read frames per second",
            )
    f = sub.add_parser("frame")
    f.add_argument("file")
    args = ap.parse_args()
    if args.mode == "frame":
        img = load(Path(args.file))
        ok, text = picture_verdict(img)
        say(f"{classify(img)}: {'picture' if ok else 'NOT a picture'} ({text})")
        return 0 if ok else 1
    if sys.platform != "darwin":
        sys.exit(f"macos_drive.py: the {args.mode} mode runs on macOS only")
    # A kill or a closed terminal must run the finally blocks, which stop the game.
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda number, frame: sys.exit(128 + number))
    modes = {
        "household": household,
        "pad": pad,
        "firststart": firststart,
        "launcherstart": launcherstart,
        "interrupt": interrupt,
        "quarantine": quarantine,
        "tools": tools,
        "update": update,
        "display": display,
        "ab": ab,
        "verify": verify,
        "gaps": gaps,
    }
    return modes[args.mode](args)


if __name__ == "__main__":
    sys.exit(main())
