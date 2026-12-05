# macOS

## What you need

- A Mac with Apple Silicon and macOS 12 or newer. The port was tested on macOS 27.
- The Vulkan loader and MoltenVK from Homebrew: `brew install vulkan-loader molten-vk`.
- Apple's Command Line Tools, for the first PLAY. When they are missing, macOS offers to install
  them, and the game waits for the install.
- Your own disc image of the game.

The build is native arm64: Vulkan on Metal through MoltenVK, and SDL3. It uses no Wine, no
virtual machine and no Rosetta.

## Get the game

Release [v0.1.0-jp.2](https://github.com/julian-perge/bustinout-recomp/releases/tag/v0.1.0-jp.2)
has no macOS package. Build the game from source:

```
brew install cmake ninja vulkan-loader vulkan-headers molten-vk
./build.sh
./out/build/macos-release/SimsBustinOut
```

[building.md](building.md) has the steps before that (the clone and the disc).
`./release.sh macos` packs `SimsBustinOut-macos-arm64.zip` from that build, the package that a
player gets: the executable, the `compiler` folder, `assets/` and `READ_ME_FIRST.txt`.

## The download mark

The package is not signed, and macOS marks an unpacked download. Clear the mark once:

```
xattr -dr com.apple.quarantine <the unpacked folder>
```

While the mark is there, the game names this command.

## The first PLAY

The package holds no game code. The first PLAY translates the game's code from your disc and
compiles it with the clang of Apple's Command Line Tools. The launcher shows the progress. A
quit or a kill in the middle keeps the compiled files, and the next start carries on.

## Limits

- Point sprites are not drawn.
- Texture packs, texture dumps and HDR work on Windows only. The F1 panel has no HDR row.
- The game code was written for x86, which keeps the order of memory writes between threads.
  arm64 does not. A rare threading fault that the Windows and Linux builds cannot have is
  possible.
- The build is for Apple Silicon. Intel Macs are not tested.

## What was tested

`tools/check_macos.sh` proves the port on the Mac it runs on.
[building.md](building.md#toolscheck_macossh) lists what each mode proves. On 2026-12-05, on an
M2 Pro, `household` and `pad` passed: a new game reached a loaded household at 1831 to 2030
draws per frame, and 35 of 35 states of an SDL gamepad arrived in the game.

A real controller, on the old SDK base: an Xbox Elite Series 2 controller, paired over
Bluetooth, needed no mapping file. The game opened it as controller 1, and the 24 controls of
the Xbox pad that the game reads arrived from it.

Not tested: saving and reloading, long play sessions, the cheats. Nobody has confirmed that the
sound can be heard: the check runs are muted. [performance.md](performance.md) has the frame
rates and the sound capture.
