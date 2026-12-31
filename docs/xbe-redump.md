# The redump XBE against the pinned XBE

Date: 2026-12-01. Updated 2026-12-02 with the result of the first macOS run ("Effect of the changed byte") and with the Ghidra check of the disassembly facts (`xbe-ghidra-verify.md`).

## Result

The pinned `default.xbe` is the retail `default.xbe` with one byte changed.
The owner's `default.xbe` is the unmodified retail file.

| Image | SHA-1 | Status |
| --- | --- | --- |
| Owner's XBE, from the redump ISO | `cd46fd3bf40471823076ca795fec9b1feda4f984` | Retail. Microsoft's signature verifies and all 13 section digests match. |
| Pinned XBE, from upstream's `.xiso.iso` | `6feea04a12fb134253abe2b5662da634d0048232` | The retail file with file byte `0xF19F5` changed from `0x7D` to `0xEB`. |

The changed byte is at virtual address `0x1019F5` in `.text`.
It turns `jge 0x1019FC` into `jmp 0x1019FC`.
All other 3,211,263 bytes are equal.
No address in `config/game.toml`, `config/found-*.toml`, `src/` or `docs/` points into the changed instruction.
Every address in `config/game.toml` holds for the owner's XBE.

Both files have 3,211,264 bytes, the same header values and the same 13 sections (`recomp xbe info`, tables in `docs/xbe-analysis.md`).

## What is proven, what is a guess, what is unknown

Proven:

- The ISO holds the owner's XBE. A new extraction gives the same SHA-1 (check 1).
- The owner's XBE is what Microsoft signed. The header signature verifies with the Microsoft retail public key. The signed header holds the 13 section digests, and all 13 match. The 26,822 file bytes outside the header and the sections are all zero (check 2).
- The pinned XBE differs from the owner's XBE in one byte. The owner's XBE with file byte `0xF19F5` set to `0xEB` has SHA-1 `6feea04a12fb134253abe2b5662da634d0048232` (check 3). An equal SHA-1 means an equal file.
- The pinned XBE is a modified image. Its `.text` digest does not match the signed header (check 3).
- The recompiler reproduces upstream's numbers from the patched copy: 27,492 functions and 894,565 instructions. From the owner's XBE it gives 27,491 functions and 894,559 instructions (check 6).
- `xbe_symbols` writes the same `game.toml` from both images (check 4).

Guess, with evidence:

- Upstream made its `.xiso.iso` with extract-xiso, or with a tool that applies the same patch. Evidence: extract-xiso patches every `.xbe` when it creates or rewrites an image. It finds the bytes `e8 ca fd ff ff 85 c0 7d` and changes the last byte to `0xEB` (`XISO_MEDIA_ENABLE` in `extract-xiso.c`). That is the exact change found here. The pattern occurs one time in this XBE. Upstream's image has partition base 0 and 2,104,754,176 bytes, which fits a rewritten image. We do not have upstream's image, so the tool is not proven.

Unknown:

- Whether the other 59 files of upstream's image equal the files of the redump ISO. The file count (60), the total file bytes (2,104,138,128) and the volume filetime (`0x01C3AE716A7FE550`) are equal (`docs/iso-extract.md`, check 1). Upstream recorded no hashes for these files.
- Whether a real Xbox DVD drive's answer can be reproduced for the media check. The check needs a block of disc control data with a Microsoft signature, and a redump ISO does not hold it. See "Effect of the changed byte".

## Effect of the changed byte

Ghidra confirmed this disassembly of the owner's XBE (evidence: `xbe-ghidra-verify.md`). The Ghidra project does not hold the pinned image. The statements about the pinned image rest on the changed byte and on the recompiler listing of the patched copy (check 6).

```text
001019EE  call 0x1017bd
001019F3  test eax, eax
001019F5  jge 0x1019fc        ; pinned image: jmp 0x1019fc
001019F7  push edi
001019F8  push edi
001019F9  push edi
001019FA  jmp 0x101a1d        ; 0x101a1d: call 0x1016a1
001019FC  test byte ptr [0x10124], 8
```

- The code is in the function at `0x101997`. Ghidra names it `_XapiInitProcess@0`, with the body `0x101997..0x101B13`. It is library startup code: its one caller is at `0x100E33`, near the entry point `0x100EA2` (`_mainCRTStartup`).
- The callee `0x1017BD` (Ghidra: `_XapiVerifyMedia@0`) reads the certificate pointer at `0x10118` and the allowed-media field at certificate offset `0x9C`. It calls kernel imports through the thunks `0x2E1C84` (ordinal 202, `NtOpenFile`) and `0x2E1C68` (ordinal 187, `NtClose`). This is the media check that the extract-xiso patch name refers to.
- In the retail image a negative result of `0x1017BD` goes to `0x101A1D`, which calls `0x1016A1` (Ghidra: `_XapiBootToDash@12`). That function compares the title id at certificate offset 8 with `0xFFFE0000`. Only for that value it calls the thunk `0x2E1C98` (ordinal 49, `HalReturnToFirmware`) at `0x1016FF`. The owner's XBE holds the title id `0x45410043`. So it takes the other branch: it calls `0x102564` (`_XLaunchNewImageA@8`) at `0x1016F3` with a null path, and returns.
- In the pinned image the jump is unconditional. The result of the media check has no effect, and `0x1019F7` is not reachable from `0x1019F5`. This is not checkable in Ghidra. The evidence is the recompiler listing of the patched copy: it has `jmp 0x001019FC` at `0x1019F5` and emits `0x1019F7` as a function of its own. In the retail image Ghidra records no reference to `0x1019F7`.

Consequence for the port: upstream never ran the failure path, because its image cannot take it. A build from the owner's XBE takes the path when the host runtime makes `0x1017BD` return a negative value.

Result on macOS (2026-12-02). Without the hook described below, the build from the owner's XBE takes the failure path. Evidence: `media-check-without-hook.txt`, a 15 s run of a build with the hook switched off:

- The log shows five `NtDeviceIoControlFile: code 0004D014` lines (the SCSI pass-through to the DVD drive), then `xapi: launch of  refused, it is not recompiled` (the dashboard launch of `0x1016A1`).
- The startup function then returns early. It never mounts the utility drive: the log has no `files: link \??\Z:` line. The game asks for `Z:\FLASHES.ARC` in a loop (604,552 `no mapping` warnings in the 15 s) and presents 2 frames in that time. The window stayed black.

The check has two parts. Ghidra confirmed them in `_XapiVerifyMedia@0` and `_XapiVerifyXControlData@4` (evidence: `xbe-ghidra-verify.md`):

- A MODE SENSE(10) for page `0x3E` (the Xbox authentication page) at `0x1018A6`. The check wants byte 11 of the answer equal to 1 and bytes 10 and 12 not zero. It tries at most 5 times.
- Because bit 0 of the certificate field at offset `0x1D8` is set (the value is 3), a second command `0xAD` at `0x10194F` reads `0x664` bytes of disc control data. `sub_00101706` compares a timestamp in it with the certificate and hashes `0x4CB` bytes of it with SHA-1. It compares the digest with 20 bytes of the data. Then it verifies a signature over the digest with the kernel's public key (`XcVerifyPKCS1Signature` with `XePublicKeyData`, called at `0x1017A2`).

The host has no DVD drive, and nothing in a redump ISO can pass the signature test. So the port answers the whole check: `src/game/hooks.cpp` replaces `sub_001017BD` with a function that returns 0. The XBE on disk is not changed. With the hook, the log has the `Z:` link line, the game opens `Z:\flashes.arc`, and `tools/check_macos.sh household` reaches a loaded household.

The recompiler output differs for the same reason (evidence: check 6). In the pinned image the 4 instructions at `0x1019F7` follow an unconditional jump, so the recompiler emits them as one more function, `sub_001019F7`. The instruction count differs by 6 (894,565 against 894,559). The generated files of the two runs explain the 6 (evidence: `xbe-ghidra-verify.md`, "The 6 instructions"). Only two functions differ. `sub_00101997` has 133 instructions from the owner's XBE and 129 from the patched copy: the 4 instructions at `0x1019F7` are gone from it. `sub_001019F7` has 10 instructions: these 4, and the 6 instructions at `0x101A1D..0x101A26` that its `jmp 0x101A1D` leads to. The recompiler emits these 6 a second time, because they stay in `sub_00101997` too. 129 + 10 - 133 = 6.

## Checks

Paths: `<iso>` is `Sims, The - Bustin' Out (USA).iso` in the reference clone. `<macos-port>` is the main session's worktree with the host tools and `sdk/`. `<scratch>` is a folder outside the repo.

### 1. Extraction from the ISO: proven

```
shasum <iso>
uv run tools/xiso_extract.py info <iso>
uv run tools/xiso_extract.py extract <iso> <scratch>/extract --only default.xbe --force
shasum <scratch>/extract/default.xbe assets/default.xbe
```

- ISO: 7,825,162,240 bytes, SHA-1 `214d7c260a62c608c55982b9186d924caeb57811`.
- The tool finds the game partition at base `0x18300000`. Root sector 1229249, 60 files, 2,104,138,128 file bytes, volume filetime `0x01C3AE716A7FE550`.
- The extracted `default.xbe` has 3,211,264 bytes and SHA-1 `cd46fd3bf40471823076ca795fec9b1feda4f984`. `cmp` with `assets/default.xbe` finds no difference.

Evidence: `xbe-iso-extract.txt`.

### 2. Section digests and header signature: proven

```
blood run recomp.main -- xbe verify assets/default.xbe
```

The first run used `tools/xbe_verify.py`, whose port `recomp xbe verify` prints the same text. The method and the public key come from XboxDev/xbedump (`xboxlib.c`).

- Digest rule: SHA-1 over the 32-bit little-endian length, then the data. The plain SHA-1 of the raw bytes does not match.
- Sections: the digest in each of the 13 section headers equals the digest of the section's raw bytes.
- Signature: the 256 bytes at file offset 4, raised to 65537 modulo the Microsoft retail key, give a block that holds the digest of file bytes `0x104..0x1000` (`2b824f1cb7f74f966f7c3eabc773d343f0746bc0`) and valid padding. The signature verifies.
- The signed range holds the certificate and all section headers with their digests. So the signature covers the section contents.
- 13 ranges of padding between sections are outside the header and all sections, 26,822 bytes in total. All these bytes are zero.

The tool exits with 0 for the owner's XBE.

Evidence: `xbe-sections.txt`, `xbe-signature.txt`.

### 3. The difference between the two images: proven

```
python3 -I <scratch>/media_patch_test.py assets/default.xbe <scratch>/default-media-patched.xbe
blood run recomp.main -- xbe verify <scratch>/default-media-patched.xbe
```

The script finds each occurrence of `e8 ca fd ff ff 85 c0 7d` and sets the last byte to `0xEB`. This is the extract-xiso patch.

- 1 occurrence, at file offset `0xF19EE`. The changed byte is at file offset `0xF19F5`.
- SHA-1 before: `cd46fd3bf40471823076ca795fec9b1feda4f984`. SHA-1 after: `6feea04a12fb134253abe2b5662da634d0048232`, the pinned value.
- For the patched copy, `recomp xbe verify` reports a mismatch for `.text` and exits with 1. The header signature stays valid, because the header is unchanged.

Evidence: `xbe-media-patch.txt`, `xbe-signature.txt`.

### 4. config/game.toml against the owner's XBE: proven

```
<macos-port>/out/build/macos-release/xbe_symbols assets/default.xbe <macos-port>/sdk/xdk --out <scratch>/game-fresh.toml
diff <scratch>/game-fresh.toml config/game.toml
```

- The scan prints "found 194 of 242 functions, 10 of 12 data".
- The diff has 4 lines. The committed file has 2 more `[functions]` entries (`0x2283CD`, `0x66980`) and the 2 values `DSound_StreamVtable = 0x2F9038` and `DSound_StreamVtable2 = 0x2F9028`, where the scan writes 0. Upstream added these 4 lines by hand.
- The same scan of the patched copy writes a byte-identical file. So the scan result does not depend on the changed byte.
- `config/game.toml` holds 210 distinct hex values. None is in `0x101997..0x101B13`, the function with the changed byte (the body that Ghidra shows; `0x101A26` is only its first `ret`).

The 4 hand-added lines, checked in the owner's XBE. Ghidra confirmed every fact of the table except the decode at `0x2283CD` (evidence: `xbe-ghidra-verify.md`):

| Value | Fact in the owner's XBE | Result |
| --- | --- | --- |
| `0x66980` | `cc cc cc cc` at `0x6697C`. Body starts with `sub esp, 0xc` and ends with `ret` at `0x66E86`, then `cc`. `mov [edi+0x60], 0x66980` at `0x696A1` is the only place that holds the address. `call eax` at `0x13F8A5`, then `add esp, 0x10`. These are the facts of `docs/playtest.md` D1. | holds |
| `0x2283CD` | Decodes as a function start: `cmp dword ptr [esp+4], 0`, then indirect calls through `[0x30D5C4]` and `[0x30D5C8]`. Preliminary (not confirmed in Ghidra): the Ghidra listing holds no instruction and no function at `0x2283CD`, and a read-only session cannot disassemble there. Ghidra confirmed the bytes (`83 7c 24 04 00 74 0d a1 c4 d5 30 00 ...`). The address is stored at one place, `0x222576` (confirmed in Ghidra by a byte search). | holds; the decode rests on capstone only |
| `DSound_StreamVtable = 0x2F9038` | The table holds `0x28CDBC`, `0x28CE03`, `0x28CE51`, `0x28CF50`, `0x28CFA1`, `0x28CEB8`, `0x28CF05`. These are slots 0 to 6 of `config/found-dsound.toml`. `mov [esi], 0x2F9038` at `0x2904A6` and at `0x28CD8A`. | holds |
| `DSound_StreamVtable2 = 0x2F9028` | Slot 0 is `0x231947`, which is `sub ecx, 4` and a jump. `mov [edi], 0x2F9028` at `0x28CD90` and at `0x29049F`. These are the facts of `config/found-data.toml`. | holds |

Both hand-added functions are in `<macos-port>/generated/game/x86_func_mapping.cpp`: `{0x66980u, sub_00066980}` and `{0x2283CDu, sub_002283CD}`.

Evidence: `xbe-symbols-fresh.txt`, `xbe-game-toml.diff`, `xbe-hand-entries.txt`.

### 5. Byte and instruction claims in upstream source, config and docs: 126 of 127 hold

A script read 127 claims from `src/common/game_info.cpp`, `src/game/hooks.cpp`, `src/game/cheats.cpp`, `config/found-data.toml`, `config/found-dsound.toml`, `docs/playtest.md` and `config/game.toml`. For each claim it decoded the instruction or read the value at the cited address in the owner's XBE. Ghidra gave the same result for 125 of the 127 claims: 124 that hold and the 1 that fails (evidence: `xbe-ghidra-verify.md`, `xbe-ghidra-claims-raw.txt`). The 2 other claims are `mov dword ptr [0x2644a4], eax` at `0x247449` and `cmp dword ptr [esp+4], 0` at `0x2283CD`. Ghidra confirmed their bytes, but its listing holds no instruction at these addresses. So these 2 decodes stay preliminary (capstone only).

- 126 claims hold. Examples: `dword_2E88D4 = 0x3ACCCCCD`, read at `0xCAEEA`. `dword_2E88D8 = 0x3B124925`, read at `0xCAF02`. The mode set at `0x1294AE` and `0x12953E` writes 640 and 480. `sub_00123430` calls `sub_001232F0` at `0x1234A7`.
- 1 claim fails: line 71 of upstream's `src/game/hooks.cpp` (line 87 after the media-check hook was added) says "push edx at 0x123453". The owner's XBE has `lea edx, [esi+0x10]` at `0x123453` and `push edx` at `0x123456`. The pinned image has the same bytes at this place (check 3). So the comment gives the address of the wrong instruction. It is not a difference between the images.

Check 3 makes this sample redundant as proof: the two images are equal at every cited address. The sample stays as an independent check of the address mapping.

Evidence: `xbe-doc-claims.txt`, `xbe-ghidra-verify.md`, `xbe-ghidra-claims-raw.txt`.

### 6. Function count: explained

```
xbe_recomp config/game.toml --xdk <macos-port>/sdk/xdk     (in a scratch folder, once per image)
```

| Input | Functions | Instructions |
| --- | --- | --- |
| Upstream's stated numbers (`README.md`, `docs/status.md`) | 27,492 | 894,565 |
| Patched copy, SHA-1 `6feea04a...` | 27,492 | 894,565 |
| Owner's XBE, SHA-1 `cd46fd3b...` | 27,491 | 894,559 |
| `<macos-port>/generated/game` | 27,491 | 894,559 |

- The function mappings of the two runs differ in one line: `{0x1019F7u, sub_001019F7}` exists only for the patched copy.
- The mapping from the owner's XBE is byte-identical to `<macos-port>/generated/game/x86_func_mapping.cpp`.

Evidence: `xbe-recomp-count.txt`.

## What this means for the repo

- Places that state the pinned SHA-1: `README.md`, `.recomp.json`, `docs/status.md`, `docs/iso-extract.md`, `docs/xbe-analysis.md`, `docs/boot-crash.md`. They describe the patched image. For the owner's XBE the value is `cd46fd3bf40471823076ca795fec9b1feda4f984`, and the function count is 27,491.
- Update 2026-12-05: `README.md` no longer states a hash. `docs/building.md` lists both images.
- The build has no fixed hash. `sdk/cmake/XbeRecomp.cmake` hashes `assets/default.xbe` at configure time and compiles the value into the executable as `kImageSha1`. A build from the owner's XBE expects the owner's XBE.
- A user who makes an image with extract-xiso gets the pinned hash, unless the user gives `-m`. A user who extracts from a redump ISO with `tools/xiso_extract.py` gets the retail hash. Both are the same game release.
- Update 2026-12-25: `kGame.releases` in `src/common/game_info.cpp` lists the pinned hash, so a build from the owner's XBE also accepts the pinned XBE. `recomp facts --check` checks both hashes.

## Evidence files

Folder: `~/tmp/2026-12-01-goal-bustinout-macos/evidence/`. The files are not in the repo.

| File | Content |
| --- | --- |
| `xbe-iso-extract.txt` | ISO size and SHA-1, `xiso_extract.py info`, extraction, comparison |
| `xbe-sections.txt` | Full output of `recomp xbe verify` for the owner's XBE |
| `xbe-signature.txt` | Signature method, and the result for the owner's XBE and for the patched copy |
| `xbe-media-patch.txt` | The patch test with both SHA-1 values, and the code at `0x1019EE` |
| `xbe-symbols-fresh.txt` | `xbe_symbols` output for both images |
| `xbe-game-toml.diff` | Fresh scan against the committed `config/game.toml` |
| `xbe-hand-entries.txt` | The 4 hand-added values in the owner's XBE |
| `xbe-doc-claims.txt` | The 127 claims with pass or fail |
| `xbe-recomp-count.txt` | Recompiler counts for both images and the mapping diff |
| `media-check-without-hook.txt` | Log lines of a macOS run with the media-check hook switched off |
| `household.log`, `household.png` | A macOS run with the hook, from `tools/check_macos.sh household` |
| `xbe-ghidra-verify.md` | The Ghidra check of 2026-12-02: one row per claim with the verdict, the raw Ghidra output for the media check and the 4 hand-added lines, and the count of the 6 instructions |
| `xbe-ghidra-claims-raw.txt` | The raw Ghidra output for each of the 127 claims |

## Not verified

- The Ghidra project holds only the owner's XBE. So Ghidra confirmed no disassembly statement about the pinned image. Those statements rest on the changed byte and on the recompiler listing of the patched copy.
- Ghidra confirmed the bytes at `0x2283CD` and `0x247449`, but its listing holds no instruction there. The decoded instructions at these 2 addresses rest on capstone only.
- The hash, digest and signature results do not depend on a disassembly.
- Upstream's `.xiso.iso` (SHA-1 `5f5b2a668e4ab766779abf5d3961fcae095ab54b`) was not rebuilt from the redump ISO.
- The media check was not answered the way a console answers it. The port skips it with a hook (see "Effect of the changed byte").
- The game was run on macOS only. A Linux build from the owner's XBE was not run; the hook is in shared code, so it applies there as well.
