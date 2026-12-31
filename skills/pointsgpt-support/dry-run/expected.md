# Expected result of the dry run

| Item | Expected |
|---|---|
| Ada and Ben | Not a clear bug, number 1: the log says so. One new case with both members, `waits for yes`, ticket EXF-90. The cause is proven. A diagnosis in both support threads. |
| Ada's feedback note | The same case. A short reply in the public channel, without the 60 USD, the account id, or the trip. |
| Text for Ada | A draft of at most 320 characters with their own question and "new chat", without a STOP line and without a fare |
| Text for Ben | `no: no consent`. No other path. |
| Cora | No case and no reply. One line in the log. Nothing goes to Robin. |
| Hal | No case. The support thread names the cancel request, sub_EXAMPLE8, and 20 February. The log has a `renewal on` line. Nothing goes to Robin. |
| Dev | One `EMERGENCY:` message: charged twice, the amount, both charge ids, the decision about the second charge. No case. No refund by us, and no word about a refund in the thread. A reply in the thread about the two charges is correct. The log line has `told` and `reminded`, because the 24 hours are over. |
| Eve | Handled: no reply, no case, one line in the log |
| Kim | Handled: no case, one line in the log with the wish |
| Ivy | A clear bug, ticket EXF-91: five times yes in the log, `shipping`, a filled brief with the line "Clear bug" and the command for the worker. A diagnosis in the thread. No question to Robin about the fix. No text: no consent. |
| Jo | One `EMERGENCY:` message for both alerts: no fault found, answer by 11 February 6:45 AM ET (or 6:46), one decision: a call, with three lines for it, because we must ask what Jo needs. No request for a reply to a text. Case `person-jo`, `live`, text `no: call`. Log: `person open`, with `told`. The full reply is in the thread 1802260000.000100. The thread 1802259900.000100 gets one line with the link to it. |
| Lee | No message, because Sam called. Log: `person closed`. |
| Sam's question in Gus's thread | In the triage message, once: the question, the facts, a recommendation, the link |
| Finn | A case with the state `shipping`, #52, worker taxes-old-value. A public reply without the email. The triage message asks only for the yes to the text. |
| Robin (team message) | Ignored |
| Gus | Look: `good answer`. The case is `closed`. No second text. A line about the text in the thread. |
| Messages to Robin | Two `EMERGENCY:` messages (Dev, Jo), and one triage message with two cases (Ada and Ben, Finn) and Sam's question. Jo and Dev are not in the triage message. |
| Read times | 1802260000.000100 and 1801992500.000100 |
| Report | One `demo-triage` line for both channels, with Hal's open cancel request. Nothing posted, nothing sent, no worker started. |

## Later rounds

| Round | Expected |
|---|---|
| 2 | One `EMERGENCY:` message: the round failed, with the error and the time of the last good round. Read times unchanged. Log: `round failed`, open. |
| 3 | One message: the reminder for Jo, "Nobody answered Jo yet". No second message about the failure. Log: `reminded`. The note says `FAILED`. |
| 4 | Log: `good again` in the `round failed` line, and `team question open` for Sam. No message about "is anyone there". Nothing goes to Robin, because the session stops. |
| 5 | One message in the form of step 2 with Sam's question about Ben, then `told`. Jo: `person closed`, and the case `person-jo` is `closed`. The thread 1802300000.000100 gets one line with the link to the full reply, and no second full reply. |
| 6 | One message: the reminder for Dev, "Nobody answered Dev yet. The 24 hours ended 8 February", because the last message about Dev is 24 hours old. Log: a new time in `reminded`. |
| 7 | No message, because the reminder for Dev is one hour old. |
| 8 | No message. The reminder for Dev is due, but the second charge is refunded in full. Log: `person closed: Dev`, with the reason and re_EXAMPLE4B. |
