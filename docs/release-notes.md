# The Sims: Bustin' Out v0.1.0-jp.4

You need your own USA disc for the original Xbox. The
[README](https://github.com/julian-perge/bustinout-recomp#readme) has the setup steps for
Windows, Linux and macOS.

## What is new since v0.1.0-jp.3

- This is the first version with a Mac package. It needs Apple Silicon and macOS 12 or newer.
  The compiler comes with the app. Install through [RecompLauncher](https://recomplauncher.com)
  or follow the [Safari steps with pictures](https://github.com/julian-perge/bustinout-recomp/blob/master/README.md#mac-with-safari).
- In v0.1.0-jp.4, RecompLauncher offers 120 fps and **Your display's rate** alongside
  30 and 60 fps. Windows and Linux also offer 144, 240 and **No limit**.
- The camera zooms at the same speed at different frame rates. At 60 fps it moves as before.
- On Linux the **Speakers** row offers **Stereo** and **Mono** now. v0.1.0-jp.3 also offered 5.1
  surround there, but the game played it in stereo. Windows keeps 5.1 surround.

## Where to find your saves

With RecompLauncher, open `recompdata/hdd/E` in the game's folder on any system.
Without it, open `hdd/E` beside the program on Windows or Linux. On a Mac, use
`~/Library/Application Support/SimsBustinOut/hdd/E`.

## Keep your saves from v0.1.0-jp.2

Your saves stay in the folder `hdd` beside the program. To take them along, close the game and copy
`hdd/E` into `recompdata/hdd`.

`recompdata` is in the game's folder in RecompLauncher. The game makes `recompdata/hdd` when it
starts for the first time after the setup. To open that folder, choose **Game Settings** on the
game's page, then **Open** in the row **Saves**. Copy your saves before you save a new game, because
the copy can replace a save in the same slot.

Without RecompLauncher, copy the old `E` folder into the new `hdd` folder listed above.

## Known limits

- With Direct3D 12, the game stops once for about 2.5 seconds when it opens the first household
  after an install. Shorter stops can follow it. They can come back once after an update that
  changes the shaders. Nothing is lost.
- A screen wider than 16:9 gets a 16:9 picture with black bars.
- On Windows with a high display scaling, such as 300%, RecompLauncher's setup window can hide its
  buttons. Press Tab to reach them.
- On a GNOME desktop, such as Ubuntu, RecompLauncher's Big Picture mode can stay hidden when the game
  closes. Press Alt+Tab to bring it back.
- Texture packs and HDR work on Windows only. HDR needs the Direct3D 12 renderer.
- macOS draws no point sprites.

## What nobody has tested with v0.1.0-jp.4

- A real controller. The tests used a virtual one.
- The sound. The tests ran without it.
- An AMD card and the Steam Deck.
- A long play session.

When something breaks, open an
[issue](https://github.com/julian-perge/bustinout-recomp/issues) and add the log. To open its
folder in RecompLauncher, choose **Game Settings** on the game's page, then **Open** in the row
**Logs**.
