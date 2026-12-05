# The Sims: Bustin' Out - Static Recompilation

An unofficial native PC port of the original Xbox release of *The Sims: Bustin' Out* (USA),
produced by statically recompiling the game's x86 XBE with the
[XboxXBERecomp SDK](https://github.com/abilliontokens/XboxXBERecomp) fork (vendored in `sdk/` as a submodule; `git submodule status` prints the fork's commit, and `.gitmodules` names the fork that holds the macOS port).
Windows uses Direct3D 12 and XAudio2; Linux is a native Vulkan and SDL3 build — no Wine.
macOS is a native arm64 build: Vulkan on Metal through MoltenVK, and SDL3. It uses no Wine, no
virtual machine and no Rosetta.

**This branch (`tgp482-sdk`) moves the SDK to TGP482's current `main`.** The `sdk` submodule is the
branch `main` of julian-perge/XboxXBERecomp: TGP482's `main`, the platform code for Linux and
macOS, and TGP482's own Vulkan backend. On macOS, `tools/check_macos.sh household` and `pad` pass on it
(loaded household at 1930 to 1950 draws per frame, 35 of 35 pad states). The rest of this README and
`docs/` still describe the old SDK. On this branch:

- `settings.toml` has the `aspect_ratio`, `ultrawide`, `hdr`, `hdr_paper_white` and `hdr_peak` keys
  (julian-perge/XboxXBERecomp#26). The F1 panel has the Aspect ratio and Ultrawide rows, and on Windows
  the HDR, Paper white and Peak brightness rows. The picture is 16:9, or 4:3 for
  `aspect_ratio = "4:3"`, with black bars where the window has another shape. In borderless mode
  `auto` takes the shape of the display (julian-perge/XboxXBERecomp#54). `hdr` works in the
  Direct3D 12 renderer on Windows. `tools/check_macos.sh display` checks the rows and the picture on
  macOS. `tools/check_windows.sh display` checks them on Windows: the picture after each change in
  Vulkan, and the HDR rows in Direct3D 12, with real HDR10 output when a display runs in HDR.
- The Hor+ hook is back in `src/game/hooks.cpp`: the aspect getter `sub_001287C0` returns
  `app::HostAspect()` to the projection calls. It is off unless `SIMSBO_HORPLUS` is set, and
  `docs/ultrawide.md` says why that switch must stay off. While it is off the Ultrawide row says that
  it has no effect, and a shape wider than 16:9 gets a 16:9 picture with side bars.
  `SIMSBO_NO_WIDE=1` turns the hook off when the switch is on.
- Frame captures use `XBE_CAPTURE_EVERY=<n>` and write one folder for each frame (`final.bmp`,
  `frame.txt`). `XBE_VK_CAPTURE_EVERY`, `XBE_VK_DEBUG_DRAW`, `XBE_NO_UVRECT` and the `perf:` log lines
  of a release build do not exist.
- Point sprites are not drawn on macOS. Texture packs and texture dumps are off outside Windows.
- The Linux build of this branch builds its game code at first start and reaches the title screen
  in a Fedora container with a software Vulkan driver (arm64, and the x64 release tarball under
  emulation). Play on Linux is not tested on this branch. On Windows the native build of `build.bat`
  passes `tools/check_windows.sh all`.

**Status: playable on Linux.** The native Linux build boots, plays the intro movie whole and
correctly proportioned with SDL3 audio, and drives title → main menu → save select → name
entry → Create-a-Sim → save → a loaded, playable household at 2176 draws/frame with 0 skipped
and 0 dropped draws on the final check of the committed build (`docs/black-scene.md`;
`docs/status.md`, `docs/playtest.md`). Game speed is measured at 1.000 game-seconds per real
second at 60, 144 and uncapped fps. The Vulkan allocation-ordering defect in
`UploadAlloc`/`AllocDrawSet` is fixed and proven (`stalealloc 0` over a full boot → household
run, SDK `e809cd4`; `docs/black-scene.md`).

`aspect_ratio = "auto"` presents the aspect the title is actually projecting — 16:9 on any
output 3:2 or wider, because the host answers the console's widescreen flag there, and 4:3 on
a narrower one — so a 16:9 display fills edge to edge with no black bars. A display wider
than 16:9 still gets that 16:9 picture pillarboxed: true Hor+ widening is written but gated
off behind `SIMSBO_HORPLUS` and is **not** safe to enable yet (`docs/ultrawide.md` lists
exactly what is still wrong with it).

What is still untested on Linux: no controller has ever been plugged into the Linux test
machine; saving and reloading through visible play is unproven; and the remaining
cheat rows and the per-call frame-rate consumers in `docs/frame-rate.md` are unproven in play.
Full, evidence-cited state: `docs/status.md`.

**macOS (Apple Silicon): boots to a loaded household.** `./build.sh` on macOS builds a Mach-O
arm64 `SimsBustinOut`, and the game's translated code as `SimsBustinOut.dylib` beside it. A release
has no such library: the first PLAY in the launcher builds it from the player's disc with Apple's
Command Line Tools. `tools/check_macos.sh` starts the game without the launcher
(`XBE_SKIP_LAUNCHER=1`), where the first start builds the library behind a progress window. It
proves these things on the machine it runs on:

- `build`: `./build.sh` exits 0 and the binary is a Mach-O executable built from the XBE in `assets/`.
  It holds no `sub_` symbol of the translated code, loads no library from Homebrew and is built
  for macOS 12.
- `household`: the game walks from the title to a loaded household and holds 1000 or more
  draws per frame. The check saves the frame that reached the screen as `household.png`.
- `pad`: 35 states of an SDL gamepad (each button, each stick direction, each trigger) arrive
  in the XINPUT state that the game reads, and START from that gamepad opens the main menu.
- `display`: in a loaded household the aspect ratio, ultrawide and resolution rows of the F1 panel
  are changed, and after each change the picture in the window has the place and size that the
  settings give it. The panel has no HDR row, and Save writes the rows to `settings.toml`.
- `firststart`: the executable with the `compiler` folder and no library builds the library
  behind its progress window, starts on A from the gamepad, reaches a loaded household, and
  builds nothing on the second start.
- `interrupt`: a quit and a kill in the middle of that build each keep the compiled files, and
  the next start carries on. A `default.xbe` of another release makes the game ask and build
  nothing.
- `tools`: with the Mac's compiler hidden from it, the game asks macOS for the Command Line
  Tools, waits in its window, and builds once they are there.
- `package`: the zip of `./release.sh macos` holds no game files and no game code. Unpacked, it
  names the `xattr` command while macOS still marks it as a download. Without the mark it opens
  its launcher, builds the game code after PLAY, reaches a loaded household, and builds nothing on
  the second PLAY.

Measured on an M2 Pro with macOS 27.2.1: the household draws 1850 to 2000 draws per frame at
60.0 fps, which is the default frame cap. The check proves the draw count and the frame, not
the frame rate; the frame rate is in the `perf:` lines of the run's log. An Xbox Elite
Series 2 controller, paired over Bluetooth (SDL probe before the run), needed no mapping file:
the game opened it as controller 1, and the 24 controls of the Xbox pad that the game reads
arrived in the game's XINPUT state from the real pad (A, B, X, Y, both shoulder buttons, both
triggers, both stick clicks, START, BACK, the D-pad and both sticks in each direction). Sound:
the check runs are muted (`XBE_MUTE=1`). A 41.8 s capture of the release build's output through
SDL's disk audio driver holds 33.5 s of stereo sound in three blocks, at 0.3 to 3.2 s, 10.2 to
20.5 s and 21.4 to 41.8 s. The timing fits the two intro movies and the title, but no frame was
captured with the audio. The third block has no run of zero samples longer than 1 ms. Nobody has
confirmed audible sound yet. Not
tested on macOS: Intel Macs, saving and reloading, long play sessions, cheats, the F1 and F2
panels. The game code
was written for x86, which keeps the order of memory writes between threads. arm64 does not,
so a rare threading fault that the Linux build cannot have is possible.

This repository contains **no game code and no game assets**. It holds tooling, configuration and
host-side glue only. You must supply your own legally acquired copy of the disc.

## The game

| Field | Value |
| --- | --- |
| Title ID | `0x45410043` (EA-67) |
| Region | North America |
| XBE | `default.xbe`, 3,211,264 bytes, SHA-1 `6feea04a12fb134253abe2b5662da634d0048232` |
| Built | 2003-11-13 |
| XDK | 5558 (XAPILIB, XBOXKRNL, LIBCPMT, LIBCMT, D3D8, XGRAPHC, DSOUND, XMV) |
| Kernel imports | 160 |

The build is pinned to this exact XBE. A different region or revision needs its own analysis pass.

The SHA-1 in the table is of an XBE with one changed byte (the media-check patch of
extract-xiso). The unmodified retail XBE of the same disc has SHA-1
`cd46fd3bf40471823076ca795fec9b1feda4f984`. `config/game.toml` holds for both, and the build
hashes the XBE it finds in `assets/`. `docs/xbe-redump.md` has the comparison.

## Status

| Stage | State |
| --- | --- |
| Disc image read and extracted (`tools/xiso_extract.py`) | done — the XBE is in `assets/` |
| XBE identified and analysed (`tools/xbe_info.py`) | done — see the table above |
| XDK build matched against the SDK's signature set | done — `sdk/xdk/5558/` bootstrapped from 5849 (see `docs/status.md`) |
| Repo scaffolded (this repository, Windows + Linux build files) | done |
| `config/game.toml` written by `xbe_symbols` | done — 194 of 242 `[symbols]` named, 48 at `0`, 12 of 12 `[data]` (recounted from the file; the 48 are accounted for in `docs/gap-analysis.md`) |
| Recompilation and native build | done on Linux — 27,492 functions (`generated/game/x86_recomp_stats.txt`); Windows never compiled |
| Kernel import coverage (`tools/kernel_coverage.py`) | done — 160 of 160 (`docs/kernel-coverage.md`) |
| Boot, rendering, audio, saves | boot, intro, menus, Create-a-Sim, audio and a visible playable household proven on Linux (`docs/status.md`, `docs/playtest.md`, `out/shots/house3_house.png`); save/reload through visible play **not proven** |

## Controls

The game itself only ever reads an Xbox pad, so the host translates keyboard and mouse into one
on port 0, and controllers are picked up in the order they are plugged in. This is the host
layer's mapping as `src/common/input_kbm.cpp` implements it. In play, arrows, Space, Esc and
Enter are screenshot-proven (`docs/playtest.md`). On Linux no controller has ever been plugged
into the test machine. On macOS an Xbox Elite Series 2 controller reached the game (see the
macOS status above), and `tools/check_macos.sh pad` checks the whole pad mapping.

| Keyboard / mouse | Pad | In game |
| --- | --- | --- |
| `W` `A` `S` `D` | left stick | walk; menus that read the stick |
| arrow keys | D-pad | menu and dialog navigation |
| mouse, right button held | right stick | camera |
| `Q` / `E` | right stick left/right | rotate the camera |
| `R` / `F` | right stick up/down | zoom the camera in / out |
| mouse wheel | right stick up/down, in pulses | zoom the camera in / out |
| space | A | accept, interact |
| escape, backspace | B | cancel, back |
| `X` / `Y` | X / Y | |
| `Z` / `C` | left / right trigger | |
| `1` / `2` | black / white | |
| enter | Start | "press Start", pause menu |
| tab | Back | |
| shift / ctrl, middle mouse | left / right stick click | |

Keys are read only while the game window has focus. While the F1 settings panel is up it owns
the keyboard and the mouse and the game sees neither.

## Settings, F1 / F2 overlay

The launcher opens before the game. Choose a preset or change a setting, choose the game disc, then
press **PLAY**. PLAY writes `settings.toml` and starts the game. The first PLAY builds the game code,
and the launcher shows the progress. The launcher has the plain look of the SDK.
To start straight into the game, turn on **Skip the launcher** on the Launcher page of the launcher
(`skip_launcher` in `settings.toml`). Hold Shift, or Back on a controller, while the game starts to
see the launcher again.

**F1** opens the host settings panel (display mode, resolution, aspect ratio, ultrawide,
vsync, frame cap, render scale, anisotropic filtering, HDR on Windows, and the **Cheats**
section) and **F2** the frame-time graph. In the F1 panel the **Resolution** control is
greyed out in borderless mode — borderless always follows the display it is on, so no
chosen resolution can apply there; it is editable in windowed and fullscreen, and the
stored value survives a mode switch (`src/common/overlay.cpp`, superproject `4fae9fc`).
**F3** captures a frame when `XBE_CAPTURE_DIR` is
set (see below). Settings are kept in `settings.toml` beside the executable
(`src/common/game_info.cpp`: `.settings = "settings.toml"`); the first run also creates
`logs/` and `hdd/` (where saves go) beside it. Keys read by
`sdk/runtime/app/settings.cpp` (defaults from `sdk/runtime/app/app.h`):

| Key | Values / default |
| --- | --- |
| `display_mode` | `fullscreen` / `borderless` / `windowed` (default `borderless`) |
| `width`, `height` | output size in pixels; `0` = desktop mode (default) |
| `render_percent` | render scale as a percent of the output height (default `100`) |
| `fps_cap` | frame-rate cap; `0` = unlimited (default `60`) |
| `vsync` | `true` / `false` (default `true`) |
| `anisotropic_filtering` | `0` = as the game asks (default) |
| `aspect_ratio` | `auto` (default), `4:3`, `16:9`, `16:10`, `21:9`, `32:9` — on Vulkan this sets only the aspect the finished picture is presented at (`PresentSrcAspect()` in `sdk/runtime/gpu/vulkan.cpp`); `auto` presents at the title's own 4:3 |
| `ultrawide` | `true` (default) / `false` — on Linux/Vulkan this has **no visible effect today**: the factor is computed in `sdk/runtime/app/settings.cpp` and read by the Vulkan backend for logging only, the frame target is never widened, and the picture stays pillarboxed at the presented aspect (see `docs/ultrawide.md`). The widening path exists only in the never-compiled D3D12 backend |
| `hdr`, `hdr_paper_white`, `hdr_peak` | Windows/D3D12 only: `off` (default) / `auto` / `on`; paper white default `200`, peak `0` = display maximum |
| `join_ip` | system-link co-op host address (empty by default) |

The F1 panel's **Cheats** section enters the game's own pad codes the game's own way
(`docs/cheats.md`); Give Money has been entered in play through the game's own setter
(log: `cheats: entered Give Money (code 1): on, the game's cheat mask is now 02`,
`out/shots/ui2.log`). The other rows are not yet exercised in play.

## Diagnostic environment variables

| Variable | Effect |
| --- | --- |
| `XBE_PERF=1` | per-second `perf:` log lines (fps, draws, upload, clears) mirroring the D3D12 backend (`sdk/runtime/core/diag.h`) |
| `XBE_VK_DEBUG=1` | Vulkan validation layer (`VK_LAYER_KHRONOS_validation`) + debug-utils messenger (`sdk/runtime/gpu/vulkan.cpp`) — **⚠ WARNING: do not use on this machine. It hard-froze the whole machine twice (journal ends 06:47:47 in run `fix1` and 12:50:29 in run `house5`), each less than 0.5 s after a periodic frame capture, with no kernel message (the boot command line has `nowatchdog`). No run without the validation layer has ever frozen. Use logging and the capture dumps (`XBE_PERF`, `XBE_CAPTURE_DIR`, `XBE_VK_CAPTURE_EVERY`, `XBE_VK_DEBUG_DRAW`) instead.** |
| `XBE_CAPTURE_DIR=<dir>` | where F3 frame captures and periodic front-buffer dumps are written (`sdk/runtime/core/diag.h`) |
| `XBE_VK_CAPTURE_EVERY=<n>` | dump the guest front buffer every *n* presents into `XBE_CAPTURE_DIR` (`sdk/runtime/gpu/vulkan.cpp`) |
| `XBE_MUTE=1` | silence SDL audio output for capture/benchmark runs (`sdk/runtime/audio/sdl_audio.cpp`) |
| `XBE_NO_SHADER_CACHE=1` | the Vulkan renderer neither reads nor writes `shadercache/` beside the binary, so every start compiles its shaders and pipelines again (`sdk/runtime/core/diag.h`) |
| `SIMSBO_NO_STEP=1` | disable the frame-step fix in `src/game/hooks.cpp`: the stock 1/60 s quantiser runs untouched, so game speed is tied to frame rate as on the console at high fps |
| `XBE_VK_DEBUG_DRAW=1` | full per-draw Vulkan dump (`sdk/runtime/gpu/vulkan.cpp`) |
| `XBE_CAPTURE_PROBE=<x>,<y>` | F3 capture probe point, as fractions of the presented picture's width and height: the capture lists clears/draws that changed that pixel (`sdk/runtime/core/diag.h`) |
| `XBE_NO_UVRECT=1` | disable the UV-rect clamp for 2-D sprite quads, for bisecting a texture seam (both backends: `sdk/runtime/gpu/vulkan.cpp`, `sdk/runtime/gpu/d3d12.cpp`) |
| `XBE_STATE_VERIFY=1` | render-thread state tracking compares every state piece each frame and logs changes no dirty mark covered (`sdk/runtime/gpu/render_thread.cpp`) |
| `XBE_NO_STATE_DIRTY=1` | render-thread state tracking compares every state piece each frame, as before the dirty marks (`sdk/runtime/gpu/render_thread.cpp`) |
| `XBE_NO_DRAW_REUSE=1` | the Vulkan and Direct3D 12 renderers set all the state of every draw again, as before a draw reused what the last one set (`sdk/runtime/core/diag.h`) |
| `SIMSBO_AUTOSTART=1` | scripted pad self-test on port 0 (blind Start/Up/A cycle; `src/common/game_info.cpp`) — it never finishes name entry, so it cannot reach a household unattended |
| `SIMSBO_STEP=<file>` | step mode: each token written to the file is one burst of pad-0 pulses (`src/common/game_info.cpp`) |

Unset is the normal path. Presence alone switches most of these on (any value, including
`"0"`); the exceptions are `XBE_MUTE` and the `SIMSBO_NO_*` switch in `src/game/hooks.cpp`,
which treat `"0"` as off (`sdk/runtime/audio/sdl_audio.cpp`, `src/game/hooks.cpp`).

## Layout

```
assets/        your disc image and/or the files extracted from it (never committed)
cmake/         windows-cross.cmake - clang + xwin toolchain for building the Windows release on Linux
config/        game.toml - the recompiler config written by xbe_symbols, then hand-corrected
docs/          analysis and bring-up notes
sdk/           XboxXBERecomp SDK checkout (recompiler, runtime, XDK HLE, renderers)
src/common/    host-side code shared by every game on this engine family
src/game/      hooks and overrides for recompiled functions (excluded from the host glob)
tools/         xiso_extract.py (XDVDFS reader), xbe_info.py (XBE reader),
               kernel_coverage.py (kernel import coverage), env.bat (toolchain PATH)
generated/     recompiler output (never committed)
```

## Build it from source

You supply the game: the USA Xbox release, in one of two supported shapes:

- the whole disc image (`.iso`) on its own in `assets/`, or
- the fully extracted files in `assets/` (`default.xbe` plus every other file from the disc).

> **Warning:** a folder holding only `default.xbe` is the one shape that does **not** work.
> The build needs `assets/default.xbe` there (to hash and recompile it) while the game needs
> its data files, so that folder alone leaves the title with nothing to load and it will
> report a dirty or damaged disc. Either extract the full image into `assets/` or leave the
> `.iso` itself in `assets/`.

1. Put your disc image in the repository root, or `default.xbe` plus the files extracted from
   it in `assets/`.
2. Extract it:
   ```
   uv run tools/xiso_extract.py info    "<your>.iso"
   uv run tools/xiso_extract.py extract "<your>.iso" assets
   ```
3. Check that the XBE is the one this configuration targets:
   ```
   uv run tools/xbe_info.py assets/default.xbe
   ```
   The SHA-1 must match the table above.
4. Build for your platform:

   **Windows** (Direct3D 12 / XAudio2). The release zip of the `windows-cross` build on Linux
   (commands in `docs/toolchain.md`) boots to the title on Windows 10. On a Windows PC:
   ```
   tools\env.bat
   build.bat
   ```
   `build.bat` configures the `release` preset, builds `xbe_symbols`, writes
   `config/game.toml` from the XBE and the SDK's XDK signatures, then recompiles the XBE and
   builds `SimsBustinOut.exe` into `out/build/release`. `release.bat` packs that exe with the
   README, the SDK's `THIRD_PARTY.txt` and an empty `assets/` folder into `SimsBustinOut.zip`.
   `tools/check_windows.sh`, run from MSYS2 or Git Bash, proves the build on that PC: `build`
   tests that the exe was made from your XBE, `household vulkan` and `household d3d12` walk a
   new game into a loaded household and test the frame it presents, and `perf` reads the frame
   times there.

   **Windows with MinGW** (the same Direct3D 12 / XAudio2 game, built with nothing from Visual
   Studio). In the MSYS2 UCRT64 shell:
   ```
   pacman -S --needed mingw-w64-ucrt-x86_64-clang mingw-w64-ucrt-x86_64-lld \
       mingw-w64-ucrt-x86_64-cmake mingw-w64-ucrt-x86_64-ninja mingw-w64-ucrt-x86_64-7zip
   ./build.sh
   ```
   In that shell `build.sh` takes the `mingw-release` preset and builds `SimsBustinOut.exe` into
   `out/build/mingw-release` with the clang, `ld.lld` and `llvm-dlltool` of MSYS2. The exe links
   the C++ runtime statically and imports only DLLs of Windows. `./release.sh mingw` packs
   `SimsBustinOut-win64-mingw.zip`: the exe, the DXC DLLs, the README, `THIRD_PARTY.txt`, an empty
   `assets/` folder and the `compiler` folder, without `SimsBustinOut.dll`. The compiler folder holds
   `clang.exe` and `ld.lld.exe` of MSYS2 and the MSYS2 DLLs that they load (about 220 MB unpacked,
   most of it libLLVM), and the first start builds the game code with them. The zip needs no
   Visual C++ redistributable. Its first start takes longer than the one of the `windows-cross`
   zip, and the game runs at the same speed (the numbers are on julian-perge/bustinout-recomp#15).

   **Linux** (native Vulkan + SDL3, no Wine):
   ```
   ./build.sh
   ```
   `build.sh` does the same job with the `linux-release` preset and builds
   `SimsBustinOut` into `out/build/linux-release`. Pass a preset name to override it, e.g.
   `./build.sh linux-debug`. You need clang, cmake and ninja on `PATH`, plus SDL3 and the
   Vulkan headers and loader for your distribution. Run it from beside the binary with the
   `assets/` rule above satisfied, e.g. `XBE_PERF=1 ./out/build/linux-release/SimsBustinOut`.
   `./release.sh` packs that binary with the README, the SDK's `THIRD_PARTY.txt` and an
   empty `assets/` folder into `SimsBustinOut-linux-x64.tar.zst`. The build also makes
   `SimsBustinOut.so`, the game's translated code. The tarball leaves it out and carries the
   `compiler` folder, with `clang` and `ld.lld` of LLVM's Linux release, and the first start
   builds the library from the player's disc.

   **macOS** (Apple Silicon, native arm64, Vulkan on Metal through MoltenVK + SDL3):
   ```
   brew install cmake ninja vulkan-loader vulkan-headers molten-vk
   ./build.sh
   ```
   On macOS `build.sh` takes the `macos-release` preset and builds `SimsBustinOut` and
   `SimsBustinOut.dylib` into `out/build/macos-release`. clang comes from the Xcode command
   line tools. CMake downloads and builds SDL3 and glslang itself, and links both statically.
   Start the game with `./out/build/macos-release/SimsBustinOut`.
   `tools/check_macos.sh` (modes `build`, `household`, `pad`, `display`, `firststart`, `interrupt`,
   `tools`, `package`) checks the result; every mode but `build` needs `uv` and starts the
   game for some minutes. `./release.sh macos` packs `SimsBustinOut-macos-arm64.zip`: the
   executable and the `compiler` folder, without the library.

   Either way, the first build is long: it compiles one C++ function per guest function
   (27,492 of them from the pinned XBE and 27,491 from the unmodified retail XBE, `generated/game/x86_recomp_stats.txt`). `config/game.toml` is already
   written and committed for this XBE, so step 4 does not need to regenerate it.

5. Publish a release of this fork with
   `uv run tools/release/release.py publish <tag> --windows-zip <zip>`, e.g. `v0.1.0-jp.1`, on a
   Mac. `tools/release/README.md` has the steps. The zip comes from `release.bat` on a Windows
   PC, or from `./release.sh windows` on Linux after a build of the `windows-cross` preset
   (`docs/toolchain.md`). The script runs `tools/check_macos.sh all`, packs the macOS zip, and
   builds and packs the Linux tarball in an amd64 container on the podman machine
   (`tools/release/Containerfile.linux`). With `--no-macos`, the script runs on a Linux x64
   machine instead: it leaves the macOS zip out and builds the Windows zip and the Linux tarball
   there. `--mingw-zip <zip>` adds the zip of `./release.sh mingw` as one more package. No package
   carries translated game code: each
   executable builds it from the player's disc at first start. The script checks each package
   against the lists in `tools/release/` (file list, the XBE SHA-1 in the executable, the
   libraries it loads, no game files), and checks that the macOS and Linux executables hold no
   `sub_` symbol and are below 16 MB. It also checks that no ELF file of the Linux tarball asks
   for a newer glibc or libstdc++ than Ubuntu 22.04 has, so the tarball runs on Ubuntu 22.04,
   Debian 12 and newer distributions. Then it tags, pushes the tag and publishes a GitHub release
   with the three packages and `SHA256SUMS.txt`. `--dry-run` prints the git and gh commands of that
   last step instead of running them, `package` in place of `publish` stops after the checks, and
   `--record` writes the lists from new packages for review.

## Working on the port

- Never edit anything in `generated/`; it is rewritten on every recompile.
- Behaviour changes go in `src/game/` as `X86_FUNC(sub_XXXXXXXX)` overrides (call
  `__imp__sub_XXXXXXXX` for the original) or as `[[hook]]` entries in `config/game.toml`.
- Analysis mistakes are corrected in `config/game.toml` with `[[function]]`, `[[switch]]` and
  `[xbe] data_ranges`.

## Legal

Bring your own disc. Do not commit or distribute the XBE, the disc image, extracted assets, or
any key material. `assets/`, `generated/`, `*.iso` and `out/` are ignored by git for that reason.
The SDK is MIT licensed; see `sdk/LICENSE` and `sdk/THIRD_PARTY.txt`.
