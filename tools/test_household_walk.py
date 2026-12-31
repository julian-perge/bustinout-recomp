#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.15"
# dependencies = ["numpy", "pillow"]
# ///
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, ClassVar
from unittest import mock
from unittest.mock import patch

import household_walk
import macos_drive
import windows_drive
from household_walk import CLOSE_MESSAGE, FIRST_MESSAGE, TO_HOUSEHOLD, TO_TITLE, Part, Step

type Frame = tuple[int, float]

FPS = 60
WALK = 900
MENUS = 1000
LOAD = 1800
LOADING = 1900
NO_OVERLAY = 2100
PLAY = 2200
CLOSED = 2520
END = 3780
AFTER_END = 3900
STARTED_LATE: Frame = (3, 98.5)

CALL_RETURNS_LATE_S = 0.2


def spread(first: int, last: int, count: int, ms: float = 30.0) -> list[Frame]:
    """Count late frames from first to last, both included."""
    return [(first + (last - first) * n // (count - 1), ms) for n in range(count)]


class Run:
    """The logs of a made-up household walk at 60 frames per second."""

    def __init__(
        self,
        late: Sequence[Frame],
        *,
        walk: int = WALK,
        rows: int | None = None,
        perf: str = "893 stand-in draws 0 waits",
        status: str | None = None,
        no_overlay: str = '{"frames": 9, "matched": true, "value": 0}',
    ) -> None:
        events = [
            (frame, f"perf: late frame {frame}: guest {ms - 0.5:.1f} ms, present 0.5 ms")
            for frame, ms in late
        ]
        events.append((PLAY, f"perf: per frame 2080 draws (2080 raw) | 0 shaders 0 psos, {perf}"))
        events.sort()
        self.lines = [f"[{frame / FPS:9.3f}] {text}" for frame, text in events]

        def lines_at(frame: float) -> int:
            return sum(at < frame for at, _ in events)

        steps: list[tuple[Step, float]] = [
            (TO_TITLE, walk),
            (TO_HOUSEHOLD, LOAD),
            (FIRST_MESSAGE[0], NO_OVERLAY + CALL_RETURNS_LATE_S * FPS),
            (CLOSE_MESSAGE[0], CLOSED),
        ]
        self.marks = [(step, lines_at(frame)) for step, frame in steps]
        self.end = lines_at(END)
        self.rows = None if rows is None else lines_at(rows)
        answered = walk / FPS
        self.walk_log_starts = answered - 0.5
        status = status or f'{{"game": "simsbo", "uptime_s": {answered:.3f}, "frames": {walk}}}'
        self.walk_log = "".join(
            self.call(words, at, took, reply)
            for words, at, took, reply in (
                ("status", answered, 0.24, status),
                (
                    "wait --until household_loaded --frames 150",
                    NO_OVERLAY / FPS - 0.3,
                    1.5,
                    '{"frames": 90, "matched": true, "value": 2201699264}',
                ),
                ("wait --until no_overlay --frames 600", NO_OVERLAY / FPS, 0.35, no_overlay),
                (
                    "status",
                    CLOSED / FPS,
                    0.24,
                    f'{{"game": "simsbo", "uptime_s": {CLOSED / FPS:.3f}, "frames": {CLOSED}}}',
                ),
            )
        )

    def call(self, words: str, answered: float, took: float, reply: str) -> str:
        began = answered - self.walk_log_starts + CALL_RETURNS_LATE_S - took
        return f"[{began:7.2f} s] recomp bridge {words}  ({took:.2f} s, exit 0)\n  {reply}\n"


class FramesOnTime(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.walk_log = Path(folder.name) / "household-walk.log"
        self.out = Path(folder.name) / "household-frames.txt"

    def judge(self, run: Run) -> tuple[str, str]:
        """The verdict and the printed text of frames_on_time."""
        self.walk_log.write_text(run.walk_log, encoding="utf-8")
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            passed = household_walk.frames_on_time(
                run.lines, run.marks, run.end, self.walk_log, self.out
            )
        text = printed.getvalue()
        self.assertEqual(passed, "FAIL: " not in text, text)
        self.assertEqual(passed, "PASS: frames on time: " in text, text)
        if not passed:
            return "FAIL", text
        return "WARN" if "WARN: frames on time: " in text else "PASS", text

    def check(self, cases: dict[str, tuple[str, list[Frame]]], part: Part) -> None:
        for name, (expected, late) in cases.items():
            with self.subTest(part=part, case=name):
                verdict, text = self.judge(Run([STARTED_LATE, *late]))
                self.assertEqual(verdict, expected, text)
                if verdict != "PASS":
                    self.assertIn(f"{verdict}: frames on time: {part}: ", text)
                longest = max(late, key=lambda frame: frame[1])
                self.assertIn(
                    f"late frames, {part}: {len(late)}, the longest frame {longest[0]} "
                    f"{longest[1]} ms\n",
                    text,
                )

    def test_menus(self) -> None:
        self.check(
            {
                "4 in 60": ("PASS", spread(MENUS, MENUS + 59, 4)),
                "5 in 60": ("FAIL", spread(MENUS, MENUS + 59, 5)),
                "5 in 61": ("PASS", spread(MENUS, MENUS + 60, 5)),
                "66.6 ms": ("PASS", [(MENUS, 66.6)]),
                "66.7 ms": ("WARN", [(MENUS, 66.7)]),
                "1000 ms": ("WARN", [(MENUS, 1000.0)]),
            },
            Part.MENUS,
        )

    def test_loading_screen(self) -> None:
        self.check(
            {
                "4 in 60": ("PASS", spread(LOADING, LOADING + 59, 4)),
                "5 in 60": ("FAIL", spread(LOADING, LOADING + 59, 5)),
                "5 in 61": ("PASS", spread(LOADING, LOADING + 60, 5)),
                "66.6 ms": ("PASS", [(LOADING, 66.6)]),
                "66.7 ms": ("WARN", [(LOADING, 66.7)]),
                "999.9 ms": ("WARN", [(LOADING, 999.9)]),
                "1000 ms": ("FAIL", [(LOADING, 1000.0)]),
            },
            Part.LOADING,
        )

    def test_play(self) -> None:
        self.check(
            {
                "1": ("WARN", [(PLAY, 25.1)]),
                "4 in 60": ("WARN", spread(PLAY, PLAY + 59, 4)),
                "5 in 60": ("FAIL", spread(PLAY, PLAY + 59, 5)),
                "5 in 61": ("WARN", spread(PLAY, PLAY + 60, 5)),
                "5 on both sides of A on the message": ("WARN", spread(PLAY, END - 1, 5)),
                "6 on both sides of A on the message": ("FAIL", spread(PLAY, END - 1, 6)),
                "66.6 ms": ("WARN", [(PLAY, 66.6)]),
                "66.7 ms": ("FAIL", [(PLAY, 66.7)]),
                "66.7 ms in the last frame": ("FAIL", [(END - 1, 66.7)]),
            },
            Part.PLAY,
        )

    def test_no_late_frame_in_a_judged_part_passes_with_a_count_of_each(self) -> None:
        verdict, text = self.judge(Run([STARTED_LATE]))
        self.assertEqual(verdict, "PASS", text)
        for part in (Part.MENUS, Part.LOADING, Part.PLAY):
            self.assertIn(f"late frames, {part}: 0\n", text)

    def test_a_span_of_60_frames_stays_in_one_part(self) -> None:
        late = [*spread(LOAD - 20, LOAD - 1, 3), *spread(LOAD, LOAD + 20, 3)]
        verdict, text = self.judge(Run([STARTED_LATE, *late]))
        self.assertEqual(verdict, "PASS", text)

    def test_play_begins_at_no_overlay_and_not_at_the_next_step(self) -> None:
        before, after = (NO_OVERLAY - 24, 95.5), (NO_OVERLAY + 3, 95.5)
        verdict, text = self.judge(Run([STARTED_LATE, before]))
        self.assertEqual(verdict, "WARN", text)
        self.assertIn(f"WARN: frames on time: {Part.LOADING}: frame {before[0]} ", text)

        run = Run([STARTED_LATE, after])
        next_step = dict(run.marks)[FIRST_MESSAGE[0]]
        self.assertTrue(any(f"late frame {after[0]}:" in line for line in run.lines[:next_step]))
        verdict, text = self.judge(run)
        self.assertEqual(verdict, "FAIL", text)
        self.assertIn(f"FAIL: frames on time: {Part.PLAY}: ", text)

    def test_first_60_frames_are_listed_only(self) -> None:
        verdict, text = self.judge(Run([(frame, 900.0) for frame in range(3, 61)], walk=0))
        self.assertEqual(verdict, "PASS", text)
        self.assertIn(f"frame 60\t900.0 ms\t{Part.START}\n", self.out.read_text(encoding="utf-8"))
        verdict, text = self.judge(Run([(frame, 30.0) for frame in range(57, 65)], walk=0))
        self.assertEqual(verdict, "PASS", text)
        verdict, text = self.judge(Run([(frame, 30.0) for frame in range(57, 66)], walk=0))
        self.assertEqual(verdict, "FAIL", text)

    def test_the_intro_before_the_walk_counts_as_menus(self) -> None:
        verdict, text = self.judge(Run([STARTED_LATE, *spread(WALK - 60, WALK - 1, 5)]))
        self.assertEqual(verdict, "FAIL", text)
        self.assertIn(f"FAIL: frames on time: {Part.MENUS}: ", text)

    def test_display_rows_after_the_walk_do_not_count(self) -> None:
        verdict, text = self.judge(Run([STARTED_LATE, *spread(END, AFTER_END, 7, 290.0)]))
        self.assertEqual(verdict, "PASS", text)
        listed = self.out.read_text(encoding="utf-8")
        self.assertEqual(listed.count(f"\t{Part.ROWS}\n"), 7)

    def test_display_rows_before_a_closes_the_message_are_not_play(self) -> None:
        rows = CLOSED - 100
        run = Run(
            [
                STARTED_LATE,
                (rows - 1, 30.0),
                (rows, 290.0),
                (CLOSED - 1, 290.0),
                (CLOSED, 31.0),
                (END, 290.0),
            ],
            rows=rows,
        )
        self.walk_log.write_text(run.walk_log, encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            late = household_walk.list_late_frames(
                run.lines, run.marks, run.end, self.walk_log, self.out, run.rows
            )
        self.assertIsNotNone(late)
        self.assertEqual(
            self.out.read_text(encoding="utf-8"),
            f"frame 3\t98.5 ms\t{Part.START}\n"
            f"frame {rows - 1}\t30.0 ms\t{Part.PLAY}\n"
            f"frame {rows}\t290.0 ms\t{Part.ROWS}\n"
            f"frame {CLOSED - 1}\t290.0 ms\t{Part.ROWS}\n"
            f"frame {CLOSED}\t31.0 ms\t{Part.PLAY}\n"
            f"frame {END}\t290.0 ms\t{Part.END}\n",
        )

    def judge_d3d12(self, run: Run) -> tuple[bool, str]:
        self.walk_log.write_text(run.walk_log, encoding="utf-8")
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            passed = household_walk.d3d12_frames_on_time(
                run.lines, run.marks, run.end, self.walk_log, self.out, run.rows or run.end
            )
        return passed, printed.getvalue()

    def test_direct3d_12_has_the_limits_of_play_and_no_rule_for_waits(self) -> None:
        rows = CLOSED - 100
        for ms, expected in ((52.7, True), (66.7, False)):
            with self.subTest(ms=ms):
                run = Run([STARTED_LATE, (PLAY, ms), (rows, 290.0)], rows=rows, perf="")
                passed, text = self.judge_d3d12(run)
                self.assertEqual(passed, expected, text)
                self.assertNotIn("waits", text)

    def test_direct3d_12_says_that_the_shader_cache_was_cold(self) -> None:
        rows = CLOSED - 100
        compiled = "34 shaders 39 psos this second, 0 stand-in draws 0 waits"
        for late, expected in (([(PLAY, 1154.7)], False), ([], True)):
            with self.subTest(late=late):
                run = Run([STARTED_LATE, *late], rows=rows, perf=compiled)
                passed, text = self.judge_d3d12(run)
                self.assertEqual(passed, expected, text)
                self.assertIn("34 shaders compiled\n", text)
                self.assertEqual("the shader cache was cold" in text, not expected)

    def test_a_draw_that_waits_fails(self) -> None:
        verdict, text = self.judge(Run([STARTED_LATE], perf="893 stand-in draws 1 waits"))
        self.assertEqual(verdict, "FAIL", text)
        self.assertIn("FAIL: frames on time: 1 waits ", text)

    def test_no_count_of_waits_fails(self) -> None:
        verdict, text = self.judge(Run([STARTED_LATE], perf=""))
        self.assertEqual(verdict, "FAIL", text)
        self.assertIn("FAIL: frames on time: the log has no 'stand-in draws ... waits' count", text)

    def test_a_log_with_no_late_frame_line_fails(self) -> None:
        verdict, text = self.judge(Run([]))
        self.assertEqual(verdict, "FAIL", text)
        self.assertIn("FAIL: frames on time: the log has no 'perf: late frame' line", text)

    def test_a_walk_log_that_does_not_say_when_play_began_fails(self) -> None:
        runs = {
            "no uptime_s": Run([STARTED_LATE], status='{"game": "simsbo", "frames": 13}'),
            "no match": Run([STARTED_LATE], no_overlay='{"frames": 600, "matched": false}'),
        }
        for name, run in runs.items():
            with self.subTest(name):
                verdict, text = self.judge(run)
                self.assertEqual(verdict, "FAIL", text)
                self.assertIn("does not say when play began", text)


@dataclass(frozen=True)
class Recorded:
    """The first status call, the two waits and the first household frame of a run."""

    status_took: float
    uptime: float
    loaded_began: float
    loaded_frames: int
    wait_began: float
    wait_took: float
    wait_frames: int
    late_at: float
    late_frame: int
    late_ms: float
    press_began: float = 31.7


class PlayBeginsInRecordedRuns(unittest.TestCase):
    """The Direct3D 12 runs of #126: DP1 to DP3 beside a build, DQ1 to DQ3 on a quiet PC."""

    BESIDE_A_BUILD: ClassVar = {
        "DP1": Recorded(0.17, 1.178, 33.23, 77, 34.75, 0.37, 1, 36.093, 2100, 91.2),
        "DP2": Recorded(0.15, 1.155, 33.29, 74, 34.84, 0.36, 1, 36.174, 2105, 85.9),
        "DP3": Recorded(0.14, 1.354, 33.54, 68, 34.97, 0.37, 1, 36.518, 2123, 87.7),
    }
    QUIET: ClassVar = {
        "DQ1": Recorded(0.18, 1.185, 32.26, 69, 33.60, 0.21, 2, 34.891, 2034, 46.5),
        "DQ2": Recorded(0.17, 1.167, 32.21, 70, 33.56, 0.23, 3, 34.864, 2031, 48.8),
        "DQ3": Recorded(0.14, 1.337, 32.08, 71, 33.46, 0.21, 2, 34.943, 2034, 51.7),
    }

    def judge(self, run: Recorded) -> str:
        late = f"late frame {run.late_frame}: guest {run.late_ms} ms, present 0.0 ms"
        lines = [
            "[    0.982] perf: late frame 3: guest 45.5 ms, present 0.1 ms",
            f"[{run.late_at:9.3f}] perf: {late}",
        ]
        marks = [(TO_TITLE, 0), (TO_HOUSEHOLD, 1), (FIRST_MESSAGE[0], 2), (CLOSE_MESSAGE[0], 2)]
        calls = (
            (0.0, "status", run.status_took, f'{{"uptime_s": {run.uptime}, "frames": 13}}'),
            (
                run.press_began,
                "press a --frames 8 --until household_loaded",
                0.33,
                '{"frames": 8, "matched": false, "value": 0}',
            ),
            (
                run.loaded_began,
                "wait --until household_loaded --frames 150",
                run.wait_began - run.loaded_began,
                f'{{"frames": {run.loaded_frames}, "matched": true, "value": 2202105424}}',
            ),
            (
                run.wait_began,
                "wait --until no_overlay --frames 600",
                run.wait_took,
                f'{{"frames": {run.wait_frames}, "matched": true, "value": 0}}',
            ),
        )
        printed = io.StringIO()
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(printed):
            walk_log = Path(folder) / "household-walk.log"
            walk_log.write_text(
                "".join(
                    f"[{began:7.2f} s] recomp bridge {words}  ({took:.2f} s, exit 0)\n  {reply}\n"
                    for began, words, took, reply in calls
                ),
                encoding="utf-8",
            )
            out = Path(folder) / "household-frames.txt"
            household_walk.d3d12_frames_on_time(lines, marks, 2, walk_log, out, 2)
        return printed.getvalue()

    def test_the_first_frame_of_the_household_is_play_beside_a_build(self) -> None:
        for name, run in self.BESIDE_A_BUILD.items():
            with self.subTest(name):
                expected = f"FAIL: frames on time: {Part.PLAY}: a frame of 66.7 ms or more: "
                self.assertIn(expected, self.judge(run))

    def test_the_first_frame_of_the_household_warns_on_a_quiet_pc(self) -> None:
        for name, run in self.QUIET.items():
            with self.subTest(name):
                text = self.judge(run)
                self.assertIn(f"WARN: frames on time: {Part.PLAY}: frame {run.late_frame} ", text)
                self.assertNotIn("FAIL: ", text)

    def test_a_frame_before_the_wait_is_play_when_no_overlay_held_already(self) -> None:
        run = self.BESIDE_A_BUILD["DP1"]
        before_the_wait = run.wait_began + run.uptime - run.status_took - 0.02
        self.assertIn(
            f"FAIL: frames on time: {Part.PLAY}: ",
            self.judge(replace(run, late_at=before_the_wait)),
        )

    def test_a_frame_before_both_waits_is_play_when_both_held_already(self) -> None:
        run = replace(
            self.BESIDE_A_BUILD["DP1"], loaded_began=35.13, loaded_frames=1, wait_began=35.40
        )
        self.assertIn(f"FAIL: frames on time: {Part.PLAY}: ", self.judge(run))


class FinishedCaptures(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.cap = Path(folder.name)

    def capture(self, names: Sequence[str]) -> None:
        """Make finished capture folders, each written one second after the one before."""
        for second, name in enumerate(names, start=1_000_000):
            folder = self.cap / name
            folder.mkdir()
            (folder / "final.bmp").touch()
            os.utime(folder, (second, second))

    def names(self, *, delete_old: bool = True) -> list[str]:
        found = household_walk.finished_captures(self.cap, delete_old=delete_old)
        return [folder.name for folder in found]

    def test_a_capture_after_midnight_is_the_newest(self) -> None:
        self.capture(["235958", "235959", "000000", "000001"])
        self.assertEqual(self.names(), ["235958", "235959", "000000"])

    def test_the_captures_before_midnight_are_deleted_first(self) -> None:
        self.capture([f"2359{n}" for n in range(50, 60)] + [f"00000{n}" for n in range(5)])
        kept = [f"2359{n}" for n in range(52, 60)] + [f"00000{n}" for n in range(4)]
        self.assertEqual(self.names(delete_old=False), kept)
        self.assertTrue((self.cap / "235950").exists())
        self.assertEqual(self.names(), kept)
        self.assertFalse((self.cap / "235950").exists())
        self.assertTrue((self.cap / "000000").exists())


class TripBridge(household_walk.Bridge):
    def __init__(self, ticks_per_s: float, gap: float) -> None:
        super().__init__(0, io.StringIO(), lambda: None)
        self.ticks_per_s = ticks_per_s
        self.braking = {
            household_walk.BRAKING_DISTANCE: 2,
            household_walk.BRAKING_PART_LEFT: gap / 2,
        }
        self.now = 0.0
        self.shot_at = 0.0

    def sleep(self, seconds: float) -> None:
        self.now += seconds

    def call(self, *words: str) -> dict[str, Any]:
        if (address := words[2].removesuffix(">=0")) in self.braking:
            return {"matched": True, "value": self.braking[address]}
        if words[2].endswith(">=66"):
            self.now += 2
            self.shot_at = self.now
        else:
            self.now += 0.25
        left = max(0, 72 - int((self.now - self.shot_at) * self.ticks_per_s))
        return {"matched": True, "value": left}


class VehicleTrip(unittest.TestCase):
    def test_the_camera_and_the_arrival_keep_the_rate_of_the_console(self) -> None:
        for ticks_per_s, gap, expected in (
            (60, 0.0223, True),
            (50, 0.0223, False),
            (70, 0.0223, False),
            (240, 0.0223, False),
            (60, 0.0757, False),
            (60, 0.2929, False),
        ):
            with self.subTest(ticks_per_s=ticks_per_s, gap=gap):
                bridge = TripBridge(ticks_per_s, gap)
                printed = io.StringIO()
                with (
                    mock.patch.object(household_walk.time, "sleep", bridge.sleep),
                    mock.patch.object(household_walk.time, "monotonic", lambda b=bridge: b.now),
                    mock.patch.object(household_walk, "walk"),
                    mock.patch.object(household_walk, "take"),
                    mock.patch.object(household_walk, "set_limit", lambda *a: str(a[-1])),
                    mock.patch.object(bridge, "frame"),
                    contextlib.redirect_stdout(printed),
                ):
                    passed = household_walk.check_trip(bridge, Path(), lambda *_: True, Path())
                self.assertEqual(passed, expected, printed.getvalue())

    def test_the_states_of_each_walk_exist(self) -> None:
        with household_walk.STATES.open("rb") as file:
            states = tomllib.load(file)
        for step in (
            *household_walk.NEW_GAME,
            *household_walk.SAVED_GAME,
            *FIRST_MESSAGE,
            *household_walk.TO_TRIP,
            *household_walk.TO_DESTINATION,
        ):
            if isinstance(step, household_walk.Press | household_walk.Wait):
                self.assertIn(step.state, states)
        self.assertIn("vehicle_arrived", states)


class SavedSettings(unittest.TestCase):
    def test_display_settings(self) -> None:
        want = ["hdr = 'on'", "ultrawide = true"]
        cases = [
            ("hdr = 'on'\nultrawide = true", True),
            ('hdr = "on"\nultrawide = true', True),
            ("hdr = 'off'\nultrawide = true", False),
            ("hdr = 'on'\nultrawide = \"true\"", False),
            ("hdr = 'on'\nultrawide = 1", False),
            ("hdr = 'on'", False),
        ]
        with tempfile.TemporaryDirectory() as stage, contextlib.redirect_stdout(io.StringIO()):
            path = Path(stage) / "settings.toml"
            for text, expected in cases:
                path.write_text(text, encoding="utf-8")
                for driver in (windows_drive, macos_drive):
                    with self.subTest(driver=driver.__name__, text=text):
                        self.assertEqual(driver.saved(path.parent, want), expected)


class CursorIconAndExit(unittest.TestCase):
    def setUp(self) -> None:
        self.printed = io.StringIO()
        self.enterContext(contextlib.redirect_stdout(self.printed))
        self.enterContext(patch.object(household_walk, "CURSOR_SECONDS", 0.2))
        self.enterContext(patch.object(household_walk, "QUIT_SECONDS", 2))

    def follows(self, by_command: dict[str, bool | None]) -> bool:
        sent: list[str] = []

        def send(command: str) -> bool:
            sent.append(command)
            return True

        return household_walk.cursor_follows_panel(lambda: by_command[sent[-1]], send)

    def test_the_cursor_shows_only_with_the_panel(self) -> None:
        self.assertTrue(self.follows({"open": True, "close": False}))

    def test_a_cursor_that_never_changes_fails(self) -> None:
        for shown in (True, False):
            with self.subTest(shown=shown):
                self.assertFalse(self.follows({"open": shown, "close": shown}))

    def test_a_status_without_the_cursor_fails(self) -> None:
        self.assertFalse(self.follows({"open": None, "close": None}))
        self.assertIn("the SDK is too old", self.printed.getvalue())

    def test_the_icon_line(self) -> None:
        cases = (
            ("[ 0.2] icon: title image 128x128\n", True),
            ("[ 0.2] icon: title image 1x1\n", False),
            ("[ 0.2] icon: none, the xbe has no title image that can be read\n", False),
            ("[ 0.2] Vulkan device: a GPU\n", False),
        )
        for text, expected in cases:
            with self.subTest(text=text):
                self.assertEqual(household_walk.icon_logged(text), expected)

    def test_a_desktop_without_the_icon_protocol_passes_on_linux_only(self) -> None:
        no_protocol = f"[ 0.2] {household_walk.NO_ICON_PROTOCOL_LINE}\n"
        no_image = "[ 0.2] icon: none, the xbe has no title image that can be read\n"
        for platform, text, expected in (
            ("linux", no_protocol, True),
            ("linux", no_image, False),
            ("darwin", no_protocol, False),
            ("win32", no_protocol, False),
        ):
            with (
                self.subTest(platform=platform, text=text),
                patch.object(sys, "platform", platform),
            ):
                self.assertEqual(household_walk.icon_logged(text), expected)

    def quits(self, program: str, log: str, *, taken: bool = True) -> bool:
        with subprocess.Popen(
            [sys.executable, "-c", f"import sys, time; sys.stdin.read(); {program}"],
            stdin=subprocess.PIPE,
        ) as process:

            def send(command: str) -> bool:
                self.assertEqual(command, "quit")
                if taken and process.stdin:
                    process.stdin.close()
                return taken

            try:
                return household_walk.quits(process, send, lambda: log)
            finally:
                process.kill()

    def test_a_clean_exit(self) -> None:
        self.assertTrue(self.quits("sys.exit(0)", "Exit (0)"))

    def test_an_exit_that_is_not_clean_fails(self) -> None:
        self.assertFalse(self.quits("sys.exit(1)", "Exit (0)"))
        self.assertFalse(self.quits("sys.exit(0)", "Exit (23)"))

    def test_a_game_that_goes_on_fails(self) -> None:
        self.assertFalse(self.quits("time.sleep(60)", "Exit (0)"))
        self.assertFalse(self.quits("sys.exit(0)", "Exit (0)", taken=False))


class ClientBeforeTheGame(unittest.TestCase):
    def start(self, client: mock.Mock, popen: mock.Mock) -> None:
        stages = household_walk.REPO / "out" / "check"
        stages.mkdir(parents=True, exist_ok=True)
        with (
            tempfile.TemporaryDirectory(dir=stages) as stage,
            patch.object(household_walk, "client", client),
            patch.object(macos_drive.Game, "fill"),
            patch.object(macos_drive.subprocess, "Popen", popen),
        ):
            macos_drive.Game("SimsBustinOut", stage, {"XBE_BRIDGE": "1"})

    def test_the_client_is_built_before_the_game_starts(self) -> None:
        client = mock.Mock()
        with self.assertRaisesRegex(OSError, "the game starts"):
            self.start(client, mock.Mock(side_effect=OSError("the game starts")))
        client.assert_called_once()

    def test_without_a_client_no_game_starts(self) -> None:
        popen = mock.Mock()
        client = mock.Mock(side_effect=household_walk.WalkError("blood is not on PATH"))
        with self.assertRaisesRegex(SystemExit, "FAIL: blood is not on PATH"):
            self.start(client, popen)
        popen.assert_not_called()


if __name__ == "__main__":
    unittest.main()
