# Settings

RecompLauncher, the game's own launcher and the F1 panel write `settings.toml`. The game reads it
from the [data folder](#where-the-files-are) at each start. "Launcher" below means the game's
own launcher.

## Keys

| Key | Launcher page | Values |
| --- | --- | --- |
| `display_mode` | Display | `fullscreen`, `borderless` (default), `windowed` |
| `width`, `height` | Display (Resolution) | the output size in pixels. `0` is the size of the desktop (default) |
| `fps_cap` | Display | the most frames in a second. `0` is unlimited, `1` is the display's refresh rate, default `60` |
| `vsync` | Display | `true` (default), `false` |
| `aspect_ratio` | Display | `auto` (default), `4:3`, `16:9`, `16:10`, `21:9`, `32:9`. The game draws a 16:9 picture, or a 4:3 one for `4:3` and for `auto` on a window or display narrower than 3:2. Black bars fill what the picture does not |
| `ultrawide` | Display | locked in this game: it does not draw a wider view yet |
| `hdr`, `hdr_paper_white`, `hdr_peak` | Display | Windows only: [windows.md](windows.md#hdr) |
| `render_percent` | Graphics | the render scale, in percent of the output height: 25 to 400, default `100` |
| `anisotropic_filtering` | Graphics | `0` is as the game asks (default), else `2`, `4`, `8`, `16` |
| `renderer` | Graphics | Windows only: `d3d12`, `d3d11`, `vulkan` ([windows.md](windows.md#renderer)) |
| `custom_textures`, `dump_textures`, `texture_dump_format` | Graphics | Windows only: [windows.md](windows.md#texture-packs) |
| `audio_output` | Audio (Speakers) | `0` automatic (default), `1` stereo, `2` 5.1 surround, `3` mono. 5.1 surround works on Windows only. From v0.1.0-jp.4, Linux and macOS have `0` stereo (default) and `3` mono |
| `keyboard_mouse` | Controls | `true` (default): the keyboard and the mouse play as the first controller. `false` turns both off while a controller is connected. With no controller the keyboard always plays |
| `mouse_camera` | Controls | the speed of the mouse camera in percent: 25 to 300, default `100`. No preset sets it |
| `skip_launcher` | Launcher | `true` starts straight into the game. Hold Shift, or Back on a controller, while the game starts to see the launcher again |
| `disc` | home page (Change) | the path of the chosen disc image or disc folder |
| `join_ip` | none | nothing in this game, which has no system link. The SDK writes the key for games that have it |

## Presets

| Preset | What it sets |
| --- | --- |
| Recommended | a borderless window at the desktop's resolution, 60 fps cap, vsync, 16x anisotropic filtering, automatic aspect ratio, texture packs on, keyboard and mouse on |
| Original Xbox | 4:3, 60 fps cap, vsync, textures filtered as the game asks, no texture packs, HDR off, keyboard and mouse off |
| Steam Deck (Windows and Linux only) | fullscreen at 1280 x 800, 60 fps cap, vsync, 4x anisotropic filtering, HDR off, keyboard and mouse on |

The first start, with no `settings.toml`, applies Recommended, or Steam Deck on a Steam Deck.
The home page shows "Custom" when no preset matches.

## The look of the launcher

`launcher/skin.rcss` and `launcher/disc.rcss` are the skin, and the build puts them into the
executable. The launcher uses `disc.rcss` only while a disc that can start is chosen. Its
pictures come from `textures.arc` of that disc: the logo, the background of the start screen and
one loading picture, which changes each day. `src/common/launcher_skin.cpp` reads them and
measures the colours of the buttons and panels from the logo and the background. A word such as
`$(accent)` in `disc.rcss` stands for one measured colour. To change the skin without a build,
put a copy of the `launcher` folder beside the executable.

## The F1 panel

F1 changes the display mode, the resolution, the aspect ratio, vsync, the frame rate cap, the
render scale and anisotropic filtering while the game runs. The [README](../README.md#settings)
has the rows. **Apply** uses them at once. **Save** also writes them to `settings.toml`.

**Quit game** is at the top right of the panel. It asks first, because what you did not save in the
game is lost. The mouse cursor shows while the panel is open and is hidden while it is closed.

## Where the files are

The data folder holds `settings.toml`, your saves in `hdd/E` and your logs in `logs/`.

- With RecompLauncher on any system, open `recompdata` in the game's folder.
- Without RecompLauncher on Windows or Linux, open the folder that holds the program.
- Without RecompLauncher on a Mac, open `~/Library/Application Support/SimsBustinOut`.

| Windows and Linux without RecompLauncher | Mac app or RecompLauncher on any system | Content |
| --- | --- | --- |
| `settings.toml` | `settings.toml` | the settings |
| `hdd/` | `hdd/`, and `cache/hdd/` for the drives X, Y and Z | the Xbox hard disk of the game. The saves are in `hdd/E` |
| `logs/` | `logs/` | the logs |
| `textures/` | `textures/` | Windows: texture packs and saved textures |
| `CrashDumps/` | `CrashDumps/` | Windows: the dump of a crash |
| `shadercache/` | `cache/shadercache/` | the compiled shaders of the Vulkan renderer, and those of the Direct3D 12 renderer in `dxbc/`, with the list of its pipelines in `d3d12-pipelines.bin` |
| `compiler/work/` | `cache/work/` | the work files of the build of the game code |
| `SimsBustinOut.dll` on Windows or `SimsBustinOut.so` on Linux | `build/SimsBustinOut.dll` on Windows, `build/SimsBustinOut.so` on Linux or `build/SimsBustinOut.dylib` on macOS | the built game code and its `SimsBustinOut_built.txt` file |

On Windows and Linux, `compiler/` and `assets/` stay beside the program. You can put the disc
image or the extracted disc files in `assets/` when playing without RecompLauncher.
The Mac app includes its own compiler. Choose your disc in the launcher.
