# Timers file

`~/.herdr/orchestrator/timers.md` holds every timer. A timer lives only in its session, so this file
is the record that survives an end of the session.

```
| name | when | repeat | to | prompt |
|---|---|---|---|---|
| cleanup | 41 */3 * * * | yes | routines | Timed check cleanup: give briefs/cleanup.md to a worker. Do not run the check yourself. |
| card-check-1 | 2026-12-31 08:32 | no | routines | Timed check card-check-1: give briefs/card-check-1.md to a worker. Do not run the check yourself. |
```

| Column | Rule |
|---|---|
| `name` | Unique. 1 to 32 characters of `a-z`, `0-9`, and `-`. |
| `when` | Local time of the machine. Five cron fields for a repeating timer. `YYYY-MM-DD HH:MM` for a timer that fires once. |
| `repeat` | `yes` or `no`. |
| `to` | The thread in T3 Code that gets the prompt: `routines`, the title of another standing worker, or `orchestrator`. In Herdr, each timer comes to you, and you give its prompt to a worker. |
| `prompt` | The full text for the timer. It must make sense without this conversation. Never use the character `\|` in it. |

## Change a timer

1. Change the row in the file first.
2. Set or delete the timer in the session.
3. Delete the row of a one-time timer when it fired.

## Set the timers at a start

1. Run `CronList`. A resumed session can still hold its timers.
2. For each row without a timer, call `CronCreate` with the prompt and `recurring` from `repeat`. For a one-time
   timer, write the date as cron fields: `2026-12-31 08:32` becomes `32 8 31 12 *`.
3. For a one-time row in the past, do the prompt now, then delete the row. **Never** pass its date to
   `CronCreate`, because the timer then waits until the next year.
4. Delete each timer that has no row.
5. Run `herdr-doctor`. It reports each row with a wrong format.

A repeating timer ends after 30 days. When a prompt says that it is the last run, set the timer again
from its row.

Codex has no timers. On Codex, read the file at each turn and do each prompt that is due.
