# What reaches the decider on the phone

This file owns `scripts/watch.mjs`: which messages go to the phone of the decider, when, and what happens when a check stops.
The decider mutes the channels, so each path must work without a look at Slack.

## The messages

`watch.mjs run` starts every 3 minutes, day and night, and uses no model. It reads the requests, notes, cancel reasons, and
feedback forms from the database of the product. It sends a direct message in Slack as the bot of the product.

| A member writes | On the phone |
|---|---|
| A request that the chat passed to the team | At once, and it stays open |
| A request for a refund or a cancel, with any word more than a plain request has | At once, but only one time. A word about a person or a charge makes it a request that stays open. |
| A plain request for a refund or a cancel: each word is in the list `PLAIN` | Nothing. The round handles it. |
| A note, a cancel reason, or a feedback form that names a person to talk to, or a charge | At once |
| A message whose post to the channel failed, also about a refund | At once, because no round can see it |
| Everything else | Nothing. The round reads it within the hour. |

A request in another language goes to the phone, because its words are not in the list `PLAIN`. A feedback form in another
language waits for the round.

A message at night goes out at once too. The notification schedule of Slack on the phone decides if it makes a sound.

## Open until a person answered

Each request on the phone stays open. It closes in one of these ways:

- A text or an email of the team went out to the member after the request.
- The decider reacts to the message with any emoji.
- Somebody runs `watch.mjs answered <user id or name> "<who answered, and how>"`. The round does this after it reads in the
  channel that a person answered. The orchestrator does it after the decider says so.

An answer closes only what the member wrote before it. If the member writes again, react to the newest message.

An open request sends a reminder 4 hours before the 24 hours end. If that time is between 9 PM and 9 AM, it comes at 8 PM on the
evening before. The next one comes when the 24 hours end, then one each day at 10 AM.

A reply of ours in the thread never closes a request, because the member does not see it.

## When a check stops

| What stops | Who tells the decider |
|---|---|
| The runs of `watch.mjs`: the machine is off, or the database or Slack does not answer | Slack itself. Good runs keep a scheduled message 15 to 20 minutes ahead. Without a good run, Slack sends it. |
| The rounds: 3 in a row did not read each channel | `watch.mjs`, with the last error |

After a stop, the next good run reads everything since the last good one. If its state file is lost, it lists the open requests
of 7 days in one message.

The SRE bot uses the same token. If the token is revoked, no message reaches the phone, and only the round sees it.

## Commands

Run each with `node $S/watch.mjs`, and add `--home` and `--name` when they are not the defaults.

| Command | Use |
|---|---|
| `status` | The open requests, and the age of the last good run. Exit code 1: no good run in the last 15 minutes. |
| `tell "<text>"` | One message to the phone now |
| `round ok`, `round failed "<error>"` | The end of each round |
| `answered <user id or name> "<how>"` | Closes a request at the next run |

To test the words of a message, add `--rows <file> --out <file>`. Then it reads made-up rows and sends nothing.
`tests/test_watch.py` shows the format.

## What the decider sets up

1. Install Slack on the phone, and allow its notifications.
2. Allow direct messages in the notification settings of Slack. Do not mute the app of the bot.
3. Put the Slack user id in `alarm.slackUser` of the settings, then run `flow.mjs setup`.
