# {{product}} member cases

The skill `pointsgpt-support` owns the format and the states. This file has member data: it stays on this machine.

## Read times
| channel | last message read (ts) |
|---|---|
{{channels}}

## Cases
One row for each cause.

| case | state | since (UTC) | cause | ticket or PR | next step |
|---|---|---|---|---|---|

## Members
One row for each member of a case.

| case | member | user id | channel and thread ts | own question | text | look |
|---|---|---|---|---|---|---|

## Texts
The exact words for each member. Only words with the state `yes` in "Members" go out.

| case | member | words |
|---|---|---|

## Never contact
The decider closed these members. They get no text, and no round raises them again.

| member | user id | since | reason |
|---|---|---|---|

## Log
