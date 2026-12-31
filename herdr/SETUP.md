# Set up a machine

You are an agent on a new machine, or on one that lost a part of its setup. Do the steps in order.
Each script is safe to run again. `herdr-doctor` shows what is still missing, on this machine and on
the other one. [README.md](README.md) explains how the parts work.

- `<role>` is `desktop` for Windows with WSL, and `laptop` for macOS.
- **Phillip does the parts marked PHILLIP.** Give him one part at a time. He never sends you a password, a key, or a code.
- **Never write a machine name, email, key, project fact, or `.env` value into this repository.** It is public.
- **Do not run a step on a machine where agents work, unless `herdr-doctor` names its fix.** Never run
  `wsl --shutdown` there, because it stops every agent.

## Before you start (PHILLIP)

| Machine | Do this |
|---|---|
| Windows | 1. In PowerShell as administrator, run `wsl --install -d Ubuntu`. Restart, then choose the Linux user name.<br>2. In Ubuntu, run `curl -fsSL https://claude.ai/install.sh \| bash`. |
| macOS | 1. Install Homebrew from <https://brew.sh>. It asks for the Mac password and installs Git.<br>2. In Terminal, run `curl -fsSL https://claude.ai/install.sh \| bash`. |

Then start the agent with the `ultra` login, sign in, and give it this file:

```sh
CLAUDE_CONFIG_DIR=~/.claude-work ~/.local/bin/claude "Read https://raw.githubusercontent.com/ptrandev/agent-skills/master/herdr/SETUP.md and do it."
```

## 1. Prepare the system

Clone this repository. No login is necessary.

```sh
git clone https://github.com/ptrandev/agent-skills.git ~/Git/agent-skills
```

**On macOS**, ask Phillip to turn on System Settings > General > Sharing > Remote Login. Go to step 2.

**On Windows**, the script `windows-setup.ps1` sets the WSL limits, the two tasks that keep WSL running, and
the SSH server. It asks for the Windows password, because one task starts before the login.

1. Copy the script to a Windows folder: `cp ~/Git/agent-skills/herdr/windows-setup.ps1 /mnt/c/Users/Public/`.
2. PHILLIP: in PowerShell as administrator, run:

   ```powershell
   powershell -ExecutionPolicy Bypass -File C:\Users\Public\windows-setup.ps1 -Apply
   ```

3. Do step 2 of this file now. It turns on systemd.
4. PHILLIP: in PowerShell, run `wsl --shutdown`, then `Start-ScheduledTask 'WSL keepalive'`. Start the agent again.

Check: `powershell.exe -ExecutionPolicy Bypass -File 'C:\Users\Public\windows-setup.ps1'` prints only `ok` lines, and
`systemctl --user show-environment` works.

## 2. Install the programs and links

```sh
cd ~/Git/agent-skills
herdr/install-tools <role>
exec bash -l            # macOS: exec zsh -l
herdr/install <role>
```

`install-tools` installs programs and skills from other repositories. `install` links the scripts, rules, and skills,
and writes the shared settings of Claude Code and Codex.

Set `HERDR_GIT_ROOT` in `~/.config/herdr-core/local.env` when the clones are not in `~/Git`.

Check: `herdr-doctor` shows no line under Programs, Links, and Settings.

## 3. Sign in (PHILLIP)

Do them in this order, because later steps need the first ones. Each command opens a browser.

| Order | Login | Command or place | Minutes |
|---|---|---|---|
| 1 | Claude Code, `ultra` | `CLAUDE_CONFIG_DIR=~/.claude-work claude`, then `/login`. Done when this agent already runs in it. | 2 |
| 1 | Claude Code, `team` | `CLAUDE_CONFIG_DIR=~/.claude-team claude`, then `/login`. Choose the team organization. | 2 |
| 1 | Claude Code, `personal` | `CLAUDE_CONFIG_DIR=~/.claude-personal claude`, then `/login` with the private account. Optional. | 2 |
| 2 | GitHub | `gh auth login`: GitHub.com, HTTPS, browser | 2 |
| 3 | Codex | `codex login` | 2 |
| 4 | Tailscale | The app on Windows or macOS, with the account of the other machine | 3 |
| 5 | Linear, Slack, Google | <https://claude.ai/settings/connectors>. They belong to the Claude account. Connect them for `ultra` and for `team`. | 0 to 5 |
| 6 | Chrome | Sign in to Chrome, install the Claude extension, and sign in to it. Give the browser a name. | 5 |
| 7 | Xcode and App Store Connect, macOS only | Install Xcode from the App Store. Add the Apple account in Xcode > Settings > Accounts. | 10, plus the download |

After login 2, do this yourself:

1. Run `gh auth setup-git`, so that Git uses the login.
2. Ask Phillip for the name and email for commits, then set them with `git config --global user.name` and `user.email`.
3. Clone each repository in [`skills/shared/repos.md`](../skills/shared/repos.md) into `HERDR_GIT_ROOT`: `gh repo clone <owner/name>`.

New workers use `team` first, then `ultra`, then ChatGPT. To change that, set `HERDR_WORKER_PROFILE` in `local.env`. [README.md](README.md) explains `auto`.

After login 6, write the browser names into `HERDR_BROWSER` and `HERDR_PEER_BROWSER` in `local.env`.

Check: `herdr-doctor` shows no line under Logins.

## 4. Connect the two machines

`<laptop>` and `<desktop>` are the Tailscale names. PHILLIP allows each key.

1. On each machine without a key, run `ssh-keygen -t ed25519 -N '' -f ~/.ssh/id_ed25519`.
2. Add the public key of WSL to `~/.ssh/authorized_keys` on the laptop.
3. Add the public key of the laptop to Windows. PHILLIP runs the command of step 1 with `-Apply -AuthorizeKey '<public key>'`.
4. In WSL, run:

   ```sh
   ssh -o StrictHostKeyChecking=accept-new <mac-user>@<laptop> true
   hc machine add <mac-user>@<laptop> --name laptop
   ```

5. On the laptop, run:

   ```sh
   ssh -o StrictHostKeyChecking=accept-new '<windows-user>@<desktop>' exit
   hc machine add --name desktop \
     --via "$HOME/.local/bin/herdr-ssh-wsl '<windows-user>@<desktop>' Ubuntu /home/<wsl-user>/.local/bin/herdr-wsl-exec"
   ```

6. In `local.env` on both machines, set `HERDR_PEER` to the name of the other machine, and `HERDR_SELF_ON_PEER` to the
   name that the other machine uses for this one.

Check: `herdr-doctor --peer` prints a report of both machines.

## 5. Bring the private parts

The private parts never go into this repository. `herdr-private` packs them on the old machine and puts them in
place here. It keeps a file that is newer here, and it saves each file that it replaces in `~/.herdr/replaced/`.

| Part | What it is | Where it lives |
|---|---|---|
| `memory` | What the orchestrator remembers | `~/.claude-work/projects/<folder>/memory/`. `~/.claude` and `~/.claude-team` link to it. |
| `orchestrator` | Ledger, briefs, timers file, support list | `~/.herdr/orchestrator/` |
| `reports` | Reports and handoffs of the workers, text only | `~/.herdr/reports/` |
| `rubric` | Private review rows of `/phillip` | `skills/phillip/RUBRIC.private.md`, ignored by Git |
| `config` | Skills that are off on one machine only, and the list for `extra` | `~/.config/` |
| `credentials` (secret) | Test logins for UI checks | `skills/*/dev-credentials.md`, ignored by Git |
| `env` (secret) | Ignored `.env` files of each clone | `HERDR_GIT_ROOT` |
| `extra` (secret) | Each file that `~/.config/herdr-core/private-paths` names, one path from the home folder per line | your home folder |

1. Copy the parts from the machine that still has them:

   ```sh
   hc exec --on <machine> '~/.local/bin/herdr-private pack -' | herdr-private unpack -
   ```

   If that machine is gone, set `HERDR_BACKUP_REPO` in `local.env` to the private backup repository. Phillip knows its name.
   Then run this command. It writes only files that are missing here:

   ```sh
   herdr-private restore
   ```

   The backup holds `memory`, `orchestrator`, `rubric`, and the skill list. In it, marks such as `[phone]` replace personal data.
2. If no ledger, memory, or timers file exists anywhere, start with none. The orchestrator creates them.

Never packed: logins, SSH keys, browser profiles, conversations, and worktrees. Sign in again. Push each branch before
you retire a machine, because an unpushed commit stays on it.

**On the desktop**, turn on the daily backup. [README.md](README.md#backup) explains what it copies and what stops it.

1. If no backup repository exists, ask Phillip for a yes. Then run `gh repo create <owner/name> --private --disable-issues --disable-wiki`.
2. Set `HERDR_BACKUP_REPO` in `local.env`.
3. Run `herdr-private backup --no-push`, and read the files in `~/.herdr/backup` before the first push.
4. Run `systemctl --user start herdr-backup.service`.

Check: `herdr-doctor` shows no `MISSING` or `DIFFERENT` line under Private parts.

## 6. Start

Run one orchestrator only. If one runs on the other machine, stop here and ask Phillip which one stays.

| Machine | Command |
|---|---|
| Desktop | `systemctl --user start herdr-core.service herdr-orchestrator.timer && herdr-orchestrator` |
| Laptop | Open the Herdr app. Choose the layout `phillip`. The app shows the desktop's orchestrator. |

At the first start, Claude Code asks whether you trust `~/.herdr/orchestrator`, and the default is "No, exit". Run
`hc keys orchestrator down enter`.

Each later start continues the last live conversation, also after a restart or a takeover. `herdr-orchestrator`
records it in `~/.herdr/orchestrator/claude-session`. Do not start the orchestrator with a fixed conversation id.

The timers of the orchestrator come back from its timers file.
[`skills/orchestrator/references/timers.md`](../skills/orchestrator/references/timers.md) owns the format.

Measured in an empty Ubuntu container on 28 Dec 2026: 2 minutes for `install-tools`, and seconds for each other script.

Check: `herdr-doctor --peer` ends with no `MISSING`, `DIFFERENT`, or `PHILLIP` line.
Then ask the orchestrator for "status".

The orchestrator moves to `ultra` when `team` is full, and back after the reset. `herdr/install desktop` turns on that timer.
Both logins must be signed in. Check: `herdr-orchestrator-login --dry-run` prints both limits and the current login.

## Who owns each rule and setting

Change a rule in its owner file, push it, then pull on both machines. Run `herdr/install <role>` after a change to a
setting or a new script. `herdr-doctor --peer` shows when the two machines have different commits.

| Rule or setting | Owner |
|---|---|
| Rules for every agent: effort levels, model and effort of a subagent, fewer steps, writing style | `global/CLAUDE.md` |
| Worker rules: one task per session, fewer reports | `herdr/worker.md` |
| Orchestrator rules: model and effort of a worker, a new session for each task, timers | `skills/orchestrator/SKILL.md` |
| Effort of the orchestrator, on both agents | `HERDR_ORCHESTRATOR_EFFORT` in `herdr/lib/common.sh` |
| Claude Code settings: model, effort, updates | `global/claude-settings.json` |
| Codex settings | `global/codex-config.toml` |
| Claude skills that are off, because each description costs tokens in every session | `global/claude-skills-disabled`, and `~/.config/agent-skills/disabled` for one machine |
| Skills from other repositories | `global/external-skills` |
| Roles, peers, browsers, and models of one machine | `~/.config/herdr-core/local.env`, from `herdr/local.env.example` |
| Limits for heavy test runs | `herdr/bin/herdr-heavy` |
| Which process stops first when WSL is almost out of memory | `herdr/earlyoom.default` |
| Use the plans in the order `team`, `ultra`, ChatGPT, and the limits for a switch | `herdr/lib/usage.py`, `herdr/lib/takeover.py` |
| Move the orchestrator between `team` and `ultra` | `herdr/lib/login.py` |
| Token counts | `scripts/token-usage` |
