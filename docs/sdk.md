# The SDK

The port is built with the XboxXBERecomp SDK. It is the `sdk` submodule: the recompiler, the
runtime, the Xbox kernel and XDK libraries, the renderers and the launcher.

## The pin

`.gitmodules` names [julian-perge/XboxXBERecomp](https://github.com/julian-perge/XboxXBERecomp),
branch `main`. `git submodule status` prints the pinned commit. To move the pin, check out the
new commit in `sdk/`, build, run the checks of [building.md](building.md#checks), and commit the
`sdk` entry. Merge such a pull request with a merge commit, so the pinned commit stays on a
branch.

## The three repositories

| Repository | What it is |
| --- | --- |
| [TGP482/XboxXBERecomp](https://github.com/TGP482/XboxXBERecomp) | The upstream SDK. It builds Windows games. |
| [julian-perge/XboxXBERecomp](https://github.com/julian-perge/XboxXBERecomp) | The fork this port uses. It is TGP482's `main` with the platform code for Linux and macOS, the launcher, the build of the game code at the first start, and the display settings (`aspect_ratio`, `ultrawide`, `hdr`). |
| [abilliontokens/XboxXBERecomp](https://github.com/abilliontokens/XboxXBERecomp) | The fork that the port used first (branch `bustinout-port`). It has its own Vulkan backend. The port does not use it now. |

## History

- 2026-10-19: the port is made on the abilliontokens fork. The research write-ups in `docs/` are
  from that time, and each one says so at its top.
- 2026-12-02: the port moves to TGP482's `main` with the Linux and macOS platform code
  (commit `17f7939`).
- 2026-12-04: the submodule follows `main` of the julian-perge fork (commit `7cbc71b`).

## What changed with the move

- `settings.toml` has the `aspect_ratio`, `ultrawide`, `hdr`, `hdr_paper_white` and `hdr_peak`
  keys again ([XboxXBERecomp#26](https://github.com/julian-perge/XboxXBERecomp/issues/26)), and
  the F1 panel has the aspect ratio and ultrawide rows again. The picture is 16:9, or 4:3 for
  `aspect_ratio = "4:3"`, with black bars where the window has another shape.
- The Hor+ hook in `src/game/hooks.cpp` and its `SIMSBO_NO_WIDE` switch are gone. The game draws
  no view wider than 16:9. [ultrawide.md](ultrawide.md) is the research for that hook, on the
  old base.
- Frame captures use `XBE_CAPTURE_EVERY=<n>` and write one folder for each frame (`final.bmp`,
  `frame.txt`). The old base had other switches for it, and those do not exist now.
  [building.md](building.md#test-switches) lists the switches of the current SDK.
- No package holds the game's translated code. The first start builds it from the player's disc
  with the compiler in the package. On Windows and Linux it is in `compiler/` beside the program.
  On macOS it is inside the app in `Contents/Resources/compiler/`.
- The launcher opens before the game. A game turns it on with `GameInfo::launcher`. The SDK's
  README (`sdk/README.md`, section Launcher) says how a game adds settings, presets and a skin.
- Point sprites are not drawn on macOS. Texture packs and texture dumps are off outside Windows.
- `recomp xbe kernel` counts 155 of the game's 160 kernel imports as covered by the
  current SDK, and 270 exports in all. The other 5 are `IoQueryVolumeInformation`,
  `NtCreateIoCompletion`, `NtRemoveIoCompletion`, `NtSetIoCompletion` and `ObOpenObjectByName`. A
  call of one of them traps. The walk to a loaded household passes on Windows and macOS, so
  that walk calls none of them. [kernel-coverage.md](kernel-coverage.md) is the count on the old
  base (160 of 160).

## Names of the game's functions

`config/game.toml` names the XDK functions of the XBE. `xbe_symbols` of the SDK wrote it, and
it was corrected by hand. The names of the game's own functions (`sub_XXXXXXXX` in
`src/game/`) come from [julian-perge/bustin-out-recomp](https://github.com/julian-perge/bustin-out-recomp),
a byte-matching decompilation of the same XBE: its
[symbols.txt](https://github.com/julian-perge/bustin-out-recomp/blob/main/config/symbols.txt) has them.
