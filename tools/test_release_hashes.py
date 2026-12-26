#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.15"
# dependencies = []
# ///
import hashlib
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
XBE = ROOT / "assets" / "default.xbe"
GAME_INFO = ROOT / "src" / "common" / "game_info.cpp"
CHECKS = [ROOT / "tools" / f"check_{system}.sh" for system in ("linux", "macos", "windows")]
# extract-xiso changes this byte of the media check, see docs/xbe-redump.md
PATCHED_BYTE = 0xF19F5
PATCHED_VALUE = 0xEB


class ReleaseHashes(unittest.TestCase):
    def setUp(self) -> None:
        self.xbe = bytearray(XBE.read_bytes())

    def test_the_check_scripts_expect_the_retail_xbe(self) -> None:
        retail = hashlib.sha1(self.xbe).hexdigest()
        for check in CHECKS:
            with self.subTest(check=check.name):
                expected = re.findall(
                    r'^WANT_SHA1="\$\{SIMSBO_XBE_SHA1:-(\w+)\}"$',
                    check.read_text(encoding="utf-8"),
                    re.MULTILINE,
                )
                self.assertEqual(expected, [retail])

    def test_the_game_accepts_the_xbe_that_extract_xiso_rewrote(self) -> None:
        self.xbe[PATCHED_BYTE] = PATCHED_VALUE
        patched = hashlib.sha1(self.xbe).hexdigest()
        accepted = re.findall(
            r'^\s*\.releases = \{\{"default\.xbe", "(\w+)"\}\},',
            GAME_INFO.read_text(encoding="utf-8"),
            re.MULTILINE,
        )
        self.assertEqual(accepted, [patched])


if __name__ == "__main__":
    unittest.main()
