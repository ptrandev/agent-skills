---
name: pointsgpt-support
description: >
  Runs the member issue workflow of PointsGPT: diagnose each complaint in #pointsgpt-support and
  #pointsgpt-feedback, get one yes, ship the fix, text the member, and close the case. Use for
  "check the support channel", "triage support alerts", "go through the feedback", "diagnose the
  cancel requests", "text the member that it is fixed", or "set up the support workflow".
---

# pointsgpt-support

The goal: find the problem that a member hit, fix it, and tell the member that it is fixed.
All members with the same cause are one **case**. Each member of a case gets their own reply and their own text.

| Step | Who | Input | Output | Case state after it |
|---|---|---|---|---|
| 1. Diagnose | The round, on a timer | New messages in the channels | The cause, posted in each thread | `diagnosed` |
| 2. Triage | The decider | One message with each open case | One yes for the fix, the release, and the text | `waits for yes`, then `yes` or `declined` |
| 3. Ship | One worker for each case | The filled worker brief | A release that answers the member's own question | `shipping`, then `live` |
| 4. Text | One worker for each case | The approved text | One text for each member who can get it | `live` |
| 5. Close | The round | Live cases | Thread replies, and one look at the member's next chat | `closed` |

## Input

| Input | Do this |
|---|---|
| `round`, or empty | Steps 1, 2, and 5 for all channels |
| A Slack permalink or message ts | Step 1 for that message only |
| `text <case>` | **Read [references/text.md](references/text.md) before you open the text page.** It owns step 4. |
| `setup` or `check` | **Read [references/setup.md](references/setup.md) before you run `scripts/flow.mjs`.** It owns the settings and the first start on a machine. |
| `dry` | **Read [dry-run/README.md](dry-run/README.md) before the round.** It owns the test with made-up members. |

Options: `--home <folder>` (default `~/.herdr/orchestrator`), `--name <name>` (default `support`), and
`--no-post`. With `--no-post`, write each reply in the final message, and post and send nothing.

## Files

| File in `<home>` | Owns |
|---|---|
| `<name>-settings.json` | Product, decider, channels, schedule, logins, checkout, text page, and text hours |
| `<name>-tracker.md` | Each case, each member, their states, and the last read time of each channel |
| `ledger.md` | The answers of the decider. Only the orchestrator writes it. |

Read the settings and the tracker first. If one of these two is missing, stop and do `setup`.
Set `S=<this skill folder>/scripts`. Run each script from the checkout that `repo` in the settings names.

## Hard rules

- **Never** refund a charge, cancel a subscription, or change an account.
- **Never** message a member outside step 4. Step 4 needs the decider's yes to the exact words.
- **Never** raise or message a member of "Never contact" in the tracker. Diagnose their new messages as usual.
- **Never** promise a fix or a date in a thread.
- **Never** mention a refund in a thread, a text, or a triage message. This also bans "in review" and "we got your request".
  Only the log and the question about a double charge can name it.
- **Never** write to production. SQL is read only and Stripe calls are GET only. The one exception is the test account of
  step 4, inside the limits of [references/text.md](references/text.md).
- Run one SQL statement at a time, each under 3 seconds. Run none from minute 20 to minute 40 of an hour, and only
  small ones from 14:00 to 19:00 UTC, because the fare readers need the database then.
- **Never** put member data in a repository, a PR, or a ticket. It stays on this machine and in private channels.
- In a channel with `"private": false`, write no email, phone, account id, payment, bank, mail, or chat content.
- **Never** write a secret to a file, a message, or a log.
- **Never** mention a person of the team in a thread, and never write that somebody was told.
- Slack posts cannot be edited. Read the thread before each post, and never post the same fact twice.

## Refunds and cancel requests

The decider says no to each refund, except after a double charge. Send no refund or cancel question to the decider.

| Request | Do this |
|---|---|
| Refund | Read the charges in Stripe. Without a double charge, write one line in the log. Set no deadline and draft no reply about it. |
| Double charge: two charges for one purchase, both succeeded, none refunded | Send it to the decider at once, on the path of step 2: `DOUBLE CHARGE: <first name>, <thread link>, <amount>, <both charge ids>. Refund the second charge? Yes or no.` Write it in the log. It is no case. |
| Cancel | Read the renewal in Stripe. If it is off, write that in the log. If it is on, the request is **open**: name it in the private thread, with the subscription id and the date when the trial ends or the plan renews. Write `renewal on: <first name>, <subscription id>, <date>` in the log. |

- Look for the product problem behind each request. It gets its diagnosis and its fix as usual.
- A refund request is no reason to hold a text about a fix, or to ask about it.
- In each round with work, read each subscription with a `renewal on` line again. When its renewal is off, write that in its line.

## Step 1: Diagnose

1. Read each channel of the settings with `slack_read_channel`, with `oldest` = its read time in the tracker.
   If the read time is `none` or the channel has no row, start 7 days back. If Slack fails, report the error. Never report it as "nothing new".
2. Read the replies in each thread with a new member message. Skip join notices and messages of the team.
3. Look for work: a new member message, a new answer of the decider in `ledger.md`, a `live` case with something
   due in "Step 5: Close", or a `renewal on` line with a date in the next 2 days. If there is none, set the read times, report, and end the round.
4. If you run on Sonnet or Haiku, do not diagnose or judge. Leave the read times as they are. Run
   `t3-worker --routine --name <name>-triage --model opus --effort high`. It starts the thread alone.
   Report "started the worker", and stop. That worker does the whole round. If `t3-worker` refuses the name, the round
   before still runs: report that, and stop.
5. **Read the file that `facts` in the settings names, relative to this skill folder, before you look up a member.** It owns
   the alert formats, the lookups, and the known causes of the product.
6. For each member, read the full chat and all fares that the member saw. Write down what they asked and what they got.
7. Name the cause, and mark it **proven** or **likely**. If the product worked and the trip does not exist, say so. A member
   with two causes belongs to two cases, and gets one reply and one text for both.
8. Look for the cause in the tracker, in open and merged PRs, and in Linear. The state of the case follows from it:

   | What you found | State of the case |
   |---|---|
   | The same cause is a case in the tracker | Add the member to that case. If the case is `live`, prove the fix on this member's question. |
   | A live release repairs it, proven on this member's question | `live` |
   | Somebody works on the repair | `shipping`, with the PR and the worker |
   | A fault without a repair, or a product choice | `diagnosed`. File a ticket in Backlog without member data, if none exists. |
   | No fault: praise, a user mistake, a double charge, or only a refund or cancel request | No case. Write one line in the log of the tracker. |

9. Give the raw facts and your draft reply to an Opus subagent. Ask it to find a claim that the facts do not support.
10. Post the reply in the thread. Post nothing on praise, or on a refund request without a fault.

A reply is plain English for a reader outside engineering, under 120 words, with ET times. Use they/them for the member.

```
*<The cause in one line.>*
<What they asked, and what they got: 1 to 3 sentences. In a public channel, only what the note itself says.>
<State of the repair: live since <time>, in work, or not fixed yet.>
<For the team: open cancel request, with the subscription id and the renewal date. Only in a private channel.>
(posted for <decider>)
```

If one member wrote in two channels, post the diagnosis in the private one. In the other one, post the cause and the state of the repair only.

## Step 2: Triage

1. For each case and text that waits, read the lines of `ledger.md` that are newer than the question. Set a case from
   `waits for yes` to `yes` or `declined`. A case that is `shipping` or `live` keeps its state. Set a text to
   `yes <ledger time>` only if its state was `waits for yes`, the answer came after its words were sent to the decider, and
   the answer covers the text. A plain "yes" to the case covers the fix and the text. A yes to only the fix leaves the text at
   `waits for yes`. A `draft` stays a `draft`, also when the case gets a yes. A general permission in the ledger is no yes to a text.
2. Collect each case with the state `diagnosed`, and each `shipping` or `live` case with a text in the state `draft` or
   `ask first`. If there is none, send nothing.
3. Write one text for each member who can get one, also when the member has two cases. "The words" in
   [references/text.md](references/text.md) owns its form. Write it to "Texts" in the tracker, with the state `draft`.
4. Send **one** message with all of them, with `t3_thread_send`, to the thread that the line `Parent thread:` of your first message
   names. Without that line, put it in your final message. Put harm to paying members first. In the first message of all, say
   that step 4 asks each question in the decider's own account, changes its settings, and puts them back.
5. Set these `diagnosed` cases and these texts to `waits for yes`. Send a case again only if
   a new member has the same cause, or its facts changed.

```
DECISION FOR <decider>: <n> member cases
1. <case>: <first name>, <plan>, <paid or free>. <thread link>
   Asked: <the member's own question>. Got: <what the chat did>.
   Cause (<proven or likely>): <one line>. Others with it in 7 days: <n>.
   Fix it with <repair> (<size>), release it, and send the text? Yes or no.
   (If the repair is in work or live: <PR> repairs it. Send the text when it works? Yes or no.)
   Text to <first name>: "<text>"
   No text to <first name>: <no consent, stopped texts, or no phone>.
   <Repeat the "Asked" line and a text line for each other member of the case.>
```

## Step 3: Ship

The orchestrator does this step after a yes. Without an orchestrator, the round does it.

1. Fill in a copy of [templates/worker-brief.md](templates/worker-brief.md) as `<home>/briefs/<case>.md`. It owns the steps of the worker.
2. Start one worker for the case: `t3-worker --name <case> --repo <repo> --branch <branch> --model opus --effort high --ship`.

## Step 5: Close

Look at each case with the state `live`.

1. If a thread of a member has no reply about the fix, post one: what was wrong, what works now, since when, and the PR.
   Post it only when the release is live and the member's own question gives a good answer. The proof of the worker counts.
2. If a member got a text, add one line to the thread: when it was sent, that it was delivered, and what it said. In a
   channel with `"private": false`, say only that we told the member.
3. Look for a text in the state `yes`, or in `sending` for more than one hour. If the time is inside `textHours` for that
   member, start the worker for step 4. Write `<home>/briefs/text-<case>.md` with the one line
   `Do "text <case> --home <home> --name <name>" of the skill pointsgpt-support.` Then run
   `t3-worker --routine --chrome --name text-<case> --model opus --effort high`.
   Start at most one text worker in a round, and none while an active thread has a name that starts with `text-`, because they
   share one account. The next round takes the next case.
4. Three days after the text, or after the fix reply when there was no text, look once at the member's chats since then.
   Write the result in the column `look`: `good answer`, `did not come back`, or `failed again`.
5. If it failed again, set the case to `diagnosed` with the new facts.
6. Set the case to `closed` when each member with a thread or a sent text has a look. A case stays open while a text is
   `draft`, `ask first`, `waits for yes`, `yes`, `with <other case>`, or `sending`.

## Tracker

Change the tracker right after each post, answer, and send. A round that stops halfway then continues from it.

- `case` is a short name such as `two-return-dates`, at most 25 characters. It is also the name of its worker.
- `since` is the time when the case got its present state.
- "Texts" holds the exact words that the decider saw. **Never** change them after a yes.
- `text` holds one of these:

  | State | Meaning |
  |---|---|
  | `draft` | The decider did not see the words |
  | `waits for yes` | The words were sent to the decider |
  | `yes <ledger time>` | The decider said yes to these words, in that line of the ledger |
  | `declined` | The decider said no |
  | `with <other case>` | The text of the other case covers this one too. It goes out when both cases are `live`, or when the decider says yes to new words for one of them. When the other text ends as `sent`, `declined`, or `no: <reason>`, this one gets the same state. |
  | `ask first: <reason>` | An open cancel request, or another doubt. The next triage message names the reason with the words. Then the state is `waits for yes`. |
  | `sending <UTC time>` | A worker is about to press Send, or pressed it |
  | `sent <UTC time>` | Delivered |
  | `no: <reason>` | No text |

- Set the read time of a channel to the ts of its newest message, after the last post of step 1.
- Write everything else in the log, one line for each fact, with the date.

## Report

- In a round: one line with `t3-note <name>-triage "<new in each channel>, <posted>, <cases that wait>, <closed>,
  <open cancel requests with the renewal date>"`, also when nothing is new. Without `t3-note`, write this line as the final message.
- For a permalink: the cause, the state of the repair, and the reply link.
