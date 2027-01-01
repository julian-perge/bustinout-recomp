# Rules for agents in this repository

The skill `sdk/.agents/skills/xbox-recomp/SKILL.md` says which document of the SDK you need to build, check or
debug a game. [docs/building.md](docs/building.md) has the modes and the switches of this one.

The owner corrected these mistakes more than once. Each rule names what stops the mistake. A rule
with "Nothing" in the second column is a judgment call: read it before you write or run a check.
`recomp <command>` stands for `blood run recomp.main -- <command>`.

| Rule | What enforces it |
|---|---|
| A new criterion that needs a household goes into a mode that walks there already. | `recomp check all` counts the walks of the round, and fails over the limits `WALKS_ON_*` of `tools/game/limits.blood`. |
| A new walk begins like the others, with the step that skips the intro. | Nothing. The step is `TO_TITLE` in `tools/game/walks.blood`. |
| A frame time check counts late frames, and has no allowance in seconds. | Its limits count frames. [docs/performance.md](docs/performance.md#the-frame-rule-of-household) has the reason. |
| You cannot change a limit of a check or take out a criterion. Report the measured value and ask the owner. The commit message names the answer: `Accepted: <place>, <date>`, and `: <id>` behind it for a criterion. | `recomp rules` fails without that line, and for a limit without a new quote in `tools/game/limits.blood`. A person decides in the review whether the quote is true. |
| A name, the SHA-1 of the XBE and a limit are written once, in `tools/game`. A document gives the name of a limit and not its number. | `recomp facts --check` fails on each place of the list `places` that says something else. A new copy is on no list: nothing. |
| A higher frame rate changes no speed ([docs/deviations.md](docs/deviations.md#the-rules)). Run `recomp check speed` after a change in `src/game`, because it is no part of `all`. | `recomp release build` and `recomp release publish` refuse a version without its pass on each system of the release. |
| Prove a change with 1 run of its mode on each system that the change can affect, and with 2 runs when a walk or `tools/states.toml` changes. The pull request says why the other systems are not affected. No tables of 10 runs, unless the owner asks for them in that task. | Nothing. |
| Before a stall is put down to the game's own code, name the function ([symbols.txt](https://github.com/julian-perge/bustin-out-recomp/blob/main/config/symbols.txt) of the decompilation has the names) and time it per call. | Nothing. |

When the owner corrects a mistake, fix it and add its rule here. Enforce the rule in a script when
that is possible, and drop the rule once the mistake cannot happen.

## Code Review Rules

Report only what a user or a later check would meet, with the file, the line and the input that shows it. Report these as high priority:

- **A check that compared nothing.** A test, a judge or a command that passes with an empty list, a missing file, a skipped system or a count of 0. The same holds for a check that is `not run` where its table says that it runs.
- **A loosened test, limit or guard.** A larger tolerance, a longer wait, one more try, a wider match, a deleted case or a deleted fault. It needs the cause that a run showed, in the commit message or the pull request.
- **A limit without words of the owner.** A new or changed limit needs a quote with who, when and where, or `.NotAccepted`. Say when the quoted text does not name the number.
- **A fix without its test.** The test must fail when the fix is taken out. A planted fault, or the run that failed before the fix, shows that.
- **A private name or path.** A home folder, a computer, an account, a token, or a file of a game or made from one. The repository is public.
- **A claim without its command.** "Tested", "faster" or a cause in the pull request or a commit, without the command or the run that showed it. A guess must say that it is one.
- **An error that a caller cannot see.** A swallowed failure, an exit code of 0 after one, or a message that names another cause than the real one.

Do not report style, names or missing comments.
