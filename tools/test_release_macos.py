#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.15"
# dependencies = []
# ///
"""Checks what release.py refuses. The tests of the macOS zip need a Mac."""

import hashlib
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RELEASE = ROOT / "tools" / "release"
NAMES = (RELEASE / "macos-files.txt").read_text(encoding="utf-8").splitlines()
APP = "SimsBustinOut.app"
VULKAN = f"{APP}/Contents/Frameworks/libMoltenVK.dylib"
CLANG = f"{APP}/Contents/Resources/compiler/clang"
RECOMPILER = f"{APP}/Contents/Resources/compiler/xbe_recomp"
PLIST = {"CFBundleExecutable": "SimsBustinOut", "CFBundleShortVersionString": "0.1.0-jp.4"}


def compile_program(path: Path, *flags: str, macos: str = "12.0") -> None:
    sha1 = hashlib.sha1((ROOT / "assets" / "default.xbe").read_bytes()).hexdigest()
    source = (
        f'const char* const kHeld = "{sha1} --game --prepare"; int main() {{ return !*kHeld; }}'
    )
    command = ["/usr/bin/clang", "-arch", "arm64", f"-mmacosx-version-min={macos}", *flags]
    subprocess.run([*command, "-o", path, "-x", "c", "-"], input=source.encode(), check=True)


def sign(path: Path) -> None:
    subprocess.run(["codesign", "-f", "-s", "-", path], check=True, capture_output=True)


class ReleasedGame(unittest.TestCase):
    def test_refuses_to_check_against_a_stand_in(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            shutil.copytree(RELEASE, root / "tools" / "release")
            shutil.copy(ROOT / ".recomp.json", root)
            (root / "assets").mkdir()
            (root / "assets" / "default.xbe").write_bytes(b"XBEH, a stand-in")
            package = root / "game.zip"
            package.write_bytes(b"")
            check = [root / "tools" / "release" / "release.py", "check", package]
            result = subprocess.run(
                ["uv", "run", "--quiet", *check], capture_output=True, text=True, check=False
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("assets/default.xbe is not the game", result.stdout + result.stderr)


@unittest.skipUnless(sys.platform == "darwin", "needs codesign and the clang of a Mac")
class MacosPackage(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.stage = Path(folder.name) / "stage"
        self.dist = Path(folder.name) / "dist"
        self.dist.mkdir()
        for name in NAMES:
            path = self.stage / name
            path.parent.mkdir(parents=True, exist_ok=True)
            if name.endswith("/"):
                path.mkdir(exist_ok=True)
            else:
                path.write_text("")
        shutil.copyfile(RELEASE / "recomplauncher-macos.json", self.stage / "recomplauncher.json")
        (self.stage / APP / "Contents/Info.plist").write_bytes(plistlib.dumps(PLIST))
        compile_program(self.stage / VULKAN, "-dynamiclib", "-install_name", "@rpath/vulkan")
        for name in (CLANG, RECOMPILER, f"{APP}/Contents/MacOS/SimsBustinOut"):
            compile_program(self.stage / name)

    def refusals(self, tag: str = "v0.1.0-jp.4", signed: bool = True) -> list[str]:
        if signed:
            for name in (VULKAN, CLANG, RECOMPILER, APP):
                sign(self.stage / name)
        package = self.dist / f"SimsBustinOut-{tag}-macos-arm64.zip"
        subprocess.run(
            ["ditto", "-c", "-k", "--norsrc", "--noextattr", self.stage, package], check=True
        )
        check = [RELEASE / "release.py", "check", package]
        result = subprocess.run(
            ["uv", "run", "--quiet", *check], capture_output=True, text=True, check=False
        )
        found = re.findall(r"^FAIL: (.+)$", result.stdout, re.MULTILINE)
        self.assertEqual(result.returncode != 0, bool(found), result.stdout + result.stderr)
        return found

    def test_accepts_a_whole_package(self) -> None:
        self.assertEqual(self.refusals(), [])

    def test_refuses_a_package_without_the_manifest(self) -> None:
        (self.stage / "recomplauncher.json").unlink()
        self.assertEqual(
            self.refusals(),
            [
                "recomplauncher.json of tools/release/macos-files.txt is missing",
                (
                    "SimsBustinOut-v0.1.0-jp.4-macos-arm64.zip recomplauncher.json: "
                    "it is not in the package"
                ),
            ],
        )

    def test_refuses_a_program_for_a_newer_macos(self) -> None:
        compile_program(self.stage / RECOMPILER, macos="13.0")
        self.assertEqual(self.refusals(), [f"{RECOMPILER} asks for macOS 13.0, above 12.0"])

    def test_refuses_a_library_from_homebrew(self) -> None:
        library = "/opt/homebrew/lib/libvulkan.1.dylib"
        stand_in = self.dist / "libvulkan.dylib"
        compile_program(stand_in, "-dynamiclib", "-install_name", library)
        compile_program(self.stage / CLANG, str(stand_in))
        stand_in.unlink()
        self.assertEqual(self.refusals(), [f"{CLANG} loads {library} from Homebrew"])

    def test_refuses_a_broken_signature(self) -> None:
        self.assertEqual(self.refusals(), [])
        (self.stage / APP / "Contents/Resources/compiler/clang_link.txt").write_text("changed")
        why = f"{APP}: a sealed resource is missing or invalid"
        self.assertEqual(self.refusals(signed=False), [f"codesign refuses the app: {why}"])

    def test_refuses_an_app_of_another_version(self) -> None:
        self.assertEqual(
            self.refusals("v0.1.0-jp.5"),
            ["the app is version 0.1.0-jp.4, which is not the tag in the name of the zip"],
        )


if __name__ == "__main__":
    unittest.main()
