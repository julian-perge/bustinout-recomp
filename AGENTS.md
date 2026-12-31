# Rules for agents in this repository

The owner corrected these mistakes more than once. Each rule names what stops the mistake. A rule
with "nothing" in the second column is a judgment call: read it before you write or run a check.

| Rule | What enforces it |
|---|---|
| A round of checks walks into the household 2 times. A new criterion that needs a household goes into the `household` mode, not into a mode with its own walk. | `tools/check_macos.sh all` and `tools/check_windows.sh all` count the walks (`SIMSBO_WALKS`, written by `household_walk.note_walk`) and fail over 2. |
| Every walk skips the intro. | `household_walk.TO_TITLE` is the first step of `NEW_GAME` and of `SAVED_GAME`. |
| A frame time check counts late frames one by one. It has no allowance in seconds. | `household_walk.judge_late_frames` with one table of limits for all, which the `household` mode runs on macOS and in both of its starts on Windows, Vulkan and Direct3D 12. |
| A limit of a check is the number that the owner accepted, with the quote, its date and its place in `tools/game/limits.blood`. A run outside the limit is a finding for an issue. Do not widen the limit to pass. | `recomp rules` fails on a changed limit without a new quote that the commit message names. `recomp facts` holds the checks equal to the limits. A person decides in the review whether the quote is true. |
| Prove a change with 1 run of its mode per OS, and 2 runs when the walk or `tools/states.toml` changes. No tables of 10 runs, unless the owner asks for them in that task. | Nothing. |
| Before a stall is put down to the game's own code, name the function (`config/symbols.txt` of the decomp, julian-perge/bustin-out-recomp) and time it per call. | Nothing. |

When the owner corrects a mistake, fix it and add its rule here. Enforce the rule in a script when
that is possible, and drop the rule once the mistake cannot happen.
