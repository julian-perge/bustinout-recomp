# Windows

## What you need

The [README](../README.md#what-your-computer-needs) has the list. You also need your own
disc image of the game.

The package needs no Visual C++ redistributable: it carries the runtime DLLs.

## The package

`SimsBustinOut-<version>-windows-x64.zip` of the
[latest release](https://github.com/julian-perge/bustinout-recomp/releases/latest) holds:

- `SimsBustinOut.exe`, the game without its translated code
- `assets/`, the empty folder for your disc image or the extracted disc files
- `compiler/`, with `clang.exe`, `lld-link.exe` and `xbe_recomp.exe`. The setup in RecompLauncher,
  or the first PLAY without it, translates the game's code from your disc and compiles it with them
- `recomplauncher.json`, which tells RecompLauncher how to set the game up
- `dxcompiler.dll` and `dxil.dll` (the DirectX Shader Compiler), and the Visual C++ runtime DLLs
- `README.md` and `THIRD_PARTY.txt`

A second package, `SimsBustinOut-win64-mingw.zip`, can be built with MSYS2 and nothing from
Visual Studio. No release has it. [building.md](building.md#windows-with-mingw)
has the steps.

## Renderer

The **Renderer** setting (`renderer` in `settings.toml`) is under Advanced on the game's page in
RecompLauncher, and on the Graphics page of the game's own launcher. It chooses Direct3D 12,
Direct3D 11 or Vulkan. The default is Direct3D 12 where it runs, else Direct3D 11. A renderer that
fails to start gives way to the others.

## HDR

HDR output works with the Direct3D 12 renderer. The game itself is not HDR: the setting says
how bright its white is.

| Setting | Key | Values |
| --- | --- | --- |
| HDR output | `hdr` | `off` (default), `auto` (on while Windows runs the display in HDR), `on` |
| HDR white | `hdr_paper_white` | 80 to 480 nits, default 200 |
| HDR peak | `hdr_peak` | `0` is the display's maximum (default), else nits |

The F1 panel has the same three rows (HDR, Paper white, Peak brightness), and says below the HDR
row whether HDR is on and why.

## Texture packs

Pictures in `textures/replacement` replace the game's own textures (`custom_textures`).
`dump_textures` saves each texture that the game loads into `textures/dumps`, as PNG or DDS
(`texture_dump_format`). Both work on Windows only.

## Where the game writes

RecompLauncher keeps these in `recompdata` in the game's folder. Without it they are beside the exe:
`settings.toml`, `textures/`, `logs/`, `hdd/` (the saves) and `CrashDumps/` (a crash writes a dump
there). [settings.md](settings.md) has the list.

## What was tested

On 2026-12-25, on a Windows 11 PC with a Ryzen 9 3950X and an RTX 3090 Ti:

- RecompLauncher 0.95 Beta 2 installed test packages in Windows Sandbox and set the game up from a
  full disc image. A new game was saved, closed and loaded again. After an update of the game the
  save and the settings were the same.
- `942993a:tools/check_windows.sh household` passed on the PC in the Vulkan renderer and in the Direct3D 12
  renderer.

On 2026-12-04, on the same PC:

- `942993a:tools/check_windows.sh all` passed on the native build (`build.bat`): a new game was walked
  into a loaded household in the Vulkan renderer and in the Direct3D 12 renderer.
- On 2026-12-05 the `display` mode of `942993a:tools/check_windows.sh` passed (`household` carries its
  criteria now): the display rows of the F1 panel in the Vulkan renderer on a 1920x1080 SDR
  display, and the HDR rows in the Direct3D 12 renderer on a 3840x2160 TV that Windows ran in HDR (HDR10 swap chain, display peak 1499 nits).
- The release zip of the `windows-cross` build built its game code at the first start and
  reached the title screen in Windows Sandbox, which has no Visual C++ redistributable.

Not tested: a real controller, the sound, an AMD or Intel card, Windows 10, play after the first
household, and long play sessions.
[performance.md](performance.md) has the frame rates.
