# T3 Code setup

This folder runs the [Herdr setup](../herdr/README.md) in T3 Code, a desktop app and server for coding agents.
One orchestrator thread takes requests and gives them to workers. Each worker is its own T3 thread.

The T3 setup uses the `herdr-*` scripts, worktrees, briefs, ledger, and worker rules of Herdr. It does not replace them.

The setup has two machines:

- The **desktop** runs Linux in WSL. The service `t3code.service` runs T3 Code there. The orchestrator and its workers
  run on this machine.
- The **laptop** runs the T3 Code app. The orchestrator can start a worker there with `t3-worker --on laptop`.

`t3/install` does not install T3 Code or create `t3code.service`.

## Contents

| Path | What it does |
|---|---|
| `install` | Copies the files below and writes the settings of T3 Code. |
| `session.md` | The rules for each Claude session in T3 Code. The first lines tell a session if it is the orchestrator or a worker. |
| `orchestrator-skill.md` | The skill `t3-orchestrator`. It replaces the Herdr commands of the `orchestrator` skill with T3 tools. |
| `bin/t3-worker` | Checks a new worker, picks its login, creates its worktree, and prints the JSON for `t3_thread_launch`. It does not start the worker. |
| `bin/t3-orchestrator` | Starts the orchestrator thread. With `--watch`, it reports stuck workers and moves the orchestrator to another login. |
| `bin/t3-timers` | Makes the scheduled tasks of the orchestrator equal to `timers.md`. |
| `bin/t3-from-herdr` | Moves one live Claude Code session from a Herdr terminal into T3 Code, with its conversation. |
| `bin/t3-tell` | Sends a message to a thread by its name. |
| `bin/t3-hc` | Stands in front of `hc`, so that `hc send <name>` also reaches T3 threads. |
| `bin/t3-wt-archive` | Removes a worktree with `herdr-wt-archive`. It refuses the worktree of an active thread. |
| `bin/t3-worktree-setup` | Copies the ignored env files into a worktree that T3 Code creates, and runs the setup hook of the repo. |
| `cleanup.md` | The changes to the Herdr cleanup procedure. The cleanup worker reads it. |
| `lib/` | The connection of the scripts in `bin/` to T3 Code. `rpc.mjs` needs Node 22 or later. |
| `systemd/` | The timer that runs `t3-timers` and `t3-orchestrator --watch` every five minutes. `install` copies it on the desktop only. |
| `tests/` | The tests. They use temporary home folders and stand-in commands. |

## Logins

| Login | Provider instance | Folder | Use |
|---|---|---|---|
| Claude Team | `claude_team` | `~/.claude-team` | The default for new threads, and the first choice for workers |
| Claude Ultra | `claudeAgent` | `~/.claude-work` | The first choice for the orchestrator, the fallback for workers, and each task that needs Chrome |
| ChatGPT | `codex` | `~/.codex-work` if it exists, else `~/.codex` | Workers with `--agent codex`, and the orchestrator when both Claude logins are full |

- `t3-worker` asks `herdr-claude-usage` which Claude login has room. If no login has room, it stops.
- `t3-worker` refuses a Codex worker when the ChatGPT plan is full, because Codex then takes paid credits.
- `install` never reads or copies a login. You sign in to each one yourself.

### Limits

`t3-orchestrator --watch` moves the orchestrator between the logins. It uses the limit rules of Herdr:

- From Claude Ultra, it moves to Claude Team at 98% of the week or of the 5-hour window. A window that resets in less
  than 30 minutes does not count.
- If both Claude logins are full, it moves to ChatGPT. It does this only when the plan of ChatGPT has room.
- When Claude Ultra has room again and the orchestrator is quiet for five minutes, it moves back. From ChatGPT, it
  also moves to Claude Team when only that login has room.
- If it cannot read a limit, it does not count that login as full.

A move keeps the thread, but it starts a new session. The orchestrator first writes `t3-login-handoff.md`, and the new
session reads it. After 15 minutes without that file, the move continues without it. A session that stopped at its limit
moves at once.

- To see the next action without a change, run `t3-orchestrator --dry-run`.
- To move by hand, run `t3-orchestrator --to team`. The timer completes the move after the handoff. If Claude Ultra
  has room, the timer later moves the orchestrator back.

The watch also tells the orchestrator once about each worker that failed or waits for an answer. It ignores threads that
you started by hand.

`t3-orchestrator` does not move workers. T3 Code resumes a limited worker after the reset.

### Claude in Chrome

Chrome works only with Claude Ultra, because the extension is signed in to that account. `install` sets the
`--chrome` flag for that login only. `t3-worker --chrome` always picks Claude Ultra, and it refuses `--profile team`
and `--agent codex`.

`install` reads the browser name from `HERDR_BROWSER` in `~/.config/herdr-core/local.env`. It adds that name to the
installed `session.md`. If the name is empty, it adds no browser rule.

## Install

Do these steps on each machine:

1. Set up Herdr with [SETUP.md](../herdr/SETUP.md). The T3 scripts need its commands and files.
2. Install T3 Code.
3. Set `HERDR_BROWSER` in `~/.config/herdr-core/local.env`.
4. Sign in to Claude Ultra: run `CLAUDE_CONFIG_DIR=~/.claude-work claude`, then `/login`.
5. Sign in to Claude Team: run `CLAUDE_CONFIG_DIR=~/.claude-team claude`, then `/login`.
6. Sign in to ChatGPT: run `codex login`. If `~/.codex-work` exists, run `CODEX_HOME=~/.codex-work codex login`.
7. Run `t3/install desktop` on the desktop, or `t3/install laptop` on the laptop.

T3 Code can stay open during the install, because it reloads `settings.json` live.

Do these steps on the desktop:

1. Add each clone as a project: `t3 project add ~/Git/<repo>`.
2. Add the folder for workers without a repository: `t3 project add ~/.herdr/reports`.
3. Add the folder of the orchestrator: `t3 project add ~/.herdr/orchestrator`.
4. Run `t3-orchestrator`. It starts the orchestrator thread on Claude Ultra and prints its link. A second run
   only prints the link.
5. Start the timer: `systemctl --user daemon-reload && systemctl --user enable --now t3-orchestrator.timer`.

`install` does not start the timer. It copies the files and does not link them. After a `git pull`,
run it again. A second run without a change in the sources changes nothing.

`install` keeps each setting that it does not own. Before its first change of `~/.t3/userdata/settings.json`, it copies the file to
`settings.json.before-herdr-setup` in the same folder. Later runs keep that copy.

## Link the machines

A laptop worker needs a link in both directions, because it reports to the orchestrator. Each link gives the agents of
one machine full access to T3 Code on the other. Do these steps once for each direction:

1. On the machine that gives access, run `t3 pair`. The code works for five minutes.
2. On the other machine, run
   `t3 environment link http://<name>.<tailnet>.ts.net:3773 --pairing-code <code> --access full-access`.
3. Run `t3 environment list`. It must show `reachable`.

A link expires after 30 days. The list shows the date. To end a link, run `t3 environment unlink <id>`.

## Move from Herdr

Do these steps on the desktop, after the install steps above. Skip step 4 of the desktop steps.

1. Copy `~/.herdr/orchestrator` to a backup folder.
2. Stop the Herdr services: `systemctl --user disable --now herdr-orchestrator.timer herdr-orchestrator-login.timer`.
3. Run `t3-from-herdr orchestrator --orchestrator`.
4. Run `t3-hc on`. Do this on the laptop too.
5. Run `t3-timers`, then start `t3-orchestrator.timer`.
6. For each worker, run `t3-from-herdr <name>` when its turn ends.

Keep `herdr-core.service`, because `hc exec` connects the two machines.

**After the move, do not run `herdr/install desktop`.** It starts the Herdr orchestrator again, so two orchestrators
work from one ledger. An update of `hc` can put back its own link. If `hc send <name>` no longer reaches a thread, run
`t3-hc on` again.

## Timers

`~/.herdr/orchestrator/timers.md` is the record. T3 Code has no cron, so `t3-timers` makes one scheduled task for each
time of a row. To see the differences without a change, run `t3-timers --check`.

T3 Code skips a daily run that it missed by more than ten minutes. A one-time run that never ran shows as `overdue`.

## Cleanup

The orchestrator settles the thread of a finished worker. Then its cleanup worker removes the worktree and keeps the
branch. `cleanup.md` owns the procedure.

- To remove a worktree, run `t3-wt-archive <path>`. A thread is active until it is settled.
- To see the worktrees of active threads, run `t3-wt-archive --list`.
- If T3 Code does not answer, `t3-wt-archive` removes nothing.

## Tests

Run `python3 -m unittest discover -s t3/tests`. The tests do not touch your T3 Code, Herdr, or logins.

## Go back to Herdr

The Herdr files stay in place, so you do not need to install Herdr again. Do these steps on the desktop:

1. Let the T3 workers finish, or interrupt them. Two workers must not own one task.
2. Stop the timer: `systemctl --user disable --now t3-orchestrator.timer`.
3. Delete the scheduled tasks of the orchestrator in T3 Code. The rows stay in `~/.herdr/orchestrator/timers.md`.
4. Settle the orchestrator thread in T3 Code, and delete `~/.herdr/orchestrator/t3-thread`.
5. Run `t3-hc off`. Do this on the laptop too.
6. Delete the folder `t3-orchestrator` in `~/.herdr/orchestrator/.claude/skills` and in `~/.herdr/orchestrator/.agents/skills`.
7. Run `herdr/install desktop`. It enables the Herdr services and timers.
8. Run `systemctl --user start herdr-core.service herdr-orchestrator.timer && herdr-orchestrator`.
   It starts the Herdr orchestrator, or shows it when it already runs.

The Herdr orchestrator then has the ledger, but not the conversation that you had in T3 Code.

To undo the T3 settings too, copy `settings.json.before-herdr-setup` over `settings.json`. This also
removes the changes that you made in T3 Code after the first install.
