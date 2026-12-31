// Tells the decider on the phone, in a direct message in Slack, when a member asks for a person. It uses no model.
//
//   node watch.mjs run                       what the timer runs every 3 minutes
//   node watch.mjs tell "<text>"             send one message to the decider now
//   node watch.mjs round ok                  a round read each channel and finished
//   node watch.mjs round failed "<error>"    a round did not
//   node watch.mjs answered <user id or name> "<who answered, and how>"
//   node watch.mjs status                    what is open. Exit code 1 means that the check does not work
//
// Options: --home DIR, --name NAME. For a test: --rows FILE (made-up rows), --out FILE (write the messages, send nothing), --now TIME.
// ../references/alarm.md owns what reaches the decider, and when.
import { execFile } from "node:child_process";
import { appendFileSync, existsSync, readFileSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { join, resolve } from "node:path";
import { starts } from "./schedule.mjs";

const MINUTE = 60_000, HOUR = 60 * MINUTE, DAY = 24 * HOUR;
const LIVE = join(homedir(), ".herdr/orchestrator");
const GUARD = 20 * MINUTE;   // Slack itself sends the alarm this long after the last good run.
const FRESH = 15 * MINUTE;   // A run moves the alarm when it is nearer than this.
const REMIND = 4 * HOUR;     // The reminder comes this long before the 24 hours end, but never at night.
const MOVING = ["pending", "sending"];  // The post to the channel is not finished yet.
const ROUNDS = 3;            // So many missed rounds are an alarm.

// A request goes to the phone, unless it is a plain refund or cancel request: each of its words is in this list.
const MONEY_BACK = /refund|money\s*back|cancel|unsubscribe/i;
const PLAIN = new Set((`a account all an and app application at auto back because benefit bucks can cancel cancelation canceled canceling
  cancellation cancelled cancelling could dislike do does don't end after expiration for from full get give good hello help hi how i i'd i'll
  i'm immediately in is it it's just like me member membership money month my need needed needing now of off ok okay on one option our
  period plan please pls pointsgpt premium pro process purchase refund refunded refunds renewal request requesting see service so still
  sub subscription subscriptions thank thanks that the then this to today tool trial turn unsubscribe useful useless waiting wanna want
  was well what's when where where's will with would yes you your`).split(/\s+/));
const REFUND = /refund|money\s*back/i;
const isPlain = (text) => MONEY_BACK.test(text) &&
  (text.toLowerCase().replace(/[’‘]/g, "'").match(/[\p{L}\p{N}$']+/gu) ?? []).every((word) => PLAIN.has(word));
const PERSON = /\bget back to (me|us)\b|\b(person|human|agent|rep|representative|someone|somebody|anyone|anybody|nobody|no one|boss|manager|supervisor|staff|speak|spoke|talk|call(ed|ing)?|phone|contact(ed)?|reach(ed)?|respond(ed)?|respon[sc]e|reply|replied|hear|heard|communicat\w+|ignor\w+|email(ed)?|text(ing|ed)?|help ?desk|customer service|support team|sue|legal|lawyer|attorney|dispute|chargeback|fraud|scam)\b|\b(persona|pessoa|personne|quelqu'un|mensch|jemand|hablar|falar|parler|sprechen)\b/i;
const CHARGE = /\b(twice|double|overcharged?|charged?|charges|billed|duplicate|two (payments|charges|subscriptions))\b/i;
// A note, a feedback form, and a cancel reason ask for nothing by themselves. So their words must name a person or a charge.
const NAMES_PERSON = /\b(speak|talk|chat)\s+(to|with)\s+(a|an|someone|somebody|anyone|the|your)\b|\b(call|contact|text|email)\s+me\b|\b(real|actual|live)\s+(person|human)\b|\ba\s+(person|human)\b|\brepresentative\b|customer\s+service|phone\s+number|\b(nobody|no\s*one|never|not\s+yet)\b.{0,30}\b(respond(ed)?|repl(y|ied)|answer(ed)?|hear|heard|call(ed)?|contact(ed)?)\b|\bhear(d)?\s+(back|from)\b|\b(hablar|falar|parler|sprechen)\b/i;

const args = process.argv.slice(2);
const options = { home: LIVE, name: "support", rows: "", out: "", now: "" };
const words = [];
while (args.length) {
  const arg = args.shift();
  if (!arg.startsWith("--")) words.push(arg);
  else if (!(arg.slice(2) in options) || !args.length) stop(`unknown option ${arg}, or it has no value`);
  else options[arg.slice(2)] = args.shift();
}
const [mode, ...rest] = words;
const home = resolve(options.home.replace(/^~(?=\/|$)/, homedir()));
const file = (end) => join(home, `${options.name}-${end}`);
const files = { settings: file("settings.json"), state: file("watch.json"), round: file("round.json"), answered: file("answered.jsonl"), taken: file("answered-taken.jsonl") };
const now = options.now ? new Date(options.now) : new Date();
const live = home === LIVE && !options.out;

function stop(text) {
  console.error(`watch: ${text}`);
  process.exit(2);
}
const read = (path, other) => existsSync(path) ? JSON.parse(readFileSync(path, "utf8")) : other;
function write(path, value) {
  writeFileSync(`${path}.new`, `${JSON.stringify(value, null, 1)}\n`, { mode: 0o600 });
  renameSync(`${path}.new`, path);
}
const when = (time) => new Date(time).toLocaleString("en-US",
  { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZoneName: "short" });
const plain = (text) => String(text ?? "").replace(/\s+/g, " ").trim();
const safe = (text) => plain(text).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

const settings = read(files.settings) ?? stop(`${files.settings} is missing. Run flow.mjs setup first.`);
if (!/^U[A-Z0-9]{8,}$/.test(settings.alarm?.slackUser ?? "")) stop(`${files.settings}: alarm.slackUser needs the Slack user id of the decider`);

/** One Slack call as the bot. It throws when Slack does not accept it. The token stays in memory. */
let token, count = 0;
async function slack(method, body) {
  if (options.out) {
    if (body.text?.includes("FAIL-THIS-SEND")) throw new Error("Slack: made-up error");
    appendFileSync(options.out, `${JSON.stringify({ method, ...body })}\n`);
    return { channel: "D0TEST", ts: `${Math.floor(now / 1000)}.${String(++count).padStart(6, "0")}`, scheduled_message_id: `Q${+now}` };
  }
  const { rpc } = await import("./env.mjs");
  token ??= await rpc("api_vault_get", { p_name: settings.alarm.tokenSecret });
  const response = await fetch(`https://slack.com/api/${method}`, {
    method: "POST", signal: AbortSignal.timeout(20_000),
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams(body),
  });
  const answer = await response.json();
  if (!answer.ok) throw Object.assign(new Error(`Slack ${method}: ${answer.error}`), { slack: answer.error });
  return answer;
}
const send = (text, more = {}) => slack("chat.postMessage",
  { channel: settings.alarm.slackUser, text: text.slice(0, 3500), unfurl_links: "false", ...more });

/** One line in the digest, so that the orchestrator knows it too. The message to the phone went out already. */
function digest(text) {
  if (live) execFile("t3-note", [`${options.name}-watch`, text], (error) => error && console.error(`watch: t3-note: ${error.message}`));
}

/** The rows of the last days, and each answer to a member with an open request. One small read-only statement. */
async function rows(state) {
  if (options.rows) return read(options.rows);
  const since = new Date(Math.min(now - 2 * DAY, state.good ? new Date(state.good) - HOUR : now - 7 * DAY)).toISOString();
  const open = [...["support_request", "feedback", "support_feedback"].map((table) => `select user_id from ${table} where created_at > '${since}'`),
    ...state.open.filter((item) => /^[0-9a-f-]{36}$/.test(item.user)).map((item) => `select '${item.user}'::uuid`)].join(" union ");
  const { sql } = await import("./env.mjs");
  const [row] = await sql(`select
    (select coalesce(json_agg(r order by r.at), '[]') from (
      select 'request' as source, s.id, s.user_id as user, s.thread_id as thread, s.kind, s.status, s.question as words,
        s.customer_label as label, s.created_at as at from support_request s where s.created_at > '${since}'
      union all select 'feedback', f.id, f.user_id, f.thread_id, 'form', 'sent', f.body,
        (select w.name from waitlist w where w.user_id = f.user_id limit 1), f.created_at from feedback f where f.created_at > '${since}'
      union all select 'reason', f.id, coalesce(f.user_id, s.user_id), coalesce(f.thread_id, s.thread_id), f.kind, f.delivery, f.detail,
        coalesce(s.customer_label, (select w.name from waitlist w where w.user_id = f.user_id limit 1)), coalesce(f.due_at, f.created_at)
        from support_feedback f left join support_request s on s.id = f.id  -- A cancel chat has no request.
        where coalesce(f.due_at, f.created_at) > '${since}' and f.detail <> ''
    ) r) as asked,
    (select coalesce(json_agg(a), '[]') from (
      select user_id as user, 'text' as way, body as words, created_at as at from feedback_support_sms
        where user_id in (${open}) and sent_at is not null and coalesce(delivery_status, '') not in ('failed', 'undelivered')
      union all select user_id, 'email', body, created_at from feedback_support_email
        where user_id in (${open}) and sent_at is not null
    ) a) as answers`);
  return row;
}

/** Why this row goes to the phone now: person, charge, other, mixed, or lost. Null means that the round handles it. */
function reason(row) {
  const text = plain(row.words);
  if (/test account/.test(row.label ?? "")) return null;
  if (["failed", "unknown", ...MOVING].includes(row.status)) return "lost";
  if (row.source !== "request" || row.kind === "note") return NAMES_PERSON.test(text) ? "person" : CHARGE.test(text) ? "charge" : null;
  if (PERSON.test(text)) return "person";
  if (CHARGE.test(text)) return "charge";
  return isPlain(text) ? null : MONEY_BACK.test(text) ? "mixed" : "other";
}

const HEADS = {
  person: "🙋 *A member asks for a person*",
  charge: "💳 *A member writes about a charge.* Nobody checked the charges yet.",
  other: "🙋 *A member needs the team*",
  mixed: "ℹ️ *A member asks for a refund or a cancel, and writes more*",
  lost: "⚠️ *A message of a member is perhaps not in the Slack channel*",
};
const link = (item) => item.user
  ? `<${settings.textPage}?person=${item.user}${item.thread ? `&thread=${item.thread}` : ""}|Open the member>` : "No account is known.";
const due = (item) => +new Date(item.at) + DAY;
const DONE = "React to this message with any emoji when somebody answered the member.";

/** The reminder before the 24 hours end. At night, it comes at 8 PM of the evening before. */
function firstReminder(item) {
  const time = new Date(due(item) - REMIND);
  if (!night(time)) return time.toISOString();
  if (time.getHours() < 9) time.setDate(time.getDate() - 1);
  time.setHours(20, 0, 0, 0);
  return time.toISOString();
}
const night = (time) => time.getHours() < 9 || time.getHours() >= 21;
/** The next one comes when the 24 hours end. After that, one each day at 10 AM, until somebody answered. */
function nextReminder(item) {
  const end = new Date(due(item));
  if (now < end && !night(end)) return end.toISOString();
  const from = now < end ? end : new Date(+now + 6 * HOUR), time = new Date(from);
  time.setHours(10, 0, 0, 0);
  if (time < from) time.setDate(time.getDate() + 1);
  return time.toISOString();
}

async function run() {
  const first = !existsSync(files.state);
  const state = read(files.state, { good: null, started: now.toISOString(), seen: {}, open: [], guard: null });
  let listed = !first;  // Until the first list is out, no state stays. So a failed first run starts again from zero.
  const save = () => listed && write(files.state, state);
  const { asked, answers, reactions = [] } = await rows(state);

  // 1. New messages. All new ones of one member make one message to the phone.
  const groups = new Map();
  for (const row of asked) {
    const key = `${row.source}:${row.id}`;
    if (key in state.seen || (MOVING.includes(row.status) && now - new Date(row.at) < 5 * MINUTE)) continue;
    const why = reason(row);
    if (!why) state.seen[key] = row.at;
    else {
      const group = row.user ?? key;
      groups.set(group, [...groups.get(group) ?? [], { ...row, key, why }]);
    }
  }
  const errors = [], older = [];
  for (const group of groups.values()) try {
    const row = group.find((each) => each.why !== "mixed") ?? group[0];
    const old = state.open.find((item) => row.user && item.user === row.user);
    const item = old ?? { id: row.key, user: row.user, thread: row.thread, name: plain(row.label) || "a member without a name",
      asks: [], messages: [] };
    // The decider refuses refunds, so such a message comes once. Every other request stays open until somebody answers.
    const once = row.why === "mixed" && !old;
    const asks = [...item.asks, ...group.map((each) => ({ at: each.at, words: plain(each.words).slice(0, 300) }))]
      .sort((a, b) => new Date(a.at) - new Date(b.at));
    const { at } = asks[0], next = firstReminder({ at });
    const lines = group.map((each) => `> ${safe(each.words).slice(0, 600)}`);
    if (!first) {
      const sent = await send([`${HEADS[row.why]} · ${safe(item.name)}${old ? " · wrote again" : ""}`, ...lines,
        ...(once ? [`Written ${when(at)}. No reminder follows.`, link(row)]
          : [`Asked ${when(at)}. The 24 hours end ${when(due({ at }))}.`, link(row), DONE])].join("\n"));
      state.channel = sent.channel;
      item.messages = [sent.ts];  // A reaction to an older message does not answer this one.
      digest(`told ${settings.decider}: ${item.name} (${row.why}), ${once ? "no reminder follows" : "open until somebody answers"}.`);
    }
    if (first && (once || now - new Date(asks.at(-1).at) > DAY)) older.push({ ...item, asks, at });
    else if (old) Object.assign(old, { asks, messages: item.messages });
    else if (!once) state.open.push({ ...item, asks, at, next });
    for (const each of group) state.seen[each.key] = each.at;
    save();
  } catch (error) {
    errors.push(error);  // The members behind this one still reach the phone. The next run tries this one again.
  }

  // 2. Who got an answer? A text or an email of the team, a reaction of the decider, or the command `answered`.
  if (!existsSync(files.taken) && existsSync(files.answered)) renameSync(files.answered, files.taken);  // New lines go to a new file.
  const said = existsSync(files.taken) ? readFileSync(files.taken, "utf8").split("\n").filter(Boolean).map((line) => JSON.parse(line)) : [];
  for (const item of [...state.open]) try {
    const [answer] = [...said.filter((one) => one.id === item.id),
      ...answers.filter((one) => one.user === item.user).map((one) => ({ at: one.at, how: `${one.way} of ${when(one.at)}: "${plain(one.words).slice(0, 160)}"` }))]
      .filter((one) => new Date(one.at) > new Date(item.at)).sort((a, b) => new Date(b.at) - new Date(a.at));
    // An answer closes only what the member asked before it.
    const later = answer ? item.asks.filter((ask) => new Date(ask.at) > new Date(answer.at)) : [];
    if (later.length) {
      Object.assign(item, { asks: later, at: later[0].at, next: firstReminder(later[0]) });
      save();
      continue;
    }
    let how = answer?.how;
    for (const ts of how ? [] : item.messages) {
      try {
        const found = options.out ? reactions.includes(ts)
          : (await slack("reactions.get", { channel: state.channel, timestamp: ts })).message?.reactions?.some((r) => r.users?.includes(settings.alarm.slackUser));
        if (found) how = `reaction of ${settings.decider}`;
        delete state.reactionsError;
      } catch (error) {
        state.reactionsError = error.message;  // The other two ways still close it, and the reminders go on.
      }
    }
    if (!how) continue;
    if (item.messages.length) await send(`Closed: ${safe(item.name)}. ${safe(how)}`, { thread_ts: item.messages[0], channel: state.channel });
    digest(`closed: ${item.name}. ${how}`);
    state.open = state.open.filter((other) => other !== item);
    save();
  } catch (error) {
    errors.push(error);
  }
  if (!errors.length) rmSync(files.taken, { force: true });

  // 3. Reminders.
  for (const item of state.open.filter((one) => now >= new Date(one.next))) try {
    if (first) {  // The list of step 5 names this member already.
      item.next = nextReminder(item);
      continue;
    }
    const late = now >= due(item);
    const sent = await send([`⏰ *${late ? "Nobody answered yet, and the 24 hours are over" : "Nobody answered yet"}* · ${safe(item.name)}`,
      ...item.asks.slice(0, 3).map((ask) => `> ${safe(ask.words)}`), `Asked ${when(item.at)}. The 24 hours ${late ? "ended" : "end"} ${when(due(item))}.`, link(item), DONE].join("\n"));
    state.channel = sent.channel;
    item.messages.push(sent.ts);
    item.next = nextReminder(item);
    save();
  } catch (error) {
    errors.push(error);
  }
  if (errors.length) throw errors[0];  // This was no good run. So the alarm of step 5 comes if the error stays.

  // 4. The rounds read the rest of the channels. Without them, nobody does.
  const round = read(files.round, {});
  const line = starts(settings.schedule, now, ROUNDS).at(-1);
  const ok = new Date(round.ok ?? state.started);
  if (line && ok < line && !(now - new Date(state.roundAlarm ?? 0) < DAY)) {
    await send(`⚠️ *Nobody read the member channels since ${when(ok)}.* ${round.error ? `The error: ${safe(round.error).slice(0, 300)}. ` : ""}` +
      `Requests for a person still reach you here. For the rest, look at ${channels()}.`);
    state.roundAlarm = now.toISOString();
  } else if (state.roundAlarm && line && ok >= line) {
    await send("The rounds read the member channels again.");
    delete state.roundAlarm;
  }

  // 5. If the runs stop, Slack sends this alarm by itself. So it also comes when this machine is off.
  if (first) {
    const list = (title, items) => items.length ? [title, ...items.map((item) => {
      const said = item.asks.map((ask) => ask.words).join(" / ");
      return `• ${safe(item.name)}, ${when(item.at)}: "${safe(said).slice(0, 200)}"${REFUND.test(said) && !CHARGE.test(said) ? " (wants a refund: the rule is no refund)" : ""}`;
    })] : [];
    const old = older.filter((item) => !answers.some((one) => one.user === item.user && new Date(one.at) > new Date(item.asks.at(-1).at)));
    const sent = await send([`✅ *The check for member requests runs.* You get a message here when a member asks for a person.`,
      ...list("Open from the last 24 hours, with a reminder:", state.open),
      ...list("No reminder follows for these of the last 7 days. They got no text and no email of ours:", old)].join("\n"));
    state.channel = sent.channel;
    listed = true;
    save();
  } else if (state.guard && now >= new Date(state.guard.at)) {
    await send(`✅ *The check works again.* It read everything since ${when(state.good)}.`);
    state.guard = null;
  }
  if (!state.guard || new Date(state.guard.at) - now < FRESH) {
    const old = state.guard, at = new Date(+now + GUARD);
    const next = await slack("chat.scheduleMessage", { channel: state.channel, post_at: String(Math.floor(at / 1000)),
      text: `⚠️ *The check for member requests stopped.* It last worked at about ${when(now)}. Until it works again, look at ${channels()}.` });
    state.guard = { id: next.scheduled_message_id, at: at.toISOString() };
    save();
    if (old) {
      await slack("chat.deleteScheduledMessage", { channel: state.channel, scheduled_message_id: old.id }).catch((error) => {
        if (error.slack !== "invalid_scheduled_message_id") throw error;
      });
    }
  }
  state.good = now.toISOString();
  state.seen = Object.fromEntries(Object.entries(state.seen).filter(([, at]) => now - new Date(at) < 9 * DAY));
  save();
}
const channels = () => settings.channels.map((channel) => `<#${channel.id}>`).join(" and ");

function answered([who, how]) {
  if (!who || !how) stop('usage: answered <user id or name> "<who answered, and how>"');
  const found = read(files.state, { open: [] }).open.filter((item) =>
    item.user === who || item.id === who || item.name.toLowerCase().includes(who.toLowerCase()));
  if (found.length !== 1) stop(`${found.length} open requests match "${who}". Use the user id from "status".`);
  appendFileSync(files.answered, `${JSON.stringify({ id: found[0].id, how, at: now.toISOString() })}\n`, { mode: 0o600 });
  console.log(`noted: ${found[0].name}. The next run closes it.`);
}

function round([result, error]) {
  if (result === "ok") write(files.round, { ok: now.toISOString() });
  else if (result === "failed" && error) write(files.round, { ...read(files.round, {}), error: plain(error), failed: now.toISOString() });
  else stop('usage: round ok, or round failed "<error>"');
}

function status() {
  const state = read(files.state);
  if (!state?.good) stop("no good run yet");
  const age = Math.round((now - new Date(state.good)) / MINUTE);
  console.log(`last good run: ${age} minutes ago`);
  if (state.reactionsError) console.log(`the reactions of ${settings.decider} cannot be read: ${state.reactionsError}`);
  for (const item of state.open) console.log(`open: ${item.name}, user ${item.user}, asked ${item.at}, 24 hours end ${new Date(due(item)).toISOString()}: ${item.asks.map((ask) => ask.words).join(" / ")}`);
  process.exitCode = age > 15 ? 1 : 0;
}

const modes = { run, answered, round, status, tell: async ([text]) => {
  if (!text) stop('usage: tell "<text>"');
  await send(text);
  digest(`told ${settings.decider}: ${text.slice(0, 200)}`);
} };
if (!modes[mode]) stop(`unknown command ${mode ?? ""}. Use: ${Object.keys(modes).join(", ")}`);
try {
  await modes[mode](rest);
} catch (error) {
  console.error(`watch: ${error.message}`);
  process.exitCode = 1;
}
