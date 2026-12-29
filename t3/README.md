# T3 Code setup

This folder runs the [Herdr setup](../herdr/README.md) in T3 Code, a desktop app and server for coding agents.
One orchestrator thread takes requests and gives them to workers. Each worker is its own T3 thread.

The T3 setup uses the `herdr-*` scripts, worktrees, briefs, ledger, and worker rules of Herdr. It does not replace them.

The setup has two machines:

- The **desktop** runs Linux in WSL. The service `t3code.service` runs T3 Code there. The orchestrator and its workers
  run on this machine.
- The **laptop** runs the T3 Code app. The orchestrator can start a worker there only when `t3_environment_links`
  lists the laptop.

`t3/install` does not install T3 Code or create `t3code.service`.

## Contents

| Path | What it does |
|---|---|
| `install` | Copies the files below and writes the settings of T3 Code. |
| `session.md` | The rules for each Claude session in T3 Code. The first lines tell a session if it is the orchestrator or a worker. |
| `orchestrator-skill.md` | The skill `t3-orchestrator`. It replaces the Herdr commands of the `orchestrator` skill with T3 tools. |
| `bin/t3-worker` | Checks a new worker, picks its login, creates its worktree, and prints the JSON for `t3_thread_launch`. It does not start the worker. |
| `bin/t3-worktree-setup` | Copies the ignored env files into a worktree that T3 Code creates, and runs the setup hook of the repo. |
| `tests/` | The tests. They use temporary home folders and stand-in commands. |

## Logins

| Login | Provider instance | Folder | Use |
|---|---|---|---|
| Claude Team | `claude_team` | `~/.claude-team` | The default for new threads, and the first choice for workers |
| Claude Ultra | `claudeAgent` | `~/.claude-work` | The fallback, and each task that needs Chrome |
| ChatGPT | `codex` | `~/.codex-work` if it exists, else `~/.codex` | Workers with `--agent codex` |

- `t3-worker` asks `herdr-claude-usage` which Claude login has room. If no login has room, it stops.
- `t3-worker` refuses a Codex worker when the ChatGPT plan is full, because Codex then takes paid credits.
- `install` never reads or copies a login. You sign in to each one yourself.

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
4. Start a thread in the orchestrator project and load the skill `t3-orchestrator`.

`install` copies the files and does not link them. After a `git pull`, run it again. A second run without a change in
the sources changes nothing.

`install` keeps each setting that it does not own. Before it changes `~/.t3/userdata/settings.json`, it copies the file to
`settings.json.before-herdr-setup` in the same folder. A later change replaces that copy.

## Tests

Run `python3 -m unittest discover -s t3/tests`. The tests do not touch your T3 Code, Herdr, or logins.

## Go back to Herdr

The Herdr files stay in place, so you do not need to install Herdr again. Do these steps on the desktop:

1. Let the T3 workers finish, or interrupt them. Two workers must not own one task.
2. Delete the scheduled tasks of the orchestrator in T3 Code. The rows stay in `~/.herdr/orchestrator/timers.md`.
3. Settle the orchestrator thread in T3 Code.
4. Delete the folder `t3-orchestrator` in `~/.herdr/orchestrator/.claude/skills` and in `~/.herdr/orchestrator/.agents/skills`.
5. Run `herdr/install desktop`. It enables the Herdr services and timers.
6. Run `systemctl --user start herdr-core.service herdr-orchestrator.timer && herdr-orchestrator`.
   It starts the Herdr orchestrator, or shows it when it already runs.

To undo the T3 settings too, copy `settings.json.before-herdr-setup` over `settings.json`. Do this only if you ran no
later install that changed the settings, because the copy holds only the last version.
