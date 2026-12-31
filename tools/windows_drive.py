#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.15"
# dependencies = ["numpy", "pillow", "pycaw"]
# ///
"""Drive the native Windows build for tools/check_windows.sh and judge what it shows.

  windows_drive.py household --bin EXE --stage DIR --evidence DIR [--renderer vulkan|d3d12|d3d11]
                             [--env NAME=VALUE ...]
  windows_drive.py perf      --bin EXE --stage DIR --evidence DIR --renderer R --save DIR
                             [--label NAME] [--settle S] [--seconds S] [--uncapped] [--draws N]
                             [--env NAME=VALUE ...]
  windows_drive.py ab        --bin EXE --stage DIR --evidence DIR --renderer R --save DIR
                             [--label NAME] [--seconds S] [--windows N] [--still] [--uncapped]
                             [--draws N] [--switch no_state_dirty|no_draw_reuse ...]
  windows_drive.py launcher  --bin EXE --stage DIR --evidence DIR [--env NAME=VALUE ...]
  windows_drive.py frame FILE

Every mode that reaches a household walks there with household_walk.py, through the bridge of the
game (XBE_BRIDGE): bridge presses that stop when a state of tools/states.toml holds
(SIMSBO_STATES names another file). The walk waits for the first message of the household, takes
the frame with recomp bridge frame and tests it. The bridge calls and replies of a walk go to a file
<name>-walk.log in the evidence folder.

household without --renderer carries every criterion that needs a household, in two starts in a
1280x720 window. In Vulkan the intro movie must fill the window, a new game is walked into the
household, which makes a family and saves it, and the display rows of the F1 panel are changed
there (SIMSBO_PANEL); after each change the presented picture (XBE_CAPTURE_PRESENT) must have the
place and size the settings give it. In Direct3D 12, on a display that Windows runs in HDR when
there is one, the walk loads that family and the HDR rows are changed. Each start must draw with
its renderer. In each, A closes the message and the household runs 1200 frames: in Vulkan before the
rows, in Direct3D 12 after them, because the panel is see-through and its pictures there need the
still scene behind the open message. The late frames of the menus, of the loading screen and of play
up to the end of those 1200 (XBE_PERF) must keep to the limits of household_walk.py. In Vulkan no
draw from the load on may wait for its pipeline (XboxXBERecomp#88).
The Direct3D 12 start ends with the mouse cursor, the icon and the exit. The real pointer goes to
the middle of the game window for some seconds and then back to its place.
The hard disk with the save stays in <stage>/vulkan. household --renderer NAME is one new game walk
in that renderer, and its save stays in the stage folder.

Apart from the walk the game is its own camera: XBE_CAPTURE_EVERY writes a folder for a frame
(final.bmp, the picture it presents, and frame.txt, one line per draw).

perf starts the game on a copy of such a hard disk (--save), loads the saved family and waits in
its household for the first message of the game ("Hey Pat!"). The game stops behind that message:
the camera and the Sims do not move, and two frames of one run differ in 0.04 percent of their
pixels. Each run stops at another moment of the dance, so two runs draw the same scene, with
about 2080 draws per frame, but not the same frames. perf leaves the message open and reads the
perf lines the game logs once a second with XBE_PERF. The game takes no frame capture while it
is measured, because a capture costs frame time: the file pause in the capture folder stops them.
--draws N fails a run whose draw count per frame is more than 1 percent away from N. Two runs
of thirty had 100 draws fewer, and such a run does not compare with the others.
--env passes a switch to the game, to compare two code paths of one build.

ab compares the code from before the two speed-ups of XboxXBERecomp#28 with the code that has
them, on the same frames. It starts as perf does. Then a file in the capture folder turns the old
code on and off while the game runs (no_state_dirty, no_draw_reuse), for --seconds each time and
--windows times each way, and ab gives the median of each code. Without --switch it is both
files in Vulkan and no_state_dirty alone in the other renderers, which reused the state of the
draw before already. --uncapped runs the game without frame cap and vsync, to read frames per
second. It takes a frame capture before the measurement and after each turn, and no capture in a
measured second. --still fails the run when one of the later captures differs from the first in
more than 0.5 percent of its pixels or in one line of its draw list. --draws N is the reference
draw count of ab: a run on another frame is kept, and the medians of state and draw are also
given scaled to N draws. The run fails when its draw count is more than
20 percent away from N, which is another scene.

launcher starts the game as a fresh unzip does, with no settings.toml, and works its launcher with
--launcher-script: the disc, each preset with the values it sets, the game's own settings, a
change of four settings, and PLAY from the virtual pad. The launcher saves pictures of its pages
(XBE_LAUNCHER_SHOTS). The home page must change when the disc is taken away, because the art and
the colours of the skin come from the disc, and the launcher folder of the repository must hold
style sheets, fonts and their licence texts only. After PLAY the settings.toml must hold what the
launcher showed, and the game must reach the main menu through its bridge, where the frame that
recomp bridge frame takes must not be black (launcher-menu.png).

Each run uses a fresh stage folder inside out/check. The sound is off: the PC's output is muted
until the game's log shows that it read XBE_MUTE.
"""

import argparse
import contextlib
import ctypes
import functools
import importlib
import itertools
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import time
import tomllib
from collections.abc import Callable
from ctypes import wintypes
from pathlib import Path
from typing import Any, Self, TypedDict

import household_walk
import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageGrab

type Picture = NDArray[np.int_]
type PerfSample = dict[str, float]
type Box = tuple[int, int, int, int]


class FrameStats(TypedDict):
    lit: float
    mean: float
    colours: int
    size: str


GAME_LOG = "simsbo.log"
SCRUBBED = ("SIMSBO_AUTOSTART", "SIMSBO_STEP")

# A frame counts as a picture, not a black or flat screen, when all three hold.
MIN_LIT_FRACTION = 0.60  # share of pixels with luma above 24
MIN_MEAN_LUMA = 40.0
MIN_COLOURS = 4000
# docs/playtest.md: a movie is 1 draw per frame, the title 6 to 8, the main menu 55,
# Create-a-Sim 328 to 480 and a loaded household more than 2000.
TITLE_MAX_DRAWS = 25

DRAW_RE = re.compile(r"^\d+ draw ", re.MULTILINE)
TRAP_RE = re.compile(r"guest trap|unhandled exception|failed to start|could not reserve")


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


WM_CLOSE = 0x0010
ES_CONTINUOUS, ES_SYSTEM_REQUIRED, ES_DISPLAY_REQUIRED = 0x80000000, 0x1, 0x2


@functools.cache
def user32() -> ctypes.WinDLL:
    dll = ctypes.WinDLL("user32", use_last_error=True)
    dll.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    dll.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    dll.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    dll.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    dll.MonitorFromWindow.restype = wintypes.HMONITOR
    dll.SendMessageTimeoutW.argtypes = [
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
        wintypes.UINT,
        wintypes.UINT,
        ctypes.POINTER(ctypes.c_size_t),
    ]
    return dll


@functools.cache
def kernel32() -> ctypes.WinDLL:
    return ctypes.WinDLL("kernel32", use_last_error=True)


class Mute:
    """Mutes the default output device and puts its mute state back."""

    def __enter__(self) -> Self:
        self.volume: Any = None
        try:
            pycaw = importlib.import_module("pycaw.pycaw")
            dev = pycaw.AudioUtilities.GetSpeakers()
            try:
                self.volume = dev.EndpointVolume
            except AttributeError:
                context = importlib.import_module("comtypes").CLSCTX_ALL
                interface: type[Any] = pycaw.IAudioEndpointVolume
                self.volume = ctypes.cast(
                    dev.Activate(interface._iid_, context, None), ctypes.POINTER(interface)
                )
            self.was = self.volume.GetMute()
            self.volume.SetMute(1, None)
        except Exception as e:
            # a PC with no output device plays no sound either
            if self.volume is not None or (
                "0x80070490" not in repr(e) and "Element not found" not in repr(e)
            ):
                raise
        return self

    def __exit__(self, *_: object) -> None:
        if self.volume is not None:
            self.volume.SetMute(self.was, None)


def junction(target: Path, link: Path) -> None:
    importlib.import_module("_winapi").CreateJunction(str(target), str(link))


def wipe(stage: Path) -> None:
    """Deletes a stage folder.

    Its links to the game files and the shader cache go first, as links.
    """
    for name in ("assets", "shadercache"):
        link = stage / name
        if link.is_junction():
            link.rmdir()
    if (stage / "assets").exists() or (stage / "shadercache").exists():
        raise SystemExit(
            f"refusing to delete {stage}: assets or shadercache in it is a real folder"
        )
    shutil.rmtree(stage, ignore_errors=True)


class Game:
    """One run of the built game in a stage folder.

    hdd is a hard disk folder to start from, a copy of it. Without one the hard disk is empty, so
    the game has no save. settings are lines for settings.toml after the renderer and the window
    size.
    """

    def __init__(
        self,
        binary: str | Path,
        stage: str | Path,
        renderer: str,
        extra_env: dict[str, str],
        hdd: Path | None = None,
        settings: str = "fps_cap = 60\nvsync = true\n",
        width: int = 1280,
        height: int = 960,
        launcher_script: str | None = None,
        launcher_shots: Path | None = None,
    ) -> None:
        self.binary = Path(binary).resolve()
        self.stage = Path(stage).resolve()
        repo = Path(__file__).resolve().parent.parent
        allowed = (repo / "out" / "check").resolve()
        if self.stage == allowed or not self.stage.is_relative_to(allowed):
            raise SystemExit(
                f"refusing to wipe a stage folder that is not inside {allowed}: {self.stage}"
            )
        self.exe = self.stage / self.binary.name
        wipe(self.stage)
        self.stage.mkdir(parents=True)
        shutil.copy2(self.binary, self.exe)
        code = self.binary.with_suffix(".dll")
        if not code.exists():
            raise SystemExit(f"FAIL: no game code at {code}: run build.bat")
        for dll in self.binary.parent.glob("*.dll"):
            if dll != code:
                shutil.copy2(dll, self.stage)
        # After the executable, with the time of the copy: the game takes build.bat's DLL as
        # current only when it is the newer of the two, and the stage has no compiler folder to
        # build another.
        shutil.copy(code, self.stage)
        junction((repo / "assets").resolve(), self.stage / "assets")
        cache = self.binary.parent / "shadercache"
        cache.mkdir(exist_ok=True)
        junction(cache, self.stage / "shadercache")
        if hdd is not None:
            shutil.copytree(hdd, self.stage / "hdd")
        command = [str(self.exe)]
        if launcher_script is None:
            (self.stage / "settings.toml").write_text(
                f'renderer = "{renderer}"\ndisplay_mode = "windowed"\n'
                f"width = {width}\nheight = {height}\n{settings}"
            )
        else:
            script = self.stage / "launcher.txt"
            script.write_text(launcher_script)
            command += ["--launcher-script", str(script)]
        self.cap = self.stage / "cap"
        self.cap.mkdir()
        self.log = self.stage / "logs" / GAME_LOG
        # Switches from the caller's shell that would press buttons or change what the game draws
        # and logs.
        env = {
            k: v for k, v in os.environ.items() if k not in SCRUBBED and not k.startswith("XBE_")
        }
        env.update(
            {
                "XBE_MUTE": "1",
                "XBE_CAPTURE_DIR": str(self.cap),
                "XBE_CAPTURE_EVERY": "60",
            }
        )
        if launcher_script is None:
            env["XBE_SKIP_LAUNCHER"] = "1"
        else:
            env["XBE_LAUNCHER_SHOTS"] = str(launcher_shots or self.stage)
        env.update(extra_env)
        if "XBE_BRIDGE" in env:
            household_walk.build_client_before_the_game()
        # The owner can be away: keep the display awake so the game keeps presenting.
        kernel32().SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED)
        with Mute():
            self.proc = subprocess.Popen(
                command,
                cwd=self.stage,
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            self.started = time.time()
            say(f"launched {self.exe} (pid {self.proc.pid}), log {self.log}")
            end = time.time() + (60 if launcher_script is None else LAUNCHER_SCRIPT_SECONDS)
            while time.time() < end and self.alive() and "XBE_MUTE" not in self.text():
                time.sleep(0.2)
            if "XBE_MUTE" not in self.text():
                self.stop()
                if launcher_script is not None:
                    launcher_script_passed(self.lines(), launcher_script)
                raise SystemExit("FAIL: the game did not log that its sound is off (XBE_MUTE)")

    def alive(self) -> bool:
        return self.proc.poll() is None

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

    def windows(self) -> list[int]:
        """The visible top-level windows of the game."""
        found: list[int] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def each(hwnd: int, _: int) -> bool:
            pid = wintypes.DWORD()
            user32().GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == self.proc.pid and user32().IsWindowVisible(hwnd):
                found.append(hwnd)
            return True

        user32().EnumWindows(each, 0)
        return found

    def captures(self) -> list[Path]:
        """The capture folders that are completely written, oldest first. Old ones are deleted."""
        return household_walk.finished_captures(self.cap)

    def pause_captures(self, paused: bool) -> None:
        """The game takes no timed capture while its capture folder holds the file pause."""
        if paused:
            (self.cap / "pause").write_text("")
        else:
            (self.cap / "pause").unlink(missing_ok=True)

    def fresh_frame(self, timeout: float = 10.0) -> Path | None:
        """The folder of a frame capture that the game finished after this call, or None."""
        seen = set(self.cap.iterdir())
        end = time.time() + timeout
        while time.time() < end and self.alive():
            new = [d for d in self.captures() if d not in seen]
            if new:
                return new[-1]
            time.sleep(0.2)
        return None

    def stop(self) -> None:
        if self.alive():
            for hwnd in self.windows():
                user32().PostMessageW(hwnd, WM_CLOSE, 0, 0)
            try:
                self.proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        kernel32().SetThreadExecutionState(ES_CONTINUOUS)


def save_png(bmp: Path, png: Path) -> tuple[bool, str]:
    png.parent.mkdir(parents=True, exist_ok=True)
    Image.open(bmp).convert("RGB").save(png)
    return picture_verdict(load(png))


def count_draws(folder: Path) -> int:
    try:
        return len(DRAW_RE.findall((folder / "frame.txt").read_text(errors="replace")))
    except OSError:
        return 0


def switches(args: argparse.Namespace) -> dict[str, str]:
    """The --env switches as a dict."""
    pairs = (pair.partition("=") for pair in args.env or [])
    return {name: value for name, _, value in pairs}


def why_stopped(game: Game) -> str | None:
    """Why the game cannot go on: it exited, or its log reports a crash. None while it runs."""
    if not game.alive():
        return f"the game exited with code {game.proc.returncode}"
    if line := game.trapped():
        return f"the game log reports a crash: {line.strip()}"
    return None


def walk_household(
    game: Game,
    log: Path,
    shot: Path,
    from_save: bool = False,
    before: Callable[[household_walk.Step], None] | None = None,
) -> bool:
    """Walk the game into its household with the first message open, and test the frame there.

    The game runs with XBE_BRIDGE. from_save loads the family on its hard disk, else the walk makes
    a family, which the game saves. before goes to household_walk.walk. The frame goes to shot and
    each bridge call and reply to log. False, with a FAIL line, when a state did not match or the
    frame is not a picture.
    """
    start = household_walk.SAVED_GAME if from_save else household_walk.NEW_GAME
    household_walk.note_walk(str(log))
    try:
        with log.open("w", encoding="utf-8") as out:
            bridge = household_walk.Bridge(game.proc.pid, out, lambda: why_stopped(game))
            household_walk.walk(bridge, (*start, *household_walk.FIRST_MESSAGE), before)
            bridge.frame(shot)
    except household_walk.WalkError as failure:
        say(f"FAIL: household walk: {failure}")
        return False
    say("PASS: loaded household with its first message open")
    ok, text = picture_verdict(load(shot))
    if not ok:
        say(f"FAIL: the household frame is not a picture: {text}")
        return False
    say(f"PASS: household frame is a picture ({text})")
    say(f"PASS: wrote {shot}")
    return True


def close_message(game: Game, log: Path, before: Callable[[household_walk.Step], None]) -> bool:
    """After walk_household, close the first message with A and run SETTLED_FRAMES frames.

    before goes to household_walk.walk, and the bridge calls go to the end of log. False, with a
    FAIL line, when live_dialogue still holds after those frames.
    """
    try:
        with log.open("a", encoding="utf-8") as out:
            bridge = household_walk.Bridge(game.proc.pid, out, lambda: why_stopped(game))
            household_walk.walk(bridge, household_walk.CLOSE_MESSAGE, before)
            if bridge.matched("wait", "--until", "live_dialogue", "--frames", "1"):
                raise household_walk.WalkError(
                    f"state live_dialogue still holds {household_walk.SETTLED_FRAMES} frames "
                    "after A on the first message"
                )
    except household_walk.WalkError as failure:
        say(f"FAIL: household walk: {failure}")
        return False
    say(
        f"PASS: closed the first message and ran {household_walk.SETTLED_FRAMES} frames in the "
        "household"
    )
    return True


def scene_drawn(game: Game, png: Path) -> bool:
    game.pause_captures(False)
    capture = game.fresh_frame(30.0)
    if capture is None:
        say("FAIL: household scene: no frame capture of the household")
        return False
    return household_walk.scene_rule(count_draws(capture), save_png(capture / "final.bmp", png))


def household_in(args: argparse.Namespace) -> int:
    """One new game walk into the household in the renderer of --renderer."""
    evidence = Path(args.evidence).resolve()
    evidence.mkdir(parents=True, exist_ok=True)
    shot = evidence / f"household-{args.renderer}.png"
    shot.unlink(missing_ok=True)
    scene = evidence / f"household-scene-{args.renderer}.png"
    scene.unlink(missing_ok=True)
    # This mode lists no late frames: a list from the two-start mode is of another log.
    (evidence / f"household-frames-{args.renderer}.txt").unlink(missing_ok=True)
    game = Game(args.bin, args.stage, args.renderer, {**switches(args), "XBE_BRIDGE": "1"})
    try:
        if not walk_household(game, evidence / f"household-walk-{args.renderer}.log", shot):
            return 1
        drawn = scene_drawn(game, scene)
        return 0 if check_renderer(game, args.renderer) and drawn else 1
    finally:
        game.stop()
        if game.log.exists():
            shutil.copy2(game.log, evidence / f"household-{args.renderer}.log")


LAUNCHER_SCRIPT_SECONDS = 120
NO_DISC_WHY = "Choose the game disc first: its disc image, or the folder with its files."
LAUNCHER_PRESETS: dict[str, dict[str, str]] = {
    "Recommended": {
        "display_mode": "borderless",
        "resolution": "desktop",
        "render_percent": "100",
        "fps_cap": "60",
        "vsync": "true",
        "anisotropic_filtering": "16",
        "aspect_ratio": "auto",
        "custom_textures": "true",
        "keyboard_mouse": "true",
    },
    "Original Xbox": {
        "render_percent": "100",
        "fps_cap": "60",
        "vsync": "true",
        "anisotropic_filtering": "0",
        "aspect_ratio": "4:3",
        "custom_textures": "false",
        "hdr": "off",
        "keyboard_mouse": "false",
    },
    "Steam Deck": {
        "display_mode": "fullscreen",
        "resolution": "1280x800",
        "render_percent": "100",
        "fps_cap": "60",
        "vsync": "true",
        "anisotropic_filtering": "4",
        "aspect_ratio": "auto",
        "hdr": "off",
        "keyboard_mouse": "true",
    },
}
LAUNCHER_SHOTS = (
    "launcher-home.png",
    "launcher-nodisc.png",
    "launcher-preset-original-xbox.png",
    "launcher-preset-steam-deck.png",
    "launcher-preset-recommended.png",
    "launcher-controls.png",
    "launcher-display.png",
)
SAVED_BY_PLAY: dict[str, object] = {
    "display_mode": "windowed",
    "width": 1280,
    "height": 720,
    "aspect_ratio": "auto",
    "fps_cap": 60,
    "vsync": True,
    "anisotropic_filtering": 16,
    "keyboard_mouse": True,
    "mouse_camera": 125,
}
SKIN_FILE_KINDS = (".rcss", ".ttf", ".otf", ".txt")
MIN_DISC_LOOK_SHARE = 0.90
LAUNCHER_LINE_RE = re.compile(r"launcher-script: (PASS|FAIL) (.*)")


def preset_expects(settings: dict[str, str]) -> list[str]:
    return [f"expect setting:{key} {value}" for key, value in settings.items()]


def launcher_commands(disc: Path, presets: dict[str, dict[str, str]]) -> str:
    """The script of the launcher check, for macos_drive.py too.

    presets are in the order of the home page, with Recommended first.
    """
    recommended, *others = enumerate(presets)
    lines = [
        "wait 1000",
        "expect page home",
        "expect disc-state ready",
        "expect play on",
        "expect preset Recommended",
        *preset_expects(presets["Recommended"]),
        "expect setting:mouse_camera 100",
        "expect picture:logo 256x256",
        "expect picture:backdrop 256x256",
        "expect picture:hero 512x256",
        "expect style disc",
        "wait 300",
        "shot launcher-home",
        "disc none",
        "expect play off",
        f"expect play-why {NO_DISC_WHY}",
        "expect style none",
        "wait 300",
        "shot launcher-nodisc",
        f"disc {disc}",
        "expect disc-state ready",
        "expect play on",
        "expect style disc",
    ]
    for index, name in (*others, recommended):
        lines += [
            f"click #preset:{index}",
            f"expect preset {name}",
            *preset_expects(presets[name]),
            "wait 300",
            f"shot launcher-preset-{name.lower().replace(' ', '-')}",
        ]
    lines += [
        "click #tab:Controls",
        "expect page settings:Controls",
        "mouse #set:keyboard_mouse",
        "expect focus set:keyboard_mouse",
        "key Right",
        "expect setting:keyboard_mouse false",
        "expect preset Custom",
        "key R",
        "expect setting:keyboard_mouse true",
        "expect preset Recommended",
        "mouse #set:mouse_camera",
        "expect focus set:mouse_camera",
        "key Right",
        "expect setting:mouse_camera 125",
        "expect preset Recommended",
        "wait 300",
        "shot launcher-controls",
        "click #tab:Display",
        "expect page settings:Display",
        "mouse #set:display_mode",
        "expect focus set:display_mode",
        "key Right",
        "expect setting:display_mode windowed",
        "mouse #set:resolution",
        "expect focus set:resolution",
        "key Left",
        "expect setting:resolution 1280x720",
        "expect preset Custom",
        "wait 300",
        "shot launcher-display",
        "click #tab:home",
        "expect page home",
        "expect play on",
        "pad start",
    ]
    return "\n".join(lines) + "\n"


def launcher_script_passed(lines: list[str], script: str) -> bool:
    expected = sum(line.startswith("expect ") for line in script.splitlines())
    results = [m.groups() for line in lines if (m := LAUNCHER_LINE_RE.search(line))]
    for verdict, text in results:
        say(f"{verdict}: launcher: {text}")
    passed = sum(verdict == "PASS" for verdict, _ in results)
    finished = any("launcher-script: finished with 0 failures" in line for line in lines)
    if passed != expected or len(results) != expected or not finished:
        say(
            f"FAIL: the launcher script did not pass each of its {expected} checks"
            f" ({passed} passed, {len(results) - passed} failed)"
        )
        return False
    say(f"PASS: the launcher script passed each of its {expected} checks")
    return True


def skin_in_repo(repo: Path) -> bool:
    folder = repo / "launcher"
    if not (folder / "skin.rcss").is_file():
        say("FAIL: the repository has no skin at launcher/skin.rcss")
        return False
    files = sorted(p for p in folder.rglob("*") if p.is_file())
    other = [str(p.relative_to(repo)) for p in files if p.suffix.lower() not in SKIN_FILE_KINDS]
    if other:
        say(f"FAIL: launcher/ holds files that are no style sheet, font or licence text: {other}")
        return False
    say(
        f"PASS: launcher/ holds style sheets, fonts and their licence texts only"
        f" ({len(files)} files), so the repository gives the launcher no picture"
    )
    return True


def disc_look_share(with_disc: Path, without_disc: Path) -> float | None:
    a, b = load(with_disc), load(without_disc)
    if a.shape != b.shape:
        return None
    return float((np.abs(a - b).max(axis=2) > 24).mean())


def saved_by_play(game: Game) -> bool:
    try:
        written = tomllib.loads((game.stage / "settings.toml").read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as e:
        say(f"FAIL: PLAY left no settings.toml that can be read: {e}")
        return False
    wrong = {k: written.get(k) for k, value in SAVED_BY_PLAY.items() if written.get(k) != value}
    disc = written.get("disc", "")
    try:
        same_disc = bool(disc) and Path(disc).samefile(game.stage / "assets")
    except OSError:
        same_disc = False
    if not same_disc:
        wrong["disc"] = disc
    if wrong:
        say(f"FAIL: settings.toml after PLAY has other values than the launcher showed: {wrong}")
        return False
    say(f"PASS: PLAY wrote settings.toml with {SAVED_BY_PLAY} and the disc {disc}")
    return True


def launcher(args: argparse.Namespace) -> int:
    evidence = Path(args.evidence).resolve()
    menu = evidence / "launcher-menu.png"
    log_copy = evidence / "launcher.log"
    for name in (*LAUNCHER_SHOTS, menu.name, log_copy.name):
        (evidence / name).unlink(missing_ok=True)
    ok = skin_in_repo(Path(__file__).resolve().parent.parent)
    stage = Path(args.stage).resolve()
    script = launcher_commands(stage / "assets", LAUNCHER_PRESETS)
    try:
        game = Game(
            args.bin,
            stage,
            "",
            {**switches(args), "XBE_BRIDGE": "1"},
            launcher_script=script,
            launcher_shots=evidence,
        )
    except SystemExit:
        with contextlib.suppress(OSError):
            shutil.copy2(stage / "logs" / GAME_LOG, log_copy)
        raise
    try:
        lines = game.lines()
        opened = re.search(r"launcher: open, (.*)", game.text())
        if opened:
            say(f"PASS: a start with no settings.toml opens the launcher: {opened.group(1)}")
        else:
            say("FAIL: the game did not open its launcher")
            ok = False
        ok = launcher_script_passed(lines, script) and ok
        broken = [line.strip() for line in lines if "launcher: rmlui:" in line]
        if broken:
            say(f"FAIL: RmlUi warns about the pages or the style of the launcher: {broken[:5]}")
            ok = False
        else:
            say("PASS: RmlUi logs no warning and no error about the pages or the style")
        missing = [name for name in LAUNCHER_SHOTS if not (evidence / name).exists()]
        if missing:
            say(f"FAIL: the launcher saved no picture {missing}")
            ok = False
        else:
            say(
                f"PASS: the launcher saved {len(LAUNCHER_SHOTS)} pictures of its pages"
                f" in {evidence}"
            )
            share = disc_look_share(evidence / LAUNCHER_SHOTS[0], evidence / LAUNCHER_SHOTS[1])
            if share is None:
                say("FAIL: the home page with the disc and without it have different sizes")
                ok = False
            elif share >= MIN_DISC_LOOK_SHARE:
                say(
                    f"PASS: the launcher takes its look from the disc: {share:.0%} of the home"
                    f" page changes when the disc is taken away (at least"
                    f" {MIN_DISC_LOOK_SHARE:.0%})"
                )
            else:
                say(
                    f"FAIL: the launcher does not take its look from the disc: {share:.0%} of the"
                    f" home page changes when the disc is taken away (at least"
                    f" {MIN_DISC_LOOK_SHARE:.0%})"
                )
                ok = False
        if any(line.rstrip().endswith("launcher: PLAY") for line in lines):
            say("PASS: PLAY in the launcher started the game")
        else:
            say("FAIL: PLAY in the launcher did not start the game")
            ok = False
        ok = saved_by_play(game) and ok
        try:
            with (evidence / "launcher-walk.log").open("w", encoding="utf-8") as log:
                bridge = household_walk.Bridge(game.proc.pid, log, lambda: why_stopped(game))
                # The menu buttons slide in over about 150 frames after main_menu holds
                # (measured on macOS), so the frame shows the whole menu.
                household_walk.walk(
                    bridge,
                    (
                        household_walk.TO_TITLE,
                        household_walk.Press("start", "main_menu", 1.5, 30),
                        household_walk.Delay(2.5),
                    ),
                )
                bridge.frame(menu)
        except household_walk.WalkError as failure:
            say(f"FAIL: the walk to the main menu: {failure}")
            return 1
        good, text = picture_verdict(load(menu))
        if not good:
            say(f"FAIL: the main menu frame is not a picture: {text}")
            return 1
        say("PASS: the game reached the main menu through its bridge")
        say(f"PASS: wrote {menu} ({text})")
        return 0 if ok else 1
    finally:
        game.stop()
        if game.log.exists():
            shutil.copy2(game.log, evidence / "launcher.log")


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


def perf_samples(lines: list[str]) -> list[PerfSample]:
    """One dict for each second the game logged: the three perf lines of that second together."""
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


CAPTURED_RE = re.compile(r"\[\s*([\d.]+)\] \w+: frame captured to")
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


def perf(args: argparse.Namespace) -> int:
    evidence = Path(args.evidence).resolve()
    evidence.mkdir(parents=True, exist_ok=True)
    save = Path(args.save).resolve()
    if not (save / "hdd").is_dir():
        say(f"FAIL: no hard disk with a save at {save / 'hdd'}: run the household check first")
        return 1
    extra = {"XBE_PERF": "1", **switches(args)}
    settings = "fps_cap = 0\nvsync = false\n" if args.uncapped else "fps_cap = 60\nvsync = true\n"
    game = Game(
        args.bin,
        args.stage,
        args.renderer,
        {**extra, "XBE_BRIDGE": "1"},
        hdd=save / "hdd",
        settings=settings,
    )
    try:
        if not walk_household(
            game,
            evidence / f"perf-{args.label}-walk.log",
            evidence / f"perf-{args.label}-walk.png",
            from_save=True,
        ):
            return 1
        walked_at = time.time() - game.started
        game.pause_captures(True)
        start = len(perf_samples(game.lines())) + args.settle
        end = start + args.seconds
        say(f"measuring perf seconds {start} to {end - 1}")
        while len(perf_samples(game.lines())) < end:
            if not game.alive() or game.trapped():
                say("FAIL: the game stopped or crashed while it was measured")
                return 1
            time.sleep(1.0)
        samples = perf_samples(game.lines())
        window = samples[start:end]
        old = set(game.captures())
        game.pause_captures(False)
        shown = time.time() + 30
        while time.time() < shown and not set(game.captures()) - old:
            time.sleep(0.5)
        new = [d for d in game.captures() if d not in old]
        folder = new[-1] if new else None
    finally:
        game.stop()
        if game.log.exists():
            shutil.copy2(game.log, evidence / f"perf-{args.label}.log")
    if not draws_with(game, args.renderer):
        say(f"FAIL: the game log does not show that it draws with {args.renderer}")
        return 1
    result: dict[str, object] = {
        "label": args.label,
        "renderer": args.renderer,
        "uncapped": args.uncapped,
        "env": extra,
        "first_second": start,
        "settle": args.settle,
        "seconds": args.seconds,
        "frames": round(sum(s["fps"] for s in window)),
        "samples": window,
    }
    failed = False
    if any(s["draws"] < household_walk.HOUSE_MIN_DRAWS for s in window):
        say("FAIL: a measured second is not in the household")
        failed = True
    counts = sorted(s["draws"] for s in window)
    if counts[-1] - counts[0] > 0.005 * counts[0]:
        say(
            "FAIL: the scene did not hold still: "
            f"{counts[0]:.0f} to {counts[-1]:.0f} draws per frame"
        )
        failed = True
    middle = statistics.median(counts)
    if args.draws and abs(middle - args.draws) > 0.01 * args.draws:
        say(
            f"FAIL: the scene has {middle:.0f} draws per frame, not {args.draws}: "
            "another run to compare with drew other frames"
        )
        failed = True
    built = sum(s["shaders"] + s["psos"] for s in window)
    if built:
        say(
            f"FAIL: the game built {built:.0f} shaders or pipelines in the measured seconds: "
            "use a longer --settle"
        )
        failed = True
    if samples[start]["t"] <= walked_at:
        say("FAIL: the walk was not done before the measured seconds: use a longer --settle")
        failed = True
    # A second holds the frames before its perf line, so a capture up to a second before the first
    # line counts.
    captured = [float(m.group(1)) for m in CAPTURED_RE.finditer(game.text())]
    if any(samples[start]["t"] - 1.5 <= t <= samples[end - 1]["t"] for t in captured):
        say("FAIL: the game took a frame capture in the measured seconds: use a longer --settle")
        failed = True
    if folder is None:
        say("FAIL: no frame capture after the measurement")
        failed = True
    else:
        ok, text = save_png(folder / "final.bmp", evidence / f"perf-{args.label}.png")
        draws = count_draws(folder)
        result["end_frame_draws"] = draws
        if (
            not ok
            or classify(load(folder / "final.bmp")) != "dialogue"
            or draws < household_walk.HOUSE_MIN_DRAWS
        ):
            say(
                "FAIL: the frame after the measurement is not the household with its message "
                f"({text}, {draws} draws)"
            )
            failed = True
    stats: dict[str, dict[str, float]] = {}
    for name in sorted(window[0]):
        values = [s[name] for s in window]
        stats[name] = {
            "median": statistics.median(values),
            "mean": statistics.fmean(values),
            "min": min(values),
            "max": max(values),
        }
    result["stats"] = stats
    (evidence / f"perf-{args.label}.json").write_text(json.dumps(result, indent=1))
    say(
        f"perf {args.label}: {args.renderer}, {len(window)} s, {result['frames']} frames, "
        f"{stats['fps']['median']:.1f} fps median"
    )
    say("  per frame, ms    " + " ".join(f"{c:>9}" for c in PERF_COLUMNS))
    for row in ("median", "min", "max"):
        say(f"  {row:<16} " + " ".join(f"{stats[c][row]:9.2f}" for c in PERF_COLUMNS))
    say(
        f"{'FAIL' if failed else 'PASS'}: perf {args.label}, "
        f"wrote {evidence / f'perf-{args.label}.json'}"
    )
    return 1 if failed else 0


SWITCH_RE = re.compile(
    r"perf: from here XBE_NO_STATE_DIRTY is (on|off) and XBE_NO_DRAW_REUSE is (on|off)"
)
DRAW_LINE_RE = re.compile(r"\d+ (draw|clear) ")
DRAWS_MAX_OFF = 0.20
PER_DRAW_COLUMNS = ("state", "draw")


def draws_near(draws: float, reference: int) -> bool:
    return abs(draws - reference) <= DRAWS_MAX_OFF * reference


STILL_MAX_CHANGE = 0.005


def draw_list(folder: Path) -> list[str]:
    """The clear and draw lines of a captured frame.

    A line names the target, the shaders, the textures, the vertex count and the render states of
    one draw, so two frames with the same list ask the same work of the renderer.
    """
    text = (folder / "frame.txt").read_text(errors="replace")
    return [line.rstrip() for line in text.splitlines() if DRAW_LINE_RE.match(line)]


def ab(args: argparse.Namespace) -> int:
    """The old code and the new code in one run of the game, in turns, on one scene.

    The files no_state_dirty and no_draw_reuse in the capture folder turn the old code on while
    the game runs. A frame is captured before the measurement and after each turn. With --still
    the check fails when one of them is not the first frame. The household stands still behind
    its first message, so both codes drew the same frames.
    """
    # Only the Vulkan renderer set all the state of every draw before the change. Direct3D 12
    # reused it already.
    args.switch = args.switch or ["no_state_dirty"] + (
        ["no_draw_reuse"] if args.renderer == "vulkan" else []
    )
    evidence = Path(args.evidence).resolve()
    evidence.mkdir(parents=True, exist_ok=True)
    save = Path(args.save).resolve()
    if not (save / "hdd").is_dir():
        say(f"FAIL: no hard disk with a save at {save / 'hdd'}: run the household check first")
        return 1
    settings = "fps_cap = 0\nvsync = false\n" if args.uncapped else "fps_cap = 60\nvsync = true\n"
    game = Game(
        args.bin,
        args.stage,
        args.renderer,
        {"XBE_PERF": "1", "XBE_BRIDGE": "1"},
        hdd=save / "hdd",
        settings=settings,
    )
    windows: list[tuple[str, list[PerfSample]]] = []
    shots: list[Path] = []
    try:
        if not walk_household(
            game,
            evidence / f"ab-{args.label}-walk.log",
            evidence / f"ab-{args.label}-walk.png",
            from_save=True,
        ):
            return 1
        first = game.fresh_frame()
        if first is None:
            say("FAIL: no frame capture before the measurement")
            return 1
        if args.draws and not draws_near(count_draws(first), args.draws):
            say(
                f"FAIL: the scene has {count_draws(first)} draws per frame, more than "
                f"{DRAWS_MAX_OFF:.0%} away from {args.draws}: it is another scene"
            )
            return 1
        shots.append(first)
        game.pause_captures(True)
        for turn in range(2 * args.windows):
            old = turn % 2 == 0
            mark = len(game.lines())
            for name in args.switch:
                if old:
                    (game.cap / name).write_text("")
                else:
                    (game.cap / name).unlink(missing_ok=True)
            # The game looks for the files once a second and logs each change. The seconds after
            # that line ran one way.
            end = time.time() + 10
            while not any(SWITCH_RE.search(line) for line in game.lines()[mark:]):
                if time.time() > end or not game.alive():
                    say(
                        "FAIL: the game did not log that it changed the switches: "
                        "its SDK is older than this mode"
                    )
                    return 1
                time.sleep(0.2)
            mark += next(i for i, line in enumerate(game.lines()[mark:]) if SWITCH_RE.search(line))
            while len(perf_samples(game.lines()[mark:])) < 1 + args.seconds:
                if not game.alive() or game.trapped():
                    say("FAIL: the game stopped or crashed while it was measured")
                    return 1
                time.sleep(0.5)
            windows.append(
                ("old" if old else "new", perf_samples(game.lines()[mark:])[1 : 1 + args.seconds])
            )
            # A capture after each turn shows that the turn drew the frame from before the
            # measurement.
            game.pause_captures(False)
            shot = game.fresh_frame(30.0)
            game.pause_captures(True)
            if shot is None:
                say("FAIL: no frame capture after a turn")
                return 1
            shots.append(shot)
        for name in args.switch:
            (game.cap / name).unlink(missing_ok=True)
    finally:
        game.stop()
        if game.log.exists():
            shutil.copy2(game.log, evidence / f"ab-{args.label}.log")
    failed = False
    if not draws_with(game, args.renderer):
        say(f"FAIL: the game log does not show that it draws with {args.renderer}")
        failed = True
    every = [s for _, samples in windows for s in samples]
    counts = sorted(s["draws"] for s in every)
    if counts[0] < household_walk.HOUSE_MIN_DRAWS or counts[-1] - counts[0] > 0.005 * counts[0]:
        say(f"FAIL: the scene did not hold: {counts[0]:.0f} to {counts[-1]:.0f} draws per frame")
        failed = True
    built = sum(s["shaders"] + s["psos"] for s in every)
    if built:
        say(f"FAIL: the game built {built:.0f} shaders or pipelines in the measured seconds")
        failed = True
    result: dict[str, object] = {
        "label": args.label,
        "renderer": args.renderer,
        "switches": args.switch,
        "seconds": args.seconds,
        "uncapped": args.uncapped,
        "draws": [counts[0], counts[-1]],
        "windows": [{"code": code, "samples": samples} for code, samples in windows],
    }
    captured = [float(m.group(1)) for m in CAPTURED_RE.finditer(game.text())]
    if any(part[0]["t"] - 1.5 <= t <= part[-1]["t"] for _, part in windows for t in captured):
        say("FAIL: the game took a frame capture in a measured second")
        failed = True
    middle = statistics.median(counts)
    if args.draws and not draws_near(middle, args.draws):
        say(
            f"FAIL: the scene has {middle:.0f} draws per frame, more than "
            f"{DRAWS_MAX_OFF:.0%} away from {args.draws}: it is another scene"
        )
        failed = True
    save_png(shots[0] / "final.bmp", evidence / f"ab-{args.label}-first.png")
    ok, text = save_png(shots[-1] / "final.bmp", evidence / f"ab-{args.label}-last.png")
    base, one = load(shots[0] / "final.bmp"), draw_list(shots[0])
    moved: list[float] = []
    other: list[int] = []
    for shot in shots[1:]:
        two = draw_list(shot)
        moved.append(float((np.abs(load(shot / "final.bmp") - base).sum(axis=2) > 0).mean()))
        other.append(sum(a != b for a, b in zip(one, two, strict=False)) + abs(len(one) - len(two)))
    result["frames"] = {
        "captures": len(shots),
        "draw_lines": len(one),
        "pixels_changed": moved,
        "draw_lines_changed": other,
    }
    say(
        f"{len(moved)} frames, one after each turn, against the frame before the measurement: "
        f"at most {max(moved):.4f} of the pixels changed, "
        f"at most {max(other)} of {len(one)} draw lines changed"
    )
    if not ok or len(draw_list(shots[-1])) < household_walk.HOUSE_MIN_DRAWS:
        say(f"FAIL: the frame after the measurement is not the household ({text})")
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
    result["median"] = stats
    scaled: dict[str, PerfSample] = {}
    if args.draws and middle:
        scaled = {
            code: {name: stats[code][name] * args.draws / middle for name in PER_DRAW_COLUMNS}
            for code in ("old", "new")
        }
        result["reference_draws"] = args.draws
        result["median_at_reference_draws"] = scaled
    (evidence / f"ab-{args.label}.json").write_text(json.dumps(result, indent=1))
    say(
        f"ab {args.label}: {args.renderer}, {' and '.join(args.switch)}, "
        f"{args.windows} windows of {args.seconds} s for each code"
    )
    say("  per frame, ms    " + " ".join(f"{c:>9}" for c in PERF_COLUMNS))
    for code in ("old", "new"):
        say(
            f"  {code + ' code, median':<16} "
            + " ".join(f"{stats[code][c]:9.2f}" for c in PERF_COLUMNS)
        )
    if scaled and middle != args.draws:
        say(
            f"  scaled from {middle:.0f} to {args.draws} draws per frame:"
            + "".join(
                f" {name} {scaled['old'][name]:.2f} -> {scaled['new'][name]:.2f},"
                for name in PER_DRAW_COLUMNS
            ).rstrip(",")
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


WINDOW_W, WINDOW_H = 1280, 720
START_KEYS = (
    'aspect_ratio = "auto"\nultrawide = false\nhdr = "on"\nhdr_paper_white = 250\nhdr_peak = 600\n'
    "fps_cap = 60\nvsync = true\n"
)
HDR_ROWS = ("HDR", "Paper white", "Peak brightness")
DISPLAY_ROWS = ("Aspect ratio", "Ultrawide", *HDR_ROWS)
ASPECTS = {"4:3": 4 / 3, "16:9": 16 / 9, "16:10": 16 / 10, "21:9": 21 / 9, "32:9": 32 / 9}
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
    "aspect_ratio=auto",
    "display_mode=Borderless",
    "display_mode=Windowed",
]
NO_UI_EFFECT = "No effect in this build"
HWND_TOPMOST, HWND_NOTOPMOST = -1, -2
SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER, SWP_NOACTIVATE = 0x1, 0x2, 0x4, 0x10


def picture_box(setting: str, wider: bool, width: int, height: int) -> Box:
    shape = width / height if setting == "auto" else ASPECTS[setting]
    aspect = 16 / 9 if shape >= 1.5 else 4 / 3
    if wider and shape > 16 / 9 * 1.01:
        aspect = min(shape, 16 / 9 * 4)
    w = min(width, height * aspect)
    h = w / aspect
    return round((width - w) / 2), round((height - h) / 2), round(w), round(h)


def lit_box(bmp: Path) -> Box | None:
    box = Image.open(bmp).convert("L").point(lambda v: 255 if v > 24 else 0).getbbox()
    return (box[0], box[1], box[2] - box[0], box[3] - box[1]) if box else None


def box_matches(got: Box | None, want: Box) -> bool:
    return (
        got is not None
        and all(0 <= g - w <= 1 for g, w in zip(got[:2], want[:2], strict=True))
        and all(0 <= w - g <= 1 for g, w in zip(got[2:], want[2:], strict=True))
    )


def desktop(game: Game) -> tuple[int, int]:
    hwnds = game.windows()
    handle = user32().MonitorFromWindow(hwnds[0] if hwnds else None, MONITOR_DEFAULTTOPRIMARY)
    info = MonitorInfo()
    info.size = ctypes.sizeof(info)
    user32().GetMonitorInfoW(handle, ctypes.byref(info))
    r = info.monitor
    return r.right - r.left, r.bottom - r.top


class Panel:
    def __init__(self, game: Game) -> None:
        self.game = game
        self.path = game.stage / "panel.txt"
        self.path.write_text("")
        self.sent = 0

    def send(self, *commands: str) -> bool:
        for _ in range(50):
            try:
                with Path(self.path).open("a", encoding="utf-8") as f:
                    f.write("".join(c + "\n" for c in commands))
                break
            except OSError:
                time.sleep(0.02)
        self.sent += len(commands)
        end = time.monotonic() + 10
        while time.monotonic() < end:
            if len(re.findall(r"overlay: panel command ", self.game.text())) >= self.sent:
                return True
            time.sleep(0.1)
        return False

    def open(self) -> tuple[list[str], dict[str, str]] | None:
        mark = len(self.game.lines())
        if not self.send("open"):
            return None
        end = time.monotonic() + 1
        while time.monotonic() < end:
            text = "\n".join(self.game.lines()[mark:])
            if rows := re.search(r"overlay: the settings panel draws the rows (.*)", text):
                says = dict(re.findall(r"overlay: the (\w+) row says: (.*)", text))
                return rows.group(1).strip().split(", "), says
            time.sleep(0.2)
        return None


def fresh_present(game: Game, timeout: float = 15) -> Path | None:
    seen = set(game.captures())
    end = time.monotonic() + timeout
    while time.monotonic() < end and game.alive():
        new = [d for d in game.captures() if d not in seen]
        if len(new) >= 3 and (new[1] / "present.bmp").exists():
            return new[1] / "present.bmp"
        time.sleep(0.2)
    return None


def measure(
    game: Game, label: str, want: Box, width: int, height: int, png: Path, tries: int = 4
) -> bool:
    got = None
    for _ in range(tries):
        bmp = fresh_present(game)
        if bmp is None:
            break
        img = Image.open(bmp)
        img.convert("RGB").save(png)
        if img.size != (width, height):
            say(
                f"FAIL: {label}: the window picture is {img.size[0]}x{img.size[1]}, expected "
                f"{width}x{height}"
            )
            return False
        got = lit_box(bmp)
        if got is not None and box_matches(got, want):
            say(
                f"PASS: {label}: picture {got[2]}x{got[3]} at x={got[0]} y={got[1]}"
                f" (expected {want[2]}x{want[3]} at x={want[0]} y={want[1]})"
            )
            return True
    say(f"FAIL: {label}: picture {got}, expected {want} (x, y, width, height)")
    return False


def wait_line(game: Game, pattern: str, since: int, timeout: float = 10) -> re.Match[str] | None:
    end = time.monotonic() + timeout
    while time.monotonic() < end and game.alive():
        if m := re.search(pattern, "\n".join(game.lines()[since:])):
            return m
        time.sleep(0.2)
    return None


def shown_windows(game: Game, timeout: float = 30) -> list[int]:
    """The visible windows of the game, as soon as it has one. Empty when none came in time."""
    end = time.monotonic() + timeout
    while not (hwnds := game.windows()) and time.monotonic() < end and game.alive():
        time.sleep(0.2)
    return hwnds


def keep_on_top(hwnd: int, on: bool) -> None:
    """Show the window above all others, or let others cover it again. It never takes the focus."""
    flags = SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE
    user32().SetWindowPos(hwnd, HWND_TOPMOST if on else HWND_NOTOPMOST, 0, 0, 0, 0, flags)


def window_shot(game: Game, png: Path) -> Picture | None:
    hwnds = game.windows()
    if not hwnds:
        return None
    hwnd = hwnds[0]
    keep_on_top(hwnd, True)
    try:
        time.sleep(1.0)
        rect, origin = wintypes.RECT(), wintypes.POINT(0, 0)
        user32().GetClientRect(hwnd, ctypes.byref(rect))
        user32().ClientToScreen(hwnd, ctypes.byref(origin))
        shot = ImageGrab.grab(
            bbox=(origin.x, origin.y, origin.x + rect.right, origin.y + rect.bottom),
            all_screens=True,
        ).convert("RGB")
    finally:
        keep_on_top(hwnd, False)
    shot.save(png)
    return np.asarray(shot).astype(int)


def panel_seen(img: Picture) -> tuple[bool, str]:
    h, w, _ = img.shape
    middle = img[int(h * 0.3) : int(h * 0.7), int(w * 0.4) : int(w * 0.6)].reshape(-1, 3)
    median = np.median(middle, axis=0)
    even = float((np.abs(middle - median).max(axis=1) <= 20).mean())
    dark = median @ np.array([0.299, 0.587, 0.114]) < 100 and median.max() - median.min() <= 40
    text = (
        f"the middle of the window is {even:.2f} one colour, median {median.astype(int).tolist()}"
    )
    return dark and even >= 0.6, text


def check_rows(labels: list[str], says: dict[str, str], renderer: str) -> bool:
    if missing := [row for row in DISPLAY_ROWS if row not in labels]:
        say(f"FAIL: {renderer}: the settings panel has no row {missing}: it draws {labels}")
        return False
    say(f"PASS: {renderer}: the settings panel draws {', '.join(DISPLAY_ROWS)}")
    for row in ("Ultrawide", "HDR"):
        if row not in says:
            say(f"FAIL: {renderer}: the log does not say what the {row} row says")
            return False
    return True


def intro_fills(game: Game, evidence: Path) -> bool:
    want = picture_box("auto", False, WINDOW_W, WINDOW_H)
    got = None
    end = time.monotonic() + 30
    while time.monotonic() < end and game.alive():
        bmp = fresh_present(game, 5)
        if bmp is None or count_draws(bmp.parent) > TITLE_MAX_DRAWS:
            continue
        got = lit_box(bmp)
        if got is not None and box_matches(got, want):
            Image.open(bmp).convert("RGB").save(evidence / "00-intro.png")
            say(
                f"PASS: intro movie, {WINDOW_W}x{WINDOW_H} window, aspect_ratio auto: picture "
                f"{got[2]}x{got[3]}"
                f" at x={got[0]} y={got[1]} (expected {want[2]}x{want[3]} at x={want[0]} "
                f"y={want[1]})"
            )
            return True
    say(
        "FAIL: intro movie, aspect_ratio auto: no captured frame of the movie fills the window, "
        f"last {got},"
        f" expected {want}"
    )
    return False


def loaded_keys(game: Game, renderer: str) -> bool:
    for line in START_KEYS.splitlines()[:5]:
        if line.replace('"', "'") not in game.text():
            say(f"FAIL: {renderer}: the log does not show the loaded setting {line}")
            return False
    say(f"PASS: {renderer}: the game loaded {', '.join(START_KEYS.splitlines()[:5])}")
    return True


def saved(stage: Path, want: list[str]) -> bool:
    with (stage / "settings.toml").open("rb") as file:
        written = tomllib.load(file)
    expected = tomllib.loads("\n".join(want))
    for key, value in expected.items():
        actual = written.get(key)
        if type(actual) is not type(value) or actual != value:
            say(f"FAIL: settings.toml after Save has {key} = {actual!r}, expected {value!r}")
            return False
    say(f"PASS: Save wrote {', '.join(want)}")
    return True


def display_vulkan(game: Game, evidence: Path) -> bool:
    width, height, setting, ultrawide = WINDOW_W, WINDOW_H, "auto", False
    if not loaded_keys(game, "vulkan"):
        return False
    if not (m := re.search(r"vulkan: hdr = on has no effect.*", game.text())):
        say("FAIL: vulkan: the log does not say that hdr = on has no effect")
        return False
    say(f"PASS: log line: {m.group(0)}")
    if not measure(
        game,
        f"household, {width}x{height} window, aspect_ratio auto",
        picture_box(setting, False, width, height),
        width,
        height,
        evidence / "01-start.png",
    ):
        return False
    panel = Panel(game)
    if (opened := panel.open()) is None:
        say("FAIL: vulkan: the game did not open the settings panel")
        return False
    labels, says = opened
    if not check_rows(labels, says, "vulkan"):
        return False
    hdr_says = "HDR is off: the hdr setting needs the Direct3D 12 renderer."
    if says["HDR"] != hdr_says:
        say(f"FAIL: vulkan: the HDR row says {says['HDR']!r}, expected {hdr_says!r}")
        return False
    say(f"PASS: vulkan: the HDR row says {says['HDR']!r}")
    wider = NO_UI_EFFECT not in says["Ultrawide"]
    say(
        f"  the Ultrawide row says {says['Ultrawide']!r}: the check expects "
        f"{'a wider picture' if wider else 'a 16:9 picture with side bars'} on a shape wider than "
        "16:9"
    )
    if (shot := fresh_present(game)) is None:
        say("FAIL: vulkan: no capture of the window with the settings panel")
        return False
    Image.open(shot).convert("RGB").save(evidence / "02-panel-vulkan.png")
    say(f"PASS: wrote {evidence / '02-panel-vulkan.png'}")
    if not panel.send("close"):
        return False

    for number, command in enumerate(DISPLAY_CHANGES, 3):
        key, value = command.split("=")
        if key == "aspect_ratio":
            setting = value
        elif key == "ultrawide":
            ultrawide = value == "1"
        elif key == "resolution":
            width, height = (int(n) for n in value.split("x"))
        if not panel.send("open", command, "apply", "close"):
            say(f"FAIL: the game did not take the panel command {command}")
            return False
        size = desktop(game) if command == "display_mode=Borderless" else (width, height)
        mode = "borderless on the display" if size != (width, height) else "window"
        label = (
            f"{command}: {size[0]}x{size[1]} {mode}, aspect_ratio {setting}, ultrawide "
            f"{'on' if ultrawide else 'off'}"
        )
        name = command.replace("=", "-").replace(":", "x")
        if not measure(
            game,
            label,
            picture_box(setting, ultrawide and wider, *size),
            *size,
            evidence / f"{number:02d}-{name}.png",
            tries=8,
        ):
            return False

    if not panel.send("open", "save", "close"):
        say("FAIL: the game did not save the settings")
        return False
    time.sleep(0.5)
    want = [
        f"aspect_ratio = '{setting}'",
        f"ultrawide = {'true' if ultrawide else 'false'}",
        f"width = {width}",
        f"height = {height}",
        "hdr = 'on'",
        "hdr_paper_white = 250",
        "hdr_peak = 600",
    ]
    return saved(game.stage, want)


class LUID(ctypes.Structure):
    _fields_ = [("low", wintypes.DWORD), ("high", wintypes.LONG)]


class PathSource(ctypes.Structure):
    _fields_ = [
        ("adapter", LUID),
        ("id", wintypes.UINT),
        ("mode", wintypes.UINT),
        ("status", wintypes.UINT),
    ]


class PathTarget(ctypes.Structure):
    _fields_ = [
        ("adapter", LUID),
        ("id", wintypes.UINT),
        ("mode", wintypes.UINT),
        ("technology", wintypes.UINT),
        ("rotation", wintypes.UINT),
        ("scaling", wintypes.UINT),
        ("refresh_num", wintypes.UINT),
        ("refresh_den", wintypes.UINT),
        ("scan_line", wintypes.UINT),
        ("available", wintypes.BOOL),
        ("status", wintypes.UINT),
    ]


class PathInfo(ctypes.Structure):
    _fields_ = [("source", PathSource), ("target", PathTarget), ("flags", wintypes.UINT)]


class ModeInfo(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.UINT),
        ("id", wintypes.UINT),
        ("adapter", LUID),
        ("data", ctypes.c_byte * 48),
    ]


class InfoHeader(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.UINT),
        ("size", wintypes.UINT),
        ("adapter", LUID),
        ("id", wintypes.UINT),
    ]


class AdvancedColor(ctypes.Structure):
    _fields_ = [
        ("header", InfoHeader),
        ("value", wintypes.UINT),
        ("encoding", wintypes.UINT),
        ("bits", wintypes.UINT),
    ]


class SourceName(ctypes.Structure):
    _fields_ = [("header", InfoHeader), ("gdi_name", wintypes.WCHAR * 32)]


class MonitorInfo(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD),
        ("monitor", wintypes.RECT),
        ("work", wintypes.RECT),
        ("flags", wintypes.DWORD),
        ("device", wintypes.WCHAR * 32),
    ]


MONITOR_DEFAULTTOPRIMARY = 1
QDC_ONLY_ACTIVE_PATHS = 2
GET_SOURCE_NAME, GET_ADVANCED_COLOR_INFO = 1, 9
ADVANCED_COLOR_ENABLED = 2


def hdr_displays() -> list[str]:
    paths, modes = wintypes.UINT(), wintypes.UINT()
    user32().GetDisplayConfigBufferSizes(
        QDC_ONLY_ACTIVE_PATHS, ctypes.byref(paths), ctypes.byref(modes)
    )
    path = (PathInfo * paths.value)()
    mode = (ModeInfo * modes.value)()
    user32().QueryDisplayConfig(
        QDC_ONLY_ACTIVE_PATHS, ctypes.byref(paths), path, ctypes.byref(modes), mode, None
    )
    found: list[str] = []
    for p in path[: paths.value]:
        colour = AdvancedColor()
        colour.header = InfoHeader(
            GET_ADVANCED_COLOR_INFO, ctypes.sizeof(colour), p.target.adapter, p.target.id
        )
        name = SourceName()
        name.header = InfoHeader(
            GET_SOURCE_NAME, ctypes.sizeof(name), p.source.adapter, p.source.id
        )
        if (
            user32().DisplayConfigGetDeviceInfo(ctypes.byref(colour)) == 0
            and colour.value & ADVANCED_COLOR_ENABLED
            and user32().DisplayConfigGetDeviceInfo(ctypes.byref(name)) == 0
        ):
            found.append(name.gdi_name)
    return found


def monitor_rects() -> dict[str, Box]:
    rects: dict[str, Box] = {}

    @ctypes.WINFUNCTYPE(
        wintypes.BOOL,
        wintypes.HMONITOR,
        wintypes.HDC,
        ctypes.POINTER(wintypes.RECT),
        wintypes.LPARAM,
    )
    def each(handle: int, _dc: int, _rect: object, _param: int) -> bool:
        info = MonitorInfo()
        info.size = ctypes.sizeof(info)
        user32().GetMonitorInfoW(handle, ctypes.byref(info))
        r = info.monitor
        rects[info.device] = (r.left, r.top, r.right - r.left, r.bottom - r.top)
        return True

    user32().EnumDisplayMonitors(None, None, each, 0)
    return rects


def move_to_display(game: Game, rect: Box) -> bool:
    hwnds = shown_windows(game)
    if not hwnds:
        return False
    hwnd = hwnds[0]
    box = wintypes.RECT()
    user32().GetWindowRect(hwnd, ctypes.byref(box))
    w, h = box.right - box.left, box.bottom - box.top
    x, y = rect[0] + max((rect[2] - w) // 2, 0), rect[1] + max((rect[3] - h) // 2, 0)
    return bool(
        user32().SetWindowPos(hwnd, None, x, y, 0, 0, SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOZORDER)
    )


def hdr_state(
    game: Game,
    panel: Panel,
    evidence: Path,
    name: str | None,
    commands: list[str],
    want_log: str,
    want_says: str,
) -> bool:
    mark = len(game.lines()) if commands else 0
    if commands and not panel.send("open", *commands, "apply", "close"):
        say(f"FAIL: d3d12: the game did not take the panel commands {commands}")
        return False
    step = ", ".join(commands) if commands else "the move to the display"
    if not (m := wait_line(game, want_log, mark)):
        say(f"FAIL: d3d12: after {step} the log has no line {want_log!r}")
        return False
    say(f"PASS: d3d12: after {step}: {m.group(0)}")
    if name is None:
        return True
    time.sleep(1.0)
    if (opened := panel.open()) is None:
        say("FAIL: d3d12: the game did not open the settings panel")
        return False
    labels, says = opened
    if not check_rows(labels, says, "d3d12"):
        return False
    if not re.fullmatch(want_says, says["HDR"]):
        say(f"FAIL: d3d12: the HDR row says {says['HDR']!r}, expected {want_says!r}")
        return False
    say(f"PASS: d3d12: the HDR row says {says['HDR']!r}")
    time.sleep(1.0)
    png = evidence / name
    if (img := window_shot(game, png)) is None:
        say("FAIL: d3d12: no game window to take a picture of")
        return False
    seen, text = panel_seen(img)
    if not seen:
        say(f"FAIL: d3d12: {png.name} does not show the settings panel: {text}")
        return False
    say(f"PASS: d3d12: wrote {png}, it shows the settings panel: {text}")
    return panel.send("close")


def display_d3d12(game: Game, panel: Panel, evidence: Path, hdr_display: bool) -> bool:
    if not loaded_keys(game, "d3d12"):
        return False
    before = window_shot(game, evidence / "20-household-d3d12.png")
    if before is None or panel_seen(before)[0]:
        say(
            "FAIL: d3d12: the window before the panel opened is missing or already looks like the "
            "panel"
        )
        return False
    hdr10 = (
        r"d3d12: hdr = {mode}, swap chain HDR10 \(R10G10B10A2, ST\.2084, BT\.2020\), display HDR "
        r"{display}.*"
        r"white at {white} nits.*"
    )
    sdr = r"d3d12: hdr = off, swap chain SDR \(B8G8R8A8\).*: hdr is off in the settings"
    off_says = r"HDR is off: hdr is off in the settings\."
    if hdr_display:
        on_says = r"HDR is on: this display (peaks at \d+ nits|does not report its peak)\."
        steps = [
            ("21-f1-hdr-on.png", [], hdr10.format(mode="on", display="on", white=250), on_says),
            ("22-f1-hdr-off.png", ["hdr=off"], sdr, off_says),
            (
                "23-f1-hdr-auto.png",
                ["hdr=auto"],
                hdr10.format(mode="auto", display="on", white=250),
                on_says,
            ),
            (
                None,
                ["paper_white=300"],
                hdr10.format(mode="auto", display="on", white=300),
                on_says,
            ),
            (None, ["peak=200"], hdr10.format(mode="auto", display="on", white=200), on_says),
            (
                "24-f1-hdr.png",
                ["hdr=on", "paper_white=300", "peak=800"],
                hdr10.format(mode="on", display="on", white=300),
                on_says,
            ),
        ]
    else:
        say(
            "  no display runs in HDR: hdr = on is forced on this SDR display, and Paper white and "
            "Peak brightness "
            "cannot change the picture here"
        )
        on_says = r"HDR is on: forced on, but Windows runs this display in SDR\."
        steps = [
            ("21-f1-hdr-on.png", [], hdr10.format(mode="on", display="off", white=80), on_says),
            ("22-f1-hdr-off.png", ["hdr=off"], sdr, off_says),
            (
                "24-f1-hdr.png",
                ["hdr=on", "paper_white=300", "peak=800"],
                hdr10.format(mode="on", display="off", white=80),
                on_says,
            ),
        ]
    for name, commands, want_log, want_says in steps:
        if not hdr_state(game, panel, evidence, name, commands, want_log, want_says):
            return False
    if not panel.send("open", "save", "close"):
        say("FAIL: the game did not save the settings")
        return False
    time.sleep(0.5)
    return saved(game.stage, ["hdr = 'on'", "hdr_paper_white = 300", "hdr_peak = 800"])


class CursorInfo(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("cursor", wintypes.HANDLE),
        ("at", wintypes.POINT),
    ]


CURSOR_SHOWING = 1
WM_GETICON, SMTO_ABORTIFHUNG = 0x7F, 2


def icons_set(hwnd: int) -> bool:
    missing = []
    for kind, name in enumerate(("small", "big")):
        icon = ctypes.c_size_t()
        user32().SendMessageTimeoutW(
            hwnd, WM_GETICON, kind, 0, SMTO_ABORTIFHUNG, 5000, ctypes.byref(icon)
        )
        if not icon.value:
            missing.append(name)
    if missing:
        say(f"FAIL: the game window has no {' and no '.join(missing)} icon")
        return False
    say("PASS: the game window has a small and a big icon")
    return True


def cursor_and_quit(game: Game, panel: Panel) -> bool:
    if not (hwnds := game.windows()):
        say("FAIL: no game window for the checks of the mouse cursor and the icon")
        return False
    hwnd = hwnds[0]
    before, rect = wintypes.POINT(), wintypes.RECT()
    user32().GetCursorPos(ctypes.byref(before))
    user32().GetClientRect(hwnd, ctypes.byref(rect))
    middle = wintypes.POINT(rect.right // 2, rect.bottom // 2)
    user32().ClientToScreen(hwnd, ctypes.byref(middle))
    nudge = itertools.cycle((0, 1))

    def shown() -> bool:
        user32().SetCursorPos(middle.x + next(nudge), middle.y)
        time.sleep(0.1)
        info = CursorInfo()
        info.size = ctypes.sizeof(info)
        user32().GetCursorInfo(ctypes.byref(info))
        return bool(info.flags & CURSOR_SHOWING and info.cursor)

    keep_on_top(hwnd, True)
    try:
        followed = household_walk.cursor_follows_panel(shown, panel.send)
    finally:
        keep_on_top(hwnd, False)
        user32().SetCursorPos(before.x, before.y)
    icon = household_walk.icon_logged(game.text())
    icon = icons_set(hwnd) and icon
    return household_walk.quits(game.proc, panel.send, game.text) and followed and icon


def household(args: argparse.Namespace) -> int:
    """Every criterion that needs a household, in two starts; with --renderer household_in.

    vulkan: the intro must fill the window, a new game is walked into the household, and the
    display rows are changed there. d3d12: the family that the vulkan start saved is loaded, and
    the HDR rows are changed there. Each start must draw with its renderer, and its late frames must
    pass the frame rule (#97).
    """
    if args.renderer is not None:
        return household_in(args)
    evidence = Path(args.evidence).resolve()
    pictures = evidence / "display"
    shutil.rmtree(pictures, ignore_errors=True)
    pictures.mkdir(parents=True)
    for renderer in ("vulkan", "d3d12"):
        (evidence / f"household-{renderer}.png").unlink(missing_ok=True)
        (evidence / f"household-scene-{renderer}.png").unlink(missing_ok=True)
        (evidence / f"household-frames-{renderer}.txt").unlink(missing_ok=True)
    env = {
        "XBE_PERF": "1",
        "SIMSBO_PANEL": "panel.txt",
        "XBE_CAPTURE_PRESENT": "1",
        "XBE_BRIDGE": "1",
        **switches(args),
    }
    say("--- vulkan: the intro, then a new game into the household ---")
    stage = Path(args.stage).resolve()
    game = Game(
        args.bin,
        stage / "vulkan",
        "vulkan",
        env,
        settings=START_KEYS,
        width=WINDOW_W,
        height=WINDOW_H,
    )
    marks: list[tuple[household_walk.Step, int]] = []

    def mark(step: household_walk.Step) -> None:
        marks.append((step, len(game.lines())))

    walk_log = evidence / "household-walk-vulkan.log"
    settled = False
    try:
        # A Vulkan window that another window covers can wait 33 ms in every second present
        # (XboxXBERecomp#91).
        for hwnd in shown_windows(game):
            keep_on_top(hwnd, True)
        if intro_fills(game, pictures):
            # Each frame capture makes a late frame of its own.
            game.pause_captures(True)
            settled = walk_household(
                game, walk_log, evidence / "household-vulkan.png", before=mark
            ) and close_message(game, walk_log, mark)
            for hwnd in game.windows():
                keep_on_top(hwnd, False)
        end = len(game.lines())
        game.pause_captures(False)
        ok = (
            settled
            and check_renderer(game, "vulkan")
            and scene_drawn(game, evidence / "household-scene-vulkan.png")
            and display_vulkan(game, pictures)
        )
        ok = ok and game.alive() and not game.trapped()
    finally:
        game.stop()
        if game.log.exists():
            shutil.copy2(game.log, evidence / "household-vulkan.log")
    on_time = settled and household_walk.frames_on_time(
        game.lines(), marks, end, walk_log, evidence / "household-frames-vulkan.txt"
    )
    if not ok:
        say("FAIL: household in vulkan")
        return 1
    hdr = hdr_displays()
    rects = monitor_rects()
    target = next((name for name in hdr if name in rects), None)
    say(
        "--- d3d12: the saved household, on "
        f"{target + ', which Windows runs in HDR' if target else 'the main display'}"
        " ---"
    )
    game = Game(
        args.bin,
        stage / "d3d12",
        "d3d12",
        env,
        hdd=stage / "vulkan" / "hdd",
        settings=START_KEYS,
        width=WINDOW_W,
        height=WINDOW_H,
    )
    game.pause_captures(True)
    marks.clear()
    walk_log = evidence / "household-walk-d3d12.log"
    panel = Panel(game)
    try:
        ok = True
        if target and not move_to_display(game, rects[target]):
            say(f"FAIL: d3d12: the game window could not be moved to {target}")
            ok = False
        walked = ok and walk_household(
            game, walk_log, evidence / "household-d3d12.png", from_save=True, before=mark
        )
        rows = len(game.lines())
        ok = walked and display_d3d12(game, panel, pictures, target is not None)
        settled = walked and close_message(game, walk_log, mark)
        end = len(game.lines())
        drawn = settled and scene_drawn(game, evidence / "household-scene-d3d12.png")
        # Last, because a lost GPU in the 1200 frames can bring another renderer.
        ok = settled and check_renderer(game, "d3d12") and drawn and ok
        ok = ok and game.alive() and not game.trapped()
        ok = ok and cursor_and_quit(game, panel)
    finally:
        game.stop()
        if game.log.exists():
            shutil.copy2(game.log, evidence / "household-d3d12.log")
    if settled:
        frames = evidence / "household-frames-d3d12.txt"
        on_time_d3d12 = household_walk.d3d12_frames_on_time(
            game.lines(), marks, end, walk_log, frames, rows
        )
        ok = on_time_d3d12 and ok
    if not ok:
        say("FAIL: household in d3d12")
        return 1
    if not on_time:
        say("FAIL: household in vulkan: frames on time")
        return 1
    say("PASS: household")
    return 0


# A line that only this renderer logs when it starts.
RENDERER_LINES = {"vulkan": "Vulkan device:", "d3d12": "D3D12 adapter:", "d3d11": "D3D11 adapter:"}


def draws_with(game: Game, renderer: str) -> bool:
    """True when the log shows that this renderer started and that no other one took its place."""
    text = game.text()
    return RENDERER_LINES[renderer] in text and not re.search(r"\] (error: )?Renderer: ", text)


def check_renderer(game: Game, renderer: str) -> bool:
    """draws_with with its PASS or FAIL line."""
    if not draws_with(game, renderer):
        say(f"FAIL: the game log does not show that it draws with {renderer}")
        return False
    say(f"PASS: the game draws with {renderer}")
    return True


def speed(args: argparse.Namespace) -> int:
    evidence = Path(args.evidence).resolve()
    evidence.mkdir(parents=True, exist_ok=True)
    env = {"XBE_BRIDGE": "1", "XBE_PERF": "1", "SIMSBO_PANEL": "panel.txt"}
    game = Game(args.bin, args.stage, "d3d12", env, settings="fps_cap = 60\nvsync = false\n")
    try:
        game.pause_captures(True)
        return household_walk.speed(
            game.proc.pid,
            evidence,
            game.stage,
            game.lines,
            Panel(game).send,
            lambda: why_stopped(game),
        )
    finally:
        game.stop()
        shutil.copy2(game.log, evidence / "speed.log")


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="mode", required=True)
    for mode in ("household", "perf"):
        p = sub.add_parser(mode)
        p.add_argument("--bin", required=True)
        p.add_argument("--stage", required=True)
        p.add_argument("--evidence", required=True)
        p.add_argument(
            "--renderer",
            required=mode == "perf",
            choices=sorted(RENDERER_LINES),
            help=(
                "one new game walk in this renderer only; without it, a start in vulkan and one"
                " in d3d12 that carry every household criterion"
                if mode == "household"
                else None
            ),
        )
        p.add_argument("--env", action="append")
        if mode == "perf":
            p.add_argument("--save", required=True)
            p.add_argument("--label", default="run")
            p.add_argument("--settle", type=int, default=5)
            p.add_argument("--seconds", type=int, default=30)
            p.add_argument("--uncapped", action="store_true")
            p.add_argument("--draws", type=int, default=0)
    d = sub.add_parser("speed")
    d.add_argument("--bin", required=True)
    d.add_argument("--stage", required=True)
    d.add_argument("--evidence", required=True)
    d = sub.add_parser("launcher")
    d.add_argument("--bin", required=True)
    d.add_argument("--stage", required=True)
    d.add_argument("--evidence", required=True)
    d.add_argument("--env", action="append")
    a = sub.add_parser("ab")
    a.add_argument("--bin", required=True)
    a.add_argument("--stage", required=True)
    a.add_argument("--evidence", required=True)
    a.add_argument("--renderer", required=True, choices=sorted(RENDERER_LINES))
    a.add_argument("--save", required=True)
    a.add_argument("--switch", action="append", choices=("no_state_dirty", "no_draw_reuse"))
    a.add_argument("--label", default="run")
    a.add_argument("--seconds", type=int, default=15)
    a.add_argument("--windows", type=int, default=2)
    a.add_argument("--still", action="store_true")
    a.add_argument("--uncapped", action="store_true")
    a.add_argument("--draws", type=int, default=0)
    f = sub.add_parser("frame")
    f.add_argument("file")
    args = ap.parse_args()
    if args.mode == "frame":
        img = load(Path(args.file))
        ok, text = picture_verdict(img)
        say(f"{classify(img)}: {'picture' if ok else 'NOT a picture'} ({text})")
        return 0 if ok else 1
    if sys.platform != "win32":
        sys.exit(f"windows_drive.py: the {args.mode} mode runs on Windows only")
    Path(args.evidence).mkdir(parents=True, exist_ok=True)
    modes = {
        "household": household,
        "speed": speed,
        "perf": perf,
        "ab": ab,
        "launcher": launcher,
    }
    return modes[args.mode](args)


if __name__ == "__main__":
    sys.exit(main())
