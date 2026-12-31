#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.15"
# dependencies = []
# ///
"""Check, package and publish a release of this fork: its packages and SHA256SUMS.txt.

    release.py check <package>... [--record]
    release.py package <tag> [--windows-zip <zip>] [--linux-tar <tar>]
                       [--macos-zip <zip> | --no-macos] [--only linux|windows] [--record]
    release.py publish <tag> [--windows-zip <zip>] [--linux-tar <tar>]
                       [--macos-zip <zip> | --no-macos] [--only linux|windows]
                       [--dry-run] [--draft]

Run it with uv. One release is one command:

    uv run tools/release/release.py publish v0.1.0-jp.2 --windows-zip SimsBustinOut.zip

<tag> is v<major>.<minor>.<patch>-jp.<n>.

check    Checks packages that exist, on macOS, on Linux or in the MSYS2 UCRT64 shell. The
         name of a package says which system it is for: SimsBustinOut-<tag>-macos-arm64.zip,
         SimsBustinOut-win64-mingw.zip, any .tar.zst is the Linux package, and any other .zip is
         the Windows package. RecompLauncher picks a file of a release by its name, so keep no
         other packages in the folder of the one that you check.
package  Builds and checks the packages, and publishes nothing. It builds each package that is
         not given as a file:
           macOS    on a Mac only. It runs tools/check_macos.sh all (builds the macOS build,
                    plays it and runs its first start) and packs the macOS zip.
           Linux    on a Linux x64 machine, it builds the linux-release preset there. Elsewhere
                    it builds in an amd64 container of Containerfile.linux on the podman
                    machine, which is slow on a Mac.
           Windows  on Linux only. It builds the windows-cross preset and packs the zip.
         It copies the packages to out/dist/<tag>/ under the names of the release, such as
         SimsBustinOut-<tag>-windows-x64.zip, checks them there and writes SHA256SUMS.txt beside
         them. With --no-macos, package and publish run on Linux.
         --windows-zip  the zip that release.bat makes on a Windows PC, or that
                        "./release.sh windows" makes on Linux after a build of the
                        windows-cross preset
         --linux-tar    a tarball that "./release.sh" made on a Linux x64 machine
         --macos-zip    a zip that "./release.sh macos <tag>" made on a Mac after
                        tools/check_macos.sh all passed there
         --no-macos     leaves the macOS package out of the release
         --only         the Linux or the Windows package only, with a SHA256SUMS.txt for it
                        alone. The release workflow builds the two packages this way in two
                        jobs at the same time, and gives them to publish as files.
publish  Refuses a work tree with changes, a HEAD that is not origin/master and a tag that
         exists here or on origin. Then it runs package, unless out/dist/<tag>/ holds the
         packages that package made from HEAD and from the given files, and no other packages.
         It checks the packages again, makes a draft GitHub release of HEAD with the packages
         and SHA256SUMS.txt, with docs/release-notes.md as its text, and publishes it. It pushes
         no tag: GitHub makes the tag at HEAD when the release is published. --dry-run does all of
         that except the last step: it prints the gh commands instead of running them. --draft
         leaves the release a draft, to be published on GitHub after a review. Until then the tag
         does not exist.

--record writes the expected file and library lists (tools/release/*.txt) from the packages
instead of comparing against them. Review the diff of those lists before committing.

Refused in a package: a file that is not in the list of its system, a listed file that is
missing, a game file (.xbe, .iso), generated code (generated/, x86_recomp, work/, the game
code library), an executable of the wrong kind, an executable made for another XBE than
assets/default.xbe, a library or DLL import that is not in its list. For each package but the MinGW
one: a recomplauncher.json that `recomp launcher check-file` of the SDK refuses, or that passes the
executable an option it does not hold. For macOS and Linux: an executable with a sub_ symbol, or of
16 MB and more. For macOS: a program or library in the app that loads a library from Homebrew or
asks for a newer macOS than 12.0, an app with another version than the name of the zip, or, on a Mac
only, a signature that is not valid. For Linux: an ELF file (the executable, lib/ or compiler/) that
asks for a newer glibc or libstdc++ than Ubuntu 22.04 has, which is GLIBC_2.35, GLIBCXX_3.4.30 and
CXXABI_1.3.13.

Nothing here runs on GitHub's machines: the build needs the owner's default.xbe, which stays on
the owner's own machines. A release workflow runs package --only on the owner's self-hosted
Linux runners, one job for each package, and then publish --no-macos with the two packages. No package carries translated game code, because each executable builds
that code from the player's own disc at first start. The checks prove it for every package.
"""  # noqa: E501

import argparse
import filecmp
import hashlib
import io
import json
import platform
import plistlib
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import zipfile
import zlib
from collections import Counter
from compression.zstd import ZstdError
from pathlib import Path
from typing import NoReturn

ROOT = Path(__file__).resolve().parents[2]
LISTS = ROOT / "tools" / "release"
DIST = ROOT / "out" / "dist"

EXE = "SimsBustinOut"
# What release.sh writes. package_names has the names in a release.
LINUX_PKG = f"{EXE}-linux-x64.tar.zst"
SUMS = "SHA256SUMS.txt"
NOTES = ROOT / "docs" / "release-notes.md"
LAUNCHER_CHECK = ["blood", "run", "recomp.main", "--", "launcher", "check-file"]
IMAGE = "localhost/recomp-release-linux:2"
SDK_COMPILER_CACHE = "recomp-llvm:/root/.cache/xbe-recomp"

TAG = re.compile(r"v[0-9]+\.[0-9]+\.[0-9]+-jp\.[0-9]+")

# For each system: where the executable is in the package, and the kind its header must name.
EXECUTABLE = {
    "macos": (rf"{EXE}\.app/Contents/MacOS/{EXE}", "a Mach-O arm64 executable"),
    "linux": (rf"{EXE}-linux-x64/{EXE}", "an ELF x86-64 executable"),
    "windows": (rf"(.*/)?{EXE}\.exe", "a PE32+ x86-64 executable"),
    "mingw": (rf"(.*/)?{EXE}\.exe", "a PE32+ x86-64 executable"),
}

# The game's files, its translated code and the library built from that code never go in a
# release, whatever the lists say.
GAME_FILE = re.compile(
    rf"\.(xbe|iso)$|(^|/)generated/|x86_recomp|(^|/)work/|(^|/){EXE}\.(dll|so|dylib)$",
    re.IGNORECASE,
)

# Every function of the game's translated code is named sub_<address>, with or without the
# __imp__ prefix. An executable that held the code would show the names in its symbol table,
# and a stripped one would still show the size of the code. The Windows exe is not checked
# this way: it exports its own replacements of game functions by those names for the DLL.
GAME_FUNCTION = re.compile(r" _?(?:__imp__)?sub_[0-9A-Fa-f]{8}$", re.MULTILINE)
# An executable without the game's translated code is 8 to 11 MB. The code adds about 12 MB.
MAX_EXE_BYTES = 16_000_000
# CMakeLists.txt sets this version as CMAKE_OSX_DEPLOYMENT_TARGET.
MACOS_FLOOR = "12.0"
# The oldest system that the Linux package starts on, and the newest version of glibc (GLIBC) and of
# libstdc++ (GLIBCXX and CXXABI) that it has. tools/release/README.md says why this is the floor.
LINUX_FLOOR = "Ubuntu 22.04"
LINUX_FLOOR_VERSIONS = {"GLIBC": (2, 35), "GLIBCXX": (3, 4, 30), "CXXABI": (1, 3, 13)}


def refuse(why: str) -> NoReturn:
    sys.exit(f"refused: {why}")


def need(*tools: str) -> None:
    for tool in tools:
        if not shutil.which(tool):
            refuse(f"{tool} is not installed")


def run(*command: str | Path) -> None:
    """Runs a command in the repo root and refuses when it fails."""
    try:
        code = subprocess.run(command, cwd=ROOT, check=False).returncode
    except OSError as error:
        refuse(f"{command[0]} cannot run: {error}")
    if code != 0:
        refuse(f"{shlex.join(map(str, command))} failed")


def git(*arguments: str) -> str:
    result = subprocess.run(
        ["git", *arguments], cwd=ROOT, capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        refuse(f"git {shlex.join(arguments)} failed: {result.stderr.strip()}")
    return result.stdout.strip()


def system_of(package_path: Path) -> str:
    if package_path.name.endswith("-macos-arm64.zip"):
        return "macos"
    if package_path.name.endswith(".tar.zst"):
        return "linux"
    if package_path.name.endswith("-mingw.zip"):
        return "mingw"
    if package_path.name.endswith(".zip"):
        return "windows"
    refuse(f"{package_path} is not a .zip or a .tar.zst package")


def read_package(package_path: Path, system: str) -> tuple[list[str], list[bytes | None]]:
    """Returns the names in a package, folders with a slash at the end, and two of its files.

    The files are the executable and the recomplauncher.json, None for one that is missing.
    """

    def wanted(names: list[str]) -> list[str | None]:
        patterns = (EXECUTABLE[system][0], r"(.*/)?recomplauncher\.json")
        return [next((n for n in names if re.fullmatch(p, n)), None) for p in patterns]

    try:
        if system == "linux":
            with tarfile.open(package_path, "r:zst") as tar:
                names = [f"{m.name}/" if m.isdir() else m.name for m in tar.getmembers()]
                files = [tar.extractfile(name) if name else None for name in wanted(names)]
                return names, [file.read() if file else None for file in files]
        with zipfile.ZipFile(package_path) as zipped:
            names = zipped.namelist()
            return names, [zipped.read(name) if name else None for name in wanted(names)]
    except (
        OSError,
        EOFError,
        RuntimeError,
        tarfile.TarError,
        zipfile.BadZipFile,
        zlib.error,
        ZstdError,
    ) as error:
        refuse(f"{package_path} cannot be read: {error}")


def kind_of(exe: bytes) -> str:
    """Names the format and the processor in the header of an executable."""
    # A 64-bit Mach-O file starts with CF FA ED FE. Then come the processor, where 0x0100000C
    # is arm64, and at byte 12 the file type, where 2 is an executable.
    if exe[:8] == b"\xcf\xfa\xed\xfe\x0c\x00\x00\x01" and exe[12:13] == b"\x02":
        return "a Mach-O arm64 executable"
    # An ELF file names 64 bits and the byte order in bytes 4 and 5. Bytes 16 and 17 are the file
    # type, where 2 and 3 are executables. Bytes 18 and 19 are the processor, where 0x3E is x86-64.
    if exe[:6] == b"\x7fELF\x02\x01" and exe[16:20] in (b"\x02\x00\x3e\x00", b"\x03\x00\x3e\x00"):
        return "an ELF x86-64 executable"
    # A Windows exe holds the offset of its PE header at byte 60. The header names the
    # processor, where 0x8664 is x86-64, and 24 bytes in the format, where 0x20B is PE32+.
    if exe[:2] == b"MZ":
        pe = int.from_bytes(exe[60:64], "little")
        if exe[pe : pe + 6] == b"PE\0\0\x64\x86" and exe[pe + 24 : pe + 26] == b"\x0b\x02":
            return "a PE32+ x86-64 executable"
    return "a file of another kind"


def objdump(exe: bytes, *flags: str) -> str:
    """Returns what llvm-objdump prints for an executable.

    On macOS objdump is llvm-objdump, which reads ELF and PE files too. Elsewhere llvm-objdump
    can be off PATH, in /usr/lib/llvm-<version>/bin, where Ubuntu installs it. The objdump of
    GNU is the last choice: it reads no Mach-O file, and not every build of it reads a PE file.
    """
    ubuntu = sorted(
        Path("/usr/lib").glob("llvm-*/bin/llvm-objdump"),
        key=lambda path: [int(number) for number in re.findall(r"[0-9]+", str(path))],
    )
    newest = str(ubuntu[-1]) if ubuntu else None
    tool = shutil.which("llvm-objdump") or newest or shutil.which("objdump")
    if not tool:
        refuse("no llvm-objdump and no objdump to read the executables")
    # On Windows another program can open the file only after this one closed it.
    with tempfile.NamedTemporaryFile(delete_on_close=False) as file:
        file.write(exe)
        file.close()
        result = subprocess.run(
            [tool, *flags, file.name],
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
        )
    if result.returncode != 0:
        refuse(f"{tool} cannot read an executable, install llvm-objdump: {result.stderr.strip()}")
    return result.stdout


# Each check below returns its refusals, one line each.


def game_files(names: list[str]) -> list[str]:
    return [f"{name} is a game file or game code" for name in names if GAME_FILE.search(name)]


def differences(names: list[str], list_name: str) -> list[str]:
    committed = LISTS / list_name
    if not committed.is_file():
        return [f"no tools/release/{list_name} yet: run with --record, review it and commit it"]
    got, want = Counter(names), Counter(committed.read_text().splitlines())
    return [f"{name} is not in tools/release/{list_name}" for name in sorted(got - want)] + [
        f"{name} of tools/release/{list_name} is missing" for name in sorted(want - got)
    ]


def game_code(exe: bytes) -> list[str]:
    functions = len(GAME_FUNCTION.findall(objdump(exe, "--syms", "--dynamic-syms")))
    refusals = []
    if functions:
        refusals.append(f"the executable holds {functions} sub_ symbols of the game's code")
    if len(exe) >= MAX_EXE_BYTES:
        refusals.append(f"the executable is {len(exe)} bytes, too large to be without game code")
    return refusals


def launcher_file(package_path: Path) -> list[str]:
    """Returns what the SDK's check refuses in the recomplauncher.json of a package."""
    result = subprocess.run(
        [*LAUNCHER_CHECK, package_path.resolve()],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    refusals = re.findall(r"^FAIL (.+)$", result.stdout, re.MULTILINE)
    if result.returncode != 0 and not refusals:
        refuse(f"{' '.join(LAUNCHER_CHECK)} failed: {result.stderr.strip()}")
    return refusals


def missing_options(exe: bytes, launcher: bytes) -> list[str]:
    """Refuses each option of the recomplauncher.json that is not in the bytes of the executable."""
    manifest = json.loads(launcher)
    words = [*manifest["start"]["args"], *manifest["prepare"]["args"]]
    options = {word.partition("=")[0] for word in words if word.startswith("--")}
    return [
        f"the executable does not hold {option}, which recomplauncher.json passes to it"
        for option in sorted(options)
        if option.encode() not in exe and option.encode("utf-16-le") not in exe
    ]


def linux_elf_files(package_path: Path) -> list[tuple[str, bytes]]:
    """Returns the name and the content of each ELF file in a Linux package."""
    files = []
    try:
        with tarfile.open(package_path, "r|zst") as tar:
            for member in tar:
                file = tar.extractfile(member) if member.isfile() else None
                content = file.read() if file else b""
                if content[:4] == b"\x7fELF":
                    files.append((member.name, content))
    except (OSError, EOFError, tarfile.TarError, ZstdError) as error:
        refuse(f"{package_path} cannot be read: {error}")
    return files


def above_floor(name: str, headers: str) -> list[str]:
    """Refuses each library version that an ELF file asks for and that the floor does not have."""
    # llvm-objdump --private-headers lists the versions that an ELF file asks for under
    # "Version References", one per line, such as "    0x09691a75 0x00 02 GLIBC_2.2.5". The section
    # ends at an empty line.
    section = headers.partition("Version References:")[2].split("\n\n")[0]
    found = re.findall(
        r"^ +0x[0-9a-f]+ 0x[0-9a-f]+ [0-9]+ ([A-Z]+)_([0-9.]+)$", section, re.MULTILINE
    )
    newest: dict[str, tuple[int, ...]] = {}
    for family, version in found:
        if family in LINUX_FLOOR_VERSIONS:
            numbers = tuple(int(number) for number in version.split("."))
            newest[family] = max(newest.get(family, numbers), numbers)
    refusals = []
    for family, version in sorted(newest.items()):
        floor = LINUX_FLOOR_VERSIONS[family]
        if version > floor:
            asked, has = ".".join(map(str, version)), ".".join(map(str, floor))
            refusals.append(
                f"{name} asks for {family}_{asked}, and {LINUX_FLOOR} has {family}_{has}"
            )
    return refusals


def mach_o_files(package_path: Path) -> list[tuple[str, bytes]]:
    """Returns the name and the content of each arm64 program and library in a macOS package."""
    with zipfile.ZipFile(package_path) as zipped:
        files = [(name, zipped.read(name)) for name in zipped.namelist()]
    return [(name, content) for name, content in files if content[:4] == b"\xcf\xfa\xed\xfe"]


def homebrew_libraries(name: str, headers: str) -> list[str]:
    libraries = re.findall(r"^ +name (.+) \(offset", headers, re.MULTILINE)
    return [
        f"{name} loads {library} from Homebrew"
        for library in libraries
        if "/opt/homebrew" in library or "/usr/local" in library
    ]


def newer_macos(name: str, headers: str) -> list[str]:
    found = re.search(r"^ +minos (\S+)", headers, re.MULTILINE)
    if not found:
        return [f"{name} does not say which macOS it asks for"]
    asked, floor = ([int(n) for n in v.split(".")] for v in (found.group(1), MACOS_FLOOR))
    return [f"{name} asks for macOS {found.group(1)}, above {MACOS_FLOOR}"] if asked > floor else []


def app_version(package_path: Path) -> list[str]:
    """Refuses an app whose version is not the tag in the name of the zip."""
    with zipfile.ZipFile(package_path) as zipped:
        info = plistlib.loads(zipped.read(f"{EXE}.app/Contents/Info.plist"))
    version = info.get("CFBundleShortVersionString")
    if package_path.name == package_names(f"v{version}")["macos"]:
        return []
    return [f"the app is version {version}, which is not the tag in the name of the zip"]


def broken_signature(package_path: Path) -> list[str]:
    with tempfile.TemporaryDirectory() as folder:
        for command in (
            ["ditto", "-x", "-k", package_path, folder],
            [
                "codesign",
                "--verify",
                "--verbose",
                "--deep",
                "--strict",
                Path(folder) / f"{EXE}.app",
            ],
        ):
            result = subprocess.run(command, capture_output=True, text=True, check=False)
            if result.returncode != 0:
                why = result.stderr.strip().replace(f"{folder}/", "").replace("\n", ", ")
                return [f"{command[0]} refuses the app: {why}"]
    return []


def verdict(passed: str, refusals: list[str]) -> list[str]:
    """Prints PASS for a check that refused nothing, or a FAIL line for each refusal."""
    for refusal in refusals:
        print(f"FAIL: {refusal}")
    if not refusals:
        print(f"PASS: {passed}")
    return refusals


def compare(names: list[str], list_name: str, record: bool) -> list[str]:
    """Compares names with a committed list, or writes the list with --record."""
    if record:
        (LISTS / list_name).write_text("".join(f"{name}\n" for name in sorted(names)))
        print(f"recorded tools/release/{list_name}")
        return []
    return verdict(f"the {len(names)} names match {list_name}", differences(names, list_name))


def check_package(package_path: Path, xbe_sha1: str, record: bool) -> list[str]:
    """Runs every check on one package and returns the FAIL lines."""
    system = system_of(package_path)
    names, (exe, launcher) = read_package(package_path, system)
    print(f"== {package_path.name} ({system})")
    failed = verdict("no game files and no game code", game_files(names))
    failed += compare(names, f"{system}-files.txt", record)
    if system != "mingw":
        refusals = launcher_file(package_path)
        failed += verdict("recomplauncher.json passes launcher check-file", refusals)
        if exe and launcher and not refusals:
            passed = "the executable holds the options of recomplauncher.json"
            failed += verdict(passed, missing_options(exe, launcher))
            if system == "macos":
                failed += verdict("the app has the version of the zip", app_version(package_path))
    if system == "linux":
        elf_files = linux_elf_files(package_path)
        refusals = [
            line
            for name, content in elf_files
            for line in above_floor(name, objdump(content, "--private-headers"))
        ]
        versions = ", ".join(
            f"{family}_{'.'.join(map(str, v))}" for family, v in LINUX_FLOOR_VERSIONS.items()
        )
        passed = (
            f"the {len(elf_files)} ELF files ask for nothing newer than {versions} of {LINUX_FLOOR}"
        )
        failed += verdict(passed, refusals)
    kind = EXECUTABLE[system][1]
    found = "missing" if exe is None else kind_of(exe)
    failed += verdict(
        f"the executable is {kind}",
        [] if found == kind else [f"the executable is {found}, expected {kind}"],
    )
    if exe is None or found != kind:
        return failed
    made_for = f"made for the XBE with SHA-1 {xbe_sha1}"
    failed += verdict(
        f"the executable was {made_for}",
        [] if xbe_sha1.encode() in exe else [f"the executable was not {made_for}"],
    )
    headers = objdump(exe, "--private-headers")
    if system not in ("windows", "mingw"):
        passed = f"the executable holds no sub_ symbols and is {len(exe)} bytes"
        failed += verdict(passed, game_code(exe))
    if system == "macos":
        programs = [
            (name, objdump(content, "--private-headers"))
            for name, content in mach_o_files(package_path)
        ]
        passed = f"the {len(programs)} programs and libraries load nothing from Homebrew"
        failed += verdict(passed, [f for p in programs for f in homebrew_libraries(*p)])
        passed = f"the {len(programs)} programs and libraries run on macOS {MACOS_FLOOR}"
        failed += verdict(passed, [f for p in programs for f in newer_macos(*p)])
        if sys.platform == "darwin":
            failed += verdict("the signature of the app is valid", broken_signature(package_path))
        else:
            print("NOT CHECKED: the signature of the app, which only a Mac can check")
    if system == "linux":
        needed = set(re.findall(r"^ +NEEDED +(\S+)", headers, re.MULTILINE))
        failed += compare(sorted(needed), "linux-needed.txt", record)
    if system in ("windows", "mingw"):
        imports = set(re.findall(r"^ +DLL Name: +(\S+)", headers, re.MULTILINE))
        failed += compare(sorted(imports), f"{system}-imports.txt", record)
    return failed


def check_packages(packages: list[Path], record: bool) -> None:
    xbe = ROOT / "assets" / "default.xbe"
    if not xbe.is_file():
        refuse("assets/default.xbe is missing")
    need("uv")
    xbe_sha1 = json.loads((ROOT / ".recomp.json").read_text(encoding="utf-8"))["original"]["sha1"]
    if hashlib.sha1(xbe.read_bytes()).hexdigest() != xbe_sha1:
        refuse(f"assets/default.xbe is not the game: .recomp.json names the SHA-1 {xbe_sha1}")
    failed = [line for package in packages for line in check_package(package, xbe_sha1, record)]
    if failed:
        refuse("see the FAIL lines above")
    print("all checks passed")


def run_logged(command: list[str | Path], log_name: str, what: str) -> None:
    """Runs a command in the repo root and prints its output as it comes.

    It keeps a copy of the output in out/<log_name> and prints the time.
    """
    log = ROOT / "out" / log_name
    log.parent.mkdir(exist_ok=True)
    started = time.monotonic()
    with log.open("w") as output:
        built = subprocess.Popen(
            command,
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
        )
        assert built.stdout is not None
        for line in built.stdout:
            print(line, end="")
            output.write(line)
    if built.wait() != 0:
        refuse(f"{what} failed, see out/{log_name}")
    minutes, seconds = divmod(round(time.monotonic() - started), 60)
    print(f"{what} took {minutes} min {seconds} s")


def build_macos(tag: str) -> Path:
    print("== macOS build, play check and first-start check")
    run("tools/check_macos.sh", "all")
    print("== macOS package")
    run("./release.sh", "macos", tag)
    return ROOT / package_names(tag)["macos"]


def build_linux() -> Path:
    # A build folder that another image configured names the compilers and libraries of that image,
    # so the configure starts fresh.
    build = "cmake --preset linux-release --fresh && cmake --build --preset linux-release"
    build += " && ./release.sh"
    if sys.platform == "linux" and platform.machine() == "x86_64":
        print("== Linux build and package (this machine)")
        run_logged(["bash", "-c", build], "release-linux.log", "the Linux build")
        return ROOT / LINUX_PKG
    print("== Linux build and package (amd64 container, emulated on Apple Silicon)")
    need("podman")
    if subprocess.run(["podman", "image", "exists", IMAGE], check=False).returncode != 0:
        containerfile = LISTS / "Containerfile.linux"
        run("podman", "build", "--platform", "linux/amd64", "-t", IMAGE, "-f", containerfile, LISTS)
    # The game files and the SDK are mounted too when assets or sdk is a link to a folder
    # outside this one.
    assets, sdk = (ROOT / "assets").resolve(), (ROOT / "sdk").resolve()
    command: list[str | Path] = ["podman", "run", "--rm", "--platform", "linux/amd64"]
    command += [f"--volume={ROOT}:{ROOT}", f"--workdir={ROOT}"]
    command += [f"--volume={assets}:{assets}:ro", f"--volume={sdk}:{sdk}:ro"]
    command += [f"--volume={SDK_COMPILER_CACHE}"]
    command += [IMAGE, "bash", "-c", build]
    run_logged(command, "release-linux.log", "the Linux build")
    return ROOT / LINUX_PKG


def build_windows() -> Path:
    print("== Windows build and package (windows-cross preset)")
    build = "cmake --preset windows-cross && cmake --build --preset windows-cross"
    build += " && ./release.sh windows"
    run_logged(["bash", "-c", build], "release-windows.log", "the Windows build")
    return ROOT / f"{EXE}.zip"


def sha256sums(packages: list[Path]) -> str:
    """Returns the text of SHA256SUMS.txt, which "shasum -a 256 -c" and "sha256sum -c" read."""
    lines = []
    for package_path in packages:
        with package_path.open("rb") as file:
            lines.append(
                f"{hashlib.file_digest(file, 'sha256').hexdigest()}  {package_path.name}\n"
            )
    return "".join(lines)


def package_names(tag: str, no_macos: bool = False, only: str | None = None) -> dict[str, str]:
    """Returns the package of each system in a release, in the order of SHA256SUMS.txt."""
    names = {
        "macos": f"{EXE}-{tag}-macos-arm64.zip",
        "linux": f"{EXE}-{tag}-linux-x64.tar.zst",
        "windows": f"{EXE}-{tag}-windows-x64.zip",
    }
    if only:
        return {only: names[only]}
    if no_macos:
        del names["macos"]
    return names


def package(
    tag: str,
    windows_zip: Path | None,
    linux_tar: Path | None,
    macos_zip: Path | None,
    no_macos: bool,
    only: str | None,
    record: bool,
) -> None:
    if not TAG.fullmatch(tag):
        refuse(f"tag {tag} is not v<x>.<y>.<z>-jp.<n>")
    names = package_names(tag, no_macos, only)
    files = {"macos": macos_zip, "linux": linux_tar, "windows": windows_zip}
    for system, given in files.items():
        if given and system not in names:
            refuse(f"--only {only} makes one package: leave out {given}")
    # These refusals come before any build, so that a long build does not end in one.
    if "macos" in names and macos_zip is None and sys.platform != "darwin":
        refuse("the macOS package builds on a Mac only: give --macos-zip, or --no-macos")
    if "windows" in names and windows_zip is None and sys.platform != "linux":
        refuse("the windows-cross preset builds on Linux only: give --windows-zip")
    need("git")
    folder = DIST / tag
    for given in files.values():
        if given and not given.is_file():
            refuse(f"{given} is not a file")
        if given and folder in given.resolve().parents:
            refuse(f"{given} is in out/dist/{tag}/, which package deletes: copy it elsewhere")
    # publish compares this with HEAD, so that the release is of the commit the packages were made
    # from.
    commit = git("rev-parse", "HEAD")
    if git("status", "--porcelain", "--untracked-files=no"):
        commit += " with changes"

    build = {"macos": lambda: build_macos(tag), "linux": build_linux, "windows": build_windows}
    sources = {name: files[system] or build[system]() for system, name in names.items()}
    if only:
        # The folder can hold the other package of the tag, which stays.
        folder.mkdir(parents=True, exist_ok=True)
        for stale in (folder / SUMS, folder / "commit.txt"):
            stale.unlink(missing_ok=True)
    else:
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
    for name, source in sources.items():
        shutil.copyfile(source, folder / name)
    packages = [folder / name for name in sources]
    check_packages(packages, record)
    if record:
        print("review the diff of tools/release/*.txt, commit it and run package again")
        return
    (folder / SUMS).write_text(sha256sums(packages))
    (folder / "commit.txt").write_text(f"{commit}\n")
    print(f"wrote {folder.relative_to(ROOT)}/ from commit {commit}:")
    print((folder / SUMS).read_text(), end="")


def release_commit(tag: str) -> str:
    """Returns HEAD, after the checks that it is the commit to tag."""
    if not TAG.fullmatch(tag):
        refuse(f"tag {tag} is not v<x>.<y>.<z>-jp.<n>")
    need("git", "gh")
    if git("status", "--porcelain", "--untracked-files=no"):
        refuse("the work tree has changes")
    git("fetch", "-q", "origin")
    head = git("rev-parse", "HEAD")
    if head != git("rev-parse", "origin/master"):
        refuse("HEAD is not origin/master")
    # A clone without every tag of origin can miss the tag, so origin is asked too.
    if git("tag", "--list", tag) or git("ls-remote", "--tags", "origin", f"refs/tags/{tag}"):
        refuse(f"tag {tag} already exists")
    return head


def already_packaged(tag: str, head: str, given: dict[str, Path | None]) -> bool:
    """Says whether out/dist/<tag>/ holds the packages that package made from HEAD.

    SHA256SUMS.txt must name the packages of given and no others, and a given file must also be the
    one that package copied there.
    """
    folder = DIST / tag
    made_from = folder / "commit.txt"
    if not made_from.is_file() or made_from.read_text().strip() != head:
        return False
    sums = folder / SUMS
    if not sums.is_file() or sums.read_text().split()[1::2] != list(given):
        return False
    for name, file in given.items():
        copy = folder / name
        if file and not (file.is_file() and copy.is_file()):
            return False
        if file and not filecmp.cmp(file, copy, shallow=False):
            return False
    return True


def publish(
    tag: str,
    windows_zip: Path | None,
    linux_tar: Path | None,
    macos_zip: Path | None,
    no_macos: bool,
    only: str | None,
    dry_run: bool,
    draft: bool,
) -> None:
    head = release_commit(tag)
    if not NOTES.is_file():
        refuse(f"no {NOTES.relative_to(ROOT)}, the text of the release")
    origin = git("remote", "get-url", "origin")
    repo = re.sub(r"^(git@github\.com:|https://github\.com/)|\.git$", "", origin)
    # A draft release has no tag yet, so the tag check of release_commit does not see it.
    found = subprocess.run(
        ["gh", "release", "view", tag, "--repo", repo], capture_output=True, text=True, check=False
    )
    if found.returncode == 0:
        refuse(f"a release {tag} exists, maybe a draft: delete it on GitHub or take the next tag")
    if "not found" not in found.stderr:
        refuse(f"gh release view {tag} failed: {found.stderr.strip()}")
    folder = DIST / tag
    files = {"macos": macos_zip, "linux": linux_tar, "windows": windows_zip}
    given = {name: files[system] for system, name in package_names(tag, no_macos, only).items()}
    if already_packaged(tag, head, given):
        print(f"== the packages of out/dist/{tag}/ were made from HEAD, so nothing is built")
    else:
        package(tag, windows_zip, linux_tar, macos_zip, no_macos, only, record=False)
    packages = [folder / name for name in given]
    for file in [*packages, folder / SUMS]:
        if not file.is_file():
            refuse(f"no {file.relative_to(ROOT)}: run package {tag} again")
    if (folder / SUMS).read_text() != sha256sums(packages):
        refuse(f"{SUMS} does not match the packages: run package {tag} again")
    check_packages(packages, record=False)

    # A draft release with --target makes no tag. GitHub makes the tag at that commit when the
    # release is published, so a draft that is deleted leaves no tag behind.
    create = ["gh", "release", "create", tag, "--repo", repo, "--draft", "--target", head]
    create += ["--notes-file", str(NOTES), "--title", tag, *map(str, packages), str(folder / SUMS)]
    commands = [create]
    if not draft:
        commands.append(["gh", "release", "edit", tag, "--repo", repo, "--draft=false", "--latest"])
    print(f"== publish {tag}")
    for command in commands:
        print(("would run: " if dry_run else "$ ") + shlex.join(command))
        if not dry_run:
            run(*command)
    if dry_run:
        print("dry run: no release and no tag")
    elif draft:
        print(f"draft release {tag} of {head}: review it at https://github.com/{repo}/releases")
        print("and click Publish release there. GitHub makes the tag then.")
    else:
        print(f"published https://github.com/{repo}/releases/tag/{tag}")


def main() -> None:
    # In a CI job stdout is a pipe, so Python holds the printed lines until the end without this.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(line_buffering=True)
    if len(sys.argv) == 1:
        sys.exit(__doc__)
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check")
    check.add_argument("packages", nargs="+", type=Path)
    check.add_argument("--record", action="store_true")
    pack = commands.add_parser("package")
    pub = commands.add_parser("publish")
    for command in (pack, pub):
        command.add_argument("tag")
        command.add_argument("--windows-zip", type=Path)
        command.add_argument("--linux-tar", type=Path)
        macos = command.add_mutually_exclusive_group()
        macos.add_argument("--macos-zip", type=Path)
        macos.add_argument("--no-macos", action="store_true")
        command.add_argument("--only", choices=("linux", "windows"))
    pack.add_argument("--record", action="store_true")
    pub.add_argument("--dry-run", action="store_true")
    pub.add_argument("--draft", action="store_true")
    arguments = parser.parse_args()
    if arguments.command == "check":
        check_packages(arguments.packages, arguments.record)
        return
    given = (
        arguments.windows_zip,
        arguments.linux_tar,
        arguments.macos_zip,
        arguments.no_macos,
        arguments.only,
    )
    if arguments.command == "package":
        package(arguments.tag, *given, arguments.record)
    else:
        publish(arguments.tag, *given, arguments.dry_run, arguments.draft)


if __name__ == "__main__":
    main()
