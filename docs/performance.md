# Measurements

Frame rates, draw counts and game speed, each with the build and the machine it was measured
on. A number from the old SDK base says so. [sdk.md](sdk.md) has the two bases.

## Windows, current SDK

PC with a Ryzen 9 3950X and an RTX 3090 Ti, release build, no frame cap and no vsync, measured
with `942993a:tools/check_windows.sh ab <renderer> <label> --still --uncapped --draws N` at SDK commit
`f6f205a`. The scene is the household behind its first message (2079 draws per frame).

| Renderer | Frames per second |
| --- | --- |
| Vulkan | 258 |
| Direct3D 12 | 264 |

[XboxXBERecomp#28](https://github.com/julian-perge/XboxXBERecomp/issues/28) has the numbers for
each thread. [#15](https://github.com/julian-perge/bustinout-recomp/issues/15) compares the
MinGW build with the `windows-cross` build: the first start of the MinGW zip takes longer, and
the game runs at the same speed.

### The load of the first household on Windows

The late frames of 8 walks on 2026-12-15 on the RTX 3090 Ti, release build, SDK `05fb35f`,
1280x720 window, warm cache, frame captures paused
([#97](https://github.com/julian-perge/bustinout-recomp/issues/97)).
[The macOS part](#the-load-of-the-first-household) says what a late frame is.

| Renderer | Walk | Late frames in the load | 1200 frames after A |
| --- | --- | --- | --- |
| Vulkan | new game, 2 runs | 1 in each, 32.4 and 32.6 ms | 0 |
| Vulkan | saved game, 2 runs | 1 in each, 31.7 and 31.9 ms | 0 |
| Direct3D 12 | new game, 2 runs | 5 of 50 ms or more in each, up to 1.1 s in one run and 1.55 s in the other | 0 |
| Direct3D 12 | saved game, 2 runs | 7 of 50 ms or more in each, up to 1.1 s | 0 |

- Vulkan: the late frame falls in the loading screen. An earlier walk had one of 40.2 ms there.
  With `SIMSBO_SPLICE_OPTIMIZE=1` a walk had 3: 41.1, 77.6 and 25.7 ms (one run). The first
  rule of `household` came from these walks: no frame of 50 ms or more and at most 1 under 50 ms in
  the load, and none in the 1200 frames. [The rule of now](#the-frame-rule-of-household) is the same
  for each computer. The waits have a rule too, see below.
- A Vulkan window that another window covers can lock at 40 fps: every second frame then waits 33
  to 46 ms for the GPU. It comes and goes
  ([XboxXBERecomp#91](https://github.com/julian-perge/XboxXBERecomp/issues/91)). While it was there,
  4 of 4 covered starts had it and 0 of 4 starts with the window on top. So the check keeps the
  Vulkan window on top of the others, without the focus, from the intro to the end of the 1200
  frames.
- Direct3D 12: this SDK compiles the HLSL of a shader on the render thread when a draw first needs
  it, and keeps nothing on disk, so each start compiles again
  ([XboxXBERecomp#89](https://github.com/julian-perge/XboxXBERecomp/issues/89)). The frame of
  1.55 s was in the first run from a new folder, when the cache of the driver was cold.

SDK `3821bd0` keeps the compiled Direct3D 12 shaders in `shadercache/dxbc/`
([XboxXBERecomp#95](https://github.com/julian-perge/XboxXBERecomp/pull/95)). 5 saved game walks on
2026-12-15 with 0 shaders compiled had 2 or 3 late frames in the load, 40.6 to 52.7 ms, and none in
the 1200 frames ([#115](https://github.com/julian-perge/bustinout-recomp/issues/115)). One of them is
the frame that makes about 40 pipelines, 43.8 to 52.7 ms. On the first start of a new exe that frame
took 504 ms ([XboxXBERecomp#112](https://github.com/julian-perge/XboxXBERecomp/issues/112)).
[The frame rule](#the-frame-rule-of-household) warns for the frame of a warm start and fails for the
one of a first start.

SDK `d1547d1` makes the pipelines of earlier runs on threads at the start and takes textures from
shared heaps ([XboxXBERecomp#128](https://github.com/julian-perge/XboxXBERecomp/pull/128)). On the
same PC on 2026-12-24 that frame was 44.4 to 53.9 ms in 3 warm starts before and on time in each
start after. In a folder that the driver had not seen it was 623 to 666 ms in 4 starts before and on
time in 2 after. The first start with this SDK has no list of pipelines yet: one such start in a
folder that the driver knew had the frame at 25.7 ms. A start with an empty `shadercache/` still has
a frame of 2.2 s ([XboxXBERecomp#129](https://github.com/julian-perge/XboxXBERecomp/issues/129)).

SDK `18ca66d` builds the Vulkan shaders and pipelines on threads
([XboxXBERecomp#93](https://github.com/julian-perge/XboxXBERecomp/pull/93)). A draw whose own
pipeline is not built yet is a stand-in draw: it uses shaders that the SDK built at the start. A
wait is a draw whose pipeline the render thread built or waited for. 5 new game walks in Vulkan with
this SDK on 2026-12-15, on the same PC
([#103](https://github.com/julian-perge/bustinout-recomp/issues/103)):

| `shadercache/` before the run | Shaders compiled | Late frames in the load | Stand-in draws | Waits |
| --- | --- | --- | --- | --- |
| kept from SDK `05fb35f` | 9, the stand-in shaders | 1, 32.7 ms | 2548 | 0 |
| kept, 2 runs | 0 | 1 in each, 33.8 and 33.3 ms | 893 and 880 | 0 |
| empty | 84 | 1, 34.0 ms | 11080 | 0 |
| empty, and the `GLCache` folder of the NVIDIA driver empty too | 84 | 1, 33.5 ms | 17058 | 0 |

The stand-in draws and the waits are counted from the A that loads the household to the end of the
1200 frames. None of the 1200 frames was late. So `household` judges a cold shader cache by the
limits of a warm one, and fails on any wait in that time.

## macOS, current SDK

M2 Pro, release build, Vulkan on MoltenVK. The check of that time (mode `household` of
`98caa65:tools/check_macos.sh`) gave on 2026-12-07: 1831 to 2032 draws per frame in the loaded
household. Today `recomp check household` fails when a frame capture of the household has fewer than
1800 draws. It also judges the picture, the late frames and the waits, not the frame rate.

### Frame rate and the two speed-ups of XboxXBERecomp#28

Measured on 2026-12-07 at SDK commit `a84b307` with
`98caa65:tools/check_macos.sh ab --still --draws 2078 --windows 3`. The scene is the household behind
its first message (2080 to 2083 draws per frame). The old and the new code ran in turns in one
game, 3 windows of 15 s for each, with no frame capture in a window. The frame capture from
before the measurement and the one from after each turn have the same draw list. The numbers
are medians in ms per frame, old code -> new code. `state` is the time of the title thread to
find and send changed draw state, `draw` the time of the render thread in the draws.

| Run | Switched | Frames per second | `state` | `draw` |
| --- | --- | --- | --- | --- |
| 60 fps cap and vsync (the default) | both speed-ups | 60.0 | 1.57 -> 0.70 | 2.46 -> 2.61 |
| 60 fps cap and vsync | Vulkan draw reuse only | 60.0 | 0.72 -> 0.71 | 2.83 -> 2.61 |
| `--uncapped` | both speed-ups | 120.0 | 1.49 -> 0.59 | 2.51 -> 2.16 |
| `--uncapped` | Vulkan draw reuse only | 120.0 | 0.62 -> 0.61 | 2.39 -> 2.23 |

- The loaded household runs at 60.0 frames per second without captures. With
  `XBE_CAPTURE_EVERY=60` a capture arrives each 1.18 to 1.22 s: the capture of a frame with 2000
  draws takes about 0.2 s.
- With no frame cap and no vsync the game runs at 120.0 frames per second, the refresh rate of
  the display. The present waits 3.0 to 5.7 ms in each frame there. So this Mac has no number
  for the rate without a limit.
- The draw state marks take 0.9 ms from `state`, more than half.
- The Vulkan draw reuse takes 0.22 ms from `draw` at the cap and 0.16 ms at 120 frames per
  second.
- At the cap, `draw` is 0.37 ms longer with the draw state marks on (2.46 against 2.83, both
  without the draw reuse, from two runs), so both speed-ups together give 2.46 -> 2.61 there. At 120 frames per
  second the marks do not make `draw` longer. The cause is not proven. A guess: with the marks
  the title thread works less, and at the cap macOS then runs the render thread at a lower clock
  rate.

[XboxXBERecomp#35](https://github.com/julian-perge/XboxXBERecomp/issues/35) has the numbers of
both games and the Windows numbers beside them.

### The load of the first household

`recomp check household` counts the late frames of its walk one by one on macOS. With `XBE_PERF=1`
the SDK logs each frame whose guest work and present take more than 25 ms at the frame cap of 60
(`perf: late frame N: guest G ms, present P ms`, SDK `05fb35f` and later). The check pauses
the frame captures, because each capture makes a late frame of its own, about 0.2 s.

The late frames of one new game walk, 4 runs on 2026-12-15 on the M2 Pro, release build, warm
shader cache, before the change of
[#94](https://github.com/julian-perge/bustinout-recomp/issues/94):

| Part of the walk | Late frames | Time of each |
| --- | --- | --- |
| The start of the game | frames 3 and 4 | 28 to 104 ms |
| The start of Create-a-Sim | 1 | 72 to 82 ms |
| The saving and the loading screen | 1 | 26 to 35 ms |
| The first frame of the household | 1 | 82 to 85 ms |
| About 5 s later, before the first message | 1 | 27 to 30 ms |
| 1200 frames after A closed the first message | 0 (0 in 3600 frames, one run) | |

The first frame of the household held 16 vertex shader splices of the game's XGraphics code
(a trial build logged them, one run), and the game optimized each spliced shader.
`src/game/hooks.cpp` now passes optimize 0 to `XGSpliceVertexShaders`, so the splice only
copies the fragments ([#94](https://github.com/julian-perge/bustinout-recomp/issues/94)).
The host driver compiles each shader again, so the Xbox optimizer bought nothing on the host. On
a scripted 5 minute route the splices took 486 ms with the optimizer and 0 ms without, and the
late frames that were mostly splices went from 6 to 0 (a trial build timed them, one run each).
Without a frame cap the household ran at 303 fps with the optimizer, and at 297 and 300.5 fps
without. `SIMSBO_SPLICE_OPTIMIZE=1` turns the optimizer back on.

Every spliced shader is new to the host shader cache after this change, so the first run of a
stage compiles host shaders. Before SDK `18ca66d` that run had late frames of its own. Since then
the SDK builds shaders and pipelines on threads, and `household` judges that run like any other.

The first rule of `household` came from the walks below: from the A that loads the household to the
end of the first message no frame of 50 ms or more and at most 2 frames under 50 ms, and no late
frame from A on the first message to the end of the 1200 frames after it.
[The rule of now](#the-frame-rule-of-household) has other parts and limits.

9 walks of the check on 2026-12-15, each with a warm shader cache (0 shaders compiled, 75 read), had
0, 1, 1, 1, 2, 3, 2, 1 and 0 late frames in the load, 25.0 to 39.6 ms
([#94](https://github.com/julian-perge/bustinout-recomp/issues/94),
[#102](https://github.com/julian-perge/bustinout-recomp/issues/102)). Those of the first 5 walks
fell in the loading screen. None had a late frame in the 1200 frames. The walk with 3 failed. It was
seen once, its cause is not known, and the owner kept the limit at 2 (#102).
With `SIMSBO_SPLICE_OPTIMIZE=1` a run failed: the loading screen took 31.9 ms and
the first frame of the household 95.5 ms. Frame 1174 of that walk, before the load, took 73.5 ms.
The table has the start of Create-a-Sim there, and the runs without the optimizer had no late
frame at that place.

With SDK `18ca66d` 4 walks on a warm shader cache had 1 late frame each in the load, 25.9 to
26.9 ms. 2 walks with an empty `shadercache/` (84 shaders compiled, 4113 and 4636 stand-in draws) had
none and 1 of 25.3 ms. None of the 6 had a wait or a late frame in the 1200 frames. Metal's own cache
was warm in all of them. A walk with SDK `05fb35f` and an empty `shadercache/` had 6 late frames in
the load, the longest 356.7 ms. A walk while other programs used 9 of the Mac's cores failed with 6
late frames in the load and 10 in the 1200 frames
([#106](https://github.com/julian-perge/bustinout-recomp/issues/106),
[#108](https://github.com/julian-perge/bustinout-recomp/issues/108)).

### The frame rule of `household`

One table for macOS and Windows, Vulkan and Direct3D 12, and a cold and a warm shader cache. The
owner accepted it on 2026-12-15 ([#97](https://github.com/julian-perge/bustinout-recomp/issues/97)).
The Urbz ([urbz-recomp#70](https://github.com/julian-perge/urbz-recomp/issues/70)) and Metal Arms
([metal-arms-pc-port#80](https://github.com/julian-perge/metal-arms-pc-port/issues/80)) get the
same table later.

In the Direct3D 12 start of `recomp check household` on Windows the HDR rows run before A closes the
first message and do not count, and there is no rule for waits: a draw waits for each pipeline that
no earlier run made.

| Part | Fails | Warns, does not fail |
| --- | --- | --- |
| The menus, with the intro, up to the first A on the question | 5 late frames in any 60 | a frame of 66.7 ms or more |
| The loading screen, from there to `no_overlay` | 5 late frames in any 60, or a frame of 1000 ms or more | a frame of 66.7 ms or more |
| Play, from `no_overlay` to the end of the 1200 frames | 5 late frames in any 60, 6 in the whole part, or a frame of 66.7 ms or more | any other late frame |

One late frame on the loading screen does not fail the check unless it takes 1000 ms, and it warns
from 66.7 ms. Play begins at `no_overlay` and not at the first message, because the player has
control there: on the M2 Pro the camera followed the right stick 17 frames after `no_overlay` (one
run), and the message opened about 7 s later. The check takes the earliest time at which
`no_overlay` can have held, from the frames that the game counted in its waits, because the time at
which the wait returns moves with the load of the computer
([#129](https://github.com/julian-perge/bustinout-recomp/issues/129)). That border is early, by up to 0.9 s
in the saved walks, so a late frame at the end of the loading screen can count as play. A walk log
without it fails.

These frames are listed and not judged:

- The first 60 frames of the process.
- The display rows, where the frame captures run, and the end of the run.

The intro counts, though the Vulkan start on Windows takes a frame capture each second there: the two
household runs of [#117](https://github.com/julian-perge/bustinout-recomp/issues/117) on a quiet PC
had these captures and no late frame in the intro.

No draw may wait for its pipeline from the A that loads the household to the end of the 1200 frames.
[The Windows part](#the-load-of-the-first-household-on-windows) says what a wait is.

The limits were replayed on 110 saved walks of 2026-12-14 and 2026-12-15. 39 pass, 11 pass with a
warning and 60 fail, without the rule for waits:

- 5 in 60: 9 walks with the 40 fps lock reach it, 1 on the cold shader cache of SDK `05fb35f`, 1
  beside a full SDK build and a bad one on macOS. The walks that do not fail have at most 2.
- 6 in play: the walks that do not fail have at most 3. The two bad ones on macOS have 15 and 65.
- 66.7 ms is 4 frames at 60 fps. The warm walks end at 52.7 ms in play, and the stutter of
  [#94](https://github.com/julian-perge/bustinout-recomp/issues/94) starts at 89.2 ms. Any limit
  between the two gives the same verdicts.
- 1000 ms on the loading screen is a guess: a stop that long looks like a hang. No walk failed on it
  alone.

### The gaps before the SDK logged late frames

Before the SDK logged late frames, the mode `gaps` of the old check for macOS walked into the household 3 times
on a warm shader cache (0 shaders compiled, 58 read) and listed the time between the captures of
every 60th frame.

| SDK commit | Loading screen | Worst gap at the load | Worst gap in the rest of the walk |
| --- | --- | --- | --- |
| `bbb84ab` | 8 to 9 captures, 8 to 9 s | 1.244 to 1.252 s | 1.203 to 1.208 s |
| `a84b307` | 4 to 5 captures, 4 to 5 s | 1.235 to 1.255 s | 1.210 to 1.218 s |

At `bbb84ab` the loader thread waited for the D3D lock while the render thread slept for the
frame cap with that lock held. `a84b307` releases the lock before the sleep
([XboxXBERecomp#64](https://github.com/julian-perge/XboxXBERecomp/pull/64)).

The gap at the load was still 17 to 41 ms longer than the worst gap of the rest. The first frame
of the household came 90 to 94 ms after the frame before it, and the capture of the next frame
fell in the same gap. A profile of that frame shows the game's render thread in the game's own
code in the XGRPH section of the XBE, not in the SDK
([#20](https://github.com/julian-perge/bustinout-recomp/issues/20)). The XGraphics work stays as
it is. `gaps` allowed the gap at the load to be up to 0.1 s longer than the worst gap of the
rest.

## macOS, old SDK base

M2 Pro with macOS 27.2.1: the household drew 1850 to 2000 draws per frame at 60.0 fps, which is
the default frame cap (the `perf:` lines of the run's log). Without two changes for macOS
(consecutive draws share one render pass, and a kernel signal wakes only the threads that wait
for that object) the household ran at 12.7 fps ([toolchain.md](toolchain.md#macos-target)).

Sound: a 41.8 s capture of the release build's output through SDL's disk audio driver holds
33.5 s of stereo sound in three blocks, at 0.3 to 3.2 s, 10.2 to 20.5 s and 21.4 to 41.8 s. The
timing fits the two intro movies and the title, but no frame was captured with the audio. The
third block has no run of zero samples longer than 1 ms. Nobody has confirmed audible sound.

## Linux, old SDK base

PC with an AMD GPU (RADV), 2026-10-19:

- The loaded household drew 2176 draws per frame with 0 skipped and 0 dropped draws
  ([black-scene.md](black-scene.md), [status.md](status.md), [playtest.md](playtest.md)).
- Game speed: 1.000 game seconds per real second at a frame cap of 60, at 144 and with no cap.
  With the frame-step fix off (`SIMSBO_NO_STEP=1`) the game ran at 1.112, 2.400 and about 23.3
  times real time ([frame-rate.md](frame-rate.md)).

## The recompiled code

27,492 functions from the patched XBE and 27,491 from the retail XBE
(`generated/game/x86_recomp_stats.txt` after a build). The macOS executable without the game's
translated code is 10.8 MB, and was 22.6 MB with it.
