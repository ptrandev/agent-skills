# Text a member that the problem is fixed

This file owns step 4: the words, the checks, the send, and what happens without a text. There is one way to send: the text
form of the page that `textPage` in the settings names. It has a STOP line, a limit, and a history. Use no other sender.

## The words

- Say what went wrong for this member, that it is fixed, and the exact question to ask in a **new chat**.
- Start with "Hi <first name>, it's the <product> team."
- Use at most 320 characters. The page adds "Reply STOP to opt out." itself.
- Use plain characters only: straight quotes, a simple hyphen, no emoji, and no line that needs its line break.
- Write no jargon, no promise, and nothing about a refund.
- Name a fare only if a live check confirmed it in the last hour. Then add the date, the points, the taxes for each person,
  and "Fares can change." A fare that "was confirmed 5 hours ago" does not count.

Example:

```
Hi Ada, it's the PointsGPT team. Sorry your search stopped when you gave two return dates. That's fixed now. Start a new chat and ask "Cape Town to Rio on November 2, back on November 9 or 11" to see what we found.
```

## Can this member get a text?

If `text` says `sending`, go to "Send" now. Otherwise do all checks right before the send, also when an earlier check passed. "Can this member get a text" in the `facts` file owns the lookups.

| Check | If it fails |
|---|---|
| The state of the text is `yes <ledger time>`, that line of `ledger.md` is a yes to this member's text, and the words in "Texts" are the ones that the decider saw | Set it back to `waits for yes`, and ask |
| The member is not in "Never contact" | `no: never contact` |
| No other case of the member has the state `with <this case>` and is not `live` | Wait until both cases are `live`. If the decider declined the other case, set its text to `no: declined`. If the words of this text name both problems, set it back to `draft`. |
| The case is `live`, and the member's own question gives a good answer in the live chat now. A case `person-<first name>` needs this only when the words name a question. | No text: `no: not better`. Tell the decider why. |
| The member has a phone number | `no: no phone` |
| The date on which the member agreed to texts is on record | `no: no consent` |
| The member did not stop texts | `no: stopped` |
| The account is active, with no open cancel request, or the decider said yes after a message that named this reason | `ask first: <reason>` |
| The history of the page and the tracker show no text of this workflow to this member about this case, or about a case with it | It is `sent` already. **Never** send a second one. |
| It is inside `textHours` in the member's time zone | Leave the text at `yes`. A later round starts this step again. |

If the facts changed since the yes, or the meaning of the text changes, set the text to `waits for yes` and show the new text to
the decider. A corrected typing error needs no new yes.

## Ask the member's question in the live chat

Use the decider's own signed-in browser, or the test account that the decider named in `ledger.md`. This account is production data:

- **Never** disconnect a bank or a mailbox.
- **Never** touch the plan, payment, name, phone, email, or notifications.
- If somebody else uses the account now, stop. A later round starts this step again.
- Remove only chats and alerts that your own question made. If it is not clear whose they are, leave them and report it.

1. If `<home>/text-account-before.md` exists, a session stopped halfway. Put those settings back first.
2. Write all settings that the chat uses to that file, with file mode 600, before the first change: home airports, cabins, cards,
   miles, points, preferences, and the list of fare alerts.
3. Set only what the question needs, as the member has it. Prefer the options that count for one chat only.
4. Ask the member's exact question in a new chat. Ask at most 2 questions for each member.
5. Judge the answer: does it give what the member asked for, with cards and miles that the member has?
6. Put each setting back at once. Archive the test chat. Stop each fare alert that the question started. Compare line by line with
   the file, then delete the file.

## Send

If `text` already says `sending`, **never** press Send. Read the history. If the text is there, continue with step 5. If it is not,
set it to `ask first: the send is not clear`.

1. Open the member on the text page by user id. Make sure that the name and the last 4 digits of the phone match the lookup.
   If the page asks for a sign-in, stop and report it. **Never** sign in.
2. Read the earlier texts in the form. If a person of the team wrote about the same thing, do not send.
3. Replace the text in the form with the words in "Texts" of the tracker. Read it back and compare each character.
4. Set `text` to `sending <UTC time>`. Then press Send **once**. If the result is not clear, do not press again. Reload the
   history and read what it says.
5. Wait for "Delivered" in the history. Set `text` to `sent <UTC time>`, also in a case with the state `with <this case>`. If it failed, set `text` to `no: not delivered`, with
   the error, and send nothing more.
6. Do "Step 5: Close" of the skill for the thread of this member.
7. If another member of the case can get a text only later, leave that text at `yes`. A later round starts this step again.

## Members without a text

A member without a phone, without consent, or with stopped texts gets **no** message on another path. The decider did not
choose one yet. The exception is an urgent request: its message asks for an email or a call, and the orchestrator starts a worker
for it after the yes. For the others, reply in the thread, set `text` to `no: <reason>`, and close the case as usual. The reason keeps the
member in the tracker for a later choice.

## Report

Run `t3-note text-<case> "<result>" --for-phillip` with at most three sentences: how many texts were delivered, who got none
and why, and that the test account is restored. If the decider has to answer something, send that to the parent thread.
