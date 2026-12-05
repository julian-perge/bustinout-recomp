#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.15"
# dependencies = []
# ///
"""Check an XBE against its own header: the SHA-1 digest of every section and
the RSA-2048 signature of the header. Stdlib only.

    uv run tools/xbe_verify.py assets/default.xbe

The method and the public key come from XboxDev/xbedump (xboxlib.c: shax,
VerifySignaturex, Verifyhash, xboxPublicKeyData). Exit code 0 means that every
section digest matches and the signature verifies with the Microsoft retail key.
"""  # noqa: D205

import argparse
import hashlib
import io
import struct
import sys
from pathlib import Path
from typing import TypedDict

sys.path.insert(0, str(Path(__file__).resolve().parent))
from xbe_info import Xbe, XbeError

# The modulus of the Microsoft retail public key, in the byte order of the key
# blob (least significant byte first). The public exponent is 65537.
RETAIL_MODULUS_LE = bytes.fromhex(
    "d3d74ee5663dd7e6c2d4a3a1f21736d42e52f6d20210f5649c347bffef7fc2ee"
    "bd058bde79b4778e5b8c1499e3aec6737273b5fb015b58466dfc8ad695daed1b"
    "2e2fa229e13ff1b95b64512ea2c0f7bab33e8a75ff06925c07267579105d47be"
    "d16a52900bae6a0b3344935ef99dfb15d9a41ccf6fe47194be1300a852ca07bd"
    "279801a19e4fa3ed9fa0aa73c471f3e94e72429cf039cebe0376fa2b89149a81"
    "16c1808c3e6baa05ec675acfa570bd600ce8379debf452ea4e609fe469cf52db"
    "68f511cb578f9da1380a0c471bb46c5a536e2698f188ae7c96bcf6bfb0479a8d"
    "e4b3e2988561b1ca5ff798512d8381760c88bad4c2d53c14c772da7ebd1b4ba4"
)
RETAIL_EXPONENT = 65537

# The decrypted block holds the digest in reverse byte order, then an optional
# SHA-1 DigestInfo in reverse byte order, then a zero byte, 0xFF bytes, 0x01 and
# a zero byte. xbedump accepts these two DigestInfo encodings or none.
DIGEST_INFO_REVERSED = (
    bytes.fromhex("140400051a02030e2b050609302130"),
    bytes.fromhex("14041a02030e2b050607301f30"),
    b"",
)


class SectionCheck(TypedDict):
    name: str
    raw_addr: int
    raw_size: int
    header: str
    with_length: str
    plain: str
    complete: bool


class SignatureCheck(TypedDict):
    signed_range: tuple[int, int]
    digest: str
    decrypted_digest: str
    decrypted_block: str
    digest_ok: bool
    padding_ok: bool
    ok: bool


def xbe_sha1(data: bytes) -> bytes:
    """The XBE digest rule: SHA-1 over the 32-bit length, then the data."""
    return hashlib.sha1(struct.pack("<I", len(data)) + data).digest()


def check_sections(xbe: Xbe) -> list[SectionCheck]:
    rows: list[SectionCheck] = []
    for sec in xbe.sections:
        raw = xbe.data[sec["raw_addr"] : sec["raw_addr"] + sec["raw_size"]]
        rows.append(
            {
                "name": sec["name"],
                "raw_addr": sec["raw_addr"],
                "raw_size": sec["raw_size"],
                "header": sec["digest_sha1"],
                "with_length": xbe_sha1(raw).hex(),
                "plain": hashlib.sha1(raw).hexdigest(),
                "complete": len(raw) == sec["raw_size"],
            }
        )
    return rows


def check_signature(xbe: Xbe) -> SignatureCheck:
    signed = xbe.data[0x104 : xbe.size_of_headers]
    digest = xbe_sha1(signed)
    modulus = int.from_bytes(RETAIL_MODULUS_LE, "little")
    signature = int.from_bytes(xbe.data[4:0x104], "little")
    block = pow(signature, RETAIL_EXPONENT, modulus).to_bytes(256, "little")
    digest_ok = block[:20] == digest[::-1]
    pad_start = next(20 + len(i) for i in DIGEST_INFO_REVERSED if block[20 : 20 + len(i)] == i)
    padding_ok = (
        block[pad_start] == 0
        and all(b == 0xFF for b in block[pad_start + 1 : 254])
        and block[254] == 1
        and block[255] == 0
    )
    return {
        "signed_range": (0x104, xbe.size_of_headers),
        "digest": digest.hex(),
        "decrypted_digest": block[:20][::-1].hex(),
        "decrypted_block": block.hex(),
        "digest_ok": digest_ok,
        "padding_ok": padding_ok,
        "ok": digest_ok and padding_ok,
    }


def uncovered_ranges(xbe: Xbe) -> list[tuple[int, int, int]]:
    """File ranges that neither the signature nor a section digest covers.

    Each row is (start, end, count of non-zero bytes).
    """
    covered = [(0, xbe.size_of_headers)]
    covered += [
        (s["raw_addr"], s["raw_addr"] + s["raw_size"]) for s in xbe.sections if s["raw_size"]
    ]
    covered.sort()
    gaps = []
    pos = 0
    for start, end in covered:
        if start > pos:
            gaps.append((pos, start))
        pos = max(pos, end)
    if pos < len(xbe.data):
        gaps.append((pos, len(xbe.data)))
    return [(a, b, sum(1 for byte in xbe.data[a:b] if byte)) for a, b in gaps]


def main(argv: list[str] | None = None) -> int:
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        description="check the section digests and the header signature of an XBE"
    )
    parser.add_argument("xbe")
    args = parser.parse_args(argv)
    try:
        xbe = Xbe(args.xbe)
    except (XbeError, OSError, struct.error) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"file      {args.xbe}")
    print(f"size      {len(xbe.data)} bytes")
    print(f"sha1      {xbe.sha1}")
    print()
    print("section digests (rule: SHA-1 of the 32-bit raw size, then the raw bytes)")
    print(
        f"  {'name':<10} {'raw':>10} {'rawsize':>9}  {'digest in the section header':<40}  result"
    )
    all_ok = True
    for row in check_sections(xbe):
        if row["with_length"] == row["header"] and row["complete"]:
            result = "match"
        elif row["plain"] == row["header"]:
            result = "MISMATCH (matches the plain SHA-1 only)"
        else:
            result = f"MISMATCH (computed {row['with_length']})"
        all_ok &= result == "match"
        print(
            f"  {row['name']:<10} 0x{row['raw_addr']:08X} {row['raw_size']:>9}  "
            f"{row['header']}  {result}"
        )
    print()
    sig = check_signature(xbe)
    start, end = sig["signed_range"]
    print(f"header signature (RSA-2048, file bytes 0x4..0x104, over 0x{start:X}..0x{end:X})")
    print(f"  computed digest   {sig['digest']}")
    print(f"  decrypted digest  {sig['decrypted_digest']}")
    print(f"  padding           {'valid' if sig['padding_ok'] else 'INVALID'}")
    print(f"  decrypted block   {sig['decrypted_block'][:80]}...{sig['decrypted_block'][-8:]}")
    print(
        "  result            "
        f"{'VERIFIED with the Microsoft retail key' if sig['ok'] else 'NOT VERIFIED'}"
    )
    print()
    print("file ranges outside the headers and every section (not covered by any digest)")
    for a, b, nonzero in uncovered_ranges(xbe):
        print(f"  0x{a:08X}..0x{b:08X}  {b - a:>7} bytes, {nonzero} non-zero")
    print()
    ok = all_ok and sig["ok"]
    print(f"verdict   {'sections and header are what Microsoft signed' if ok else 'FAILED'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
