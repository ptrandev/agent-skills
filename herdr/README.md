# Herdr setup

This folder sets up the [Herdr](https://herdr.dev) desktop app as an agent workspace. One
orchestrator agent takes requests and runs Claude Code workers. Each worker has its own git
worktree, branch, and Herdr space. The orchestrator's rules are in
[`skills/orchestrator/SKILL.md`](../skills/orchestrator/SKILL.md).

The setup has two machines:

- A **desktop** that runs Linux in WSL. It runs the orchestrator and most workers, and it stays on.
- A **laptop** that runs macOS and the Herdr app. It watches and steers, and it takes new work while the desktop runs a game.

## Contents

| Path | What it does |
|---|---|
| `bin/herdr-orchestrator` | Starts the orchestrator, or shows it when it already runs. It resumes the last conversation. |
| `bin/herdr-worker` | Starts a Claude worker in its own space, on this machine or the other one. |
| `bin/herdr-wt-new` | Creates a worktree, copies ignored env files, and runs the repo's setup hook. |
| `bin/herdr-wt-run` | Runs the repo's dev server on a free port (`HERDR_PORT`). |
| `bin/herdr-wt-archive` | Runs the repo's archive hook and removes the worktree. The branch stays. |
| `bin/herdr-place` | Prints where new work runs. |
| `bin/herdr-game-check` | Prints `busy` while a game runs on the desktop. |
| `bin/herdr-show` | Shows an image or a video in a Herdr pane. |
| `bin/herdr-ssh-wsl`, `bin/herdr-wsl-exec` | Let `hc` on the laptop reach WSL through Windows OpenSSH. |
| `repos/<repo>.sh` | Per-repo hooks: `setup`, `run`, `run_<name>`, and `archive`. |
| `worker.md` | Rules added to every worker's system prompt. |
| `systemd/` | Desktop services that start `hc` and the orchestrator at boot. |
| `app-mods/pr-status/` | A Herdr app panel with the PR and CI state of each space. |
| `app-mods/media/` | Opens image and video paths that you Cmd-click in a terminal. |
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
4. Keep WSL running after a reboot, with a startup task that runs `wsl.exe -d Ubuntu --exec /bin/sleep infinity` as your Windows user. WSL stops when no Windows-side process uses it.
5. Run `wsl -d Ubuntu -u root loginctl enable-linger <wsl-user>` from Windows. The services then start without a login.
6. In WSL, log in with `gh auth login` and `CLAUDE_CONFIG_DIR=~/.claude-work claude`, then `/login`.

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

Cmd-click an image path in any terminal to show the image in a pane to the right. Cmd-click a
video path to play it in the Mac's default player. The mod first copies a video from the desktop to
`~/Library/Caches/herdr-media`.

To show a file from an agent or a shell, run this command:

```sh
herdr-show path/to/screenshot.png
```

It opens a viewer pane beside the terminal that ran it. In the viewer, `q` closes the pane, `o`
opens the file in Preview or QuickTime on the laptop, and `r` draws the image again.
The viewer draws PNG files on both machines. Other image formats need `sips` or `ffmpeg`, so on the
desktop use PNG. A video pane shows the first frame when `ffmpeg` is installed. On the desktop, the
video pane prints the path for you to Cmd-click.

The viewer runs on the machine that has the file, so `herdr/install` must link `herdr-show` on
both machines. If `herdr-show` is missing on that machine, a Cmd-click opens the image in Preview
and shows a warning. The `link_handlers` entry in `app-layouts/phillip.json` turns on the mod.
