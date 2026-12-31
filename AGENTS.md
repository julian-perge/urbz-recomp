# Rules for agents in this repository

Each rule names what stops the mistake. A rule with "nothing" in the second column is a judgment call:
read it before you write or run a check.

| Rule | What enforces it |
|---|---|
| A mode runs once per commit and computer. | `recomp check` prints the pass from its ledger and starts no game. Only `--again "<reason>"` runs the mode again, and the reason goes into the ledger. The old scripts for macOS and Windows have no ledger: nothing. |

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
