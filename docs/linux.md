# Linux

## What you need

The [README](../README.md#what-your-computer-needs) has the list. You also need:

- A Vulkan driver and the Vulkan loader.
- `zstd`, to unpack the tarball without RecompLauncher:
  `tar --zstd -xf SimsBustinOut-*-linux-x64.tar.zst`.
- Your own disc image of the game.

The build is native: Vulkan and SDL3, no Wine.

## The package

`SimsBustinOut-<version>-linux-x64.tar.zst` of the
[latest release](https://github.com/julian-perge/bustinout-recomp/releases/latest) unpacks to the
folder `SimsBustinOut-linux-x64`:

- `SimsBustinOut`, the game without its translated code
- `assets/`, the folder for your disc image or the extracted disc files
- `compiler/`, with `clang` and `ld.lld` of LLVM's Linux release. The setup in RecompLauncher, or
  the first PLAY without it, translates the game's code from your disc and compiles it with them
- `lib/`, with the SPIRV-Tools libraries that the shader compiler of the game loads
- `recomplauncher.json`, which tells RecompLauncher how to set the game up
- `README.md` and `THIRD_PARTY.txt`

## The glibc floor

The floor comes from the `compiler` folder. Its `clang` and `ld.lld` ask for glibc 2.34 and
`GLIBCXX_3.4.30`, so a system with the libstdc++ of GCC 11 or older cannot build the game code.
Ubuntu 20.04, Debian 11 and Red Hat Enterprise Linux 9 are such systems. The release script
refuses a package that asks for more than the floor.
[tools/release/README.md](../tools/release/README.md#the-floor-of-the-linux-package) has the
versions that each file asks for.

## What was tested

On 2026-12-25, on Ubuntu 26.04 with a Ryzen 9 5950X and a GTX 1650:

- RecompLauncher 0.95 Beta 2 installed test packages in Big Picture and set the game up from a full
  disc image, with controller buttons. A new game was saved, closed and loaded again. After an
  update of the game the save and the settings were the same.
- The check of that day passed: a new game reaches a loaded household. Today that is
  [`recomp check household`](building.md#recomp-check).
- The game reached the household in a native Wayland window, and it also ran in an X11 window
  (Xwayland).

Not tested: a real controller, the sound, an AMD or Intel card on the current SDK, a Steam Deck, and
long play sessions.

On the old SDK base the Linux build was played into a loaded household on a PC with an AMD GPU
(2026-10-19). [status.md](status.md) and [playtest.md](playtest.md) are that record. No
controller was ever plugged into that machine.
