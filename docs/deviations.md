# Where the port changes the original game

The port runs the game's own code, recompiled from the disc. This file lists each place where
the port changes what that code does, the rules that decide such a change, and the known
differences that nobody has changed yet. The addresses are those of `default.xbe`.

The runtime that stands in for the console's hardware and system software is not listed here.
See [sdk.md](sdk.md) for it.

## The rules

Julian set these rules on 2026-12-28, after the report
[#176](https://github.com/julian-perge/bustinout-recomp/issues/176).

1. **A higher frame rate makes the picture smoother. It changes no speed.** Everything takes
   the time that it takes on the console at 60 Hz. A PAL disc has 50 Hz as its reference. The
   port was tested with the NTSC disc only.
2. **The kind of code decides how it keeps its speed.**
   - Code that multiplies by the frame time at `[0x30AAD4]` stays as it is. It is smooth at
     every frame rate.
   - Code that moves something by a fixed step in each frame gets its step scaled by the frame
     time. The motion stays smooth. The arithmetic then differs slightly from the console's.
   - Code that counts frames for something that is on or off runs on a tick of 60 Hz. Examples
     are a blink, a timer, a chance in each frame and the clock of a script.
3. **What the original game does at 60 Hz stays**, also when a player reports it as a fault.
   It changes only when evidence shows that the original game does something else. Evidence for
   the Xbox game is its code in Ghidra. A run of the GameCube version in an emulator supports a
   claim and does not prove it.
4. **Each change gets a row in this file**, in the pull request that makes the change.
   `blood run recomp.main -- docs` fails when a file in `src/game` replaces a function that this
   file does not name.

One alternative was not chosen: to run the game's logic at a fixed 60 Hz and let the renderer
draw the frames in between. It needs no fix for each function and keeps the console's
arithmetic. It is a large renderer project, and it adds up to 17 ms of delay to each input.

## Changes to the game's own code

| Function | The original game | The port | Switch |
| --- | --- | --- | --- |
| `sub_001232F0`, `sub_00123430`: the frame step | Counts the time of a frame in whole ticks of 1/60 s, with at least one tick, and averages three frames. A frame shorter than 16.7 ms still moves the world by 1/60 s, so the game runs faster above 60 fps | Counts ticks of 1 ms, so the world moves by the time that passed. The ceiling of 0.25 s for one frame stays. The average of three frames is gone | `SIMSBO_NO_STEP=1` runs the original |
| `sub_00124C40`, when the camera zoom `sub_00015510` calls it | The zoom moves the camera by the stick's value once in each frame | The stick's value is scaled by the frame time, so a hold zooms as far as at 60 fps. Below 60 fps the zoom is faster than on the console at that frame rate | `SIMSBO_NO_STEP=1` also turns the scale off |
| `sub_001287C0`: the aspect of the picture | Returns 4:3 or 16:9 | Returns the chosen aspect, or the shape of the output, to the 10 call sites that build a projection. This is active only with the test switch `SIMSBO_HORPLUS` and the setting `ultrawide`. Otherwise the original runs | `SIMSBO_NO_WIDE=1` runs the original |
| `sub_00012280`: the update of each frame | Reads the pad, among other work. When the last presses match the button sequence of a cheat, the game calls `sub_00072010`, which turns that cheat on or off | Calls `sub_00072010` first for each cheat that the player clicked in the F1 panel, under the conditions that the game sets for a sequence on the pad. A click is dropped when they do not hold. Then the original runs ([cheats.md](cheats.md)) | None. Without a click only the original runs |
| `sub_000CAE80`: the draw of the name keyboard | Adds 1 to a counter in each draw, and shows the cursor for 10 of 20 draws | The counter goes up at most 60 times a second, or 50 on a PAL disc. Below that frame rate it goes up once in each draw, as in the original | `SIMSBO_NO_CONSOLE_RATE=1` runs the original |
| `sub_000D2970`: the update of a goal or reward icon | Adds a fixed angle, 6 degrees, in each update | The angle is scaled by the frame time, so an icon takes the same time for a turn at every frame rate. Below 60 fps it turns faster than on the console at that frame rate | `SIMSBO_NO_CONSOLE_RATE=1` runs the original |
| `sub_002041D0`: the update of the sound scripts | Adds 1 to the clock of the scripts and steps the queued scripts, once in each frame | The whole update runs at most 60 times a second, or 50 on a PAL disc. Below that frame rate it runs once in each frame, as in the original | `SIMSBO_NO_CONSOLE_RATE=1` runs the original |
| `sub_000C30B0`: the camera of a vehicle trip | Holds a shot for 72 updates, one in each frame | The hold goes down at most 60 times a second, or 50 on a PAL disc. Below that frame rate it goes down once in each update, as in the original | `SIMSBO_NO_CONSOLE_RATE=1` runs the original |
| `sub_00014930`, when the camera of a vehicle trip calls it | Returns the position of the camera. The caller then closes 1% to 3% of the distance to its target in each frame | The two follow factors of the caller are scaled by the frame time, so the camera takes the same time at every frame rate. Below 60 fps it follows faster than on the console at that frame rate | `SIMSBO_NO_CONSOLE_RATE=1` runs the original |
| `sub_000C5200`: the update of a vehicle trip | Moves the daylight by 1/900 in each frame, and by 1/180 more near the end of the trip | Both steps are scaled by the frame time, so the daylight takes the same time at every frame rate. Below 60 fps it changes faster than on the console at that frame rate | `SIMSBO_NO_CONSOLE_RATE=1` runs the original |
| `sub_000C4490`: the movement of a vehicle trip | Moves the vehicle sideways by 0.005 units in each frame, or by 0.001 while the trip starts. At its destination the vehicle closes a fixed part of the distance left in each frame, 8.3% by default, but at least 1.575 units a second | Above 60 fps the sideways step and each step of the last part are scaled by the frame time, so the vehicle takes the same time as at 60 fps. At 60 fps and below, the steps are those of the original | `SIMSBO_NO_CONSOLE_RATE=1` runs the original |
| `sub_000C26F0`, when the last part of a vehicle trip calls it | Returns the position of the vehicle. The caller then chooses the step of the frame, and ends the trip when the step is below 0.025 units. Above 63 fps the smallest step is below that, so the vehicle stops short of its destination and jumps the rest | Above 60 fps the caller gets the longest step of a console frame. It then chooses a step of the console, and the vehicle drives up to its destination. `sub_000C4490` scales that step | `SIMSBO_NO_CONSOLE_RATE=1` runs the original |

`SIMSBO_NO_STEP=1` also gives the last eight functions their original rate, because nothing then
measures the frame time for them.

Two runs of one Mac build on 2026-12-29 measured `sub_000CAE80`, `sub_000D2970` and `sub_002041D0`,
without a window. The second run had `SIMSBO_NO_CONSOLE_RATE=1`:

| What a player sees | At 60 fps | At 220 fps without the change | At 220 fps with the change |
| --- | --- | --- | --- |
| The cursor of the name keyboard blinks | 3.0 blinks a second | 11.0 | 3.0 |
| The icon of a locked reward on the goals page turns | Its picture repeats each 0.500 s | Each 0.133 s | Each 0.500 s, at 212 fps |
| The clock of the sound scripts | 60.0 a second | 220.0 | 60.1 |

The cursor numbers come from its counter, which went up 60.0, 220.0 and 60.2 times a second.

Two more runs of one Mac build on 2026-12-29 measured the camera and the daylight of a vehicle trip
in Free Play, without a window. The second run had `SIMSBO_NO_CONSOLE_RATE=1`:

| What a player sees on a vehicle trip | With the change at 60 fps | With the change at 220 fps | Without the change at 220 fps |
| --- | --- | --- | --- |
| The frames left of a camera shot fall | 60.0 a second | 60.0 a second | 220 a second, so a shot ends after 0.33 s |
| A new camera shot starts | 7 times in 30 s | 16 times in 40 s | 46 times in 40 s |
| The camera settles after a new shot, as a time constant | 1.23 s | 1.28 s | 0.37 s |
| The daylight at the end of a trip moves | Not measured | 0.400 a second | 1.457 a second |

A new shot starts by chance, so its count varies from run to run.

Two runs of one Mac build on 2026-12-29 measured the arrival of the vehicle in Free Play, with the 3
at `[0x32183C]` that the game sets. The first was the `speed` check in a window, which the display held
at 120 fps. The second had no window and `SIMSBO_NO_CONSOLE_RATE=1`:

| The vehicle at its destination | With the change at 120 fps | Without the change at 220 fps |
| --- | --- | --- |
| The braking begins at a distance of | Not read | 0.548 units |
| It jumps the last | 0.016 units | 0.298 units |

The time of the last 5 units is computed from the code and not measured: 0.85 s at 60 fps, 0.46 s at
220 fps without the change and 0.84 s with it.

[frame-rate.md](frame-rate.md#the-fix-srcgamehookscpp) explains the frame step, and its
[camera section](frame-rate.md#the-camera-zoom-and-the-menu-repeat-2026-12-26) has the
measurements of the zoom. The section on the
[console's rate](frame-rate.md#code-that-counts-frames-2026-12-29) explains the last eight rows.
[picture-rect.md](picture-rect.md#43-and-169) explains the aspect, and [ultrawide.md](ultrawide.md) the
hook on it.

## Changes to library code inside the XBE

The game's executable contains code of the Xbox development kit. The port replaces three of
its functions, because a PC has no such hardware or does not need the work. It replaces a fourth,
`rand`, for one call that the game makes in each frame.

| Function | The original | The port | Switch |
| --- | --- | --- | --- |
| `D3DDevice_InsertCallback` at `0x24D030` | Writes a callback into the list of commands for the graphics chip. The chip's interrupt runs the callback later | Runs the callback at once | None |
| `sub_001017BD`: the media check | Asks the DVD drive for signed data of the disc, and returns to the dashboard when the answer is wrong | Reports success. A disc image has no such data ([xbe-redump.md](xbe-redump.md)) | None |
| `sub_00271F52`: `XGSpliceVertexShaders` | The game asks it to optimize each joined vertex shader | The optimizer is skipped. It stalled the first frame of each new place by 30 to 200 ms ([performance.md](performance.md)) | `SIMSBO_SPLICE_OPTIMIZE=1` runs the original |
| `sub_0021ECDE`: `rand`, when the camera of a vehicle trip calls it | After the hold of a shot, the camera asks for a random number in each frame and starts a new shot in 18 of 2048 cases, about 1 in 114 | The camera gets a random number at most 60 times a second, or 50 on a PAL disc. In the other frames it gets a fixed number that starts no shot. All other callers get the original | `SIMSBO_NO_CONSOLE_RATE=1` runs the original |

## Known differences that nobody has changed yet

These functions count frames, so they run faster above 60 fps. Each one breaks rule 1 until its
fix is merged. Then its row moves to the first table. "Run" means that a run of the port
measured the rate at both frame rates. "Read" means that the rate comes from the code only.

| What a player sees | Function | At 60 fps | At 220 fps | Fix by rule 2 | Evidence |
| --- | --- | --- | --- | --- | --- |
| The menus and the HUD animate | `0x10A9A0` adds the milliseconds of each frame, and starts again from 0 when a Flash frame of 33 ms is due | The selected icon of the pause menu pulses each 0.667 s | Each 0.717 s, which is slower | Keep the rest of the milliseconds | Run |

The report also names pulses of the cross pad buttons on the HUD that run faster. No run has
shown a faster pulse. The pulse that a run could measure is the selected icon of the pause menu,
in the last row of the table. It is the same at 60 and at 120 fps, and slower at 220 fps. In a
capture of the GameCube version on 2026-12-28 it takes 19 to 20 frames at 30 frames a second,
which is 0.63 to 0.67 s. The picture of the cross pad in the pause menu does not change in the
port or in that capture. On 2026-12-29 Julian compared v0.1.0-jp.4 with the GameCube version in
Dolphin, and saw the same pulse of the cross pad buttons in both. A
[comment on #176](https://github.com/julian-perge/bustinout-recomp/issues/176#issuecomment-8195164003)
asks the reporter for a video.

Other functions read the frame counter at `[0x35D22C]`. Nobody has read them for this list. `sub_001F4200`,
the caller of the sound script update, adds 1 to one more counter in each call (`0x1F4214`). Nobody
has read what uses it.

## Original behaviour that stays

| What a player sees | Why it happens | Status |
| --- | --- | --- |
| A jukebox or a stereo starts another song after the camera moved so far away that the music fell silent | `0x1F72D0` stops the music stream when its volume reaches 0. A sound script that waits for the music then goes on, and it can choose a song again | Read in the engine's code. Nobody decoded the script of the jukebox. It does not depend on the frame rate. No run has shown it. In a capture of the GameCube version on 2026-12-28 the same song went on while the Sim walked to the street and back. On 2026-12-29 Julian moved as far from the jukebox as he could and back, in the port and in the GameCube version in Dolphin, and the song did not change in either. Nobody knows whether the volume reached 0 on those walks |
| A jukebox or a stereo starts another song each time the pause menu closes | `0x1F28C0` stops the music stream when the game returns to live mode | Read in the engine's code. The GameCube version does the same: in the capture of 2026-12-28 another song played after at least 2 of 3 closes of the pause menu. On 2026-12-29 Julian heard the song change in the port and in the GameCube version in Dolphin |

## Larger ideas

These are requests of players that would add to the original game. Each one has an issue.

- An anti-aliasing setting:
  [XboxXBERecomp#193](https://github.com/julian-perge/XboxXBERecomp/issues/193).
- Key bindings and a mouse that moves the camera directly, then a mouse pointer:
  [XboxXBERecomp#194](https://github.com/julian-perge/XboxXBERecomp/issues/194).
- DLSS, as research with a prototype:
  [#177](https://github.com/julian-perge/bustinout-recomp/issues/177).
