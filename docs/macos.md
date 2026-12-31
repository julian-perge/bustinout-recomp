# macOS

## What you need

- A Mac with Apple Silicon. The app declares macOS 12 as its minimum.
- Your own disc image of the USA release for the original Xbox (EA-067).

The Mac package starts with v0.1.0-jp.4. It includes the compiler and MoltenVK, which runs
Vulkan graphics through Metal. You need no developer tools or Homebrew.

To build the game from source instead, follow the [macOS build instructions](building.md#macos).

## First start

Follow the [RecompLauncher steps](../README.md#play-with-recomplauncher) to install the game,
choose your disc and set up the game. RecompLauncher leaves the game without a download mark,
so macOS skips the warning about the game.

If you download the zip in Safari, follow the [five steps with pictures](../README.md#mac-with-safari).
The app has no Apple Developer ID. On macOS 27.3.1, we had to approve the app
only the first time we opened it. The first **PLAY** builds the code from the disc.
Allow about 30 to 80 seconds on a clean Mac.
Keep the disc image in place for later starts.

## Find your saves

| How you installed the game | Where to look |
| --- | --- |
| RecompLauncher | In the game's folder, open `recompdata/hdd/E`. **Game Settings**, then **Open** beside **Saves**, takes you to the parent folder. |
| Safari | In Finder, choose **Go**, then **Go to Folder...** and paste `~/Library/Application Support/SimsBustinOut/hdd/E`. |

The app keeps `settings.toml` in `recompdata` with RecompLauncher and in
`~/Library/Application Support/SimsBustinOut` when you open the app yourself.

## Limits

- Point sprites are not drawn.
- Texture packs, texture dumps and HDR work on Windows only. The F1 panel has no HDR row.
- The game code was written for x86, which keeps the order of memory writes between threads.
  arm64 does not. A rare threading fault that the Windows and Linux builds cannot have is
  possible.

## What was tested

The clean Mac tests used macOS 15.6.1 and 27.3.1. On a clean 27.3.1 system without developer tools,
RecompLauncher installed a test app and set up the game. The game saved and
loaded a household. After an update it loaded the same save, and the settings were unchanged.

On 2026-12-05, the household and controller checks passed on an M2 Pro. The game received
all 35 states of a virtual controller. [building.md](building.md#the-modes-on-macos) describes
the checks. An Xbox Elite Series 2 worked over Bluetooth on the old SDK.

Nobody has checked a physical controller, audible sound or a long play session with the new
package. See [performance.md](performance.md) for frame rates and the sound capture.
