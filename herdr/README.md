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
| `bin/herdr-orchestrator` | Starts the orchestrator, or shows it when it already runs. It resumes the last conversation. A terminal that holds only a shell gets the orchestrator back in place. |
| `bin/herdr-worker` | Starts a Claude Code or Codex worker in its own space, on this machine or the other one. |
| `bin/herdr-takeover` | Switches the desktop orchestrator and workers between Claude Code and Codex. |
| `bin/herdr-claude-usage` | Prints weekly Claude Code usage and its reset time for the work profile. |
| `lib/worker-terminal.sh` | The part of `herdr-worker` that runs in the worker's terminal. It starts the agent, and resumes it after a restart. |
| `bin/herdr-wt-new` | Creates a worktree, copies ignored env files, and runs the repo's setup hook. |
| `bin/herdr-wt-run` | Runs the repo's dev server on a free port (`HERDR_PORT`). |
| `bin/herdr-wt-archive` | Runs the repo's archive hook and removes the worktree. The branch stays. |
| `bin/herdr-place` | Prints where new work runs. |
| `bin/herdr-game-check` | Prints `busy` while a game runs on the desktop. |
| `bin/herdr-show` | Shows an image or a video in a Herdr pane. |
| `bin/herdr-ssh-wsl`, `bin/herdr-wsl-exec` | Let `hc` on the laptop reach WSL through Windows OpenSSH. |
| `repos/<repo>.sh` | Per-repo hooks: `setup`, `run`, `run_<name>`, and `archive`. |
| `orchestrator-settings.json` | Claude Code settings for the orchestrator only. They hide tool steps, recaps, spinner tips, and turn times. |
| `orchestrator.md` | The delegation rule in the orchestrator's system prompt. It stays there when a long conversation is compacted. Codex gets it as developer instructions. |
| `worker.md` | Rules added to every worker's system prompt. Codex gets them as developer instructions. |
| `systemd/` | Desktop services that start `hc` and the orchestrator at boot, and the takeover timer. |
| `app-mods/pr-status/` | A Herdr app panel with the PR and CI state of each space. |
| `app-mods/media/` | A viewer pane for images and videos. It opens the paths that you Cmd-click in a terminal. |
| `app-layouts/phillip.json` | A copy of Herdr's `main` layout with Agents above Spaces in the sidebar. Herdr does not update copies, so compare it with `main` after app updates. |

New worktrees copy the ignored files that the repo's `.worktreeinclude` lists. Without that file,
they copy `.env*` files. This matches Conductor.

## Install

Do these steps once on each machine. The scripts need `hc` (herdr-core) on both machines and the
Herdr app on the laptop.

1. Clone this repository.
2. Run `herdr/install laptop` or `herdr/install desktop`.
3. Run `scripts/link-skills` to link the `orchestrator` skill.
4. Edit `~/.config/herdr-core/local.env`. Set `HERDR_PEER` and `HERDR_SELF_ON_PEER`. On the desktop, set `HERDR_GIT_ROOT` when its clones are not in `~/Git`.
5. Restart the core with the full shell environment, from a terminal outside Herdr: `hc server restart --fresh`.

### Desktop (Windows and WSL)

1. Turn on systemd in WSL: `/etc/wsl.conf` needs `[boot]` and `systemd=true`.
2. Set `networkingMode=mirrored` under `[wsl2]` in `%USERPROFILE%\.wslconfig`. Without it, SSH from WSL to the laptop stops after the TCP connection.
3. Install the Windows OpenSSH server, and authorize the laptop's key.
4. Keep WSL running, with a Windows scheduled task named `WSL keepalive`:
   - Trigger: at startup.
   - Action: `wsl.exe -d Ubuntu --exec /bin/sleep infinity`, as your Windows user, whether you are logged on or not.
   - Settings: no time limit, and no stop on battery power.

   Make sure that the task runs. In PowerShell, `Get-ScheduledTask 'WSL keep*'` must show `Running`, not `Disabled`.
   When no Windows process uses WSL, WSL stops, and every agent stops with it.
5. Run `wsl -d Ubuntu -u root loginctl enable-linger <wsl-user>` from Windows. The services then start without a login.
6. In WSL, log in with `gh auth login` and `CLAUDE_CONFIG_DIR=~/.claude-work claude`, then `/login`.
7. In WSL, log in to Codex with `codex login`.

### Connect the machines

On the laptop, after you turn on Remote Login:

```sh
hc machine add --name desktop \
  --via "$HOME/.local/bin/herdr-ssh-wsl '<windows-user>@<desktop>' Ubuntu /home/<wsl-user>/.local/bin/herdr-wsl-exec"
```

In WSL on the desktop, after you add its SSH key to the laptop's `~/.ssh/authorized_keys`:

```sh
hc machine add <mac-user>@<laptop> --name laptop
```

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

The timer also runs `herdr-orchestrator --ensure` every ten minutes. It starts the orchestrator when
its terminal is missing or holds only an idle shell. It never touches a terminal that runs an agent
or another program.

| If | Then |
|---|---|
| A worker's terminal shows only a shell | Run `herdr-worker --resume` in that shell. |
| WSL stops when the laptop disconnects | Make sure that the `WSL keepalive` task runs. See step 4 of the desktop setup. |
| Nothing starts after a boot | Run `herdr/install desktop`. It enables the systemd units. |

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
| Orchestrator memory | Auto memory in `~/.claude-work/projects/<folder>/memory/` | The same folder, in `$HERDR_MEMORY_DIR` |
| Resume the orchestrator | `--continue` | `codex resume <id>`, with the id in `~/.herdr/orchestrator/codex-session` |
| Resume a worker | `--resume <id>`, with the id in `~/.herdr/workers/` | `codex resume <id>`, with the id in `~/.herdr/workers/` |

The Codex orchestrator uses `gpt-6.2-sol` at medium effort. Codex workers use the
effort in `HERDR_CODEX_WORKER_EFFORT`, or high, and the model that `--model` names. For `sonnet` and
`haiku`, they use `gpt-6.2-sol`. If `--model` is empty or another Claude model or tier, they use
`HERDR_CODEX_WORKER_MODEL`, or `gpt-6.2-sol`. The `--effort` flag applies to Claude Code only. Codex has one
login, so `--profile personal` and `--chrome` need Claude Code. Codex runs with `--no-daemon` to
keep its commands inside `hc`.

### Takeover

The desktop timer runs `herdr-takeover --auto` every five minutes. At 98% weekly use, it
switches the orchestrator and work-profile workers to Codex. After the weekly reset, it
switches them to Claude Code. Each switch sets the default for new workers and orchestrator
restarts. The timer records the agent and reset time in `takeover-state.json`.

The timer also replaces a Claude Code session that shows a hard usage stop. It ignores
fast-mode notices, notices on sessions that still work, and terminals that lost their agent. The controller writes each switch
to `takeover.log` and the ledger in `~/.herdr/orchestrator/`.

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
