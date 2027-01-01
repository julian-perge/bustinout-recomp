# Frame rate and game speed

[deviations.md](deviations.md) has the rule for frame rates above 60 fps, and the list of what the
port changes and of what still runs faster.

## Does a higher frame rate speed up the game?

The clock in the game kept the same pace within the precision of the readings on 2026-12-26.
From v0.1.0-jp.4, the camera also zooms at the same speed as it does at 60 fps.

| Run | Frame rates | What the clock showed |
| --- | --- | --- |
| v0.1.0-jp.3 on Linux, GTX 1650 | 60 and 379 fps (no limit, V-Sync off) | 6:22 to 6:33 in 14 seconds at each rate |
| v0.1.0-jp.3 on Windows, RTX 3090 Ti, Direct3D 12 | 144 fps | 6:22 to 6:33 in 14 seconds |
| Mac test build without a window | Limits of 30, 60, 120 and 240 fps, then no limit (295 fps) | 0.78 to 0.83 minutes of game time per real second |

The clock shows whole minutes. The Mac readings agree to within one minute.
Without a window, **Your display's rate** acts like **No limit**, so this run cannot check that setting.
The Mac test used limits beyond the choices in RecompLauncher.

The [Windows and Linux readings](https://github.com/julian-perge/bustinout-recomp/issues/159)
and the Mac readings use the clock on screen. The Mac log also showed 1.000 game seconds
per real second. That measures the time passed to the engine. The clock checks what the game
did with it. A [later Windows sample](https://github.com/julian-perge/bustinout-recomp/issues/164)
crossed the jump to morning, so it cannot measure the clock's normal pace.

See the [camera and menu measurements](#the-camera-zoom-and-the-menu-repeat-2026-12-26)
for the effect of holding the stick or a menu direction.

## Original analysis (2026-10-19)

The following analysis through **Environment switches** describes the old
abilliontokens/XboxXBERecomp SDK (`bustinout-port`). It used a static copy of `out/game.exe`
before the first run. Addresses refer to that image. The port moved to
julian-perge/XboxXBERecomp on 2026-12-02. See [sdk.md](sdk.md) for the differences.

## The defect

Without the fix, the game would run 2.4 times as fast at 144 fps. This is the same defect the sibling port (The Urbz, same EOR engine, one
year later) measured in play. The host pacer is not at fault: the engine measures real
time correctly and then quantises it to whole 1/60 s ticks with a floor of one tick, so
every frame shorter than 16.7 ms still advances the world by a whole 1/60 s.

## The clock

The engine clock object is built by `sub_001216A0`:

- it installs its vtable `0x2EC1C8` (`mov [esi], 0x2EC1C8` at `0x1216AA`), publishes
  itself at `[0x35D1A0]` (`0x1216B0`), and calls `QueryPerformanceFrequency` once with
  `&[0x35D198]` (`push 0x35D198` at `0x1216B8`, call at `0x1216C4`).

That XAPI pair is in this image, in the XAPILIB area:

- `QueryPerformanceCounter` at `0x22AC60`: `rdtsc` at `0x22AC64`, storing `eax` to its
  argument at `0x22AC66` and `edx` at `0x22AC68`, `retn 4` at `0x22AC6E`. Its xrefs
  include the clock elapsed vfuncs at `0x121717` and `0x121757`.
- `QueryPerformanceFrequency` at `0x22AC71`: it clears the argument's high dword
  (`and dword ptr [eax+4], 0` at `0x22AC75`) and writes the fixed **733,333,333**
  (`mov dword ptr [eax], 0x2BB5C755` at `0x22AC79`), `retn 4` at `0x22AC82`.

So the clock is the console CPU clock and its seconds are real. Elapsed time comes from
two identical vfuncs, `sub_00121710` (vtable+0x10) and `sub_00121750` (vtable+0x14):
both call the counter (`0x121717` / `0x121757`), load the frequency at `[0x35D198]`
(`fildll` at `0x121736` / `0x121776`) and divide (`fdivrp` at `0x12173C` / `0x12177C`).

## The quantiser and the frame tick

The frame tick is `sub_00123430` (`this` in `ecx`, no stack arguments), reached in play
through the game frame subclass's thunk `sub_00165E30` at vtable+0x18 of `0x2EED28`.
Per frame it:

1. stamps its `this+0x10` timestamp through clock vfunc+0xC (`push edx` at `0x123453`,
   call at `0x123457`);
2. takes elapsed seconds through vfunc+0x10 (`push edi` (`this+8`) at `0x123475`, call
   at `0x12347D`, `fstp` to a float at `0x123480`) and restamps `this+8` (call at
   `0x12348D`), accumulating the raw total as a double at `[0x35D238]` (`fadd` at
   `0x123494`, `fstp` at `0x1234A1`);
3. calls the quantiser `sub_001232F0` with that float (`push ecx` at `0x12349E`, call at
   `0x1234A7` - the quantiser's only call site in the image);
4. makes the engine's one frame delta and stores it at **`[0x30AAD4]`** (`movss` at
   `0x123542`), with its reciprocal at `[0x30AAD8]` (computed at `0x12354C`, stored at
   `0x12355D`).

The tick size is a writable float at **`[0x35D218]`**, set once by the frame object's
constructor `sub_00123A00`: 0.02 s from `[0x2E2428]` (`movss` at `0x123A5B`) when
`[0x2E3D78]` equals 1 (`cmp` at `0x123A70` - the 50 Hz case), otherwise 1/60 s from
`[0x2E8838]` (`movss` at `0x123A7E`, the float `0x3C888889`), stored at `0x123A8B`.

The quantiser `sub_001232F0(this in ecx, float elapsed, retn 4)` at `0x12338B` /
`0x1233A4` / `0x1233E7`:

- divides by `[0x35D218]` (`fdiv` at `0x123343` on its fixed-step path, `fdiv` at
  `0x1233AE` on the default path) and truncates to an int tick count with `fistp` to
  **`[0x30AAD0]`** (`0x123366` / `0x1233D1`) - note this title truncates; it does not add
  0.5 the way the sibling's quantiser does;
- on the fixed-step path only, clamps that count to 1..15 (`cmp eax, 1` at `0x123371`,
  `cmp eax, 0xF` at `0x12338E`);
- adds the count to the running total at **`[0x35D230]`** (`0x12337F` / `0x123398` /
  `0x1233E0`) and returns it in `eax`.

### The delta global, and the reader count that confirms it

`[0x30AAD4]` is the single delta the rest of the engine multiplies by. Counted in the
flat PE: **143 read xrefs, 126 of them in 70 recognised functions** (the other 17 sites
sit in code the analysis database has not split into functions), against **3 writes** -
the frame tick at `0x123542` and a scoped save/restore pair (`sub_001EA360` writes it at
`0x1EA69A` after saving the old value at `0x1EA692`; `sub_001E9190` restores it at
`0x1E9198`). That shape - one writer per frame, readers everywhere - is the
confirmation, and it is stronger than the sibling's (97 reads in 63 functions there).
The reciprocal at `[0x30AAD8]` has no reader besides its writer.

The tick count at `[0x30AAD0]` has three other readers: the tick itself at `0x1234B4`,
and the getter `sub_001233F0` (byte cmp at `0x1233F0`, count read at `0x1233F4`), which returns 1 whenever the fixed-step byte
below is clear; its only caller is `sub_001651A0` at `0x1651C8`. The running total at
`[0x35D230]` has one other reader, at `0x129E49`.

### Both caller paths floor a frame at one tick

Which delta the tick makes depends on the frame object's byte at `this+5`:

- **Fixed-step** (byte set, tested at `0x1234AC`): `dt = ticks * tick_size`
  (`cvtsi2ss [0x30AAD0]` at `0x1234B4`, `mulss [0x35D218]` at `0x1234BC`). But the
  quantiser's own fixed path (byte tested at `0x1232F1`) does not even use the caller's
  elapsed: it quantises the largest of four history floats at `[0x30AAE0]`,
  `[0x30AAE4]`, `[0x30AAEC]`, `[0x30AAF0]` (`movss` at `0x1232FB`, `0x123303`,
  `0x123313`, `0x12331B`), a history the tick's sibling method `sub_001235C0` shifts
  and resamples.
- **Default** (byte clear): the elapsed is clamped to `[tick_size, tick_size * 15]`
  (`movss [0x35D218]` at `0x1234C6`; `mulss` by the 15.0 at `[0x2E3A50]` at `0x1234E0`)
  and averaged with the two previous clamped values (`addss` at `0x123518` and
  `0x12351C`, `mulss` by the 1/3 at `[0x2E873C]` at `0x123520`, history stored at
  `0x123528` / `0x123530`). The floor is one tick, so a fast frame still becomes 1/60 s.

That byte is a fixed-step switch nobody flips in this image: the constructor clears it
(`mov [esi+5], bl` at `0x123A69`, with `bl` zeroed at `0x123A35`), the game's frame
subclass clears it again on init (`mov byte ptr [esi+5], 0` at `0x165ED5` in
`sub_00165EC0`), and no instruction in the image sets it. So in play the default path
runs, and at 144 fps the world would advance 144 x 1/60 = **2.4 s of game time per real
second** - the sibling's measured defect, reproduced exactly.

## The fix (`src/game/hooks.cpp`)

Two wrappers, both gated by the same switch:

- **`sub_001232F0` (the quantiser)** keeps the engine's measurement and replaces only
  the quantisation: ticks of **1 ms**, the engine's own ceiling kept (15 ticks of
  1/60 s = **0.25 s**, i.e. 250 of the new ticks), and `dt / ticks` written back into
  the tick-size float at `[0x35D218]`, so the caller's `ticks * [0x35D218]` reproduces
  the time that really passed. It stores the tick count at `[0x30AAD0]`, adds it to the
  running total at `[0x35D230]`, returns it in `eax`, publishes `dt` (seconds) into a
  file-scope `std::atomic<double> g_dt` for other wrappers, and pops its one stack
  argument (`ctx.esp += 8`, emulating its `retn 4`). An elapsed that is not positive
  (or is NaN) takes the smallest step, as the original clamp did.
- **`sub_00123430` (the frame tick)** writes nothing. It sets the frame object's
  fixed-step byte at `this+5` for the duration of the original call and restores the
  saved value afterwards, so the tick makes its delta by its own product path
  (`0x1234B4` / `0x1234BC` from the host quantiser's count and written-back tick size)
  instead of the default path's tick-floored three-frame average. Without this, the
  quantiser replacement alone would leave that average in charge: it would cap a
  60 fps frame's delta at 15 of the new 1 ms ticks and floor a fast frame at one of
  them. Inside the image the byte's only readers are the quantiser's test at
  `0x1232F1` (whose host replacement does not consult it), this tick's test at
  `0x1234AC`, and the getter's byte cmp at `0x1233F0`, whose sole call site (`0x1651C8`) is
  outside the tick and sees the restored value.

  **The byte can stay set.** The hook restores it in the line after the call. A C++ exception of the game that
  is caught outside the tick leaves the hook without that line, because the SDK then unwinds the host stack
  (`X86Resume` in `sdk/runtime/cpu/dispatch.cpp`). Each later tick saves and restores the 1, and the getter at
  `0x1233F0` returns the number of ticks of 1 ms instead of 1. No run has shown that the game does this. Look
  here when something that asks the getter runs too fast after an exception.

The same file also replaces **`D3DDevice_InsertCallback` at `0x24D030`**, which the SDK
does not implement: on the console it writes a callback token (token word `0x00081D8C`
written at `0x24D04B`) into the push buffer for the GPU interrupt handler to run, and
here that token would land in a scratch buffer the renderer walks for draws only, so
the callback - and whatever semaphore it releases - would never fire. The host
replacement runs the callback immediately, because the host renderer has no GPU
timeline the guest can be behind. Its argument order was read from the body, not
assumed: the second stack argument is stored at token+4 (`0x24D043` loads it,
`0x24D051` stores it) and the third at token+8 (`0x24D047` / `0x24D05A`), the first
only selecting the longer token form (loaded at `0x24D054`, tested at `0x24D058`), and
the function is `retn 0xC` (`0x24D073` / `0x24D098`). Guest `.text` reaches it through
the thunk at `0x16E6B0`.

## Environment switches

| Variable | Effect when set (and not `"0"`) |
| --- | --- |
| `SIMSBO_NO_STEP` | Both frame-step wrappers run the original recompiled functions untouched: the stock 1/60 s quantiser, the stock default delta path, game speed tied to frame rate as on a fast display. The zoom then steps once a frame again, because nothing publishes a frame time. The wrappers of `SIMSBO_NO_CONSOLE_RATE` also keep the original rate. |
| `SIMSBO_NO_CONSOLE_RATE` | The keyboard cursor, the goal icons, the sound scripts, and the camera, the daylight and the vehicle of a vehicle trip run the original functions once a frame, so they run faster above 60 fps ([the wrappers](#code-that-counts-frames-2026-12-29)). The frame step stays fixed. |

## The camera zoom and the menu repeat (2026-12-26)

This section is about the current port. The addresses were read in Ghidra, and the numbers come from the running game
([#160](https://github.com/julian-perge/bustinout-recomp/issues/160),
[#163](https://github.com/julian-perge/bustinout-recomp/pull/163)).

The camera of player 1 is the object at `[[0x310C54]+0x130]`. Its update `sub_00017010` calls three functions for the
right stick:

- **The zoom `sub_00015510` had no frame time.** It applies `distance(cam+0x3A0) -= RY` (`subss` at `0x155BA`) and
  keeps the result between 8 (`[0x308968]`) and 35 (`[0x308964]`). A full stick moved the camera one unit a frame.
- The turn `sub_00014230` (yaw at `cam+0x3A4`) and the tilt `sub_00014300` (`cam+0x3A8`) multiply by the delta at
  `[0x30AAD4]`. `sub_000157D0` moves the drawn camera towards these values, also by that delta.

`hooks.cpp` wraps the stick reader `sub_00124C40`. When it returns to `0x1556A`, in the zoom, the host scales the result
by `g_dt * 60`. The rest of `sub_00015510` only tests the sign of that value.

The menus need no wrapper. `sub_000FD570` repeats a held direction by the engine's clock (vfunc+0x10 of `[0x35D1A0]`),
after 1.2 s and then each 0.16 s, at the first frame after that time.

On Linux [`recomp check camera`](building.md#recomp-check) measures all three in a running household, and
`recomp check speed` does on each system. macOS, without a window, the mean of 5 holds:

| Build | Frames per second | Zoom in 0.12 s | Turn in 0.5 s | Menu moves in 2 s |
| --- | --- | --- | --- | --- |
| before the fix | 60 | 7.2 | 32.9 degrees | 6 |
| before the fix | 120 | 14.4 | 32.6 degrees | 6 |
| with the fix | 30 | 7.3 | 31.6 degrees | 6 |
| with the fix | 60 | 6.9 | 32.4 degrees | 6 |
| with the fix | 120 | 7.2 | 32.7 degrees | 6 |
| with the fix | 225 | 7.2 | 32.6 degrees | 6 |

At 144 fps, [#163](https://github.com/julian-perge/bustinout-recomp/pull/163) recorded
7.2 units of zoom with the fix. The turn and menu checks also passed. A hold can catch
one frame more or less, so the numbers differ slightly.

## Code that counts frames (2026-12-29)

Some functions of the game count frames or move by a fixed step in each frame, so they ran faster
above 60 fps ([#176](https://github.com/julian-perge/bustinout-recomp/issues/176)). `hooks.cpp` wraps
them. The frame step hook `sub_001232F0` gives the wrappers two values in each frame:

- `g_console_frames` is the frame time divided by the console's frame time.
- `g_console_frame_due` is true in the frames in which a frame of the console is due. The hook adds up
  the frame times. A frame is due when the sum is above the console's frame time less 1.5 ms. The hook
  then takes one console frame from the sum, and keeps at most one more. The 1.5 ms lets each frame
  count at 60 fps when the frame times vary a little.

The console's frame time is the tick size that the game's constructor left at `[0x35D218]`: 1/60 s, or
0.02 s on a PAL disc. The hook reads it once, before it writes its own tick size there.

| Wrapper | What it does |
| --- | --- |
| `sub_000CAE80`, the draw of the name keyboard | When no console frame is due, puts the blink counter at `this+0xB0` back after the draw added 1 (`0xCBEDB` to `0xCBEF9`) |
| `sub_000D2970`, the update of a goal icon | Multiplies the three rates at `this+0x50` by `g_console_frames` for the call. The game adds them to the angles at `this+0x44` (`0xD2A31` to `0xD2A59`). A rate that the call itself changed stays |
| `sub_002041D0`, the update of the sound scripts | When no console frame is due, skips the call. The clocks at `this+0x14` and `this+0x38` and the scripts then wait for the next one |
| `sub_000C30B0`, the camera of a vehicle trip | When no console frame is due, puts the frames left of the shot at `[0x321810]` back after the update took 1 (`0xC3330`) |
| `sub_0021ECDE`, the `rand` of the C library | Acts only on the call that returns to `0xC33A7`, where the camera decides whether a new shot starts. When no console frame is due, returns `0x10` without the original. The camera shifts the number right by 4 and starts a shot when 120 divides the result, so `0x10` starts none |
| `sub_00014930`, which reads the position of a camera | Acts only on the call that returns to `0xC34BE`. Multiplies the two follow factors in the stack frame of `sub_000C30B0` by `g_console_frames`. They are at `+0x38` for the point that the camera looks at, and at `+0x5C` for its angles and its distance |
| `sub_000C5200`, the update of a vehicle trip | Multiplies the two daylight steps, 1/900 at `[0x2E878C]` and 1/180 at `[0x2E8788]`, by `g_console_frames` for the call. No other code reads them |
| `sub_000C26F0`, which reads the position of the vehicle | Acts only on the call that returns to `0xC4AB0`, in the last part of a trip (phase 4 at `+0x8C`). Divides the longest step of the frame, at `+0x14` of the stack frame of `sub_000C4490`, by `g_console_frames`. The original then computes a whole step of the console: the braking step (`0xC4AFF` to `0xC4B11`), the smallest step (`0xC4CA9`) and the comparison with 0.025 that ends the trip (`0xC4D02`) |
| `sub_000C4490`, the movement of a vehicle trip | Multiplies what the call added to the sideways position at `+0xBC` by `g_console_frames`. In the last part of a trip it does the same with the position at `+0xC0`, and with the step at `+0x94` that moves the scenery |

The last two wrappers take 1 when `g_console_frames` is above 1. The game limits its step to the distance
that is left, and a longer step would drive past the destination.

Two runs of one Mac build on 2026-12-29 measured the first three wrappers at 60 and at 220 fps, the second
with `SIMSBO_NO_CONSOLE_RATE=1`. [deviations.md](deviations.md#changes-to-the-games-own-code) has the
numbers. The `speed` check reads the clock of the sound scripts at each limit
([building.md](building.md#checks)).

Two more runs of that build measured the next four wrappers in a vehicle trip of Free Play, at 60 and
at 220 fps, the second with the switch. The numbers are in the same section of `deviations.md`. The
`speed` check reads the frames left of a camera shot at 60 and at 240 fps.

Two more runs of that build measured the last two wrappers at the end of a trip in Free Play. The
vehicle jumped the last 0.016 units with the change, and 0.298 units at 220 fps with the switch. The
`speed` check reads that distance at a limit of 240 fps.

## Per-call consumers: what was hunted, what was proven

The Urbz had five subsystems that step per *call* rather than per delta (camera
zoom rate, pad button auto-repeat, the menu held-direction repeat gate, the idle camera
auto-return acceleration, and the shot-mode camera glide), each then scaling with the
frame rate. The section above settles the zoom and the menu gate. The October search of the pad
poll, timers, byte countdowns and camera strings did not settle any of the five.

What the hunt did prove, as negative evidence:

- **The pad object's own timers are already delta-driven.** The pad poll
  `sub_00126660` calls `XInputGetState` (call at `0x12667A`, the function's only guest
  caller besides its offset-table entry) and ends by calling the pad's vfunc+0x3C,
  `sub_0012A270`, which counts its two float timers at pad+0x78 and pad+0x7C down
  *by the frame delta*: `subss [0x30AAD4]` at `0x12A284` and at `0x12A2B1`. Scaling
  those would correct them twice.

Leads, unproven and deliberately not wrapped:

- **Pad button auto-repeat.** No per-call countdown was found in game code: an image
  scan for `dec`/`sub` on a byte or word in memory turns up only XAPILIB/DSOUND library
  functions (e.g. `sub_0029C6D2` at `0x29C6F0`, the `sub_002DF030` cluster), nothing in
  the engine's `.text`. This title's input layer is action-based (`sub_00125220` rolls
  the pressed/held history words, `sub_00125670` sets binding state words at node+28),
  so if a repeat exists it is likely expressed with the delta or with tick counts
  rather than a byte reload pair like the sibling's delay/rate bytes at pad+0x1D8 /
  pad+0x1D9 - and neither byte nor an equivalent field pair was identified on this
  title's 240-byte pad object (built by `sub_00126920`, vtable `0x2EC698`).
- **Idle auto-return and shot-mode glide.** The camera
  in this title is game-side, not in the engine core that holds the clock, pad and
  frame tick (guest `0x11xxxx`-`0x16xxxx`), and the only camera-named strings in the
  image are cheat/config names (`Cam_First_Per` at `0x2E3798`, `Cam_Tilt` at
  `0x2E37A8`, registered as bytes of a flags struct by `sub_00034360`) and a script
  property (`cameraIntensity` at `0x2E373C`). These remain the first
  things to re-hunt in play, where the camera object can be watched live; the
  `g_dt` published by the quantiser wrapper is already in place for whichever of
  them proves per-call, in the sibling's shape (scale the per-frame constant by
  `dt * 60` around the `__imp__` call, restore it afterwards, one `SIMSBO_NO_*`
  opt-out each).
