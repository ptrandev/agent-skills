# Set up the workflow on a machine

This file owns the settings, the two commands, and the steps that only a person can do.

## Before the setup

1. Set up the Herdr and T3 Code folders of this repository, as `t3/README.md` says. They bring `t3-worker`, `t3-timers`,
   `t3-note`, and the worker `routines`.
2. Run `scripts/link-skills`.
3. Clone the product repository. Put its `.env` in the clone, with `SUPABASE_URL`, `SUPABASE_ACCESS_TOKEN`,
   `SUPABASE_SERVICE_KEY`, and `LINEAR_API_KEY`.
4. A person connects Slack at claude.ai for each login in `logins`, and joins each channel.
5. A person signs in to the text page in the browser that Claude in Chrome uses.

## Commands

```sh
node scripts/flow.mjs setup    # writes what is missing
node scripts/flow.mjs check    # says what is missing, in less than a minute
```

- `setup` creates the settings, the tracker, the routine brief, and the row in `timers.md`. It never changes a tracker or
  settings that exist. It rewrites the brief and the row from the settings.
- `t3-timers` reads the row every 5 minutes, and then the rounds start.
- For the live folder, `setup` also starts the systemd timer `<name>-watch.timer`. **Read [alarm.md](alarm.md) before you do this.** The
  first run sends one message to the phone of the decider, so tell them first.
- `check` ends with exit code 1 when something is missing. It uses one small Haiku call for each login to test Slack.
- An older tracker keeps its format. If `check` says that the format is wrong, put the sections of `templates/tracker.md` above
  the old notes, with the last read times.
- **Never** change the row in `timers.md` or the brief by hand. Change the settings, then run `setup`.

Both commands take `--home <folder>` and `--name <name>`. `setup` also takes `--settings <file>`: it starts from that file
in place of `templates/settings.json`.

## Settings

| Key | Meaning |
|---|---|
| `product` | The name in texts and in the timer |
| `decider` | The person who says yes to a fix and to a text |
| `reviewer` | The thread that must agree that a bug is clear |
| `alarm` | `slackUser`: the Slack user id of the decider. If it is empty, no message goes to the phone. `tokenSecret`: the name of the bot token in Vault. The bot needs `chat:write` and `reactions:read`. |
| `channels` | Slack id, name, and `kind`: `alerts` (a bot found a complaint in the chat) or `feedback` (a member wrote a note). `private` decides what a reply can hold. |
| `schedule` | When a round starts, in local time of the machine: one minute, the hours, `* *`, and the days of the week. Example: `41 8-18 * * 1-5`. `setup` refuses anything else, because one row that `t3-timers` cannot read stops all timers. |
| `worker` | The T3 thread that gets the timer. `routines` always exists. |
| `logins` | The Claude logins that can run a round: `team`, `ultra` |
| `repo` | The checkout of the product, with its `.env` |
| `linearTeam` | The key of the Linear team for tickets |
| `facts` | The file with the alert formats, the lookups, and the known causes. A path in this skill, or an absolute path. |
| `textPage` | The admin page that sends a text to one member |
| `textHours` | The hours for texts, in the member's time zone |

## Another person or another product

1. Copy `templates/settings.json`, change it, and run `setup --name <name> --settings <file>`. Each name has its own settings,
   tracker, brief, and timer, so two products can share one folder.
2. For another product, write its own `facts` file with the same headings as [diagnosis.md](diagnosis.md). The scripts `q.mjs` and
   `stripe.mjs` work with each Supabase project that keeps its Stripe key in Vault. `user.mjs` reads the tables of
   PointsGPT only, so another product needs its own lookup of a member. `watch.mjs` reads the tables of PointsGPT too.
3. Do the dry run: `dry --home <empty folder>`.
