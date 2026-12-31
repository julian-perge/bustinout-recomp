# Build, check and release

How to build the port from source, check it and change it. The player steps are in the
[README](../README.md).

## The disc

| Field | Value |
| --- | --- |
| Title ID | `0x45410043` (EA-67) |
| Region | North America |
| XBE | `default.xbe`, 3,211,264 bytes |
| Built | 2003-11-13 |
| XDK | 5558 (XAPILIB, XBOXKRNL, LIBCPMT, LIBCMT, D3D8, XGRAPHC, DSOUND, XMV) |
| Kernel imports | 160 |

`config/game.toml` is written for this XBE. Another region or revision needs its own analysis.

Two images of this XBE exist, and `config/game.toml` holds for both:

- SHA-1 `cd46fd3bf40471823076ca795fec9b1feda4f984`: the unmodified retail XBE. The check scripts
  expect this one.
- SHA-1 `6feea04a12fb134253abe2b5662da634d0048232`: the same XBE with one changed byte, the
  media-check patch of extract-xiso.

The build hashes the XBE that it finds in `assets/`. The launcher asks before it starts an XBE
that the build does not know, and that XBE will most likely crash.
[xbe-redump.md](xbe-redump.md) has the comparison.

## Build

You supply the game: the USA Xbox release, in one of two shapes:

- the whole disc image (`.iso`) on its own in `assets/`, or
- the fully extracted files in `assets/` (`default.xbe` plus every other file from the disc).

> **Warning:** a folder that holds only `default.xbe` does **not** work. The build needs
> `assets/default.xbe` to hash and recompile it, and the game needs its data files. With the XBE
> alone the game has nothing to load and reports a dirty or damaged disc.

1. Clone with the SDK: `git clone --recurse-submodules https://github.com/julian-perge/bustinout-recomp`.
2. Extract your disc image:
   ```
   blood run recomp.main -- disc info    "<your>.iso"
   blood run recomp.main -- disc extract "<your>.iso" assets
   ```
3. Check that the XBE is one of the two above:
   ```
   blood run recomp.main -- xbe info assets/default.xbe
   ```
4. Build for your platform.

The first build is long: it compiles one C++ function for each function of the game (27,492 of
them from the patched XBE and 27,491 from the retail XBE, `generated/game/x86_recomp_stats.txt`).
`config/game.toml` is committed for this XBE, so the build does not write it again.

`build.sh` and `build.bat` only name the game. `build.sh` and `build.bat` of the SDK do the work, so
a clone without the submodule `sdk` does not build. The build needs no
[Blood](https://github.com/anomalyco/blood), but the tools and the checks need Blood 0.0.28 on `PATH`.
The build scripts write the compiler to `built_with.txt` in the build folder, and build everything again when
that file is missing or names another compiler.

### Windows

Direct3D 12, Direct3D 11 and Vulkan, with XAudio2. On a Windows PC with Visual Studio (the C++
workload and "C++ CMake tools for Windows"):

```
.\build.bat
```

`build.bat` takes the clang of Visual Studio, else the first `clang++` on `PATH` for `x86_64-pc-windows-msvc`.
It names the compiler, or offers to install one, configures the `release` preset, then recompiles the XBE and builds
`SimsBustinOut.exe` into `out/build/release`. `release.bat` packs that exe with the
README, the SDK's `THIRD_PARTY.txt` and an empty `assets/` folder into `SimsBustinOut.zip`.

The release zip is built on Linux with the `windows-cross` preset (clang and xwin).
[toolchain.md](toolchain.md#windows-target) has the commands.

After the build, `build.bat` asks "Play now?" when its input is a console and `CI` is not set. No answer in
10 minutes counts as no.

### Windows with MinGW

The same game, built with nothing from Visual Studio. In the MSYS2 UCRT64 shell:

```
pacman -S --needed mingw-w64-ucrt-x86_64-clang mingw-w64-ucrt-x86_64-lld \
    mingw-w64-ucrt-x86_64-cmake mingw-w64-ucrt-x86_64-ninja mingw-w64-ucrt-x86_64-7zip
./build.sh
```

In that shell `build.sh` takes the `mingw-release` preset and builds `SimsBustinOut.exe` into
`out/build/mingw-release` with the clang, `ld.lld` and `llvm-dlltool` of MSYS2. The exe links
the C++ runtime statically and imports only DLLs of Windows. `./release.sh mingw` packs
`SimsBustinOut-win64-mingw.zip`: the exe, the DXC DLLs, the README, `THIRD_PARTY.txt`, an empty
`assets/` folder and the `compiler` folder, without `SimsBustinOut.dll`. The compiler folder
holds `clang.exe` and `ld.lld.exe` of MSYS2 and the MSYS2 DLLs that they load (about 220 MB
unpacked, most of it libLLVM), and the first start builds the game code with them. The zip needs
no Visual C++ redistributable. Its first start takes longer than the one of the `windows-cross`
zip, and the game runs at the same speed
([#15](https://github.com/julian-perge/bustinout-recomp/issues/15) has the numbers).

### Linux

Vulkan and SDL3, no Wine:

```
./build.sh
```

`build.sh` takes the `linux-release` preset and builds `SimsBustinOut` into
`out/build/linux-release`. Pass a preset name to override it, for example
`./build.sh linux-debug`. You need clang, cmake and ninja on `PATH`, plus SDL3 and the Vulkan
headers and loader of your distribution. `./release.sh` packs the binary with the README, the
SDK's `THIRD_PARTY.txt` and an `assets/` folder that holds only `PUT_YOUR_GAME_HERE.txt` into
`SimsBustinOut-linux-x64.tar.zst`.
The build also makes `SimsBustinOut.so`, the game's translated code. The tarball leaves it out
and carries the `compiler` folder, with `clang` and `ld.lld` of LLVM's Linux release, and the
first start builds the library from the player's disc.

### macOS

Apple Silicon, native arm64, Vulkan on Metal through MoltenVK, and SDL3:

```
brew install cmake ninja vulkan-loader vulkan-headers molten-vk
./build.sh
```

On macOS `build.sh` takes the `macos-release` preset and builds `SimsBustinOut` and
`SimsBustinOut.dylib` into `out/build/macos-release`. clang comes from the Xcode command line
tools. CMake downloads and builds SDL3 and glslang itself, and links both statically. Start the
game with `./out/build/macos-release/SimsBustinOut`. `./release.sh macos <tag>` packs
`SimsBustinOut-<tag>-macos-arm64.zip`: the app with its own compiler and MoltenVK, without the
library. The first run builds that compiler, which takes about 10 minutes.
[macos.md](macos.md) has the details.

## Checks

Each check prints PASS or FAIL lines and exits 0 only when every criterion passed. The game
checks start the game muted (`XBE_MUTE=1`) and write their evidence to `out/evidence`.

Run `speed` separately on macOS, Windows or Linux. It walks a new game at 60 fps with V-Sync
off. The clock jumps when the dream ends ([#164](https://github.com/julian-perge/bustinout-recomp/issues/164)),
so the check waits for the first morning message before changing limits in the F1 panel.
At each limit it reads the HUD minute through the bridge for at least 40 seconds of play.
It closes messages with A and skips the paused time.
The HUD reads the minute at `[0x3DCE94]+0x42A`. `DrawHUD` calls `sub_000C0420`, which passes
index 5 to `sub_001E9680` for the minute at offset `0x420 + 2 * 5`.
The HUD rate must stay within 1% of the rate at 60 fps. Each complete five-second interval in
the log must show 0.99 to 1.01 game seconds per real second. The clock of the sound scripts at
`[0x3DFDC0]+0x14` must run within 5% of the measured frame rate, or of 60 a second above 60 fps
([#176](https://github.com/julian-perge/bustinout-recomp/issues/176)). The check takes the median of
5 windows of about 1 second. A missing reading fails the check.

After the last limit the check quits from the pause menu to the main menu and starts Free Play, in the
same process. Free Play begins with a vehicle trip, and the bus drives while the menu "Places to Go" is
open. At the limits 60 and 240 the check waits for a new shot of the camera. It then reads the number at
`[0x321810]` two times, about 0.7 seconds apart. That number starts at 72 and must fall by 60 a second
within 5% ([#176](https://github.com/julian-perge/bustinout-recomp/issues/176)). The check takes the
median of 5 shots. A trip that does not start fails the check.

At the limit 240 the check then chooses the first place, enters its house and waits until the vehicle
arrives. The game keeps the distance at which the braking began at `[0x309A04]`, and the part of it that
is left at `[0x321824]`. Their product is the distance that the vehicle jumps at the end. It must be at
most 0.025 units, the limit of the game's own code at 60 fps
([#176](https://github.com/julian-perge/bustinout-recomp/issues/176)). Julian accepted that limit, and the 5% of the
two rates above, on 2026-12-29. Without the fix the distance was 0.298 at 220 fps in one run on the Mac.

### tools/check_macos.sh

`tools/check_macos.sh [build|speed|household|pad|firststart|interrupt|update|tools|package|all]`.
Every mode but `build` needs `uv` and starts the game for some minutes. The checks start the game
without the launcher (`XBE_SKIP_LAUNCHER=1`), except `package`. The first start of `firststart`
sets `skip_launcher = true` in `settings.toml` instead, which keeps the ready page of the
first-start build. `SIMSBO_BIN` names another program for `household`, `speed` and `pad`, such as the one
in the app of a release.

The modes that reach a household (`household`, `speed`, `package` and `ab`) walk there the same way.
`tools/household_walk.py` presses buttons through the game's bridge (`XBE_BRIDGE=1`,
`recomp bridge` of the SDK) until a named state of `tools/states.toml` holds, so no press lasts a
set time. START skips the intro movies, and the walk waits for the first message of the
household. `ab` loads the family that `household` saved, the other modes make one. Each walk
writes its bridge calls to `<name>-walk.log` in the evidence folder, and a FAIL line names the
state that did not match.

- `build`: `./build.sh` exits 0 and the binary is a Mach-O executable built from the XBE in
  `assets/`. It holds no `sub_` symbol of the translated code, loads no library from Homebrew and
  is built for macOS 12.
- `household`: one start of the game carries every criterion that needs a household. The game
  starts in a 1280x720 window with `XBE_PERF=1`, `XBE_STATE_VERIFY=1`, `SIMSBO_PANEL` and
  `XBE_CAPTURE_PRESENT=1` and its frame captures paused. `$SIMSBO_SETTINGS` does not apply.
  - The walk goes from the title of a new game to a loaded household. The frame that
    `recomp bridge frame` takes at the first message is a picture, not a black or flat screen
    (`household.png`). Then A closes the message, and the household runs 1200 frames.
  - Scene: one frame capture of the running household after those 1200 frames has at least 1800
    draws (a complete scene has about 2080) and is a picture, not a black or flat screen
    (`household-scene.png`). The check counts the draws in `frame.txt`, because the count in the
    `perf:` lines also has the draws that the renderer dropped.
  - Frames on time: the game logs each late frame. 5 late frames in any 60 fail, in the menus, on
    the loading screen and in play. Play lasts from the end of the loading screen to the end of the
    1200 frames, and 6 late frames in all or one of 66.7 ms or more fail there too. On the loading
    screen one late frame fails only from 1000 ms. A `WARN` line does not fail the check: it names
    any other late frame in play, and one of 66.7 ms or more in the menus or on the loading screen.
    A log with no late frame line fails (an SDK older than `05fb35f`), and so does a walk log that
    does not say when play began.
  - No waits: a wait is a draw whose pipeline the render thread built or waited for. The log has
    0 waits from the A that loads the household to the end of the 1200 frames. A log with no count
    of waits fails (an SDK older than `18ca66d`). A draw whose own pipeline is not built yet is a
    stand-in draw, and the check prints how many there were
    ([XboxXBERecomp#88](https://github.com/julian-perge/XboxXBERecomp/issues/88)).
  - The shader cache can be cold or warm: the limits are the same, and the check prints how many
    shaders the run compiled.
  - `household-frames.txt` lists every late frame of the run with the part of the run it fell
    in. [performance.md](performance.md#the-frame-rule-of-household) has the rule and the
    measurements behind the numbers.
  - Draw state marks: the log names no change of draw state that no mark covered.
  - Display rows: the frame captures start again, and the aspect ratio, ultrawide and resolution
    rows of the F1 panel are changed. After each change the picture in the window has the place
    and size that the settings give it (`display/`). The panel has no HDR row and names
    `fps_cap = 1` as RecompLauncher does, and Save writes the rows to `settings.toml`.
    `display/02-panel.png` shows the panel with its Quit game button.
  - Mouse cursor: the `cursor` field of `recomp bridge status` is false while the panel is closed, true
    while it is open and false after it closes. The calls go to `household-cursor.log`.
  - Icon: the log has the line `icon: title image 128x128`.
  - Exit: the panel command `quit` ends the game within 8 seconds, with exit code 0 and the log line
    `Exit (0)` ([#176](https://github.com/julian-perge/bustinout-recomp/issues/176)). It does what the
    Quit button does after its question. The check does not click the button.
- `pad`: 35 states of an SDL gamepad (each button, each stick direction, each trigger) arrive in
  the XINPUT state that the game reads, and START from that gamepad opens the main menu.
- `firststart`: the executable with the `compiler` folder and no library builds the library
  behind its progress window, starts on A from the gamepad, reaches the main menu through its
  bridge (`firststart-menu.png`), and builds nothing on the second start.
- `interrupt`: a quit and a kill in the middle of that build each keep the compiled files, and
  the next start carries on. A `default.xbe` of another release makes the game ask and build
  nothing.
- `update`: after a first start, files of the compiler folder are changed, as when a newer
  release is unpacked over the game. The game compiles one file again for a new build of the
  executable, and every file for a changed header.
- `tools`: with Apple's developer tools and Homebrew hidden from it, the app of
  `./release.sh macos` builds the game code with its own compiler and starts the game with its own
  MoltenVK.
- `package`: `release.py check` accepts the zip of `./release.sh macos`. Unpacked, the app opens its
  launcher, where a script clicks through the pages. After PLAY it builds the game code and reaches a
  loaded household. The second PLAY builds nothing, and the signature of the app is still valid.

- `all`: the modes above in this order. Each walk into the household adds a line to
  `out/check/walks.txt` (`SIMSBO_WALKS`), and the round fails when it walked into the household
  more than 2 times: a new criterion that needs a household goes into `household`.

One mode measures and is not part of `all`. It takes the options of
`tools/macos_drive.py ab --help`, and `--label NAME` names its evidence files.

- `ab`: the game starts on a copy of the save that `household` left in `out/check/household`
  (`$SIMSBO_SAVE_DIR` names another stage folder), goes into the saved household and waits for
  its first message, which stops the scene. Then the code from before the two speed-ups of
  [XboxXBERecomp#28](https://github.com/julian-perge/XboxXBERecomp/issues/28) and the code with
  them run in turns in that one game, so both draw the same frames. The medians of both go to
  `ab-<label>.json`, with a frame from before the measurement and one from after each turn
  (`ab-<label>-frame-<n>.png`) and the game log (`ab-<label>.log`). `--still` fails the run when
  the draw list of a later frame differs from the first, or more than 0.5 percent of its pixels
  do. `--draws N` fails it when the scene is more than 1 percent from N draws per frame (2078
  here). A run also fails when the windows of one code do not agree (their medians of `state`
  or `draw` differ by more than 0.2 ms and 15 percent): other work on the machine was in the
  numbers.

`tools/macos_drive.py` does the work of each mode but `build`. It keeps the game's windows out
of focus.

### tools/check_windows.sh

`tools/check_windows.sh [build|speed|household [vulkan|d3d12|d3d11]|launcher|perf|ab|all]`, from MSYS2 or
Git Bash after `build.bat`. The modes walk into a household as the macOS ones do; `perf`, `ab` and
the Direct3D 12 start of `household` load a saved family.

- `build`: `out/build/release/SimsBustinOut.exe` exists, was made from `assets/default.xbe` and
  has its game code DLL beside it.
- `household`: two starts of the game carry every criterion that needs a household, each in a
  1280x720 window. In each the frame that `recomp bridge frame` takes at the first message is not
  black (`household-<renderer>.png`), and the log shows that the game draws with that renderer.
  A closes the message, and the household runs 1200 frames: in Vulkan before the rows are changed,
  in Direct3D 12 after it, because the panel is see-through and its pictures there need the still
  scene behind the open message. The frame captures are paused during the walk and those frames.
  - Scene: in each start, one frame capture after the 1200 frames must pass the same test as on
    macOS, at least 1800 draws and a picture (`household-scene-<renderer>.png`).
  - Vulkan: the intro movie must fill the window, and a new game is walked into the household,
    which saves the family in `out/check/household/vulkan`. The Aspect ratio, Ultrawide,
    Resolution and Display mode rows of the F1 panel are changed. After each change the presented
    picture must have the place and size that the settings give it. What the Ultrawide row says
    decides what a shape wider than 16:9 must show.
  - Frames on time and no waits in Vulkan: the same rules and limits as on macOS, on a cold and on
    a warm shader cache. The intro counts as menus. The game window stays on top of the others
    while it is measured, without the focus.
  - Direct3D 12, on a display that Windows runs in HDR when there is one: the walk loads the family
    that the Vulkan start saved. It does not make a family with a new game in Direct3D 12. The HDR
    rows are changed: the log and the HDR row must follow each change, and on an HDR display the
    white level in the log must follow Paper white and Peak brightness.
  - Frames on time in Direct3D 12: the limits of the other starts
    ([#97](https://github.com/julian-perge/bustinout-recomp/issues/97)), where the HDR rows do not
    count. There is no rule for the waits: a draw waits for each pipeline that no earlier run made.
    The check prints how many shaders the run compiled. With a cold shader cache the compiles make late frames:
    the check fails and says that the cache was cold. Run the mode again then.
  - `household-frames-<renderer>.txt` lists every late frame of a start, and a log with no late
    frame line or a walk log that does not say when play began fails.
    [performance.md](performance.md#the-load-of-the-first-household-on-windows)
    has the measurements.
  - Mouse cursor, icon and exit, at the end of the Direct3D 12 start: Windows must show the mouse
    cursor over the game window only while the panel is open. The check moves the real pointer to
    the middle of the window for some seconds and then puts it back, so do not move the mouse then.
    The log must have the line `icon: title image 128x128`, and the window must have a small and a
    big icon. The panel command `quit` must end the game as on macOS.
  - In each renderer Save must write the rows to `settings.toml`. The pictures of the rows go to
    `display/` in the evidence folder, the walks to `household-walk-<renderer>.log` and the game
    logs to `household-<renderer>.log`.
- `household <renderer>`: one new game walk in that renderer (`vulkan`, `d3d12` or `d3d11`),
  with the same picture test, the scene test on a frame capture behind the open message, and no
  list of late frames. The family is saved in
  `out/check/household-<renderer>`.
- `launcher`: the game starts as a fresh unzip does, with no `settings.toml`, and opens its
  launcher. A script (`--launcher-script`) takes the disc away and chooses it again, picks each
  preset and expects the values it sets, changes the two settings of the Controls page and the
  window settings, and presses PLAY on the virtual controller. The logo, the background and the
  loading picture must come from the disc, the home page must change when the disc is taken away,
  and `launcher/` must hold style sheets, fonts and their licence texts only. After PLAY the `settings.toml` must
  hold what the launcher showed, and the game must reach the main menu through its bridge, where
  the frame is not black (`launcher-menu.png`). It does not walk into a household, so it does not
  prove that a household loads after PLAY. The pictures of the launcher go to the evidence
  folder as `launcher-*.png`.
- `perf <renderer> <label>`: the game starts on a copy of the save of the Vulkan start of
  `household` (`$SIMSBO_SAVE_DIR` names another stage folder), goes into the household and
  waits behind its first message. The check reads the `perf:` lines of the log and writes their
  median, lowest and highest value to `perf-<label>.json`.
- `ab <renderer> <label>`: the same start. Two versions of the draw code then run in turns in
  that one game, so both draw the same frames. Some starts land on a frame with 1975 draws where
  the others have about 2078. `--draws 2078` keeps such a run and also gives its medians scaled
  to 2078 draws, and it fails a run more than 20 percent away from 2078.
- `all`: `build`, `household` and `launcher`. Each walk into the household adds a line to
  `out/check/walks.txt` (`SIMSBO_WALKS`), and the round fails when it walked into the household
  more than 2 times: a new criterion that needs a household goes into `household`.

The head of the script lists the options of `perf` and `ab`. `tools/windows_drive.py` does the
work.

### recomp check

`recomp check` of the SDK runs every mode on Linux, and `build` on all three systems. The other modes
of macOS and Windows are still in the two scripts above, and `recomp check` refuses them with exit
code 2. Commit first, and start a mode in the root of this repository with Blood 0.0.28:

```
blood run recomp.main -- check build
blood run recomp.main -- check household
blood run recomp.main -- check speed
blood run recomp.main -- check all
```

- `build`: `./build.sh` or `build.bat` exits 0, and the program was built from the XBE in `assets/`. On
  Linux it is an x86-64 ELF executable that holds no `sub_` symbol, and its link takes no object file
  of the translated code. On macOS and Windows the rules are those of `build` in the two scripts.
- `household`, on Linux with a desktop session: the game starts on an empty hard disk and walks a new
  game into a loaded household. The frame at the first message is a picture, not a black or flat
  screen (`household.png`). Then A closes the message, and the household runs 1200 frames. The check
  prints the late frames and has no limit for them, and it has no test of the draw state marks or of
  the display rows. The panel must open within 10 seconds, and its picture must follow within 15. The
  mouse cursor, the icon and the exit are checked as on macOS. The icon also passes when the log says that the desktop does not support `xdg_toplevel_icon_v1`, as
  GNOME on Wayland does not ([#191](https://github.com/julian-perge/bustinout-recomp/issues/191)).
- `speed`, on Linux with a desktop session: the measurements at the top of this section. The game must
  also keep each of the frame limits 30, 60, 120, 144 and 240 within 1%. `--package FOLDER` takes the
  program of an unpacked release package.
- `camera --pid N`, on Linux: measures a game that already runs, with `XBE_BRIDGE=1` and
  `XBE_VIRTUAL_PAD=<file>`, and stands in the household. It holds the right stick and reads how far the
  camera zooms and turns. Then it holds RIGHT in the pause menu for 2 seconds and counts the moves.
  `--out FILE` writes the numbers. `--base FILE` compares them with the numbers of a run at 60 fps: zoom
  and turn may differ by one frame of the slower run, and the menu by one move. Without `--base` these
  three rows are `not run`. It is no part of `all`, and it writes no record and no line in the ledger.
- `all`: `build` and `household` on Linux. It walks into the household at most 1 time.

`check --list` prints every mode in the table of this system. On macOS and Windows that includes modes that
still run only in the two scripts: `recomp check` refuses them with exit code 2.

Each criterion prints a line with the measured value and its limit, such as
`PASS SimsBustinOut household.quit_time: 0.50 s (at most 8 s)`. The last line starts with `VERDICT`. The exit
code tells what happened:

| Exit code | Meaning |
| --- | --- |
| 0 | every criterion passed, now or earlier in the ledger |
| 1 | a criterion failed, or the check stopped at the problem that it prints |
| 2 | wrong command line, or a mode that is not in `recomp check` yet |
| 3 | could not be judged: a value is missing, or a compiler or another game ran during a measurement |
| 4 | nothing ran |

After a 3, remove the cause that the line names and start the mode again.

A wrong program does not start: its row fails, and the rows about the game are `could not judge`. After
a black picture the visit goes on, so one run names every wrong row.

Each run writes a new folder `out/evidence/<mode>-<date>` with the pictures, the game log `run.log` and
the measured values `record.json`. `--evidence FOLDER` or `SIMSBO_EVIDENCE_DIR` names another folder.
`check household --replay FOLDER` judges such a folder again and starts no game. `SIMSBO_SETTINGS` adds
lines to `settings.toml`, and `SIMSBO_STATES` names another file of states. `check build` refuses
`SIMSBO_BIN`, because it judges the program that it builds.

#### The ledger of passes

A mode runs once per commit and computer. A pass goes into the ledger `passes.jsonl`, and the next start
of the mode on that commit prints the old verdict with `(from the ledger, <date>)`, ends with 0 and
starts no game. `--again "<reason>"` runs the mode anyway, and the reason goes into the ledger.

- Only a pass of a clean checkout counts, with a program that `build.sh` or `build.bat` built from that
  commit. Run `check build` before the other modes. When a pass does not count, the check says why.
- A failure and a verdict that could not be judged are not kept, so the mode runs again. After an
  earlier pass they withdraw it.
- A commit that changes only documents keeps the passes of the commit before it.

The ledger lies in one folder for each user of a computer: `~/Library/Application Support/recomp` on macOS,
`%LOCALAPPDATA%\recomp` on Windows, and `~/.local/state/recomp` on Linux (`$XDG_STATE_HOME/recomp` when that
is set). The lock `turn` beside it lets one check run at a time, for both games. A second check waits, and says once a minute which check has the turn.
The two scripts above do not know the lock.

### tools/game

`tools/game/values.blood` holds what the shared tools of the SDK must know about this game: its names,
the SHA-1 of its XBE, its modes, and each place that repeats one of these values.
`tools/game/limits.blood` holds each limit of the checks, with who accepted it and where. Start the
tools in the root of this repository with Blood 0.0.28:

- `blood run recomp.main -- facts --check` fails when a place says something else than the values.
  `--write` writes the values into the places. With the real `assets/default.xbe` it also takes the
  SHA-1 from the file itself.
- `blood run recomp.main -- pins` fails when `workspace.blood` or `package.lock` is not the copy that
  the `sdk` pin needs. After a move of the pin, copy `sdk/templates/game/workspace.blood` and
  `sdk/package.lock` to the root.
- `blood run recomp.main -- rules` fails when a commit changes or removes a limit without a new quote
  and a line `Accepted: <place>, <date>` in its message.
- `blood test` runs the tests of the tools.

### tools/check_python.sh

Checks the Python tools on macOS, Linux and in Git Bash on Windows: `ruff format --check`,
`ruff check`, the `ty` type checker, `pylint` for shadowed names, and `uv run <script> --help`
of each script. Then it runs two tests, which start no game. `tools/test_household_walk.py` tests
the frame rule of `household`, and `tools/test_release_macos.py` tests the release tool. The script
needs only `uv`. `ruff.toml` and `ty.toml` hold the rules. Each
script has a PEP 723 header and runs with `uv run tools/<script>.py`.

### recomp docs

`blood run recomp.main -- docs` checks each link of `README.md`, `docs/` and `tools/`: the file
exists, and the heading of an `#anchor` exists. It also checks that `README.md` is ASCII, and
that [deviations.md](deviations.md) names each function that a file in `src/game` replaces. With
`--external` it also asks each outside link for its status. GitHub runs it without `--external` in
each pull request, also in one that changes only documents.

### Merge gate

A pull request merges into `master` only when `recomp-build/windows` and `recomp-build/linux` are green on its head. [build.yml](../.github/workflows/build.yml) builds both on GitHub, and it builds `master` again after each merge. A pull request that changes only documents skips the builds.

GitHub has no file of the game. The build steps come from the `sdk` submodule, and `recomp xbe stand-in` of the SDK writes a stand-in for `default.xbe` from `config` and `src`. So a green build does not show that a hook sits at the start of a function, or that `xbe_recomp` translates the real game. When you change `src/game`, `config` or the `sdk` submodule, also run the checks of your system on a computer that has the game.

`gh pr merge --auto --merge <number>` merges the pull request when both are green. Wait for it with `gh pr checks <number> --watch --fail-fast`.

## Release

`uv run tools/release/release.py publish <tag> --windows-zip <zip>` checks, packs and publishes a
release of this fork. No package carries translated game code: each executable builds it from
the player's disc at the first start. The script checks each package against the lists in
`tools/release/` (the file list, the XBE SHA-1 in the executable, the libraries it loads, no game
files), and checks that the macOS and Linux executables hold no `sub_` symbol and are below
16 MB. [tools/release/README.md](../tools/release/README.md) has the steps, the Linux glibc
floor and the MinGW zip.

## Work on the port

- Never edit anything in `generated/`. Each recompile writes it again.
- Behaviour changes go in `src/game/` as `X86_FUNC(sub_XXXXXXXX)` overrides (call
  `__imp__sub_XXXXXXXX` for the original) or as `[[hook]]` entries in `config/game.toml`.
- Analysis mistakes are corrected in `config/game.toml` with `[[function]]`, `[[switch]]` and
  `[xbe] data_ranges`.
- [sdk.md](sdk.md) says which SDK the port uses and how to move the pin.

### Test switches

Environment variables for test runs. Unset is the normal path.

| Variable | Effect |
| --- | --- |
| `XBE_MUTE=1` | no sound output |
| `XBE_SKIP_LAUNCHER=1` | starts the game without the launcher, and as soon as a game-code build is ready. When the game code cannot be built or loaded, the start logs the reason and exits with code 1 |
| `XBE_PERF=1` | three `perf:` lines a second in the log: the render thread, the title thread and the counts (draws, shaders and pipelines built). Also a `perf: late frame` line for each frame whose guest work and present take more than 25 ms at the frame cap of 60 |
| `XBE_CAPTURE_DIR=<folder>` | F3 saves one frame capture into a new subfolder of the folder, named by the date and the time, such as `20261217-061102`: `final.bmp` and `frame.txt`, the list of the frame's draws. A relative path is taken from the executable's folder |
| `XBE_CAPTURE_EVERY=<n>` | captures every nth frame without a key press, until the capture folder holds a file named `pause` |
| `XBE_CAPTURE_PRESENT=1` | each capture of the Vulkan renderer also holds `present.bmp`, the picture as the window gets it, with the bars and the F1 panel |
| `XBE_VIRTUAL_PAD=<file>` | SDL attaches a virtual gamepad. The first line of the file sets its state, and the game applies it again each time its `seq=` number changes |
| `XBE_VIRTUAL_PAD2=<file>` | Sets the state of a second virtual gamepad. Set `XBE_VIRTUAL_PAD` too so that the first pad takes port 1 |
| `XBE_PAD_TRACE=1` | logs each change of the XINPUT state that the game reads |
| `XBE_NO_SHADER_CACHE=1` | the Vulkan and Direct3D 12 renderers neither read nor write `shadercache/` beside the executable |
| `XBE_NO_STATE_DIRTY=1`, `XBE_NO_DRAW_REUSE=1` | each turns one speed-up of the renderer off, to measure it |
| `XBE_STATE_VERIFY=1` | logs a draw state write that the first speed-up would miss |
| `XBE_D3D12_DEBUG=1` | the Direct3D 12 debug layer |
| `XBE_DEVELOPER_DIR=<folder>` | macOS: the first-start build looks for the compiler in this folder alone |
| `XBE_LAUNCHER_SCRIPT=<file>`, `XBE_LAUNCHER_SHOTS=<folder>` | the test mode of the launcher: one command a line, and the folder for its screenshots |
| `SIMSBO_STEP=<file>` | each token written to the file is one burst of presses on controller 1 (`START`, `A`, `UPx3`). |
| `SIMSBO_PANEL=<file>` | each line written to the file is a command for the F1 panel. The `household` mode of each check script uses it, and `quit` ends the game |
| `SIMSBO_AUTOSTART=1` | a scripted controller that repeats Start, Up, A. It never finishes name entry, so it cannot reach a household |
| `SIMSBO_NO_STEP=1` | turns the frame-step fix of `src/game/hooks.cpp` off: the game speed follows the frame rate again ([frame-rate.md](frame-rate.md)) |
| `SIMSBO_NO_CONSOLE_RATE=1` | the cursor of the name keyboard, the goal icons, the sound scripts, and the camera, the daylight and the vehicle of a vehicle trip run once a frame again, so they run faster above 60 fps ([frame-rate.md](frame-rate.md#code-that-counts-frames-2026-12-29)) |
| `SIMSBO_SPLICE_OPTIMIZE=1` | the game optimizes each vertex shader it splices, as on the Xbox. `src/game/hooks.cpp` turns the optimizer off, because it stalled the first frame of each new place ([#94](https://github.com/julian-perge/bustinout-recomp/issues/94)) |

The SDK's README (`sdk/README.md`) has the commands of the launcher's test mode.
