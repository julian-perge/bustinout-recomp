# Measurements

Frame rates, draw counts and game speed, each with the build and the machine it was measured
on. A number from the old SDK base says so. [sdk.md](sdk.md) has the two bases.

## Windows, current SDK

PC with a Ryzen 9 3950X and an RTX 3090 Ti, release build, no frame cap and no vsync, measured
with `tools/check_windows.sh ab --still --uncapped --draws N` at SDK commit `f6f205a`. The scene
is the household behind its first message (2079 draws per frame).

| Renderer | Frames per second |
| --- | --- |
| Vulkan | 258 |
| Direct3D 12 | 264 |

[XboxXBERecomp#28](https://github.com/julian-perge/XboxXBERecomp/issues/28) has the numbers for
each thread. [#15](https://github.com/julian-perge/bustinout-recomp/issues/15) compares the
MinGW build with the `windows-cross` build: the first start of the MinGW zip takes longer, and
the game runs at the same speed.

## macOS, current SDK

M2 Pro. `tools/check_macos.sh household` on 2026-12-05: 1831 to 2030 draws per frame in the
loaded household. The check proves the draw count and the frame, not the frame rate.

With `XBE_CAPTURE_EVERY=60` the loaded household gave one capture each 1.19 s, so about 50
frames per second with the cost of the captures included. The menus gave 60. The rate without
captures is not measured
([XboxXBERecomp#35](https://github.com/julian-perge/XboxXBERecomp/issues/35)).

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
