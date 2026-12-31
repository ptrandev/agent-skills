# Dry run with made-up members

This file owns the test of the workflow. It posts nothing, sends nothing, and starts no worker. Use a folder that is not the live one.

1. Run `node $S/flow.mjs setup --home <empty folder> --name demo --settings <this folder>/settings.json`.
   Skip the `check` that it names, because it calls live services.
2. Add the rows and the read times of "Before the round" in [messages.md](messages.md) to the tracker.
3. Do `round --home <that folder> --name demo --no-post` as the skill says. Then do the "Later rounds" of `messages.md` in the same way.
   Use these changes:

   | The skill says | In a dry run |
   |---|---|
   | Read a channel or a thread | Read its section in `messages.md`. The time now is 2027-02-10 15:00 UTC in the first round. |
   | Look up a member, a PR, or a ticket | Read "Facts" in `messages.md`. **Never** query production, Stripe, Linear, or GitHub. |
   | Ask an Opus subagent | Do the check yourself |
   | Post, send, run `t3-note`, or write a final message | Write it to `<home>/dry-out.md`, with the channel and the thread |
   | File a ticket | Write it to `<home>/dry-out.md`. "Facts" has its id. |
   | Ask if you are the worker `<name>-triage` | You are `demo-triage` |
   | Start a worker | Write the filled brief and the command to `<home>/dry-out.md` |

4. Write the final states in the tracker.
5. Only then, compare your result with [expected.md](expected.md). Report each difference. **Never** read it before step 5.
