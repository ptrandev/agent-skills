# T3 Code setup

This folder runs the [Herdr setup](../herdr/README.md) in T3 Code, a desktop app and server for coding agents.
One orchestrator thread takes requests and gives them to workers. Each worker is its own T3 thread.

The T3 setup uses the `herdr-*` scripts, worktrees, briefs, ledger, and worker rules of Herdr. It does not replace them.

The setup has two machines:

- The **desktop** runs Linux in WSL. The service `t3code.service` runs T3 Code there.
- The **laptop** runs the T3 Code app.

One of them has the work: the orchestrator, its timers, and its records. That is normally the desktop, and it can start a
worker on the laptop with `t3-worker --on laptop`. `t3-move` brings all work to the other machine. See "Move the work".

`t3/install` does not install T3 Code or create `t3code.service`.

## Contents

| Path | What it does |
|---|---|
| `install` | Copies the files below and writes the settings of T3 Code. |
| `session.md` | The rules for each Claude session in T3 Code. The first lines tell a session if it is the orchestrator or a worker. |
| `orchestrator-skill.md` | The skill `t3-orchestrator`. It replaces the Herdr commands of the `orchestrator` skill with T3 tools. |
| `bin/t3-worker` | Checks a new worker and returns in seconds. In the background, it creates the worktree, starts the thread, and adds a line to the ledger. See "Start of a worker". |
| `bin/t3-orchestrator` | Starts the orchestrator thread. With `--watch`, it reports stuck workers and moves the orchestrator to another login. |
| `bin/t3-takeover` | Moves a worker to another login when its own is full, and back when there is room. See "Limits". |
| `bin/t3-backup` | Backs up the threads, timers, and settings of T3 Code once a day. |
| `routines.md` | The rules for the worker `routines` and each other standing worker that a timer starts. |
| `bin/t3-timers` | Makes the scheduled tasks equal to `timers.md`, starts the worker `routines`, and reports a timer without a result. |
| `bin/t3-inbox` | Holds the messages to the orchestrator while Phillip is away, and prints them when he is back. See "Inbox". |
| `bin/t3-move` | Moves all work between the two machines. See "Move the work". |
| `bin/t3-note` | Writes one line to the digest. With `--send`, it sends the results for Phillip at 9:00 and 18:00. |
| `bin/t3-openai-watch` | Tells the worker `routines` once about each jump in the OpenAI spend. It uses no model. See "OpenAI watch". |
| `bin/t3-from-herdr` | Moves one live Claude Code session from a Herdr terminal into T3 Code, with its conversation. |
| `bin/t3-tell` | Sends a message to a thread by its name. |
| `bin/agent-fence` | Runs a command that can open only `~/Downloads` of the personal folders. See "Closed folders". |
| `bin/codex-laptop` | The `codex` command of the laptop: its home folder, the fence, and the closed folders for its read-only mode. |
| `bin/t3-hc` | Stands in front of `hc`, so that `hc send <name>` also reaches T3 threads. |
| `bin/t3-wt-archive` | Removes a worktree with `herdr-wt-archive`. It refuses the worktree of an active thread. |
| `bin/t3-worktree-setup` | Copies the ignored env files into a worktree that T3 Code creates, and runs the setup hook of the repo. |
| `cleanup.md` | The changes to the Herdr cleanup procedure. The cleanup worker reads it. |
| `lib/` | The connection of the scripts in `bin/` to T3 Code. `rpc.mjs` needs Node 22 or later. |
| `bin/t3-round` | What the timer runs every five minutes: `t3-takeover --auto`, `t3-timers`, `t3-note --send`, `t3-inbox --pass-on`, and `t3-orchestrator --watch`. |
| `systemd/` | The three timers of the desktop: `t3-round`, `t3-backup` once a day, and `t3-openai-watch` every hour. |
| `launchd/` | The two jobs of the laptop: `t3-round`, and `t3-backup` once a day. See "The timers on the laptop". |
| `tests/` | The tests. They use temporary home folders and stand-in commands. |

## Logins

| Login | Provider instance | Folder | Use |
|---|---|---|---|
| Claude Team | `claude_team` | `~/.claude-team` | The first choice for the orchestrator, each worker, and new threads |
| Claude Ultra | `claudeAgent` | `~/.claude-work` | When Team is full, and for each task that needs Chrome or Google Calendar |
| ChatGPT | `codex` | `~/.codex-work` if it exists, else `~/.codex` | When both Claude logins are full, and for workers with `--agent codex` |

- `t3-worker` asks `herdr-claude-usage` which Claude login has room. If none has room, it uses ChatGPT. If that plan is full too, it stops.
- `t3-worker` refuses a Codex worker when the ChatGPT plan is full, because Codex then takes paid credits.
- `install` never reads or copies a login. You sign in to each one yourself.

### Start of a worker

`t3-worker` refuses a wrong option, a full login, or a name in use at once. The rest runs in a process of its own, so the
orchestrator can go on. That process keeps `~/.herdr/orchestrator/starting/<name>.json` locked and writes `<name>.log`
beside it. It removes both after a success.

If the start fails, one message goes to the parent thread, or to the worker `routines` for a routine check. If the process dies
or T3 Code does not answer, the file stays without a lock, and `t3-orchestrator --watch` sends the message on the desktop.

When the disk is busy, T3 Code can keep its database locked for longer than the 5 seconds that a `t3` command waits. On
1 January 2027 it stayed locked for 82 seconds. The command then ends with `Failed to issue session token` and `database is locked`,
before it sends anything. `t3()` in `lib/threads.py` tries again every 5 seconds, for up to 3 minutes. It never repeats a
command after another error, because the server can have that command already.

T3 Code writes `user` as the creator of such a thread, with the source `server`. `by_agent` in `lib/threads.py` tells it from
a thread that Phillip started.

### Limits

Everyone uses the logins in the order Claude Team, Claude Ultra, ChatGPT. `herdr/lib/usage.py` owns these numbers:

| Rule | Claude Team | Claude Ultra | ChatGPT |
|---|---|---|---|
| New work starts here, while the week is under | 95% | 90% | 95% |
| New work starts here, while the 5-hour window is under | 90% | 90% | 95% |
| The orchestrator leaves, when the week or the 5-hour window reaches | 95%, 95% | 90%, 95% | 95%, 95% |
| Work comes back here, when the week and the 5-hour window are under | 85%, 70% | 80%, 70% | |

The last 10% of the week of Claude Ultra is for tasks that only this login can do: Claude in Chrome and Google Calendar.
Start such a worker with `--chrome` or `--profile ultra`. It keeps its login.

A timer runs `t3-takeover --auto` for the workers and `t3-orchestrator --watch` for the orchestrator every five minutes:

| When | What happens |
|---|---|
| A limit stopped a worker | It moves to the first login with room, also when the reset is near. Its unanswered messages go along. The script ends its background tasks first, because T3 Code refuses the move until then. |
| A limit stopped a worker that needs Claude Ultra | It waits for the reset. The digest says until when. |
| A login is over its limit for new work | The workers that `timers.md` names leave it before they stop, because each of their runs is a fresh session. Other workers stay until a limit stops them. |
| A better login has clear room again | Each worker that was quiet for five minutes writes its handoff, then moves. A worker in a turn or with a background task waits. |
| The ChatGPT plan is full | Each worker leaves it at once, also in a turn, because Codex then takes paid credits. With no other login free, it waits on Claude Team. |
| All three logins are full | The orchestrator gets one message with the time of the next reset. |
| The orchestrator reaches a limit | It writes `t3-login-handoff.md`, then moves. After 15 minutes, it moves without that file. It stays when its 5-hour window resets in less than 30 minutes. |
| A limit stopped the orchestrator | It moves at once, with the messages that it did not answer. What you typed on another login does not go to Claude Team. You get one line about it. |

- A move keeps the thread, its name, and its folder. It starts a new session, because the conversation of one organization
  must not go to another.
- If the move of a worker fails three times in a row, the orchestrator gets one `[T3 watch]` message with the error. If the
  worker is `routines`, its thread is also settled. `t3-timers` starts a new one, and the messages without an answer go to it.
- A stop at a limit is not a fault, so the watch sends nothing about it. If `t3-takeover` did not move the worker within 30
  minutes of the first stop, `routines` gets one message. For `routines` itself, the orchestrator gets it, and the thread is
  replaced, at most once in an hour. If it fails again within that hour, the timers stand still, so the message starts with
  `EMERGENCY:`.
- A background task holds a worker that only moves back to a better login, also on the laptop. This is no failure. If the
  ChatGPT plan gets full in that time, the worker leaves at once.
- If you move `routines` to another login by hand, the next run of the timer sends the messages again that it did not answer.
- T3 Code continues a stopped thread after the reset. If it does not do so within 10 minutes, the scripts do it.
- `t3-takeover` also moves the workers on the laptop. The desktop decides, and the laptop does the move.
- If a script cannot read a limit, it does not count that login as full.

To see the next action without a change, run `t3-takeover --dry-run` or `t3-orchestrator --dry-run`. To move by hand, run
`t3-takeover <name> --to ultra` or `t3-orchestrator --to ultra`. A background task of the worker holds the move. To end the
task, add `--interrupt` to `t3-takeover`. If a better login has clear room, the timer moves it back later.

The watch also reports each worker once that waits for an answer, failed for another reason, or ended without a report. The
worker `routines` gets these reports. The watch ignores threads that you started by hand.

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
4. Run `t3-orchestrator`. It starts the orchestrator thread on Claude Team and prints its link. A second run
   only prints the link.
5. Start the timers: `systemctl --user enable --now t3-orchestrator.timer t3-backup.timer t3-openai-watch.timer`.

On the desktop, `install` does not start the timers. It copies the files and does not link them. After a `git pull`,
run it again. A second run without a change in the sources changes nothing.

### The timers on the laptop

`t3/install laptop` writes `~/Library/LaunchAgents/local.herdr.t3-orchestrator.plist` and `local.herdr.t3-backup.plist`, and
loads each one that changed. The logs are in `~/.herdr/logs`.

| To | Run |
|---|---|
| See the last rounds | `tail -n 40 ~/.herdr/logs/t3-orchestrator.log` |
| See the exit code of the last round | `launchctl print gui/$(id -u)/local.herdr.t3-orchestrator` |
| Start a round now | `launchctl kickstart gui/$(id -u)/local.herdr.t3-orchestrator` |
| Stop the rounds | `launchctl bootout gui/$(id -u)/local.herdr.t3-orchestrator` |

- Each round keeps the Mac awake for 10 minutes, but only on the charger. With the lid closed or on the battery, the Mac can
  sleep, and then no timer runs.
- T3 Code must be open, because it runs the scheduled tasks.
- `t3-backup` makes no copy on the desktop, because a call to the desktop starts WSL there.
- The desktop has two more jobs, and the laptop has no job for them. `t3-openai-watch` needs `openai-watch.json`.
  `herdr-private backup` needs `HERDR_BACKUP_REPO` and the file `backup-leave-out`. Do not run that backup without this file:
  it names what must stay out of the copy.

`install` keeps each setting that it does not own. Before its first change of `~/.t3/userdata/settings.json`, it copies the file to
`settings.json.before-herdr-setup` in the same folder. Later runs keep that copy.

## Closed folders

Of Phillip's personal folders on the Mac, an agent can open only `~/Downloads`. Put a file for an agent there. He decided this on
2 January 2027, after a worker ran `find /` and macOS downloaded 29 GB of old iCloud files onto an almost full disk.

`agent-fence` starts each command in a sandbox of macOS. A closed folder answers "Operation not permitted", also through a link.
`agent-fence --closed` prints the list:

- Each visible folder in the home folder that is not in `open_home` in the script. So a new folder there is closed until someone adds it.
- iCloud Drive, Google Drive, and the data of personal apps in `~/Library`.
- `/Volumes`, with the external disks and Time Machine. To open a disk image, run `hdiutil attach -mountpoint <folder in the temp folder>`.

Hidden folders, loose files in the home folder, and the rest of `~/Library` stay open.

| Start | Where the fence is |
|---|---|
| Each shell command, hook, and MCP server of Claude Code, on every login | `CLAUDE_CODE_SHELL_PREFIX` in `settings.json`, from `scripts/link-skills` |
| The file tools of Claude Code | The deny rules in `settings.json`, from `scripts/link-skills` |
| `codex` on the laptop, also from T3 Code | `bin/codex-laptop`. The read-only and workspace modes get the list as a permission profile. |
| Claude Code and Codex in a Herdr terminal | `herdr/lib/worker-terminal.sh` |
| `hc run`, `hc exec`, and `hc file` | `bin/t3-hc` |
| The setup hook of a new worktree | `bin/t3-worktree-setup` |
| The `launchd` jobs | `ProgramArguments` in each file. `herdr-doctor` names a `local.herdr.*` job without the fence. |

- After a change of the list, run `scripts/link-skills --scope user --host claude`. Run it also after a new folder in the home folder.
- macOS has no privacy switch for iCloud Drive that stops T3 Code. Full Disk Access is off for it, and it still read the folder.
- The setting `binaryPath` in T3 Code does the same for a whole session. A change of it stops every running session of that login.
- These ways go around the fence: a program that starts `sandbox-exec` itself, a new `launchd` job without `agent-fence`, a template of
  `hc`, an app that `open` or `osascript` controls, Codex in the ChatGPT app and in VS Code, and a session in the Claude app.
  So the rule stays: never search `/`, `~`, or `~/Library` as a whole.
- To turn it off, remove `CLAUDE_CODE_SHELL_PREFIX` and the `deny` rules from each `settings.json`. Running sessions keep the prefix
  until they end, so leave `~/.local/bin/agent-fence` in place.

## Link the machines

A laptop worker needs a link in both directions, because it reports to the orchestrator. Each link gives the agents of
one machine full access to T3 Code on the other. Do these steps once for each direction:

1. On the machine that gives access, run `t3 pair`. The code works for five minutes.
2. On the other machine, run
   `t3 environment link http://<name>.<tailnet>.ts.net:3773 --pairing-code <code> --access full-access`.
3. Run `t3 environment list`. It must show `reachable`.

A link expires after 30 days. The list shows the date. To end a link, run `t3 environment unlink <id>`.

## Move the work

`t3-move --to laptop` and `t3-move --to desktop` move all work, for example when Phillip wants the memory of the desktop for a
game. The command runs on the machine that has the work. The steps for the orchestrator are in `orchestrator-skill.md`.

The file `~/.herdr/orchestrator/owner` names the machine that has the work. On the other machine, `t3-round`, `t3-timers`,
`t3-takeover --auto`, `t3-orchestrator`, `t3-worker`, and `t3-openai-watch` refuse to run. `t3-note` and `hc send orchestrator` go to
the machine with the work. Without this file, nothing changes.

| Step | What `t3-move` does |
|---|---|
| 1 | On the way to the desktop, it starts WSL, and stops T3 Code there at once. |
| 2 | It brings `agent-skills` on the other machine up to date and runs `t3/install` there. |
| 3 | It deletes the scheduled tasks that an earlier time left on the other machine. A copy goes to `~/.herdr/backups`. |
| 4 | It stops the timers on this machine, and asks each worker to save and to write `.context/handoff.md`. It waits up to 15 minutes. |
| 5 | It copies the files, and compares them by hash. |
| 6 | It carries the commits and edits of each worktree that GitHub does not have. |
| 7 | It writes `owner` on both machines. |
| 8 | It starts the timers on the other machine, runs each daily check that was due in between, and wakes the orchestrator. |
| 9 | On the way to the laptop, it stops Docker and WSL, and the laptop sends the free memory to its orchestrator. |

**Files.** The orchestrator folder, the memory of Claude Code, the top three levels of the reports, and `.context` of each worktree go
along. Of the reports, a file over 1 MB or a picture goes along only when it changed since the last move. A file over 20 MB stays. The output
names it. Each version that the move replaces is in `~/.herdr/backups/move-<time>` on the other machine.

**Changes on both sides.** `~/.herdr/move/last.jsonl` has the hash of each file after the last move. When both machines changed a
file, the move stops before it copies anything, and puts the other versions in `~/.herdr/move/conflicts`.

**Paths.** The home folder changes in each text file, also in a file that no run copied. Three things stay as they are: the ledger, the digest, and the
support tracker, a line that names both home folders, and a line with `rhome=`. A paragraph that starts with `**LAPTOP NOTE`, `**DESKTOP NOTE`, or
`**MOVE NOTE` is only true on one machine, so it does not go along.

**Commits and edits.** They travel as a Git bundle, so merges and hashes stay the same. The worktree of the worker does not
change. On the other machine, `t3-worker` applies them when it creates the worktree, and `t3-move` applies them to a worktree that
exists. To do it by hand, run `t3-move --apply <folder>`. It refuses when that worktree has other work.

**What only your machines need.** A script `~/.herdr/orchestrator/arrive/laptop.sh` or `arrive/desktop.sh` runs on that machine before its timers
start, for example to install an own service.

Before the first move, set `HERDR_MOVE_SHELL` and `HERDR_WINDOWS_SSH` on the laptop. `herdr/local.env.example` shows them.

## Move from Herdr

Do these steps on the desktop, after the install steps above. Skip step 4 of the desktop steps.

1. Copy `~/.herdr/orchestrator` to a backup folder.
2. Stop the Herdr services: `systemctl --user disable --now herdr-orchestrator.timer herdr-orchestrator-login.timer`.
3. Run `t3-from-herdr orchestrator --orchestrator`.
4. Run `t3-hc on`. Do this on the laptop too.
5. Run `t3-timers`, then start both timers.
6. For each worker, run `t3-from-herdr <name>` when its turn ends.

Keep `herdr-core.service`, because `hc exec` connects the two machines.

While `~/.herdr/orchestrator/t3-thread` exists, `herdr-orchestrator` starts nothing, and `herdr/install desktop` keeps the
Herdr timers of the orchestrator off. So there is never a second orchestrator.

An update of `hc` can put back its own link. `t3-round` repairs it.

## Timers

`~/.herdr/orchestrator/timers.md` is the record. T3 Code has no cron, so `t3-timers` makes one scheduled task for each
time of a row. To see the differences without a change, run `t3-timers --check`.

T3 Code skips a daily run that it missed by more than ten minutes. `t3-timers` runs it then, up to 12 hours late. Of one
row, it runs only the newest missed time. A one-time run that never ran shows as `overdue`.

When the work moves to another machine, `t3-timers` makes all tasks there. A one-time row of a worker that was due during
the move runs once, up to 12 hours late. If the digest already has its result, the row goes away.

## OpenAI watch

`t3-openai-watch` runs at minute 7 of each hour on the desktop. It reads the OpenAI usage by key, prices it, and sends one
message for each jump. It only reads. It stops nothing.

| Alarm | Limit |
|---|---|
| Each developer key | More than 5 USD in one hour, more than 10 USD in a UTC day, and each time that day total doubles |
| Each other key except production | More than 15 USD in 3 hours, or more than 40 USD in 24 hours |
| The production key | In 3 hours, 10 USD and 50% more than its member questions normally cost |
| The production key, questions included | More than 45 USD in 3 hours, or more than 150 USD in 24 hours |
| The bill of yesterday | 15 USD more for one key than the priced usage |
| The watch itself | No good read for 6 hours, or no new usage in the report for 8 hours while members ask questions |

- "Normally" is the mean cost of one question in the 7 days before.
- A new jump of the same key counts as new after more than 3 hours under the limit.
- The report of OpenAI can be hours late, and then the alarm is late too. Each run looks at the last 30 hours again.
- A developer key is a key of the project `developer_project`.
- The limits and the model prices are at the top of the script.

The settings are in `~/.config/herdr-core/openai-watch.json`, because this repository is public. It needs `env_file` (a file with
`SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, and `SUPABASE_ACCESS_TOKEN`), `vault_function`, `admin_key` (its name in the vault),
`production_key` (its name at OpenAI), and `questions_sql` (rows of `hour`, `n`, and `usd` for 9 days). The script never
prints a key.

Set `developer_project` to the project name in OpenAI. The 7:07 AM Eastern read adds one line to the 9 AM summary
through `t3-note`. The 8:07 AM read retries a failed note. The line shows the UTC bill for yesterday and the current
month to date against 200 USD. It covers all keys in that project. The watch sets no limit on charges.

To test it, run `t3-openai-watch --out <file>`. It writes the alarms to the file and sends nothing.

## Model gate

`model-gate` holds the paid OpenAI key of our own test runs on the desktop. A worker gets no key. It gets a token for one
run, and the gate sends its calls to OpenAI.

```sh
model-gate run --worker <name> --reason "<what the CLI cannot show>" --usd <amount> -- <command>
model-gate status
```

| Limit | What happens |
|---|---|
| No worker, reason, or amount | The run gets no key. The message names the CLI login. |
| A run above 5 USD | It needs `--approved "<the yes of Phillip, with its time>"`. The next summary shows him each use of a yes. |
| All workers together above 10 USD in a UTC day | A new run is refused without `--approved-day "<his yes for this day>"`. A yes to the size of a run does not count here, and a yes for the day ends at midnight UTC. The sum counts the used cost and the open amount of each running job. |
| A run reaches its amount | The gate refuses its next call. The run keeps its results. |
| The gate or its record cannot be read | There is no paid run. |

- The command finds the token in `OPENAI_API_KEY` and `FN_OPENAI_API_KEY`, and the address in `OPENAI_BASE_URL` and
  `MODEL_STUB_URL`. So `developerKey` and the local stack of pointsgpt work without a change.
- For a local stack, add `--keep`: `model-gate run ... --usd 1 --keep -- npm run local:up`. End it with `model-gate close <id>`.
  Without that, it ends after 7 days.
- A run without a call for an hour gives back what it did not use. Its next call takes it again.
- A call reserves its input and 3,000 output tokens first. Each call that is open can pass that with a longer answer. So
  many parallel calls with long answers can take a run over its amount. The day has a hard stop: when its calls cost 10 USD,
  no other call goes out.
- The gate passes only text calls and transcriptions of OpenAI, for the models in `PRICES` at the top of the script.

The gate runs in the Docker container `model-gate`. The key and the record are in the Docker volume `model-gate`, so no file
in the home folder holds the key. To install or update it, run `model-gate install </dev/null`. To change the key, run
`model-gate install` with the new key on stdin. **Do not delete the volume.** It holds the only copy of the key.

These ways past it stay open. The watch above finds them, and the hard limit at OpenAI stops them:

- A worker that reads the Docker volume on purpose. All workers run as the same user, so nothing on this machine can stop that.
- A worker that invents a yes. Phillip sees the text of each yes in the summary.
- A copy of the key on another machine.

## Codex test runs

`t3-codex` stands in front of `codex`. It refuses `codex exec` when 50% of the week of the ChatGPT plan is used, or when the
plan cannot be read. The other half stays for real work, and no test run takes paid credits. For a review or other real
work, set `CODEX_WORK=1`. Then the limit is 95%. All other commands of `codex` pass unchanged.
`t3-round` runs `t3-codex on` every 5 minutes, because an update of `codex` puts back its own link. It leaves a `codex` that is no link as it is. To stop it, take
`t3-codex on` out of `t3-orchestrator.service`, then run `t3-codex off`.

## Quiet orchestrator thread

The orchestrator reads a very long context at each message, so routine work does not go there. The column `to` of
`timers.md` names the thread that gets a timer. The default is the worker `routines`: Claude Sonnet, medium effort, a fresh
session for each message. It does a small check itself, and it starts a worker for a larger one.

Each result is one line in `~/.herdr/orchestrator/digest.md`. A line that is marked for Phillip goes to the orchestrator
in a summary at 9:00 and 18:00.

Four messages show a fault, so that silence does not hide a broken check:

- If a timer of a worker leaves no line within 90 minutes, `t3-timers` tells `routines` to run it again. After 3 hours, it
  tells the orchestrator. For the row `support-triage`, this message starts with `EMERGENCY:`, because nobody else reads the
  member channels. It comes once for each outage.
- If `t3-timers` itself fails six times in a row, which is half an hour, the orchestrator gets one `EMERGENCY:` message.
- A step of `t3-orchestrator.service` that hangs ends after some minutes, so that the later steps and the next runs start.
- If the worker `routines` fails, `t3-orchestrator --watch` settles its thread and tells the orchestrator. `t3-timers` then
  starts a new one.
- If `t3-orchestrator.timer` stops, a daily check of `routines` finds it. Add a row for this check to `timers.md`.

## Inbox

While Phillip is away, no message wakes the orchestrator. He is away when he typed nothing in its thread for 20 minutes, the
answer to him is as old, and no turn runs. `lib/inbox.py` owns these rules.

`install` adds a `UserPromptSubmit` hook to `~/.herdr/orchestrator/.claude/settings.json`. Claude Code runs it before each
message, before any model call. The hook finds the message in the database of T3 Code, and so it knows who sent it. It
writes the message to `inbox.jsonl` and blocks it. The message still shows in the thread, without an answer.

| What | Result while he is away |
|---|---|
| `t3_thread_send`, `hc send`, `t3 thread send`, timers, summaries, alarms, PR notices, launch notices, ends of background commands | Held |
| A message that starts with `EMERGENCY:` | Passes |
| The handoff and the start of a login move | Pass, because the next session needs both. A move to a better login waits until he writes. |
| A message that the hook does not know, or an error of the hook | Passes. `inbox-errors.log` has the error. |
| Every message while the orchestrator runs on ChatGPT | Passes, because the hook belongs to Claude Code |
| A message while the orchestrator waits in a question dialog | T3 Code gives it to the dialog as the answer |

- `t3-inbox` prints the open entries. `t3-inbox --done <number>` marks them as handled, and keeps them for 30 days in
  `inbox-handled.jsonl`. An entry stays open until then, also after a restart or a login move.
- `t3-inbox --pass-on` tells `routines` about new entries at most once an hour. It does the approved next steps.
- `t3-inbox --away` prints `away` or `here`.
- To turn the hook off, remove its entry from the settings file. The next `install` adds it again.

## Cleanup

The orchestrator settles the thread of a finished worker. Then its cleanup worker removes the worktree and keeps the
branch. `cleanup.md` owns the procedure.

- To remove a worktree, run `t3-wt-archive <path>`. A thread is active until it is settled.
- To see the worktrees of active threads, run `t3-wt-archive --list`.
- If T3 Code does not answer, `t3-wt-archive` removes nothing.

## Backup

`t3-backup` runs at 04:50. It keeps seven days in `~/.herdr/backups/t3`, and three days on the other machine. It has no
login or secret. If it fails, the orchestrator gets a message.

It does not hold the native sessions of Claude Code and Codex. Without them, a thread shows its messages, and its next
turn starts from that history.

To restore on the desktop:

1. Stop T3 Code: `systemctl --user stop t3-orchestrator.timer t3code.service`.
2. Move `statev2.sqlite`, `statev2.sqlite-wal`, and `statev2.sqlite-shm` out of `~/.t3/userdata`.
3. Unpack the backup: `gzip -dc ~/.herdr/backups/t3/<file> >~/.t3/userdata/statev2.sqlite`.
4. Start T3 Code: `systemctl --user start t3code.service t3-orchestrator.timer`.

## Tests

Run `python3 -m unittest discover -s t3/tests`. The tests do not touch your T3 Code, Herdr, or logins.

## Go back to Herdr

The Herdr files stay in place, so you do not need to install Herdr again. Do these steps on the desktop:

1. Let the T3 workers finish, or interrupt them. Two workers must not own one task.
2. Stop the timers: `systemctl --user disable --now t3-orchestrator.timer t3-backup.timer`.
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
