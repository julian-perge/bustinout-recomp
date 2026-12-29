#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.15"
# dependencies = []
# ///
import argparse
import json
import re
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "tools/release/recomplauncher-linux.json"
REPO = json.loads(MANIFEST.read_text(encoding="utf-8"))["repo"]
REPO_FILES = f"https://github.com/{REPO}/blob/master/"
FENCE = re.compile(r"^\s*(```|~~~)")
HEADING = re.compile(r"^#{1,6}\s+(.*?)\s*$")
LINK = re.compile(r"\[[^\]]*\]\(([^()\s]+)\)")
INLINE_CODE = re.compile(r"`[^`]*`")
LINK_TEXT = re.compile(r"\[([^\]]*)\]\([^)]*\)")
GONE = (404, 410)
HOOKS = ROOT / "src/game/hooks.cpp"
DEVIATIONS = ROOT / "docs/deviations.md"
REPLACED = re.compile(r"^(?:X86_FUNC|HLE_STDCALL)\((?!__imp__)(\w+)", re.MULTILINE)


def prose_lines(path: Path) -> list[str]:
    lines: list[str] = []
    fenced = False
    for line in path.read_text(encoding="utf-8").splitlines():
        if FENCE.match(line):
            fenced = not fenced
            lines.append("")
        else:
            lines.append("" if fenced else line)
    return lines


def slug(heading: str) -> str:
    text = LINK_TEXT.sub(r"\1", heading).lower()
    return "".join(c for c in text if c.isalnum() or c in " -_").replace(" ", "-")


def anchors(path: Path) -> set[str]:
    found: set[str] = set()
    for line in prose_lines(path):
        match = HEADING.match(line)
        if not match:
            continue
        base = slug(match.group(1))
        name, n = base, 0
        while name in found:
            n += 1
            name = f"{base}-{n}"
        found.add(name)
    return found


def links(path: Path) -> list[tuple[int, str]]:
    return [
        (number, target)
        for number, line in enumerate(prose_lines(path), 1)
        for target in LINK.findall(INLINE_CODE.sub("", line))
    ]


def link_fault(source: Path, target: str) -> str | None:
    file_part, _, anchor = target.partition("#")
    if file_part.startswith(REPO_FILES):
        file_part = file_part.removeprefix(REPO_FILES)
        dest = ROOT / file_part
    elif target.startswith(("http://", "https://", "mailto:")):
        return None
    elif source == ROOT / "README.md":
        return f"relative link in the packaged README: {target}"
    else:
        dest = (source.parent / file_part).resolve() if file_part else source
    if not dest.exists():
        return f"{file_part} does not exist"
    if anchor and dest.suffix == ".md" and anchor not in anchors(dest):
        return f"{dest.relative_to(ROOT).as_posix()} has no heading #{anchor}"
    return None


def unlisted_hooks() -> list[str]:
    listed = DEVIATIONS.read_text(encoding="utf-8")
    replaced = REPLACED.findall(HOOKS.read_text(encoding="utf-8"))
    return [name for name in dict.fromkeys(replaced) if name not in listed]


def url_status(url: str) -> int | str:
    request = urllib.request.Request(url, method="GET", headers={"User-Agent": "link-check"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return int(response.status)
    except urllib.error.HTTPError as exc:
        return exc.code
    except (urllib.error.URLError, TimeoutError) as exc:
        return str(exc)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="check the links of README.md, docs/ and tools/, that README.md is ASCII, "
        "and that docs/deviations.md names each function that src/game/hooks.cpp replaces"
    )
    parser.add_argument(
        "--external", action="store_true", help="also fetch each http link (needs the network)"
    )
    args = parser.parse_args()

    files = [
        ROOT / "README.md",
        *sorted(ROOT.glob("docs/**/*.md")),
        *sorted(ROOT.glob("tools/**/*.md")),
    ]
    faults: list[str] = []
    urls: dict[str, str] = {}
    count = 0
    for path in files:
        shown = path.relative_to(ROOT).as_posix()
        for number, target in links(path):
            count += 1
            if target.startswith(("http://", "https://")):
                urls.setdefault(target.partition("#")[0], f"{shown}:{number}")
            fault = link_fault(path, target)
            if fault:
                faults.append(f"{shown}:{number}: {fault}")

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for number, line in enumerate(readme.splitlines(), 1):
        if not line.isascii():
            faults.append(f"README.md:{number}: a character outside ASCII")

    hooks, listing = (path.relative_to(ROOT).as_posix() for path in (HOOKS, DEVIATIONS))
    faults += [
        f"{hooks}: {name} is replaced, and {listing} does not name it: add its row"
        for name in unlisted_hooks()
    ]

    if args.external:
        for url, where in urls.items():
            status = url_status(url)
            if status in GONE or isinstance(status, str):
                faults.append(f"{where}: {url} gives {status}")
            elif status != 200:
                print(f"NOTE: {where}: {url} gives {status}")

    for fault in faults:
        print(f"FAIL: {fault}")
    if faults:
        return 1
    external = f", {len(urls)} of them fetched" if args.external else ""
    print(f"PASS: {count} links in {len(files)} files{external}, and README.md is ASCII")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
