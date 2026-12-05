# Gap analysis

> **History.** This file is research from 2026-10-19, when the port ran on the abilliontokens/XboxXBERecomp SDK
> (branch `bustinout-port`). Since 2026-12-02 the port uses julian-perge/XboxXBERecomp. The paths, commits,
> switches and numbers below are from the old base and can be wrong for the current one.
> [sdk.md](sdk.md) has the differences.

Recorded 2026-10-19. Everything below is counted or read from files in this repository; nothing
here is claimed to have been exercised in play. Companion to `docs/status.md`.

## 1. The remaining `[symbols]` names at `0`

`config/game.toml` today: **242 `[symbols]` names, 194 at a non-zero address, 48 at `0`, and
12 of 12 `[data]` symbols named** (recounted from the file). A name at `0` becomes a trapping
stub: the host traps only if guest code calls it. Grouped by why:

### a) Section absent from this XBE - 41 names (0 is correct, not a gap)

This XBE's sections are `.text, D3D, XGRPH, DSOUND, XMV, XPP, .rdata, .data, DOLBY, $$XTINFO,
$$XTIMAGE, $$XSIMAGE, .XTLID` (`docs/xbe-analysis.md`). There is no BINK, XNET or XONLINE section,
and their `.XTLID` ids (`0x30001` - `0x4003B`) are not among the 479 ids this XBE exports, so no
guest code calls them.

- **Bink (4)** - video is XMV here, as the `XMV` section and the 32 `.xmv` files on the disc
  show: `BinkDoFrame`, `BinkGetSummary`, `BinkNextFrame`, `BinkWait`.
- **Sockets / WSA / XNet / XOnline (37)**: `accept`, `bind`, `closesocket`, `connect`,
  `getsockname`, `getsockopt`, `ioctlsocket`, `listen`, `recv`, `recvfrom`, `select`, `send`,
  `sendto`, `setsockopt`, `shutdown`, `socket`, `WSACancelOverlappedIO`, `WSAGetLastError`,
  `WSAGetOverlappedResult`, `WSARecv`, `WSARecvFrom`, `WSASend`, `WSASendTo`, `WSAStartup`,
  `XNetCreateKey`, `XNetDnsLookup`, `XNetDnsRelease`, `XNetGetEthernetLinkStatus`,
  `XNetGetTitleXnAddr`, `XNetInAddrToXnAddr`, `XNetRandom`, `XNetRegisterKey`, `XNetStartup`,
  `XNetUnregisterKey`, `XNetXnAddrToInAddr`, `XOnlineCleanup`, `XOnlineStartup`.

### b) Genuinely unmatched - 7 names

`crt_atan`, `crt_cos`, `crt_log`, `crt_log10`, `crt_sin`, `crt_sqrt`, `crt_tan`. Unlike group
(a), the CRT **is** linked: LIBCMT code sits in `.text`, and its neighbours were found - 
`crt_pow` at `0x220A24`, `crt_acos` at `0x21EAF1`, `crt_asin` at `0x220879` (with `_CIacos` /
`_CIasin`). These seven carry constant sets too small for the constant matcher (mostly float
masks), so they remain unnamed; the in-image copies serve guest callers, and naming them matters
only if host code ever needs to call them by name (the SDK computes the `crt_*` math on the host
to avoid the Xbox x87 result mismatch). Lead: they sit in the same link cluster in link order
(`docs/xbe-analysis.md`).

No name at `0` is in a third state: every one of the 48 is accounted for by (a) or (b). The D3D
section's remaining unnamed entries are a different census - 655 unnamed IDA entries of 760 in
`0x243D00` - `0x259763`, most of them library internals with no XDK API name - enumerated in
`docs/d3d-gap-functions.md`, including its miniport risk register: 16 functions touch
`[CDevice+0x1C28]` directly, and the still-unnamed ones (`0x244120`, `0x247670`, `0x248140`,
`0x248AD0`, `0x24CFE0` / `0x24D1D0`) are future same-shape crashes if ever reached.

## 2. `d3d: MakeSpace from <addr>` - inline push-buffer writers

The verbose log (`out/build/linux-verbose/logs/simsbo_001.log`) repeats, roughly every 0.63 s
from 4.160 s on:

```
d3d: MakeSpace from 00170CBD, some caller still pushes hardware commands
d3d: MakeSpace from 0016F815, some caller still pushes hardware commands
d3d: MakeSpace from 0016F20C, some caller still pushes hardware commands
d3d: MakeSpace from 00170B0E, some caller still pushes hardware commands
```

Four distinct guest `.text` return addresses: **`0016F20C`, `0016F815`, `00170B0E`, `00170CBD`**.
`D3DDevice_MakeSpace` itself is named (`0x24D5B0` in `config/game.toml`); the log line means a
caller obtained push-buffer space and is writing hardware commands into it inline, rather than
going through a named `D3DDevice_*` entry the host intercepts.

What the sibling port says this symptom means (`/home/work/Desktop/Projects/urbz-recomp/docs/
status.md` section "Input, sound and the menu screens" item 3, and `docs/input-and-draw-path.md` section 3):
the engine writes its own push-buffer packets - in the sibling, vertex-shader constant packets
(`0x41EA4` head + `0x0B80` inline data) from its writer family - and if the host's push walker
skips those packets, or only drains the ring at a few points, the state they carry never reaches
the renderer: projection constants stayed zero, and draws snapshotted the previous drain's
matrices. The sibling's fix was to parse those packets into its constant store and drain the
ring at the top of every draw entry point. The four callers above are this title's equivalent
writer sites, not yet identified packet-by-packet; until they are, any state they push inline
(vertex constants, inline vertex data, texture switches in the sibling's census) is a candidate
explanation for a presented picture that is not the game's picture - but that connection is a
lead, **not proven**: no packet from these four callers has been decoded yet.

**Decoded on the TGP482 base (2026-12-02).** A temporary probe in `sdk/runtime/xdk/d3d8.cpp`
logged every word that stopped `Walk()` or `RunCommands()`, and every method that `Walk()` read
after each `MakeSpace`, on a walk from the title to the first loaded household
(`tools/check_macos.sh household`, which passed with the probe in). No word stopped either
function, so these writers push no JUMP, CALL or RETURN (julian-perge/XboxXBERecomp#9). The four
callers above, and five more that the probe saw (`0016F5DA`, `00170C31`, and `0024E043`,
`0024E083`, `0024E173` in the push-packet writers of `docs/d3d-gap-functions.md` rows 427 to 431),
all push the same methods:

| Method | NV2A method | Values seen |
|---|---|---|
| `1EA4` | transform constant load | registers `0x61` to `0x91` |
| `0B80` | transform constant data | 4 to 32 dwords |
| `1944`, `194C` | vertex data 4ub, slots 1 and 3 | `0000FF00`; colours such as `80804C19` |
| `18C8` | vertex data 2f, slot 9 | texture coordinates |
| `1A20` | vertex data 4f, slot 2 | 4 floats |
| `1518` | vertex 4f, the position | 4 floats |

The probe filed every method read between one `MakeSpace` and the next walk under that caller,
so some methods in a group can come from writers that run after the caller in the same frame.
`ApplyConstant` and `ApplyImmediate` in `sdk/runtime/xdk/d3d8.cpp` handle each of these methods,
so their state reaches the renderer on this base. The lead is closed. `Walk()` now logs the word
it stops on in a debug build, so a game that does push a control word shows it.

## 3. Unimplemented-opcode census

`generated/game/x86_recomp_stats.txt`: 27,492 functions, 894,565 instructions, and 389
unimplemented-opcode reports across 25 mnemonics:

```
aaa 26   aad 7    aam 16   aas 17   arpl 13  bound 69  cvttsd2si 1  daa 50
das 26   enter 10 femms 3  insb 3   int1 7   into 4    iretd 1      lds 13
les 101  lldt 1   lss 1    outsb 11 outsd 2  prefetch 1 salc 1      sldt 4
str 1
```

The sibling port's note (`urbz-recomp/docs/status.md`, "Known gaps" item 4) applies to the same
shape of list: these are typical of **data decoded as code** - `les` (101), `bound` (69),
`daa` (50), `aaa`/`aas`/`das` and friends are not instructions a compiler emits into real
functions, and if they sit only in data they are harmless; if any sits inside a real function it
needs an `[xbe] data_ranges` or `[[function]]` entry.

The one exception to call out: **`cvttsd2si` (1)** is a real SSE2 instruction (scalar
double-to-integer conversion), not BCD/string debris. A single occurrence could still be a data
word that happens to decode as it, but unlike the rest of the list it cannot be dismissed by
family; it needs its address checked against the function map before it is declared noise. The
same caution applies in miniature to `prefetch` (1) and `femms` (3, 3DNow!/EMMS-family).

## 4. Per-call frame-rate consumers - unproven leads

`docs/frame-rate.md` proves the quantiser defect and its fix statically, and records the hunt
for the sibling's five per-call subsystems (camera zoom rate, pad button auto-repeat, menu
held-direction repeat gate, idle camera auto-return acceleration, shot-mode camera glide).
**None of the five could be proven per-call in this image, so none was wrapped** - a wrong
wrapper is worse than a missing one. What is proven as negative evidence: the pad object's own
timers are already delta-driven (`sub_0012A270` counts down by `[0x30AAD4]` at `0x12A284` and
`0x12A2B1`), so scaling them would correct them twice.

The unproven leads, as listed there:

- **Pad button auto-repeat.** No per-call byte/word countdown exists in game `.text` (an image
  scan turns up only XAPILIB/DSOUND library functions). This title's input layer is action-based
  (`sub_00125220` rolls pressed/held history, `sub_00125670` sets binding state at node+28), so a
  repeat is likely expressed with the delta or tick counts - and no equivalent of the sibling's
  delay/rate byte pair was identified on this title's 240-byte pad object (`sub_00126920`,
  vtable `0x2EC698`).
- **Camera zoom, idle auto-return, shot-mode glide, menu held-repeat gate.** The camera here is
  game-side, not in the engine core holding the clock/pad/tick; the only camera-named strings
  are cheat/config names (`Cam_First_Per` `0x2E3798`, `Cam_Tilt` `0x2E37A8`) and a script
  property (`cameraIntensity` `0x2E373C`). No camera update function was found that applies a
  per-call rate constant without also reading `[0x30AAD4]`. These are the first things to
  re-hunt in play, where the camera object can be watched live; the `g_dt` published by the
  quantiser wrapper is already in place for whichever proves per-call.

The frame-step fix itself is now measured in play: 1.000 game-seconds per real second at
`fps_cap` 60, 144 and uncapped, against `SIMSBO_NO_STEP=1` controls of 1.112, 2.400 and
~23.3 (`docs/status.md`, "Frame-step measurement"). The five consumers above remain
**not proven** - the measurement proves the quantiser, not any per-call consumer.

## 5. Indirect-call entry points the analysis missed

`config/game.toml` `[functions]` carried two extra entry points the recompiler's
analysis never reached. Only `0x2283CD` is still there:

- **`0x2283CD`** - added during bring-up; without it that guest code was unreachable
  to the dispatcher (`docs/status.md`, defect item 1).
- **`0x66980`** - confirming a Sim aborted with `indirect call to 00066980 has no
  recompiled function` at guest `0x13F8A7` (`out/shots/loop1.log`); it is a real
  `__cdecl` callback stored as a function pointer at `0x696A1` and called
  indirectly (`docs/playtest.md` section 2 D1, commit `1672ac7`).

Both were **indirect calls through stored function pointers**, which is why the
analysis - which follows direct calls, code pointers and gaps between known
functions - missed them. **More may exist**: any other callback stored and called
the same way will only surface when play first reaches it, as a trap of the same
shape. This is a standing risk for untested play paths, not a closed census.

On the TGP482 base (2026-12-02) the recompiler finds `0x66980` by itself, through the immediate
at `0x696A1`: a build without the entry still had `sub_00066980`, and the household walk passed the
Create-a-Sim confirm. So that entry was removed from `config/game.toml`. `0x2283CD` is still needed. Without it the game traps at boot
(`indirect call to 002283CD has no recompiled function (return address 00101D6F ...)`). A trap
like that also writes `logs/icall-misses.txt` beside the log, and
`uv run sdk/tools/recomp/icall_misses.py config/game.toml <folder>/logs/icall-misses.txt` adds its
targets to `[functions]` (julian-perge/XboxXBERecomp#8). Rebuild after it.

## 6. Operational hazards recorded here so they are not re-learned

- **Vulkan validation layer hard-freezes this machine.** Both freezes (journal
  ends 06:47:47 in run `fix1` and 12:50:29 in run `house5`) were runs with
  `VK_LAYER_KHRONOS_validation` loaded, each less than 0.5 s after a periodic
  frame capture, with no kernel message (the boot command line has
  `nowatchdog`). No run without the layer has ever frozen. Do not set
  `XBE_VK_DEBUG=1` here; the warning is also beside that variable in `README.md`.
- **`tools/bringup_loop.sh` can report a false pass.** With `SIMSBO_AUTOSTART`
  the blind Start/Up/A cycle never finishes Create-a-Sim name entry (it was
  still typing a name at 89 s), so a trap point past name entry - as `0x66980`
  was - is never reached unattended, and the loop reports "no missing entry
  point, error lines: 0" having proven nothing about it (`docs/playtest.md` section 2
  D1). The loop only proves something when the drive is known to pass the trap
  point; the same caveat is in the script's own header.
