# Herdr setup

This folder sets up the [Herdr](https://herdr.dev) desktop app as an agent workspace. One
orchestrator agent takes requests and gives them to Claude Code or Codex workers. It does no other work.
Each worker has its own git worktree, branch, and Herdr space. The orchestrator's rules are in
[`skills/orchestrator/SKILL.md`](../skills/orchestrator/SKILL.md).

The setup has two machines:

- A **desktop** that runs Linux in WSL. It runs the orchestrator and most workers, and it stays on.
- A **laptop** that runs macOS and the Herdr app. It watches and steers, and it takes new work while the desktop runs a game.

## Contents

| Path | What it does |
|---|---|
| `bin/herdr-orchestrator` | Starts the orchestrator, or shows it when it already runs. It resumes the last live conversation. A terminal that holds only a shell gets the orchestrator back in place. |
| `bin/herdr-worker` | Starts a Claude Code or Codex worker in its own space, on this machine or the other one. |
| `bin/herdr-orchestrator-login` | Moves the live orchestrator from the login `team` to `ultra` at a limit, and back after the reset. |
| `bin/herdr-takeover` | Switches the desktop orchestrator and workers between Claude Code and Codex. |
| `bin/herdr-claude-usage` | Prints the use and the reset time of one Claude login. `--text all` prints one line for each login. `--pick` picks the login of a new worker. |
| `lib/usage.py` | Reads the limits of the Claude logins and the ChatGPT plan, and picks the login of a new worker. |
| `lib/profiles.py` | The names and folders of the Claude logins. It makes each folder ready, without the login. |
| `lib/worker-terminal.sh` | The part of `herdr-worker` that runs in the worker's terminal. It starts the agent, and resumes it after a restart. |
| `bin/herdr-wt-new` | Creates a worktree, copies ignored env files, and runs the repo's setup hook. |
| `bin/herdr-wt-run` | Runs the repo's dev server on a free port (`HERDR_PORT`). |
| `bin/herdr-wt-archive` | Runs the repo's archive hook and removes the worktree. The branch stays. |
| `bin/herdr-place` | Prints where new work runs. |
| `bin/herdr-game-check` | Prints `busy` while a game runs on the desktop. |
| `bin/herdr-doctor` | Shows what is missing or different on this machine and on the other one. It changes nothing. |
| `bin/herdr-private` | Moves the private parts between machines, backs them up, and restores them. |
| `lib/backup.py` | The backup: what leaves the machine, the masks, and the check before each push. |
| `bin/herdr-heavy` | Runs a heavy test, build, or Playwright run when the desktop has memory for it, and limits the memory of that job. |
| `earlyoom.default` | Settings of `earlyoom`, which stops one large process before WSL runs out of memory. |
| `bin/herdr-sweep-temp` | Deletes old scratch folders of closed agent sessions. |
| `bin/herdr-show` | Shows an image or a video in a Herdr pane. |
| `bin/herdr-ssh-wsl`, `bin/herdr-wsl-exec` | Let `hc` on the laptop reach WSL through Windows OpenSSH. |
| `install-tools`, `install`, `windows-setup.ps1` | The setup scripts. [SETUP.md](SETUP.md) says when to run each one. |
| `repos/<repo>.sh` | Per-repo hooks: `setup`, `run`, `run_<name>`, and `archive`. |
| `orchestrator-settings.json` | Claude Code settings for the orchestrator only. They hide tool steps, recaps, spinner tips, and turn times. |
| `orchestrator.md` | The delegation rule in the orchestrator's system prompt. It stays there when a long conversation is compacted. Codex gets it as developer instructions. |
| `worker.md` | Rules added to every worker's system prompt. Codex gets them as developer instructions. |
| `systemd/` | Desktop services that start `hc` and the orchestrator at boot, the timer for the login of the orchestrator, the takeover timer, and the backup timer. |
| `app-mods/pr-status/` | A Herdr app panel with the PR and CI state of each space. |
| `app-mods/media/` | A viewer pane for images and videos. It opens the paths that you Cmd-click in a terminal. |
| `app-layouts/phillip.json` | A copy of Herdr's `main` layout with Agents above Spaces in the sidebar. Herdr does not update copies, so compare it with `main` after app updates. |

New worktrees copy the ignored files that the repo's `.worktreeinclude` lists. Without that file,
they copy `.env*` files. This matches Conductor.

## Install

[SETUP.md](SETUP.md) owns the setup of a machine, from an empty computer to a running orchestrator.
Give it to an agent. Run `herdr-doctor --peer` at any time to see what is missing or different.

## Restarts

The orchestrator and the workers come back on their own after a reboot, a WSL stop, or a crash of
`hc`. Each one keeps its terminal address, parent, labels, conversation, profile, model, effort, and mode.

1. The agents run in kept terminals (`hc run --keep`). Each start gives `hc` a resume command through
   [OSC 7577](https://www.superlogical.com/rex/docs/build/program-resume).
2. When `hc` starts again, it runs that command in the same terminal: `herdr-orchestrator --here` or
   `herdr-worker --resume`.
3. Each worker gets a message that a restart happened and that its processes and subagents are gone.

`hc` drops the resume command when the agent exits or when you run `hc kill`. A finished worker stays finished.

`~/.herdr/workers/<terminal id>/` holds the command, first message, and current session of each worker.
A session-start hook updates the session, so the worker also resumes the right one after `/clear`.

`~/.herdr/orchestrator/claude-session` holds the transcript path of the last live conversation of the
orchestrator. Each start continues that conversation in its profile, with the permission mode, model, and effort of
`herdr-orchestrator`. A session-start hook writes the file. `herdr-orchestrator --ensure` also writes it, so that it
is right after a person starts `claude` in that terminal by hand.

The timer also runs `herdr-orchestrator --ensure` every ten minutes. It starts the orchestrator when
its terminal is missing or holds only an idle shell. It never touches a terminal that runs an agent
or another program.

| If | Then |
|---|---|
| A worker's terminal shows only a shell | Run `herdr-worker --resume` in that shell. |
| WSL stops when the laptop disconnects | Run `herdr-doctor`. It reports the two Windows tasks that keep WSL running. |
| Nothing starts after a boot | Run `herdr-doctor`, then `herdr/install desktop` when a unit is not enabled. |

Run the tests with `python3 -m unittest discover -s herdr/tests`. They use a scratch `hc` session
and stand-in agents, so they do not touch your live terminals.

## Claude Code or Codex

The orchestrator and each worker run on Claude Code or Codex. `HERDR_AGENT` in `local.env` sets
the default for both. `herdr-orchestrator --agent` and `herdr-worker --agent` override it.

Both agents use the same files:

| What | Claude Code | Codex |
|---|---|---|
| Global rules | `~/.claude/CLAUDE.md` | `~/.codex/AGENTS.md`, a link to `~/.claude/CLAUDE.md` that `herdr/install` makes |
| Repository rules | `CLAUDE.md`, which imports `AGENTS.md` | `AGENTS.md` |
| Skills | `~/.claude/skills/`, from `scripts/link-skills` | `~/.agents/skills/`, from `scripts/link-skills` |
| Orchestrator rule | `orchestrator.md`, appended to the system prompt | `orchestrator.md`, as developer instructions |
| Worker rules | `worker.md`, appended to the system prompt | `worker.md`, as developer instructions |
| Orchestrator memory | Auto memory in `~/.claude-work/projects/<folder>/memory/` | The same folder, in `$HERDR_MEMORY_DIR`. `herdr/install` links the memory folders of `~/.claude` and `~/.claude-team` to it |
| Resume the orchestrator | `--resume <id>`, with the transcript path in `~/.herdr/orchestrator/claude-session` | `codex resume <id>`, with the id in `~/.herdr/orchestrator/codex-session` |
| Resume a worker | `--resume <id>`, with the id in `~/.herdr/workers/` | `codex resume <id>`, with the id in `~/.herdr/workers/` |

The orchestrator uses the effort in `HERDR_ORCHESTRATOR_EFFORT`, or medium, with both agents. Workers use
`--effort`, or `HERDR_WORKER_EFFORT`, or high, with both agents. On Codex, the orchestrator uses `gpt-6.2-sol`.
Codex workers use the model that `--model` names. For `sonnet` and `haiku`, they use `gpt-6.2-sol`. If
`--model` is empty or another Claude model or tier, they use `HERDR_CODEX_WORKER_MODEL`, or `gpt-6.2-sol`.
Codex has one login, for work, so `--profile personal` and `--chrome` need Claude Code. Codex runs with `--no-daemon` to
keep its commands inside `hc`.

### Claude logins

Each login has its own folder, so all three stay signed in side by side. `herdr-worker --profile` picks one.
`HERDR_WORKER_PROFILE` in `local.env` is the default for new workers, and `auto` is its value when it is empty.

With `auto`, a new worker starts on `team` while the week is under 95% and the 5-hour window is under 90%.
Then it starts on `ultra`, while its week is under 90%, because the rest is for Claude in Chrome and Google Calendar.
Then it starts on ChatGPT. If all three are full, it does not start. If the limit
of a login cannot be read, that login counts as free. `herdr-worker` prints the login and the reason. A
reading is at most 10 minutes old.

| Profile | Folder | Use |
|---|---|---|
| `team` | `~/.claude-team` | Work, and the orchestrator |
| `ultra`, also `work` | `~/.claude-work` | Work when `team` is full, and tasks that need Chrome or Google Calendar |
| `personal` | `~/.claude-personal` | Private tasks, only when you name it |

- `herdr/install` runs `lib/profiles.py prepare`. It links the global rules and skills, and copies the settings once. It
  also answers the questions of a first start. It never reads or copies a login.
- `ultra` and `team` share the work memory. Each one keeps its own conversations, unless you share them (see below).
- `personal` gets the global rules and skills. It gets no work memory, hooks, plugins, or MCP servers.
- Connectors (Slack, Linear, Google) belong to the Claude account. You connect them once for each login.
- A running worker keeps its login. No script moves it between `ultra` and `team`. The orchestrator can change its login.
- On macOS, the login is in the keychain. An `hc` terminal can read it. An `ssh` session cannot.

### The same sessions for each login

`scripts/share-sessions apply` lets each login list and continue every local session of the machine. It is off
until you run it. `herdr/install` then keeps it. The laptop uses it.

| Command | What it does |
|---|---|
| `scripts/share-sessions status` | Shows what is shared |
| `scripts/share-sessions apply` | Copies each folder to `~/.claude-backups/`, merges the sessions into `~/.claude`, and links the other folders to it |
| `scripts/share-sessions undo` | Puts the folders back. Sessions that started later stay in `~/.claude` |

- **Shared:** transcripts, work memory, checkpoints, plans, task lists, and what hooks saved for a session.
- **Apart:** logins, account data, settings, and the prompt history of the up arrow.
- `personal` gets its own memory folder, `~/.claude-personal/memory`, for all its projects. It does not load the work memory.
- `apply` and `undo` stop when a session runs in a folder that they change.
- Claude Code deletes a transcript after 30 days. Keep `cleanupPeriodDays` the same in each `settings.json`, because the
  shortest value now applies to every session.

**A session that you continue on another login sends its whole history to that organization.** Its admins can possibly
read it. In the terminal, Claude Code asks first. For `personal`, it only offers a copy with a new id. The VS Code
extension does not ask. With `claude -p`, add `--allow-account-switch`. The new login cannot use the earlier thinking,
so Claude Code drops it for that login and continues.

To change the login in VS Code, type `/`, then choose **Switch account**. To change it without a new sign-in, set the
folder of the login in the user settings. The next tab uses it. `/status` shows the active login.

```json
"claudeCode.environmentVariables": [{ "name": "CLAUDE_CONFIG_DIR", "value": "/Users/<you>/.claude-team" }]
```

### The login of the orchestrator

The orchestrator runs on `team`. `herdr-orchestrator-login.timer` runs `herdr-orchestrator-login --auto` every five minutes:

| When | What happens |
|---|---|
| The week of `team` is at 95%, and `ultra` has room | The orchestrator moves to `ultra` at the end of its turn. |
| The 5-hour window of `team` is at 95%, its reset is more than 30 minutes away, and `ultra` has room | The same. |
| The session shows a usage stop, and `ultra` has room | It moves at once, without a handoff. |
| `team` has room again (under 85% and 70%), and the orchestrator was idle for 5 minutes without a background task | It moves back to `team`. |
| Both are full | Nothing moves here. The rules for a takeover apply. |

A move does these steps:

1. It asks the orchestrator to write `login-handoff.md`, and waits for the end of the turn. After 15 minutes, it no longer
   waits for the handoff, a background task, or an unsent draft. It passes the draft on.
2. It types one key and does not send it. `hc` then holds each message for the terminal.
3. It ends the old session, and then starts the new one in the same terminal. The name, address, and workers stay.
4. It deletes the key, and `hc` delivers the messages to the new session.

If the new session does not start, the old one starts again, and the next try is 30 minutes later.

**The conversation does not go to `team`.** The two logins belong to different organizations, and Claude Code warns that the
admins of the other one may be able to read the history. So `team` starts a fresh session from the handoff, the ledger, the
memory, and the timers file. A return to `ultra` continues the conversation of `ultra`.

| To | Command |
|---|---|
| See what the timer does now, and change nothing | `herdr-orchestrator-login --dry-run` |
| Move by hand, at the end of the current turn | `herdr-orchestrator-login --to team`, or `--to ultra` |
| Stop the automatic moves | `systemctl --user disable --now herdr-orchestrator-login.timer` |

### Takeover

The plans are used in the order `team`, `ultra`, ChatGPT. The desktop timer runs `herdr-takeover --auto` every
five minutes:

| When | What happens |
|---|---|
| The week of `team` is at 95% or more, the week of `ultra` is at 90% or more, and the ChatGPT plan is under 95% | The orchestrator and the work workers switch to Codex. Codex is the default for new workers. |
| `team` or `ultra` has room again | The workers switch back to the first login with room. The orchestrator waits for the login of its last conversation. |
| A session shows a hard usage stop, both logins are full, and the ChatGPT plan has room | Only that session switches to Codex. |
| All three plans are full | Nothing moves. The orchestrator gets one message. |
| The limit of `team` or `ultra` cannot be read, and the other one is full | Nothing moves. |

Codex takes paid credits without a question when the ChatGPT plan is full. So no switch and no new Codex worker starts
without room in that plan, also when you ask for it by hand.

The timer ignores fast-mode notices, notices on sessions that still work, and terminals that lost their agent. It keeps
its state in `takeover-state.json`. It writes each switch to `takeover.log` and the ledger in `~/.herdr/orchestrator/`.

| To | Command |
|---|---|
| Read the weekly percentage and reset time from Claude Code's [`/usage` command](https://code.claude.com/docs/en/commands) | `herdr-claude-usage` |
| Move one Claude Code session to Codex | `herdr-takeover <name>` |
| Move one Codex session to Claude Code | `herdr-takeover --to claude <name>` |
| Move all eligible desktop sessions to a named agent | `herdr-takeover --to <agent> --all` |
| Test one screen for a usage-stop notice | `herdr-takeover --check <name>` |

Use `orchestrator` as the name for the orchestrator. A worker keeps its original task, name,
worktree, mode, parent, and Herdr labels. It reads its prior conversation through a file in
`~/.herdr/orchestrator/takeover-handoffs/`. The handoff also points to the ledger and the worker's
`.context/handoff.md`. The restart preserves open decisions and review gates.

## Backup

`herdr-backup.timer` runs `herdr-private backup --service` once a day. The end of a Claude Code orchestrator session
also starts it. Codex has no such hook, so there the daily run covers it.

1. It writes a copy of the memory, ledger, briefs, timers file, support list, review rows, and skill list to `~/.herdr/backup`.
   Reports, conversations, `.env` files, and logins stay out.
2. In the copy, a mark replaces each phone number, email address, server address, and test code. The originals do not change.
3. The check stops the push when it finds a secret (`gitleaks`), a private key, or a login in a URL.
   It also stops when it finds a value of a `.env` file or a missing mark.
   Without a `gitleaks` run or a private repository, nothing leaves the machine.
4. It pushes one commit. It never uses force.

The first failure waits for the next run. From the second one in a row, the ledger gets a line and the orchestrator gets a message.
The check cannot recognize the meaning of a text. Never write an answer from the mail or bank data of a person into a brief or the ledger.
When one is there, name the file or the words in `~/.config/herdr-core/backup-leave-out`. `lib/backup.py` owns the format.

| To | Command |
|---|---|
| See what a backup holds, without a push | `herdr-private backup --no-push`, then look in `~/.herdr/backup` |
| Back up now | `systemctl --user start herdr-backup.service` |
| Read why it failed | `journalctl --user -u herdr-backup.service -n 20` |
| Restore | `herdr-private restore`. [SETUP.md](SETUP.md), step 5, owns the steps. |

## Daily use

Talk to the orchestrator in its space. Open it with `herdr-orchestrator`. Say "status" for a
table of the workers. Click any worker's space to read it or type into it.

Turn the desktop's busy switch on or off by hand with `touch ~/.config/herdr-core/busy` and
`rm ~/.config/herdr-core/busy`.

## PR status panel

To open the panel beside the current pane, run this command:

```sh
herdr-app do pane.split '{"direction":"right","mod":"pr-status"}'
```

To open the panel in its own tab, run this command:

```sh
herdr-app do tab.new '{"name":"PRs","mod":"pr-status"}'
```

The panel needs `gh` and a `gh auth login` on each machine that has a space. It runs `gh` at most
once per minute for each folder, and only while the Herdr window is active. Click a row to select
its space. Click the PR number to open the PR in the browser.

## Images and videos

Cmd-click an image or video path in any terminal, on either machine. The `media` mod opens a
viewer pane to the right, inside the Herdr app.

- An image fits the pane. Use Fit, −, 1:1 and +, or Cmd-scroll, to zoom. Preview opens the file.
- A video plays as an animated preview without sound. QuickTime opens the original.
- A video longer than 30 seconds or larger than 200 MB opens in QuickTime instead, because the app
  keeps every preview frame in memory. `VIDEO_MAX_SECONDS` and `VIDEO_MAX_BYTES` in
  `bin/herdr-show` set these limits.

To show a file from an agent or a shell, run this command on either machine:

```sh
herdr-show path/to/screenshot.png
```

It opens the same viewer pane beside the terminal that ran it. On the desktop, it asks the laptop
through `hc`, with `HERDR_PEER` and `HERDR_SELF_ON_PEER` from `local.env`.

The laptop does the work with `herdr-show --prepare`. It copies the file into
`~/.config/herdr-app/data/media/cache`, and `ffmpeg` turns a video into an animated GIF there.
Only the laptop needs `ffmpeg`. Each new file removes cached files older than 3 days, then the
oldest files until the cache is under 1 GiB.

If the app cannot open the pane, `herdr-show` opens a terminal pane that draws the file with Kitty
graphics. In that pane, `q` closes it, `o` opens the file on the Mac, and `r` draws it again.
The `link_handlers` entry in `app-layouts/phillip.json` turns on the mod.
