// Usage: node flow.mjs setup|check [--home DIR] [--name NAME] [--settings FILE]
//   setup  puts the settings, the tracker, the routine brief, the timer row, and the timer of watch.mjs in place. A second run
//          changes nothing.
//          --settings is the start of the settings when the folder has none.
//   check  says what is missing. It changes nothing. Exit code 1 means that something is missing.
// ../references/setup.md owns the settings and the steps that only a person can do.
import { execFileSync, spawn } from "node:child_process";
import { copyFileSync, existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { valid } from "./schedule.mjs";

const SKILL = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const LIVE = join(homedir(), ".herdr/orchestrator");
const HEAD = "| name | when | repeat | to | prompt |";
const LOGINS = { team: ".claude-team", ultra: ".claude-work" };
const MARK = "`flow.mjs setup` writes this file";
const TEXTS = ["product", "decider", "reviewer", "schedule", "worker", "repo", "linearTeam", "facts", "textPage", "textHours"];

const [mode, ...rest] = process.argv.slice(2);
const options = { home: LIVE, name: "support", settings: join(SKILL, "templates/settings.json") };
for (let i = 0; i < rest.length; i += 2) {
  const key = rest[i].replace(/^--/, "");
  if (!(key in options) || !rest[i + 1]) stop(`unknown option ${rest[i]}, or it has no value`);
  options[key] = rest[i + 1];
}
if (!["setup", "check"].includes(mode)) stop("usage: node flow.mjs setup|check [--home DIR] [--name NAME] [--settings FILE]");
if (!/^[a-z0-9-]{1,25}$/.test(options.name)) stop("--name takes 1 to 25 characters of a-z, 0-9, and -");

const { name } = options;
const home = resolve(full(options.home));
const timer = `${name}-triage`;
const files = {
  settings: join(home, `${name}-settings.json`),
  tracker: join(home, `${name}-tracker.md`),
  brief: join(home, `briefs/${timer}.md`),
  timers: join(home, "timers.md"),
};
const live = home === LIVE;
const unit = `${name}-watch`;
const units = join(homedir(), ".config/systemd/user");

function stop(text) {
  console.error(`flow: ${text}`);
  process.exit(2);
}
function full(path) {
  return path.replace(/^~(?=\/|$)/, homedir());
}
function short(path) {
  return path === homedir() || path.startsWith(`${homedir()}/`) ? `~${path.slice(homedir().length)}` : path;
}
function template(file, values) {
  const text = readFileSync(join(SKILL, "templates", file), "utf8");
  return text.replace(/\{\{(\w+)\}\}/g, (_, key) => values[key]);
}

function read(file) {
  let settings;
  try {
    settings = JSON.parse(readFileSync(file, "utf8"));
  } catch (error) {
    stop(`${file}: ${error.message}`);
  }
  const bad = TEXTS.filter((key) => typeof settings[key] !== "string" || !settings[key].trim() || /[|\n]/.test(settings[key]));
  const good = (c) => /^[CG][A-Z0-9]{8,}$/.test(c?.id) && c.name && ["alerts", "feedback"].includes(c.kind) && typeof c.private === "boolean";
  if (!settings.channels?.length || !settings.channels.every(good)) bad.push("channels");
  if (!settings.logins?.length || !settings.logins.every((login) => LOGINS[login])) bad.push("logins");
  if (!valid(settings.schedule)) bad.push("schedule");
  if (typeof settings.alarm?.slackUser !== "string" || !/^\w+$/.test(settings.alarm.tokenSecret ?? "")) bad.push("alarm");
  if (bad.length) stop(`${file}: wrong or missing: ${[...new Set(bad)].join(", ")}`);
  return settings;
}

const row = (settings) =>
  `| ${timer} | ${settings.schedule} | yes | ${settings.worker} | ${settings.product} triage: do ${short(files.brief)} now. |`;
const brief = () => template("routine-brief.md", { name, home: short(home) });
const service = (settings) => `[Unit]
Description=Tell ${settings.decider} on the phone when a member of ${settings.product} asks for a person

[Service]
Type=oneshot
TimeoutStartSec=2min
WorkingDirectory=${full(settings.repo)}
ExecStart=/bin/bash -lic 'exec node "${join(SKILL, "scripts/watch.mjs")}" run --name ${name}'
`;
const clock = `[Unit]
Description=Look for a request for a person every 3 minutes

[Timer]
OnCalendar=*-*-* *:0/3
AccuracySec=10s

[Install]
WantedBy=timers.target
`;
const rowNow = (text) => text.split("\n").find((line) => line.startsWith(`| ${timer} |`));

function put(file, text) {
  const old = existsSync(file) ? readFileSync(file, "utf8") : null;
  if (old === text) return console.log(`same     ${file}`);
  mkdirSync(dirname(file), { recursive: true });
  writeFileSync(`${file}.new`, text);
  renameSync(`${file}.new`, file);
  console.log(`${old === null ? "created" : "changed"}  ${file}`);
}

function setup() {
  const settings = read(existsSync(files.settings) ? files.settings : full(options.settings));
  // The two files that a person or a round changes: write them once, never again.
  if (existsSync(files.settings)) console.log(`kept     ${files.settings}`);
  else put(files.settings, `${JSON.stringify(settings, null, 2)}\n`);
  if (existsSync(files.tracker)) console.log(`kept     ${files.tracker}`);
  else {
    const channels = settings.channels.map((c) => `| ${c.name} (${c.id}) | none |`).join("\n");
    put(files.tracker, template("tracker.md", { product: settings.product, channels }));
  }

  if (existsSync(files.brief) && !readFileSync(files.brief, "utf8").includes(MARK)) {
    copyFileSync(files.brief, `${files.brief}.before-setup`);
    console.log(`saved    ${files.brief}.before-setup`);
  }
  put(files.brief, brief());

  const text = existsSync(files.timers) ? readFileSync(files.timers, "utf8") : `# Timers\n\n${HEAD}\n|---|---|---|---|---|\n`;
  const lines = text.split("\n");
  const head = lines.indexOf(HEAD);
  if (head < 0) stop(`${files.timers} has no line "${HEAD}"`);
  const at = lines.findIndex((line) => line.startsWith(`| ${timer} |`));
  if (at >= 0) lines[at] = row(settings);
  else {
    let end = head;
    while (lines[end + 1]?.startsWith("|")) end++;
    lines.splice(end + 1, 0, row(settings));
  }
  put(files.timers, lines.join("\n"));

  if (live && settings.alarm.slackUser) {
    put(join(units, `${unit}.service`), service(settings));
    put(join(units, `${unit}.timer`), clock);
    for (const args of [["daemon-reload"], ["enable", "--now", `${unit}.timer`]]) execFileSync("systemctl", ["--user", ...args], { stdio: "inherit" });
  } else console.log(`no phone messages: ${live ? `alarm.slackUser in ${files.settings} is empty` : `only ${short(LIVE)} has a timer for them`}`);
  console.log(`\nNow run: node ${short(join(SKILL, "scripts/flow.mjs"))} check --home ${short(home)} --name ${name}`);
}

/** Run a command. It never throws: the result has the exit code and the text. */
function run(command, args, { cwd, env, seconds = 60 } = {}) {
  return new Promise((done) => {
    let out = "";
    const child = spawn(command, args, { cwd, env: { ...process.env, ...env }, stdio: ["ignore", "pipe", "pipe"], timeout: seconds * 1000 });
    child.stdout.on("data", (data) => (out += data));
    child.stderr.on("data", (data) => (out += data));
    child.on("error", (error) => done({ code: 127, out: error.message }));
    child.on("close", (code) => done({ code: code ?? 124, out: out.trim() }));
  });
}
const last = (text) => {
  const lines = text.split("\n").filter((line) => line.trim());
  return (lines.find((line) => /^\w*Error: /.test(line)) ?? lines.at(-1) ?? "no output").slice(0, 160);
};

async function slack(login, channels) {
  const tool = "mcp__claude_ai_Slack__slack_read_channel";
  const ids = channels.map((c) => c.id);
  const prompt = `Call ${tool} (load it with ToolSearch if necessary) with limit 1 for each of these channel ids: ${ids.join(", ")}. ` +
    "Answer with one line for each id, only '<id> OK' or '<id> FAIL <error>'. Never write the text of a message.";
  const { out } = await run("claude", ["-p", prompt, "--model", "haiku", "--allowedTools", `ToolSearch,${tool}`],
    { env: { CLAUDE_CONFIG_DIR: join(homedir(), LOGINS[login]) }, seconds: 120 });
  return channels.map((c) => {
    const line = out.split("\n").find((l) => l.includes(c.id));
    return [`Slack ${c.name} with login ${login}`, /\bOK\b/.test(line ?? ""), line ?? last(out)];
  });
}

async function check() {
  if (!existsSync(files.settings)) stop(`${files.settings} is missing. Run setup first.`);
  const settings = read(files.settings);
  const repo = full(settings.repo);
  const text = existsSync(files.timers) ? readFileSync(files.timers, "utf8") : "";
  const tracker = existsSync(files.tracker) ? readFileSync(files.tracker, "utf8") : "";
  // Without the checkout, these commands would use another folder and say ok.
  const inRepo = (command, args) => existsSync(join(repo, ".env")) ? run(command, args, { cwd: repo })
    : { code: 1, out: "needs the checkout first" };
  const node = async (script, arg) => inRepo("node", [join(SKILL, "scripts", script), arg]);

  const checks = [
    ["routine brief", existsSync(files.brief) && readFileSync(files.brief, "utf8") === brief(), "run setup"],
    ["tracker", existsSync(files.tracker), "run setup"],
    ["tracker has the format of the skill", /^## Read times$/m.test(tracker) && settings.channels.every((c) => tracker.includes(`(${c.id}) |`)),
      "it needs the sections of templates/tracker.md, and a row in \"Read times\" for each channel"],
    ["timer row equals the settings", rowNow(text) === row(settings), "run setup"],
    ["product facts", existsSync(resolve(SKILL, full(settings.facts))), settings.facts],
    [`checkout ${settings.repo} with .env`, existsSync(join(repo, ".env")), "clone it, and put its .env in place"],
    ...(await Promise.all([
      node("q.mjs", "select 1 as ok").then(({ code, out }) => [["database, read only", code === 0, last(out)]]),
      node("stripe.mjs", "balance").then(({ code, out }) => [["Stripe, read only", code === 0 && !/"error"/.test(out), last(out)]]),
      node("linear.mjs", settings.linearTeam).then(({ code, out }) => [["Linear", code === 0, last(out)]]),
      Promise.resolve(inRepo("gh", ["repo", "view", "--json", "viewerPermission", "-q", ".viewerPermission"]))
        .then(({ code, out }) => [["GitHub, can push", code === 0 && /WRITE|MAINTAIN|ADMIN/.test(out), last(out)]]),
      fetch(settings.textPage, { redirect: "manual", signal: AbortSignal.timeout(20000) })
        .then((r) => [["text page answers", r.status < 404, `HTTP ${r.status}`]], (e) => [["text page answers", false, e.message]]),
      ...settings.logins.map((login) => slack(login, settings.channels)),
      live
        ? run("t3-timers", ["--check"]).then(({ code, out }) => [["timer is active in T3 Code", code === 0 && !out.includes(timer), last(out)]])
        : [["timer is active in T3 Code", null, `only ${short(LIVE)} has live timers`]],
      live
        ? run("node", [join(SKILL, "scripts/watch.mjs"), "status", "--name", name]).then(({ code, out }) => [["messages to the phone of the decider", code === 0, last(out)]])
        : [["messages to the phone of the decider", null, `only ${short(LIVE)} sends them`]],
      run("python3", ["-c", "import sys; sys.path.insert(0, sys.argv[1]); from threads import active; print('\\n'.join(t['title'] for t in active()))",
        join(homedir(), ".t3/setup")]).then(({ code, out }) =>
        [[`standing worker ${settings.worker}`, code === 0 && out.split("\n").includes(settings.worker),
          code === 0 ? "no such thread. Until it exists, `routines` does the rounds" : last(out)]]),
    ])).flat(),
  ];
  for (const [what, ok, hint] of checks) console.log(ok ? `ok       ${what}` : `${ok === null ? "skipped" : "MISSING"}  ${what}: ${hint}`);
  console.log(`by hand  sign in to ${settings.textPage} in the browser that sends the texts. A script cannot see that sign-in.`);
  process.exitCode = checks.some(([, ok]) => ok === false) ? 1 : 0;
}

await (mode === "setup" ? setup() : check());
