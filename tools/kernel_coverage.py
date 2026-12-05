#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.15"
# dependencies = []
# ///
"""Cross-check the XBE's kernel imports against the exports the SDK runtime registers.

The runtime binds kernel imports by ordinal: `KERNEL_EXPORT(ord, name, args)`,
`KERNEL_FASTCALL(ord, name)` and `KERNEL_DATA(ord, name, size)`, or direct
`RegisterExport(ord, "Name", fn)` / `RegisterData(ord, "Name", size)` calls, fill a 400-slot
table (`sdk/runtime/cpu/dispatch.cpp`), and an import with no entry logs
"kernel import <n> (<name>) has no implementation" at boot and traps if called.
This reports exactly which of *this* game's imports are covered.

    uv run tools/kernel_coverage.py assets/default.xbe
    uv run tools/kernel_coverage.py assets/default.xbe --markdown docs/kernel-coverage.md
"""

import argparse
import io
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from xbe_info import Xbe, XbeError, load_ordinal_names

REGISTRATION = re.compile(
    r"\bKERNEL_(EXPORT|FASTCALL|DATA)\s*\(\s*(0x[0-9A-Fa-f]+|\d+)\s*,\s*([A-Za-z_][A-Za-z0-9_]*)"
)
# Direct calls such as `kernel::RegisterExport(8, "DbgPrint", DbgPrintEntry)`. The numeric
# ordinal and quoted name exclude the `RegisterExport(ord, #name, ...)` macro bodies.
DIRECT_REGISTRATION = re.compile(
    r"\bRegister(Export|Data)\s*\(\s*(0x[0-9A-Fa-f]+|\d+)\s*,\s*\"([^\"\\]+)\""
)


def sdk_exports(sdk_dir: str) -> dict[int, tuple[str, str]]:
    """Ordinal -> (kind, name) for every export the runtime registers."""
    root = Path(sdk_dir) / "runtime" / "kernel"
    found: dict[int, tuple[str, str]] = {}
    if not root.is_dir():
        return found
    for path in sorted(root.iterdir(), key=lambda p: p.name):
        if not path.name.endswith((".cpp", ".h")):
            continue
        with path.open(encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        for kind, ordinal, symbol in REGISTRATION.findall(text):
            if symbol in ("ord", "name"):  # the macro definitions themselves
                continue
            found[int(ordinal, 0)] = (kind.lower(), symbol)
        for kind, ordinal, symbol in DIRECT_REGISTRATION.findall(text):
            found.setdefault(int(ordinal, 0), (kind.lower(), symbol))
    return found


def main(argv: list[str] | None = None) -> int:
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="kernel import coverage for an XBE")
    parser.add_argument("xbe")
    parser.add_argument("--sdk", default="sdk")
    parser.add_argument("--markdown", help="write the report to this path as well")
    args = parser.parse_args(argv)

    try:
        xbe = Xbe(args.xbe)
    except (XbeError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    names = load_ordinal_names(args.sdk)
    exports = sdk_exports(args.sdk)
    if not exports:
        print(
            f"error: no kernel export registrations found under {args.sdk}/runtime/kernel",
            file=sys.stderr,
        )
        return 1

    rows = []
    for imp in sorted(xbe.imports, key=lambda i: i["ordinal"]):
        ordinal = imp["ordinal"]
        kind, symbol = exports.get(ordinal, ("", ""))
        rows.append((ordinal, names.get(ordinal, "?"), kind or "MISSING", symbol))

    covered = [r for r in rows if r[2] != "MISSING"]
    missing = [r for r in rows if r[2] == "MISSING"]

    print(f"{Path(args.xbe).name}: {len(rows)} kernel imports")
    print(f"  implemented by the SDK runtime: {len(covered)}")
    print(f"  not implemented (traps if called): {len(missing)}")
    for ordinal, name, _, _ in missing:
        print(f"    {ordinal:>4}  {name}")
    print(f"  SDK registers {len(exports)} exports in total")

    if args.markdown:
        lines = [
            "# Kernel import coverage",
            "",
            (
                f"`{Path(args.xbe).name}` imports {len(rows)} xboxkrnl ordinals. "
                f"The SDK runtime registers {len(exports)} exports; "
                f"{len(covered)} of this game's imports are covered, {len(missing)} are not."
            ),
            "",
            (
                "An uncovered import logs "
                "`boot: kernel import <n> (<name>) has no implementation` at boot"
            ),
            "and traps the first time the game calls it.",
            "",
            "| Ordinal | Export | SDK |",
            "| --- | --- | --- |",
        ]
        for ordinal, name, kind, symbol in rows:
            cell = "not implemented" if kind == "MISSING" else f"`{kind}` {symbol}"
            lines.append(f"| {ordinal} | `{name}` | {cell} |")
        lines.append("")
        Path(args.markdown).resolve().parent.mkdir(parents=True, exist_ok=True)
        with Path(args.markdown).open("w", encoding="utf-8", newline="\n") as fh:
            fh.write("\n".join(lines))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
