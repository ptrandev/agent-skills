# PointsGPT facts

This file owns the alert formats, the lookups, and the known causes of PointsGPT.

## Alert formats

| Channel | What a message has | How to find the member |
|---|---|---|
| `alerts` | Name, plan, phone, what they typed, and earlier questions | The id after `user`, or `person=` in the link "Open support conversation" |
| `feedback` | "New feedback from <name> (<plan>)" and the note. No user id. | The table `feedback`: match the note and the time, then take `user_id` and `thread_id` |

```sql
select id, user_id, thread_id, created_at, body from feedback
where created_at between '<message time minus 5 minutes>' and '<message time plus 5 minutes>'
```

A row without `user_id` comes from the public site, so there is no account to look up.
Bot replies in a feedback thread are status notes. They are no diagnosis.

## Scripts

Run them from the checkout. They fall back to the `.env` of `~/Git/pointsgpt`, then of `~/dev/pointsgpt`.

| Script | Does |
|---|---|
| `node $S/user.mjs <uuid> [--since YYYY-MM-DD]` | One member: account, billing in the database, every Stripe subscription and charge (also from a guest account that joined later), a timeline of turns, refusals, slow flags, searches and app events, and the full chat: every question, every answer, and every board row with stops, taxes, and seats |
| `node $S/q.mjs "<sql>"` | One read-only statement. Only the last statement's rows come back |
| `node $S/stripe.mjs "<path>"` | One Stripe GET, for example `subscriptions/sub_123` |

1. Run `user.mjs` with `--since` 7 days before the message.
2. Read every board row before you describe a board. A claim such as "the board showed only 1-stop fares" must hold for
   every row.
3. Do not shorten the dump with `head`, `cut`, or a subagent summary. A shortened answer or board leads to a wrong diagnosis.
4. If a call prints `Unexpected token '<'`, repeat it once.

**Stripe is the authority** for trial and subscription state. The database misses cancels made in the Stripe dashboard. Read
every deadline from Stripe `trial_end`, never from `entitlement.expires_at`, which runs a day late.

## What the team has to know about billing

Add this to the reply in a private channel when the member asks for a cancel. For a refund request, use only the row
"Two charges for one purchase".

| Billing state in Stripe | Line for the team |
|---|---|
| Trial live (`trialing`, not cancelled) | The subscription id and `trial_end` in ET. Under 24 hours: say "urgent" first |
| Trial or subscription cancelled | Who cancelled and when, and that they paid nothing |
| Paid and active | The subscription id and the renewal date |
| Two charges for one purchase | Both charge ids. This is a double charge: the decider hears it at once |
| No Stripe or App Store record | Nothing to cancel. The team asks for a receipt if they say they paid |

## Can this member get a text

```sql
select w.name, right(w.phone, 4) as phone_end, w.sms_consent_at, w.sms_consent_text, w.sms_opted_out_at, w.sms_error,
  w.home_origin, e.is_active,
  t.tz as app_tz, to_char(now() at time zone t.tz, 'Dy HH24:MI') as local_time,
  (select count(*) from feedback_support_sms s where s.user_id = w.user_id and s.created_at > now() - interval '7 days') as staff_texts_7d
from waitlist w left join entitlement e on e.user_id = w.user_id
left join lateral (select m.tz from mobile_install m where m.user_id = w.user_id and m.tz <> ''
  order by m.last_seen_at desc nulls last limit 1) t on true
where w.user_id = '<uuid>'
```

- No row, or an empty phone: the member has no phone number with us.
- Empty `sms_consent_at`: no consent. A value in `sms_opted_out_at`, or `sms_error` = `21610`: the member stopped texts.
- Time: compare `local_time` with `textHours`. If it is empty, take the zone of the home airport and the zone of the phone's area
  code, and read each with `select to_char(now() at time zone '<zone>', 'Dy HH24:MI')`. Send only in an hour that both allow.
- The page refuses the fourth staff text in 7 days.
- Text page of one member: `<textPage>?person=<uuid>`, then **Text**.

Run the queries below with `node $S/q.mjs "<sql>"`, one statement per call.

## Gaps in the `user.mjs` dump

| Gap | What to do |
|---|---|
| `DELETED: no auth.users row` | The chat is gone. Rebuild the questions from `ask_flag.question` and `search_event` (both survive). A live Stripe subscription on a deleted account is a billing bug: see the deleted-account row below |
| No `chat_thread` rows, account exists | A web guest, or the thread was merged. Check `first_flow_billing_identity` (`source_user_id` is the guest, `target_user_id` the member) |
| Payment in Slack but not in `payment_ledger` | Search Stripe by subscription metadata: `node $S/stripe.mjs "subscriptions/search?query=metadata['supabase_user_id']:'<uuid>'"`. Some customers carry no metadata, so a customer search misses them |
| App Store purchase | `entitlement.store = 'APP_STORE'`, `granted_by = 'revenuecat'`. `last_event = 'CANCELLATION'` means they cancelled. No `payment_ledger` row means Apple never charged |
| Turn with `searches = 0` and a REFUSED line | The agent refused its own search call. Read the reason: a misread origin or destination is a bug |

A thread turn has no timestamp. Match a turn to an `agent_turn` row by `user_id` and
`question_len = length(q)`.

Is a fare really missing? Check stored availability for the route and dates:

```sql
select origin, destination, program_code, airlines, is_direct, min(mileage_cost) pts,
       max(remaining_seats) seats, max(crawled_at)::date seen
from award_row
where cabin = 'J' and origin = 'HKG' and destination in ('LAX','SFO')
  and flight_date between '2027-04-05' and '2027-04-25'
  and crawled_at > now() - interval '5 days'
group by 1,2,3,4,5 order by pts limit 15
```

Cabin codes are `Y`, `W`, `J`, `F`.

## Known causes

| Cause | Signs in the dump | Resolution |
|---|---|---|
| Trip not available on points | Empty boards, or fares far above what they asked; `award_row` agrees | No bug. Say the fare does not exist in our data. |
| Answer ignored a constraint | Board cabin, origin, dates, or passengers differ from the question, and the answer does not say so | Bug. Quote the question and the board. Ticket if none exists |
| Refused search | REFUSED line, then "this search failed" or a needless confirm question | Bug (POI-947 fixed the empty-origin case on 13 Oct 2026). A new reason needs a ticket |
| Slow turns | `flag slow` over 30 s, or a turn the member stopped | Speed. Report the seconds |
| Stored paywall or blurred board after paying | Upgrade tapped, then a complaint within minutes | POI-780 fixed it on 3 Oct 2026. Confirm Pro in Stripe and say the board predates the payment |
| Trial cancel to avoid the charge | Cancel request minutes after the trial started, with good results | No bug. For the team: `trial_end` |
| Asked how to cancel | "How do I cancel" with no complaint. The chat answers that a person will be in touch | No bug. For the team: the member can cancel in Settings, Manage subscription |
| Deleted account, live subscription | `DELETED` and a `trialing`, `active`, or `past_due` subscription | POI-976: the account function cancels only `status=active` subscriptions found by customer metadata. For the team: the subscription id, and each charge after the deletion |
| Bot advised against paying | The answer comments on whether Pro is worth it | Fixed 13 Oct 2026 by a prompt rule and an answer check. A new case needs a ticket |
| Marketing texts after a cancel request | `sms_campaign_recipient` rows after the request | POI-948 |

## Texts after a cancel request

```sql
select c.slug, r.delivered, c.sent_at
from sms_campaign_recipient r join sms_campaign c on c.id = r.campaign_id
where r.user_id = '<uuid>' order by c.sent_at
```
