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
| [abilliontokens/XboxXBERecomp](https://github.com/abilliontokens/XboxXBERecomp) | The fork that the port used until 2026-12-02 (branch `bustinout-port`). It has its own Vulkan backend. |

## What stands in for the console

The game runs its own code. Each row names a part of the console that the runtime replaces, and what
differs from a real Xbox. [deviations.md](deviations.md) has the changes to the game's own code.

| Part of the console | What stands in for it | What you can notice | The file that shows it |
| --- | --- | --- | --- |
| Graphics chip | The Direct3D functions of the game draw on Direct3D 12, Direct3D 11 or Vulkan, at the size that `render_percent` gives | The picture is sharper. The two filters that softened it for a television do nothing | `SetFlickerFilter` in `sdk/runtime/xdk/d3d8.cpp` |
| Four samples in each pixel | One sample. The SDK only converts the positions ([picture-rect.md](picture-rect.md#positions-count-double)) | Edges are as rough as `render_percent` leaves them. There is no anti-aliasing setting ([XboxXBERecomp#193](https://github.com/julian-perge/XboxXBERecomp/issues/193)) | `SetMultiSampleType` in `sdk/runtime/xdk/d3d8.cpp` |
| Points | Drawn with geometry shaders, which a Mac does not have | macOS draws no points | `geometry_` in `sdk/runtime/gpu/vulkan.cpp` |
| The shape of the picture | The game is told that the television is wide, but not for `aspect_ratio = "4:3"`, and not for `auto` on an output narrower than 3:2 | 16:9 or 4:3, with black bars where the window has another shape | `Widescreen` in `sdk/runtime/app/settings.cpp` |
| The signal at the end of each picture | It comes 60 times a second, at every frame limit and on every display | Code that waits for it does not run faster with more frames | `VerticalBlank` in `sdk/runtime/xdk/d3d8.cpp` |
| Movies | The game's own decoder, recompiled. The SDK has none for XMV | Nothing | `code_sections` in `config/game.toml` |
| Sound chip | A mixer in software. Stereo or mono, and 5.1 on Windows only | Nothing known. The SDK ignores a start time of a sound, and it holds a sound with the flag 4 until `IDirectSound_SynchPlayback`. The three calls of this game (`0x17EBAF`, `0x17EBC7`, `0x17EC7F`) give the time 0 and no flag 4. The effects image of this game has one effect, the crosstalk, and the mixer plays it: the log says `dsound: effects image, reverb 0, effects 0 crosstalk` | `PlayEx` in `sdk/runtime/xdk/dsound.cpp`, `sdk/runtime/xdk/dsp_image.cpp`, `sdk/runtime/audio/sdl_audio.cpp` |
| Processor | Each thread of the game is a thread of the computer. The game measures time with a counter of 733 MHz, as on the console | Threads really run at the same time. On the console one processor shared them, so a fault in their order can show here only | `x86_rdtsc` in `sdk/runtime/cpu/dispatch.cpp` |
| Controllers | SDL gamepads at the ports 1 to 4 | A new controller reaches the game with a short delay: SDL must report it first, and the runtime looks for a change, waits 250 ms and looks again. A, B, X, Y, black and white are pressed or not, without a pressure between | `UpdatePorts` in `sdk/runtime/xdk/xapi.cpp`, `Read` in `sdk/runtime/core/input.cpp` |
| Memory units | None | The game saves only to the hard disk | `XInputOpen` in `sdk/runtime/xdk/xapi.cpp` |
| Hard disk | The folder `hdd` ([settings.md](settings.md#where-the-files-are)) | The game always sees 8 GB free of 16 GB, also on a full disk | `NtQueryVolumeInformationFile` in `sdk/runtime/kernel/files.cpp` |
| The key that signs saves | Zeros, the same on each computer | A save of this port loads on another computer. One of a real Xbox is refused as "Unable to load saved game", until it is signed again ([XboxXBERecomp#131](https://github.com/julian-perge/XboxXBERecomp/issues/131)) | `XboxSignatureKey` in `sdk/runtime/kernel/xboxkrnl.cpp` |
| The settings of the console | Fixed: English, North America, NTSC with 60 Hz. What the game writes there is lost | The language follows no setting | `ExQueryNonVolatileSetting` and `ExSaveNonVolatileSetting` in `sdk/runtime/kernel/xboxkrnl.cpp` |
| Disc drive | The disc image or a folder. A hook answers the question whether the disc is genuine ([xbe-redump.md](xbe-redump.md)) | Loading takes the time of your disk | `sdk/runtime/kernel/disc.cpp`, `sub_001017BD` in `src/game/hooks.cpp` |
| Dashboard | None | A call that goes back to the dashboard is refused, and one that restarts the console ends the program | `XLaunchNewImageA` in `sdk/runtime/xdk/xapi.cpp`, `HalReturnToFirmware` in `sdk/runtime/kernel/xboxkrnl.cpp` |
| Network | The XBE has no network library, and the names in the config are 0 | The setting `join_ip` changes nothing in this game | `config/game.toml` |
| Kernel | 155 of the 160 functions that the game imports, by `blood run recomp.main -- xbe kernel assets/default.xbe` | `IoQueryVolumeInformation`, `NtCreateIoCompletion`, `NtRemoveIoCompletion`, `NtSetIoCompletion` and `ObOpenObjectByName` stop the game when it calls one. The walk to a household passes, so it calls none of them | `sdk/runtime/kernel` |

Nobody has compared the sound or the picture with a real Xbox side by side.

## What the SDK adds

- The launcher opens before the game. A game turns it on with `GameInfo::launcher`. The SDK's
  README (`sdk/README.md`, section Launcher) says how a game adds settings, presets and a skin.
- No package holds the game's translated code. The first start builds it from the player's disc
  with the compiler in the package. On Windows and Linux it is in `compiler/` beside the program.
  On macOS it is inside the app in `Contents/Resources/compiler/`.
- Texture packs, texture dumps and HDR work on Windows only. HDR needs the Direct3D 12 renderer.
- A frame capture writes `final.bmp` and `frame.txt` into a folder that has the date and the second as its
  name. `XBE_CAPTURE_EVERY=<n>` captures every nth frame, and none while the capture folder holds a file named
  `pause`. Two captures in one second share a folder, and the later one overwrites the files of the earlier one.
  [building.md](building.md#test-switches) lists the switches.

## Names of the game's functions

`config/game.toml` names the XDK functions of the XBE. `xbe_symbols` of the SDK wrote it, and
it was corrected by hand. The files `config/found-*.toml` say how each name was found. The names of the
game's own functions (`sub_XXXXXXXX` in `src/game/`) come from
[julian-perge/bustin-out-recomp](https://github.com/julian-perge/bustin-out-recomp),
a byte-matching decompilation of the same XBE: its
[symbols.txt](https://github.com/julian-perge/bustin-out-recomp/blob/main/config/symbols.txt) has them, and
those of the Direct3D library too.

- 48 names have the address 0. 41 are functions for Bink movies and the network, which this XBE does not
  have. The other seven are `crt_atan`, `crt_cos`, `crt_log`, `crt_log10`, `crt_sin`, `crt_sqrt` and
  `crt_tan`. No body was found for them, and `config/found-crt-xapi.toml` has the leads.
- **A crash at a small address, with `0x266578` in `ecx` or `edi`,** means that the game runs Direct3D code of
  its own that expects the graphics chip. `0x266578` is the part of the device that holds the address of
  the chip, and that address is 0 here. Name the Direct3D function at the top of that chain in
  `config/game.toml`, and not the one that crashed. `D3DDevice_Reset` was found this way.
- **A write to `0x68084C`** is the same fault one step later: the code took the address 0 and added the number of
  a register of the chip. Two functions without a name write there, `sub_00248140` (`0x248160`, `0x248248`) and
  `sub_00252250` (`0x25227A`, `0x252296`). No run has shown either. A search of the recompiled code and of the XBE
  found no call, no jump and no stored address that leads to `sub_00248140`, and one stored address for
  `sub_00252250`.
- `"0x2283CD"` stands under `[functions]` because only a stored pointer leads to it. Without it the game stops
  at its start. Another function of that kind can come up in a part of the game that nobody has played, and
  `sdk/docs/faults.md` says how to add it.
