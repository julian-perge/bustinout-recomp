# The Sims: Bustin' Out - Static Recompilation

An unofficial native port of the original Xbox game *The Sims: Bustin' Out* (USA) to Windows,
Linux and macOS. The game's x86 code is translated to C++ ahead of time with the
[XboxXBERecomp SDK](https://github.com/julian-perge/XboxXBERecomp). The port uses no emulator,
no Wine and no virtual machine.

You need your own copy of the disc. The downloads hold **no game files**: the first PLAY reads
your disc and builds the game's code on your computer.

## Play

1. Download the package for your system from release [v0.1.0-jp.2](https://github.com/julian-perge/bustinout-recomp/releases/tag/v0.1.0-jp.2) and unpack it.

   | System | Package | Details |
   | --- | --- | --- |
   | Windows 10 or newer, 64 bit | `SimsBustinOut-win64.zip` | [docs/windows.md](docs/windows.md) |
   | Linux x64: Ubuntu 22.04, Debian 12 or newer | `SimsBustinOut-linux-x64.tar.zst` | [docs/linux.md](docs/linux.md) |
   | macOS 12 or newer, Apple Silicon | not in this release: build it from source | [docs/macos.md](docs/macos.md) |

2. Put the disc image (`.iso`) of your game in the `assets` folder of the package. The files
   extracted from the disc work too.
3. Start `SimsBustinOut.exe` on Windows or `./SimsBustinOut` on Linux. On macOS, build the game
   first and start it as [docs/macos.md](docs/macos.md) says. The launcher opens.
4. Choose a preset (Recommended, Original Xbox or Steam Deck), or change single settings, then
   press **PLAY**.

The first PLAY builds the game code from your disc, and the launcher shows the progress. On
Windows and Linux the package holds the compiler for it. On macOS the first start asks macOS to
install the Command Line Tools when they are missing. Later starts build nothing.

A disc in another folder works too: choose **Change** on the launcher's home page, then
**Disc image...** or **Folder...**. You can also drop the disc image on the window. The port is
made for the USA release (title ID `0x45410043`). The launcher asks before it starts a disc of
another release.

## Status

In progress. The game boots, plays its intro movies, and a new game reaches a loaded household
that can be played.

| System | What the checks prove |
| --- | --- |
| Windows | 2026-12-04: a new game reaches a loaded household in the Vulkan renderer and in the Direct3D 12 renderer. The release zip built its game code at the first start and reached the title screen in Windows Sandbox. |
| Linux | 2026-12-03: the release tarball built its game code at the first start and reached the title screen in a container with a software Vulkan driver. Play on a Linux PC with a GPU is not tested on the current SDK. |
| macOS | 2026-12-05, on an M2 Pro: a new game reaches a loaded household, and each button, stick and trigger of a gamepad arrives in the game. |

Not tested on any system: long play sessions and play after the first household. Known gaps:

- A screen wider than 16:9 gets a 16:9 picture with black bars. The game draws no wider view yet.
- Texture packs, texture dumps and HDR work on Windows only. HDR needs the Direct3D 12 renderer.
- macOS draws no point sprites, and nobody has confirmed that the sound can be heard there.

[docs/performance.md](docs/performance.md) has the measured frame rates. [docs/status.md](docs/status.md)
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
the keyboard and the mouse, and the game sees neither.

The Controls page of the launcher has two settings for them. When **Keyboard and mouse**
is off, a connected controller alone plays. With no controller the keyboard always plays. **Mouse
camera speed** sets how fast the camera follows the mouse, from 25% to 300%.

## Settings

**The launcher** opens before the game. It has the pages Display, Graphics, Audio, Controls and
Launcher, and three presets that set many settings at once: Recommended, Original Xbox and Steam
Deck. When your disc is chosen, the launcher takes its logo, its background, a loading picture
and its colours from the disc. The repository and the release hold none of them, so the launcher
has a plain look until a disc is chosen.
PLAY saves the settings to `settings.toml` beside the game. To start straight into the game,
turn on **Skip the launcher** on the Launcher page. Hold Shift, or Back on a controller, while
the game starts to see the launcher again.

**F1** opens the settings panel in the game. **Apply** uses the rows at once, and **Save** also
writes them to `settings.toml`.

| Section | Row | Values |
| --- | --- | --- |
| Display | Display mode | Fullscreen, Borderless, Windowed |
| | Resolution | 1280 x 720 to 5120 x 1440. Greyed out in Borderless, which has the size of its display |
| | Aspect ratio | auto, 4:3, 16:9, 16:10, 21:9, 32:9. The game draws a 4:3 or a 16:9 picture, and black bars fill the rest. A change between those two is complete after a restart |
| | Ultrawide | no effect in this build: a shape wider than 16:9 gets a 16:9 picture with side bars |
| | Vertical sync | on, off |
| | Frame rate cap | unlimited, 30, 60, 72, 120, 144, 165, 240 |
| | HDR, Paper white, Peak brightness | Windows only |
| Quality | Render scale | 50% to 200% of the output height |
| | Anisotropic filtering | as the game asks, 2x, 4x, 8x, 16x |
| Input | | shows the keyboard and mouse controls |
| Cheats | Cheat gnome, Give money, Fill motives, Unlock all objects, Unlock all locations, Unlock all socials, Unlock all skins, Team picture | each row enters the game's own cheat code ([docs/cheats.md](docs/cheats.md)) |

**F2** shows the frame times.

[docs/settings.md](docs/settings.md) lists each key of `settings.toml`, the presets and the
folders that the game makes beside itself (saves, logs).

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
| Build the game from source on Windows, Linux or macOS | [docs/building.md](docs/building.md) |
| Run the checks: `tools/check_macos.sh`, `tools/check_windows.sh`, `tools/check_linux.sh`, `tools/check_python.sh`, `tools/check_docs.py` | [docs/building.md](docs/building.md#checks) |
| Change the port: hooks, `config/game.toml`, test switches | [docs/building.md](docs/building.md#work-on-the-port) |
| Merge a pull request into `master`: it needs a passing `recomp-build/windows` status | [docs/building.md](docs/building.md) |
| Make a release with `tools/release/release.py` | [tools/release/README.md](tools/release/README.md) |
| Know the SDK: the forks, the pinned commit, what changed with the move | [docs/sdk.md](docs/sdk.md) |
| Know one platform: packages, limits, what was tested | [docs/windows.md](docs/windows.md), [docs/linux.md](docs/linux.md), [docs/macos.md](docs/macos.md) |
| See the measurements | [docs/performance.md](docs/performance.md) |
| See the toolchain versions and the Windows cross build | [docs/toolchain.md](docs/toolchain.md) |

Research write-ups. The ones marked "history" at their top were made on the old SDK base:

- The disc and the XBE: [iso-extract](docs/iso-extract.md), [xbe-analysis](docs/xbe-analysis.md),
  [xbe-redump](docs/xbe-redump.md), [kernel-coverage](docs/kernel-coverage.md),
  [gap-analysis](docs/gap-analysis.md), [d3d-gap-functions](docs/d3d-gap-functions.md)
- Bring-up: [status](docs/status.md), [playtest](docs/playtest.md),
  [boot-crash](docs/boot-crash.md), [black-scene](docs/black-scene.md),
  [code-review](docs/code-review.md), [windows-target](docs/windows-target.md)
- The picture: [picture-rect](docs/picture-rect.md), [movie-quad](docs/movie-quad.md),
  [movie-draw](docs/movie-draw.md), [guest-projection](docs/guest-projection.md),
  [widescreen-flag](docs/widescreen-flag.md), [ultrawide](docs/ultrawide.md)
- The game: [frame-rate](docs/frame-rate.md), [cheats](docs/cheats.md)

## Legal

Bring your own disc. Do not commit or distribute the XBE, the disc image, extracted assets, or
any key material. `assets/`, `generated/`, `*.iso` and `out/` are ignored by git for that reason.
The SDK is MIT licensed; see `sdk/LICENSE` and `sdk/THIRD_PARTY.txt`.
