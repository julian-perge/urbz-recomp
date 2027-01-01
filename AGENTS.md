# Rules for agents in this repository

The skill `sdk/.agents/skills/xbox-recomp/SKILL.md` says which document of the SDK you need to build, check or
debug a game. [docs/building.md](docs/building.md) has the modes and the switches of this one.

Each rule names what stops the mistake. A rule with "Nothing" in the second column is a judgment call:
read it before you write or run a check. `recomp <command>` stands for `blood run recomp.main -- <command>`.

| Rule | What enforces it |
|---|---|
| A round of checks walks into the Create-an-Urb room at most 3 times on macOS and Windows, and 1 time on Linux. A new criterion that needs the room goes into a mode that walks there already. | `recomp check all` counts the walks, and fails over 3 on macOS and Windows and over 1 on Linux. The walks of a second start after a cold one stand beside the count. |
| A mode runs once per commit and computer. | `recomp check` prints the pass from its ledger and starts no game. Only `--again "<reason>"` runs the mode again, and the reason goes into the ledger. |
| Every walk skips the boot movies. | The first step of the walk `room` in `tools/game/walks.blood` presses START until the state `title` holds, and the walks to the city start behind it. The main scene of a round looks at one picture of the movies before its walk, and a test in `tools/game/criteria_tests.blood` counts that look. |
| A limit of a check is the number that the owner accepted, with the quote, its date and its place in `tools/game/limits.blood`. A run outside the limit is a finding for an issue. Do not widen the limit to pass. | `recomp rules` fails on a changed limit without a new quote that the commit message names. A person decides in the review whether the quote is true. |
| A criterion leaves a table of `tools/game` only when the owner accepted that. | `recomp rules` fails on a removed or renamed row without a line `Accepted: <place>, <date>: <id>` in the commit message. |
| A higher frame rate makes the picture smoother and changes no speed ([docs/deviations.md](docs/deviations.md#the-rules)). | `recomp check speed` measures the clock, the game time, the sound, the camera and the menu at each frame limit. It is no part of `all`, so run it after a change in `src/game`. `recomp release build` and `recomp release publish` refuse a version without its pass on each system of the release. |
| Each function that `src/game` replaces has a row in `docs/deviations.md`. | `recomp docs` fails without it, also on GitHub. |
| A name, the SHA-1 of the XBE and a limit are written once, in `tools/game`. | `recomp facts --check` fails on each place of the list `places` that says something else. |
| A document names only commands, modes, switches and files that are there. A section with old text starts with `> **History.**`. | `recomp rules` fails on the line. |
| Prove a change with 1 run of its mode on each system that the change can affect, and with 2 runs when a walk or `tools/states.toml` changes. The pull request says why the other systems are not affected. | Nothing. |

When the owner corrects a mistake, fix it and add its rule here. Enforce the rule in a tool when that is
possible, and drop the rule once the mistake cannot happen.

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
