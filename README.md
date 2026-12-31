# The Sims: Bustin' Out - Static Recompilation

<a href="https://recomplauncher.com"><picture><source media="(prefers-color-scheme: dark)" srcset="https://recomplauncher.com/assets/press/launcher/badge-light.svg"><img alt="Get it on RecompLauncher" src="https://recomplauncher.com/assets/press/launcher/badge-dark.svg" height="48"></picture></a>

An unofficial native port of the original Xbox game The Sims: Bustin' Out (USA) to Windows,
Linux and macOS. The game's x86 code is translated to C++ ahead of time with the
[XboxXBERecomp SDK](https://github.com/julian-perge/XboxXBERecomp). The port uses no emulator,
no Wine and no virtual machine.

You need your own USA disc for the original Xbox. The downloads hold **no game files**.
Setup reads your disc and builds the game's code on your computer.

**Which version do I need?** The Mac file and the frame rates above 60 in RecompLauncher start
with **v0.1.0-jp.4**. Check the version on the
[releases page](https://github.com/julian-perge/bustinout-recomp/releases).
If the newest version is v0.1.0-jp.3, wait for v0.1.0-jp.4 to play on a Mac.
For v0.1.0-jp.3 on Windows or Linux, follow the
[README for that version](https://github.com/julian-perge/bustinout-recomp/blob/v0.1.0-jp.3/README.md).

## Play with RecompLauncher

Use [RecompLauncher](https://recomplauncher.com) on Windows, Linux or an Apple Silicon Mac
(v0.1.0-jp.4 or newer). It sets up the game from your disc and handles updates.
On a Mac, installing this way skips the **Open Anyway** steps below.

Use a mouse and keyboard for steps 1 and 2. To finish with a controller, hold its Menu button
for one second before step 3 and let go. That opens Big Picture mode.

1. Install RecompLauncher and open its **Library**.
2. Choose **Add a Recomp**, paste `https://github.com/julian-perge/bustinout-recomp` and choose
   **Next**. Then choose **Add to Library** and **Install**. The launcher can say that this looks
   like a game in the Catalog, with a button **See It**. That is another version of the port, so go
   on with **Add to Library**.

   An empty Library does not show **Add a Recomp**. In that case, add any game from the Catalog to
   the Library first. You do not have to install that game.
3. Choose **Play**, or **Easy Setup** when the page shows that. Then choose **Choose File** and
   select your [disc image](https://github.com/julian-perge/bustinout-recomp/blob/master/README.md#the-disc).
   On a Mac, RecompLauncher can ask for access to Downloads, Desktop and Documents. Choose **Allow**
   for the folder with your disc image.
4. Choose **Set Up**. The launcher checks the disc, and the game builds its code from it.
5. When the launcher says "Ready to Play", choose **Play**.

Keep the disc image where it is, because the game reads it each time you play.

- **Settings** are under **Game Settings** on the game's page in RecompLauncher. **F1** opens a
  panel with most of them in the game. In Big Picture mode the game always
  covers the screen, also with a window setting.
- **Saves** are in `recompdata/hdd/E` in the game's folder. To open `recompdata/hdd`, choose
  **Game Settings**, then **Open** in the row **Saves**.
- **To quit with a controller**, save in the game, press both sticks in and hold them for one
  second. Then choose **Quit**. With a keyboard, press
  Alt+F4 on Windows and Linux, or Command+Q on a Mac.
- **On a GNOME desktop**, such as Ubuntu, RecompLauncher's Big Picture mode can stay hidden when
  the game closes. Press Alt+Tab to bring it back.

To move from release v0.1.0-jp.2, read
[how to keep your saves](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/release-notes.md#keep-your-saves-from-v010-jp2).

### The disc

You need the USA release for the original Xbox (EA-067, title ID `0x45410043`). A full disc image
(`.iso`), a trimmed one (XISO) and a folder with all files of the disc work. Only the USA release is
supported.

### What your computer needs

| | Windows | Linux | macOS |
| --- | --- | --- | --- |
| System | Windows 10 version 1703 or newer, 64 bit | Linux x64 with glibc 2.35 and the libstdc++ of GCC 12 or newer, such as Ubuntu 22.04 or Debian 12 | macOS 12 or newer |
| Processor | Intel or AMD with SSE4.2 and POPCNT | Intel or AMD with SSE4.2 and POPCNT | Apple Silicon |
| Graphics | Direct3D 11 or 12 with feature level 11_0, or Vulkan 1.3. Tested with a GeForce RTX 3090 Ti | Vulkan 1.3. Tested with a GeForce GTX 1650 | Metal. Tested on an M2 Pro |
| Memory | Tested with 8 GB | Tested with 16 GB | Tested with 8 GB in a virtual machine |

Leave 1 GB free after installation for setup. A full disc image takes another 7.8 GB. Nobody has looked for the slowest computer that runs the game.

See the package details for
[Windows](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/windows.md),
[Linux](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/linux.md) and
[macOS](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/macos.md).

## Play without RecompLauncher

### Windows and Linux

1. Open the [releases page](https://github.com/julian-perge/bustinout-recomp/releases).
   Download and unpack `SimsBustinOut-<version>-windows-x64.zip` on Windows or
   `SimsBustinOut-<version>-linux-x64.tar.zst` on Linux.
2. Start `SimsBustinOut.exe` on Windows or `./SimsBustinOut` on Linux.
3. Choose **Change**, then **Disc image...** or **Folder...**, and select your disc.
   You can also drop the disc image on the window or put it in `assets` before you start.
4. Choose a preset or change individual settings, then press **PLAY**. The first PLAY builds
   the game code from your disc. The package includes the compiler.

Your saves are in `hdd/E` beside the program. To quit, press Alt+F4.

### Mac with Safari

The Mac file comes with v0.1.0-jp.4 and every later release. These pictures show macOS 27.3.1.
Apple cannot verify this app. Continue only if you trust the download.

1. On the [releases page](https://github.com/julian-perge/bustinout-recomp/releases),
   choose `SimsBustinOut-<version>-macos-arm64.zip`. Allow the download in Safari.
   Safari unpacks the zip into **SimsBustinOut-v0** in **Downloads**.
2. Open that folder and double-click **SimsBustinOut**. When you see **"SimsBustinOut" Not
   Opened**, choose **Done**.

   ![SimsBustinOut Not Opened. Choose Done.](https://raw.githubusercontent.com/julian-perge/bustinout-recomp/master/docs/images/mac-not-opened.png)

3. Open **System Settings**, then **Privacy & Security**. Scroll down to **Security**.
   Choose **Open Anyway** beside the message that "SimsBustinOut" was blocked.

   ![Open Anyway beside the blocked app in Privacy & Security](https://raw.githubusercontent.com/julian-perge/bustinout-recomp/master/docs/images/mac-open-anyway.png)

4. Choose **Open Anyway** again and enter your Mac password. The game's own launcher opens.

   ![Open SimsBustinOut? Choose Open Anyway.](https://raw.githubusercontent.com/julian-perge/bustinout-recomp/master/docs/images/mac-confirm.png)

5. Choose **Change**, then **Disc image...**. Select your disc image and press **PLAY**.
   If the first click on **PLAY** does nothing, click it again. The app includes the compiler. Allow
   about 30 to 80 seconds for the first build on a clean Mac.

Keep the disc image where it is. Next time, open **SimsBustinOut** directly.
Your saves are in `~/Library/Application Support/SimsBustinOut/hdd/E`.
To open that folder in Finder, choose **Go**, then **Go to Folder...** and paste the path.
To quit, press Command+Q.

### Save and load your first Sim

Choose **Bust Out** and an empty slot. Name your Sim, choose the check mark in Create-a-Sim
and confirm **Yes** to save. To save later, press the Start button, choose **Save** and confirm **Yes**.
Next time, choose **Continue**, select that slot and confirm your Sim again. On a keyboard, press
Enter for Start, use the arrow keys to move and Space to select.

## Status

In progress. The game boots, plays its intro movies, and a new game reaches a loaded household
that can be played.

| System | What the checks prove |
| --- | --- |
| Windows | 2026-12-25, Windows 11 with an RTX 3090 Ti: RecompLauncher installed test packages in Windows Sandbox, set the game up from the disc and updated it. A new game was saved, closed and loaded again. The check on the PC itself loads a household in the Vulkan renderer and in the Direct3D 12 renderer. |
| Linux | 2026-12-25, Ubuntu 26.04 with a GTX 1650: the same path through RecompLauncher, with its controller buttons, and the check on Linux loads a household. |
| macOS | Tested on macOS 15.6.1 and 27.3.1. On a clean 27.3.1 Mac, RecompLauncher installed a test app, built the game, loaded a save and kept it through an update. |

Those runs used a virtual controller or the keyboard, and the sound was off. Nobody has tested a
real controller, the sound, a long play session, an AMD card or a Steam Deck on this build. Known
gaps:

- A screen wider than 16:9 gets a 16:9 picture with black bars. The game draws no wider view yet.
- Texture packs, texture dumps and HDR work on Windows only. HDR needs the Direct3D 12 renderer.
- macOS draws no point sprites.

[docs/performance.md](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/performance.md)
has the measured frame rates.
[docs/status.md](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/status.md)
is the record of the first bring-up.

## Controls

The game reads an Xbox controller. Controllers work in the order they are plugged in. The
keyboard and the mouse act as the first controller:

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

The game reads keys only while its window has focus. While the F1 panel is open, the panel has
the keyboard and the mouse, and the game sees neither. The mouse cursor shows only while the
panel is open.

The game's page in RecompLauncher and the Controls page of the game's own launcher have two settings
for them. When **Keyboard and mouse** is off, a connected controller alone plays. With no controller
the keyboard always plays. **Mouse camera speed** sets how fast the camera follows the mouse, from
25% to 300%.

## Settings

In RecompLauncher, open **Game Settings** on the game's page. From v0.1.0-jp.4,
**Frame rate limit** under **Display** offers 30, 60, 120 and **Your display's rate**.
Windows and Linux also offer 144, 240 and **No limit**. V-Sync can keep the game at your
display's rate. The [clock and camera tests](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/frame-rate.md)
show how the game plays at different limits.

**The game's own launcher** opens when you start the game without RecompLauncher. It has the pages
Display, Graphics, Audio, Controls and Launcher. All three systems offer the **Recommended** and
**Original Xbox** presets. Windows and Linux also offer **Steam Deck**.

When you choose your disc, the launcher takes its logo, background, loading picture and colours
from the disc. Until then the launcher has a plain look.

PLAY saves `settings.toml` beside the game on Windows and Linux. On a Mac it goes in
`~/Library/Application Support/SimsBustinOut`. RecompLauncher keeps it in `recompdata`
on all three systems. In the game's own launcher, turn on **Skip the launcher** to
start straight into the game. Hold Shift, or Back on a controller, while the game starts
to see the launcher again.

**F1** opens the settings panel in the game. **Apply** uses the rows at once, and **Save** also
writes them to `settings.toml`. **Quit game** at the top right of the panel ends the game after a
question. Save in the game first.

| Section | Row | Values |
| --- | --- | --- |
| Display | Display mode | Fullscreen, Borderless, Windowed |
| | Resolution | 1280 x 720 to 5120 x 1440. Greyed out in Borderless, which has the size of its display |
| | Aspect ratio | auto, 4:3, 16:9, 16:10, 21:9, 32:9. The game draws a 4:3 or a 16:9 picture, and black bars fill the rest. A change between those two is complete after a restart |
| | Ultrawide | no effect in this build: a shape wider than 16:9 gets a 16:9 picture with side bars |
| | Vertical sync | on, off |
| | Frame rate cap | unlimited, 30, 60, 72, 120, 144, 165, 240, and from v0.1.0-jp.4 your display's rate |
| | HDR, Paper white, Peak brightness | Windows only |
| Quality | Render scale | 50% to 200% of the output height |
| | Anisotropic filtering | as the game asks, 2x, 4x, 8x, 16x |
| Input | | shows the keyboard and mouse controls |
| Cheats | Cheat gnome, Give money, Fill motives, Unlock all objects, Unlock all locations, Unlock all socials, Unlock all skins, Team picture | each row enters the game's own cheat code ([docs/cheats.md](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/cheats.md)) |

**F2** shows the frame times.

[docs/settings.md](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/settings.md)
lists each key of `settings.toml`, the presets and the folders that the game makes (saves, logs).

## Credits

This port stands on the work of other people:

- [TGP482/XboxXBERecomp](https://github.com/TGP482/XboxXBERecomp) is the SDK: the recompiler, the
  runtime, the Xbox kernel and XDK libraries, and the Direct3D 12, Direct3D 11 and Vulkan
  renderers.
- [abilliontokens/bustinout-recomp](https://github.com/abilliontokens/bustinout-recomp) is the
  first port of this game, and this repository is a fork of it. With
  [abilliontokens/XboxXBERecomp](https://github.com/abilliontokens/XboxXBERecomp) it brought
  XDK 5558 support, the native Linux build, the game hooks, the cheats and the research in
  `docs/`.
- [julian-perge/XboxXBERecomp](https://github.com/julian-perge/XboxXBERecomp) is the SDK fork
  that this port builds on now: TGP482's `main` with the Linux and macOS platform code, the
  launcher and the build of the game code at the first start.
- [GiZcesi/OpenTricky](https://github.com/GiZcesi/OpenTricky) is the model for the launcher.
- The launcher's type is [Fredoka One](https://github.com/hafontia/Fredoka-One) by Milena
  Brandao and [Varela Round](https://fonts.google.com/specimen/Varela+Round) by Joe Prince, both
  under the SIL Open Font License (`launcher/fonts`).
- [julian-perge/bustin-out-recomp](https://github.com/julian-perge/bustin-out-recomp) is a
  byte-matching decompilation of the same XBE. Its `config/symbols.txt` names the `sub_`
  addresses that this port uses. It takes its names from
  [daftblazer/bustin-out-decomp](https://github.com/daftblazer/bustin-out-decomp), the
  decompilation of the GameCube release.
- Libraries and tools: [SDL3](https://github.com/libsdl-org/SDL),
  [MoltenVK](https://github.com/KhronosGroup/MoltenVK), [Vulkan](https://www.vulkan.org/),
  [glslang](https://github.com/KhronosGroup/glslang),
  [SPIRV-Tools](https://github.com/KhronosGroup/SPIRV-Tools),
  [Dear ImGui](https://github.com/ocornut/imgui), [RmlUi](https://github.com/mikke89/RmlUi),
  [FreeType](https://freetype.org), [toml++](https://github.com/marzer/tomlplusplus),
  [clang](https://clang.llvm.org/) and [xwin](https://github.com/Jake-Shadle/xwin).
  `THIRD_PARTY.txt` in each package has the licenses.

## For developers

The files below are in the repository:
[github.com/julian-perge/bustinout-recomp](https://github.com/julian-perge/bustinout-recomp).

```
assets/        your disc image or the files extracted from it (never committed)
config/        game.toml, the recompiler config: XDK function names, hooks, switches
docs/          build, platform and SDK notes, and the research write-ups
sdk/           the XboxXBERecomp SDK, a submodule
src/common/    host code: game info, the F1 panel, keyboard and mouse input
src/game/      hooks and overrides for recompiled functions, the cheats
tools/         disc and XBE readers, the check scripts, the release script
generated/     the recompiler's output (never committed)
```

| To do this | Read |
| --- | --- |
| Build the game from source on Windows, Linux or macOS | [docs/building.md](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/building.md) |
| Run the checks: `tools/check_macos.sh`, `tools/check_windows.sh`, `blood run recomp.main -- check` on Linux, `tools/check_python.sh`, `blood run recomp.main -- docs` | [docs/building.md](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/building.md#checks) |
| Change the port: hooks, `config/game.toml`, test switches | [docs/building.md](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/building.md#work-on-the-port) |
| Merge a pull request into `master`: `recomp-build/windows` and `recomp-build/linux` must be green | [docs/building.md](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/building.md) |
| Make a release with `tools/release/release.py` | [tools/release/README.md](https://github.com/julian-perge/bustinout-recomp/blob/master/tools/release/README.md) |
| Know the SDK: the forks, the pinned commit, what changed with the move | [docs/sdk.md](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/sdk.md) |
| Know one platform: packages, limits, what was tested | [docs/windows.md](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/windows.md), [docs/linux.md](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/linux.md), [docs/macos.md](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/macos.md) |
| See the measurements | [docs/performance.md](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/performance.md) |
| See the toolchain versions and the Windows cross build | [docs/toolchain.md](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/toolchain.md) |

Research write-ups. The ones marked "history" at their top were made on the old SDK base:

- The disc and the XBE: [iso-extract](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/iso-extract.md),
  [xbe-analysis](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/xbe-analysis.md),
  [xbe-redump](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/xbe-redump.md),
  [kernel-coverage](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/kernel-coverage.md),
  [gap-analysis](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/gap-analysis.md),
  [d3d-gap-functions](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/d3d-gap-functions.md)
- Bring-up: [status](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/status.md),
  [playtest](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/playtest.md),
  [boot-crash](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/boot-crash.md),
  [black-scene](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/black-scene.md),
  [code-review](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/code-review.md),
  [windows-target](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/windows-target.md)
- The picture: [picture-rect](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/picture-rect.md),
  [movie-quad](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/movie-quad.md),
  [movie-draw](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/movie-draw.md),
  [guest-projection](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/guest-projection.md),
  [widescreen-flag](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/widescreen-flag.md),
  [ultrawide](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/ultrawide.md)
- The game: [frame-rate](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/frame-rate.md),
  [cheats](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/cheats.md),
  [deviations](https://github.com/julian-perge/bustinout-recomp/blob/master/docs/deviations.md)

## Legal

Bring your own disc. Do not commit or distribute the XBE, the disc image, extracted assets, or
any key material. `assets/`, `generated/`, `*.iso` and `out/` are ignored by git for that reason.
The SDK is MIT licensed; see `sdk/LICENSE` and `sdk/THIRD_PARTY.txt`.
