# Cheats

The **Cheats** section of the F1 panel enters the game's own cheat codes. You can also enter them on
a controller, as on the console. Press all buttons of a code within 1.5 seconds. The public lists of
codes say to pause the game first.

| Bit | Row in the panel | Buttons on the controller | Effect |
| --- | --- | --- | --- |
| 0 | Cheat gnome | R L Down Black Left B | The cheat gnome appears at the house |
| 1 | Give money | L Black Right X Left | The gnome offers money |
| 2 | Fill motives | R Left B Down White | The gnome offers to fill the motives |
| 3 | Unlock all objects | Black Up Y Down R | |
| 4 | Unlock all locations | Black Down R L Down Y | |
| 5 | Unlock all socials | L R A Down Black | |
| 6 | Unlock all skins | L B A Black Down Y | |
| 7 | Team picture | R Black Down | |

L and R are the triggers, and Down, Up, Left and Right the directions of the D-pad. The same code a second
time turns the cheat off. The game keeps the bits in one word of its memory, and they are no part of
`settings.toml`.

## How the panel enters a code

The comment at the top of `src/game/cheats.cpp` has the addresses. In short:

- `sub_00011F20` compares the last six presses with a table of eight rows, which `sub_000720A0` builds
  when the game starts. A match calls `sub_00072010` with the number of the row, and that function
  turns the bit at `0x310C0E` on or off.
- A click in the panel makes the same call, at the same place of the frame. The host replaces
  `sub_00012280` for it ([deviations.md](deviations.md#changes-to-the-games-own-code)).
- The game takes no code while the byte at `0x3DCF70` is set, and the panel keeps to that. No
  instruction of the game sets that byte.

The name of row 6 is a conclusion and not a quote: the game tests its bit for the locked clothes in
Create-a-Sim (`sub_0002BD90`), and the public lists of codes do not have it. In play, a run on
2026-10-19 has shown row 1 only: the log said that the game's word had the bit.
