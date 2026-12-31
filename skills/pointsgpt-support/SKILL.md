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
| 2. Triage | The round for a clear bug, else the decider | One message with each open case | One yes for the fix, the release, and the text | `shipping`, or `waits for yes`, then `yes` or `declined` |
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
`--no-post`. With `--no-post`, write each reply, message, note, ticket, and
worker command in the final message. Post, send, and start nothing, and leave the tracker as it is. A dry run does write its own tracker.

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
- **Never** end a round as good when a Slack call failed or a page is missing. Do "A round that fails".
- **Never** promise a fix or a date in a thread.
- **Never** mention a refund in a thread, a text, or a triage message. This also bans "in review" and "we got your request".
  Only the log and the question about a double charge can name it.
- **Never** write to production. SQL is read only and Stripe calls are GET only. The one exception is the test account of
  step 4, inside the limits of [references/text.md](references/text.md).
- Run one SQL statement at a time, each under 3 seconds. Run none from minute 20 to minute 40 of an hour, and only
  small ones from 14:00 to 19:00 UTC, because the fare readers need the database then.
- **Never** put member data in a repository, a PR, or a ticket. It stays on this machine and in private channels.
- The repository of this skill is public. A fixture or an example uses invented words, names, and numbers. **Never** use the words
  of a member there, also not shortened or without the name.
- In a channel with `"private": false`, write no email, phone, account id, payment, bank, mail, or chat content.
- **Never** write a secret to a file, a message, or a log.
- **Never** mention a person of the team in a thread, and never write that somebody was told.
- Slack posts cannot be edited. Read the thread before each post, and never post the same fact twice.

## Where each message goes

The decider mutes the channels and reads none of them. You read them instead. So each new message ends in one of two ways:

- **Handled**: you did what this skill allows, and one line in the log says what.
- **A finished case for the decider**: what happened, the cause, the exact words, and **one** decision. The decider never has to open a channel.

| Message | Way |
|---|---|
| A member asks for a person, says that nobody answered, was charged twice, or threatens with a lawyer, a bank, or a dispute | "Urgent requests" |
| A person of the team asks the decider something, or needs an act of the decider | A finished case, in the message of step 2, also when no other case waits: who, the question, the facts that you looked up, your recommendation, the link |
| Another message of the team | Handled. Change the tracker, if it changes a case or answers a member. |
| A message from the account of the decider | Nothing. Our own replies come from the same account, so it is **never** a yes. |
| A fault, or a complaint with a cause in the product | A case. "Clear bugs" says if you handle it. |
| Feedback without a fault, a wish, or praise | Handled |
| Anything of a member of "Never contact" | Handled. One line in the log, and no message to the decider, also when another row fits. |
| Only a refund or a cancel | "Refunds and cancel requests" |
| An alert that no row names | A fault |

## Urgent requests

Do these members first, and send each one **as soon as its case is ready**, before you look at the next member.

1. Do items 5 to 10 of "Step 1: Diagnose" for this member. If you cannot name the cause, say what the data shows.
2. Choose the case:
   - A double charge alone: no case and no words, only the log line.
   - No fault: a case `person-<first name>` with the state `live`, because nothing needs a repair. If that name is taken, add a number.
   - A fault: the case of the fault. "Clear bugs" applies as usual. If it is not a clear bug, this message asks for the repair too,
     and the case gets the state `waits for yes`.
3. Write the exact words of an answer to "Texts", with the state `waits for yes`. If the member cannot get a text, write the
   words for an email or three lines for a call, and set the text to `no: <reason>`.
   **Never** ask for a reply to a text or a mail, because no round reads them yet. If you must ask the member something, recommend a
   call, with the state `no: call`.
4. Write `person open: <first name>, <user id>, <thread ts>, until <UTC time: 24 hours after the request>` in the log.
5. Send one message for the member, not for each line that the member wrote, to the thread that `Parent thread:` names.
   Without that line, put it in your final message.

   ```
   EMERGENCY: <first name> (<plan>) <asks for a person | was charged twice | threatens with a dispute>. Answer by <time ET>. <thread link>
   Wanted: <one line>
   What went wrong: <the cause, proven or likely, or "no fault found">
   We do: <the worker repairs it without a question | nothing to repair | nothing before your answer | the repair waits for your yes, because ...>
   Decision: <Send this text | Repair it, and send this text when it works | Send this email | Call them | Refund the second charge>? Yes or no.
   "<the exact words>"
   ```

   For a double charge, add the amount and both charge ids. If the member also wants a refund, add "Refund wish: the rule is no refund."
6. Add `, told <UTC time>` to the log line. Read the log before each send. A line with `told` gets no second message,
   except "The reminder".
   If less than 4 hours are left now, or the 24 hours are over, say that in the first line, and add `, reminded <UTC time>` too.

The word `EMERGENCY:` lets the message pass the inbox while the decider is away. `worker.md` and `routines.md` keep it for harm that
nobody can stop. On 30 December 2026, the decider asked for two exceptions: "Urgent requests" and "A round that fails". For these
two, this file wins. Use the word for nothing else.

If a member with a `person open` line writes again, send a new message only if the new words change the decision.

If a person of the team answered the member before this round, send nothing. Write the line as closed.

**The line closes** when a text to the member is `sent`, or when the decider says no. It also closes when a message of the team or a
line of `ledger.md` says that a person answered, or when the ledger has the answer to a double charge. Then change `person open` to `person closed`, with the reason.
A thread reply with `(posted for <decider>)` is no answer, because the member does not see it.

**The reminder**: send the same message again when one of these is true for an open line:

- It ends in less than 4 hours and has no `reminded`.
- Its 24 hours are over, and the newest time in `told` and `reminded` is 24 hours old or older. This repeats each day until the
  line closes, also when `told` and `reminded` came together.

The first line is `EMERGENCY: Nobody answered <first name> yet. The 24 hours <end | ended> <date and time ET>. <thread link>`.
Then write the time of this message as `reminded <UTC time>`, in place of the old one.

Before each reminder about a double charge, read both charges in Stripe again:

| Stripe shows | Do this |
|---|---|
| One of the two is refunded in full | Send no reminder. Change `person open` to `person closed`, with the reason and the refund id. If the member also asked for a person or threatened with a dispute, and nobody answered that, leave the line open. Send the reminder without the question about the refund, and name the refund id. |
| A refund of only a part | Send the reminder. Name the refunded amount and the refund id. The decision is: "Refund the rest of <amount>?" |
| The read fails twice | Send the reminder without a claim that nothing is refunded. The round goes on. Add: "We cannot read Stripe now, so somebody possibly refunded it already." |
| No refund | Send the reminder |

## A round that fails

A round fails when a Slack call fails twice, a page is missing, the database does not answer, or the worker of an earlier round
hangs. **Never** report that as "nothing new".

1. Leave the read times as they are, so that the next round reads the same messages again.
2. Send each reminder that is due. If you are the worker `<name>-triage`, also finish "Urgent requests" for each member whose
   message you read already. The log is enough for a reminder. Add to it: "We cannot read Slack now, so a person of the team
   possibly answered there."
3. If the log has no open line `round failed`, send this to the thread that `Parent thread:` names:
   `EMERGENCY: the support round failed at <time ET>: <error>. Nobody reads the member channels since <time of the last good round>.`
   Then write `round failed: <UTC time>, <error>, open` in the log. An open line means that the message is out already.
4. Run `t3-note <name>-triage "FAILED: <the error>"`, and stop. Send nothing else. This replaces the row "a step failed twice" of `routines.md`.

As soon as all reads of a later round work, change `open` to `good again <UTC time>`.

## Refunds and cancel requests

The decider says no to each refund, except after a double charge. Send no refund or cancel question to the decider.

| Request | Do this |
|---|---|
| Refund | Read the charges in Stripe. Without a double charge, write one line in the log. Set no deadline and draft no reply about it. An alert that says "Needs a person" changes nothing, if the member wants only a refund or a cancel. |
| Double charge: two charges for one purchase, both succeeded, none refunded | Do "Urgent requests". The decision is: "Refund the second charge?" |
| Cancel | Read the renewal in Stripe. If it is off, write that in the log. If it is on, the request is **open**: name it in the private thread, with the subscription id and the date when the trial ends or the plan renews. Write `renewal on: <first name>, <subscription id>, <date>` in the log. |

- Look for the product problem behind each request. It gets its diagnosis and its fix as usual.
- A refund request is no reason to hold a text about a fix, or to ask about it.
- In each round with work, read each subscription with a `renewal on` line again. When its renewal is off, write that in its line.

## Step 1: Diagnose

1. Read each channel of the settings with `slack_read_channel`. Set `oldest` to its read time in the tracker, and read all pages.
   If the read time is `none` or the channel has no row, start 7 days back.
   Then find the messages of the team, also in old threads: search with `slack_search_public_and_private`, the filter
   `in:<#channel id>` for each channel and `-from:<@user id>`, sorted by timestamp, limit 10, concise. The user id is the one that
   this tool names as the logged in user, because our own replies come from that account.
   New ones are newer than the line `team read: <ts>` in the log. Read more pages until a message is older than that line. Write
   the line again after you handled them. If one asks the decider something, first write
   `team question open: <who>, <ts>, <the question>` in the log.
   If a Slack call fails twice, do "A round that fails".
2. Read the replies in each thread with a new message. Skip join notices.
3. Look for work. If there is none of these, set the read times, report, and end the round:
   - a new message of a member or of the team
   - a new answer of the decider in `ledger.md`
   - a `diagnosed` case
   - a `live` case with something due in "Step 5: Close"
   - a `renewal on` line with a date in the next 2 days
   - a `team question open` line without `told`
   - a `person open` line with a due reminder ("The reminder" in "Urgent requests"), or with a new answer
4. In a `round`: if you are not the worker `<name>-triage`, do not diagnose or judge, whatever model you run on. Leave the read times and
   `team read` as they are. Run `t3-worker --routine --name <name>-triage --model opus --effort high`. It starts the thread alone.
   Report "started the worker", and stop. That worker does the whole round. If `t3-worker` refuses the name, look at that thread:

   | The thread `<name>-triage` | Do this |
   |---|---|
   | It works for less than 2 hours | Report that the round before still runs, and stop |
   | It finished or failed | Settle it with `t3_thread_organize`, and run the command again |
   | It works for more than 2 hours | "A round that fails" |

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
   | No fault: praise, a wish, a user mistake, a double charge, or only a refund or cancel request | No case, except `person-<first name>` of "Urgent requests". Write one line in the log of the tracker. |

9. Give the raw facts and your draft reply to an Opus subagent. Ask it to find a claim that the facts do not support.
10. Post the reply in the thread. Post nothing on praise, a wish, or a refund request without a fault, and
    nothing in a thread where the team already answered the member.

A reply is plain English for a reader outside engineering, under 120 words, with ET times. Use they/them for the member.
Without a fault, write what the data shows, and leave out the state of the repair.

```
*<The cause in one line.>*
<What they asked, and what they got: 1 to 3 sentences. In a public channel, only what the note itself says.>
<State of the repair: live since <time>, in work, or not fixed yet.>
<For the team: open cancel request, with the subscription id and the renewal date. Only in a private channel.>
(posted for <decider>)
```

If one member wrote in two channels, post the diagnosis in the private one. In the other one, post the cause and the state of the repair only.

If one member has two or more alerts in one channel, compare the problems:

- **The same problem**: post the full reply in the newest thread. In each older thread, post one line:
  `Same problem as in <link to the newest thread>. (posted for <decider>)`. All of these threads then count as answered.
  If an older thread has the full reply from an earlier round, the new thread gets this line instead, with the link to that thread.
  A `person open` line names the newest thread, and its 24 hours start at the oldest alert.
- **Different problems**: post a reply in each thread.

## Clear bugs

The decider gave a standing yes on 30 December 2026: a clear bug gets its fix and its release without a question. A bug is clear
only when all five are true:

1. The product contradicts something that is decided: a written rule, its own text on the screen, or how the feature worked before.
2. We reproduced it with the steps of the member, and proved the cause. "Likely" is not enough.
3. There is one right result. If two reasonable people can want different behavior, it is a product choice.
4. The fix is contained. It does not change how the answers of other members are ranked, worded, or priced.
5. It is safe to undo. It does not delete or rewrite member data.

The `reviewer` in the settings must agree on all five **before** the release. In doubt, the decider gets the case.

**Always ask the decider** about prices, plans, paywalls, privacy, how long data is kept, new monthly costs, and the exact words
of each message to a member.

| Problem | Path |
|---|---|
| An alert shows the price of one person as the total for four | Clear bug: its own text is wrong |
| A follow-up calls a finished search incomplete | Clear bug: its own text is wrong |
| Skip a fare that a member opened | The decider: two behaviors make sense |
| Which trip is the best deal | The decider: it changes the ranking of other answers |

For each `diagnosed` case without the log line `not clear: <case>`:

1. Write one log line with the answer to each of the five: `clear bug? <case>: 1 <yes or no, why> ... 5 <yes or no, why>`. For
   number 2, the proven cause is enough here, because the worker reproduces it.
2. If one answer is no or a doubt, write `not clear: <case>, number <n>`. The case goes to step 2.
3. If all are yes, do step 3 with the standing yes, and set the case to `shipping`. If no active thread has the name of the
   reviewer, the case goes to step 2.

## Step 2: Triage

1. For each case and text that waits, read the lines of `ledger.md` that are newer than the question. Set a case from
   `waits for yes` to `yes` or `declined`. A case that is `shipping` or `live` keeps its state. Set a text to
   `yes <ledger time>` only if its state was `waits for yes`, the answer came after its words were sent to the decider, and
   the answer covers the text. A plain "yes" to the case covers the fix and the text. A yes to only the fix leaves the text at
   `waits for yes`. A `draft` stays a `draft`, also when the case gets a yes. A general permission in the ledger is no yes to a text.
2. Collect each case that is still `diagnosed` after "Clear bugs", and each `shipping` or `live` case with a text in the state `draft` or
   `ask first`. Add each line `team question open` without `told`. If there is none of these, send nothing.
   After the send, add `, told <UTC time>` to those lines.
3. Write one text for each member who can get one, also when the member has two cases. "The words" in
   [references/text.md](references/text.md) owns its form. Write it to "Texts" in the tracker, with the state `draft`.
   Leave out a member whose case went out as an urgent request in this round or before.
4. Send **one** message with all of them, with `t3_thread_send`, to the thread that the line `Parent thread:` of your first message
   names. Without that line, put it in your final message. Put harm to paying members first. In the first message of all, say
   that step 4 asks each question in the decider's own account, changes its settings, and puts them back.
5. Set these `diagnosed` cases and these texts to `waits for yes`. Send a case again only if
   a new member has the same cause, or its facts changed.

```
DECISION FOR <decider>: <n> member cases, <n> questions of the team
1. <case>: <first name>, <plan>, <paid or free>. <thread link>
   Asked: <the member's own question>. Got: <what the chat did>.
   Cause (<proven or likely>): <one line>. Others with it in 7 days: <n>.
   Fix it with <repair> (<size>), release it, and send the text? Yes or no.
   (If the repair is in work or live: <PR> repairs it. Send the text when it works? Yes or no.)
   Text to <first name>: "<text>"
   No text to <first name>: <no consent, stopped texts, or no phone>.
   <Repeat the "Asked" line and a text line for each other member of the case.>
2. <Who> of the team asks: <the question>. <thread link>. Facts: <what you looked up>. I recommend <answer>. Yes or no?
```

## Step 3: Ship

The orchestrator does this step after a yes. The round does it for a clear bug, and when there is no orchestrator.

1. Fill in a copy of [templates/worker-brief.md](templates/worker-brief.md) as `<home>/briefs/<case>.md`. It owns the steps of the worker.
   `t3-worker` reads briefs only from `~/.herdr/orchestrator/briefs`.
   For a clear bug, use its line "Clear bug" in place of the line with the yes.
2. Start one worker for the case: `t3-worker --name <case> --repo <repo> --branch <branch> --model opus --effort high --ship`.

## Step 5: Close

Look at each case with the state `live`.
A case `person-<first name>` has no fix. So skip item 1 for it, and skip item 4 when it got no text. Close it when its line
says `person closed` and a text that was sent has its look.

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

- Set the read time of a channel after the last post of step 1. Use the ts of the newest message that item 1 of step 1 read.
  A message that arrives during the round then belongs to the next round.
- After the release of a clear bug, the log has `clear bug live: <case>, <PR>, <time>, undo: <how>`. After an undo, it has
  `clear bug undone: <case>, <why>`. The list for the decider comes from these lines.
- Write everything else in the log, one line for each fact, with the date.

## Report

- In a round: one line with `t3-note <name>-triage "<new in each channel>, <posted>, <cases that wait>, <closed>,
  <open cancel requests with the renewal date>"`, also when nothing is new. Without `t3-note`, write this line as the final message.
- For a permalink: the cause, the state of the repair, and the reply link.
