# Cleanup

You are the cleanup worker. Your brief names the finished workers and the live workers. Do this on
both machines. Run a command on the other machine with `hc exec --on <machine> -- <command>`.

**Never remove a worktree, a terminal, a simulator, or a server that a live worker uses.** When the
brief and `hc ls` disagree about a worker, ask the orchestrator.

## Finish each named worker

1. Look for uncommitted or unpushed work in its worktree. If you find some, skip this worker and report it as a decision for Phillip.
2. Copy any artifacts that exist only in ignored files (for example `.context/`, PDFs, mockups) to
   `~/.herdr/reports/<name>/`.
3. Run `hc kill <name>`, then `hc rm <name>`.
4. Run `herdr-wt-archive <path>` on the worker's machine. It keeps the branch.
   **Never run `herdr-wt-archive --force` without Phillip's approval.** It discards uncommitted work.
5. Close the worker's space in the Herdr window, on the machine that runs the window:
   `herdr-app do space.close '{"id":"<machine>/w-<name>","confirmed":true}'`.

## Sweep

1. Run `hc ls --all`, then `hc rm` each terminal in state `finished`. This includes the setup, start, review, and
   helper terminals.
2. List `~/.herdr/worktrees` on each machine. Archive each worktree that no live worker uses.
   Check it for uncommitted or unpushed work first.
3. List the laptop simulators with
   `DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer xcrun simctl list devices`.
   Ask the worker that owns each simulator if it still needs it. Delete each simulator that no
   live worker needs. Shut down each idle booted simulator. Then run `xcrun simctl delete unavailable`.
4. Stop each dev server and Docker container that no live worker uses.
5. Run `herdr-app ls`, then close each Herdr space with no terminals.
6. Run `herdr-sweep-temp`, read its list, then run `herdr-sweep-temp --yes`. It deletes old scratch folders of
   closed sessions.

## Report

**Do not edit the ledger.** Report to the orchestrator: the workers that you finished, the workers that you
skipped and why, what else you removed, and the free disk space on each machine.
