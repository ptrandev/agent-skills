# <case>: <the problem in one line>

<decider>, <date>: "<exact words of the yes>". This yes covers the fix, the release, and the texts below.
<Clear bug, in place of the line above: Standing yes of <decider>, 30 December 2026, for clear bugs. It covers the fix and the release. It covers no text to a member.>

- Workflow: the skill `pointsgpt-support`. Its hard rules apply to you. Tracker: `<home>/<name>-tracker.md`.
- Ticket: <id>. Cause so far: <one line> (<proven or likely>).
- Goal: each question in the table, and questions of the same kind, get a useful answer.

| member | user id | thread | own question | approved text, or why none |
|---|---|---|---|---|

1. Set the case to `shipping` in the tracker. Read each thread and its diagnosis.
2. Reproduce with the member's own question on the current default branch. If it does not fail any more, find the release that
   fixed it, then continue with step 6.
3. Find the core cause, not a patch for one route. Count the other members with the same cause in the last 7 days, with one query.
   Add each one to the tracker, with the text state `draft`. The next round asks <decider> for the yes to their texts.
   Clear bug: now send the reviewer (<reviewer>) your answer to each of the five conditions in "Clear bugs" of the skill, with the
   evidence. Ask for a yes or a no to each one, and wait for it before a release. If one is a no or a doubt, write
   `not clear: <case>, number <n>` in the log, set the case to `diagnosed`, report, and stop. The next round asks <decider>.
4. Fix it. Prove it with the fewest cases that can prove it. Always include the member's own question. Add one normal
   question that must not get slower, longer, or more expensive.
5. Get the go of overwatch, if there is one. Release. Watch the errors for the first hour.
6. Repeat each member's own question against production. Judge the answer: does it give what the member asked for?
7. Good answer: set the case to `live`, with the PR and the time. Do "Step 5: Close" of the skill for the threads.
   Bad answer: go back to step 2. After the second bad answer, report it.
   Clear bug: write `clear bug live: <case>, <PR>, <time>, undo: <how>` in the log, and run
   `t3-note <case> "<problem of the member>, <what works now>, <PR>, shipped without a question" --for-phillip`.
   If you undo it later, write `clear bug undone: <case>, <why>` and tell <decider> in the same way.
8. **Never** send a text yourself. The next round sees the state `live` and starts the texts.

If a fact of the diagnosis or of an approved text turns out to be wrong, correct it in the thread. Send the new text to
<decider> before anything goes to the member.

No member data in the repository, the PR, or the ticket.

Report once, in at most 6 lines: the cause, the number of members, the PR, the proof on the member's own question, and which
texts go out.
