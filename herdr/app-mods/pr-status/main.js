// PR status: GitHub PR and CI state for each space's current branch.
// One `gh pr view` per place (machine + folder), at most once per POLL_MS, only while the window is active.
import { View, div } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import { spaces, panes, exec, run, theme, window, props, checking } from "herdr";

const POLL_MS = 60000;      // Least time between two gh runs for one place.
const TICK_MS = 5000;       // How often the timer looks for places that are due.
const AT_ONCE = 3;          // Places looked at together.
const FIELDS = "number,title,state,isDraft,url,statusCheckRollup,reviewDecision";

// Where a space is now: its first terminal's live folder, else where it was made.
function place(space, allPanes) {
  const tabs = new Set((space.tabs ?? []).map((tab) => tab.id));
  return allPanes.find((p) => tabs.has(p.tab) && p.cwd)?.cwd || space.folder;
}

// Sorts statusCheckRollup entries (CheckRun or StatusContext) into passing, failing and pending.
function summarize(rollup) {
  const sum = { pass: 0, fail: 0, pending: 0 };
  for (const c of rollup ?? []) {
    if (c.__typename === "StatusContext" || (c.state && !c.status)) {
      if (c.state === "SUCCESS") sum.pass++;
      else if (c.state === "PENDING" || c.state === "EXPECTED") sum.pending++;
      else sum.fail++;
    } else if (c.status !== "COMPLETED") sum.pending++;
    else if (["SUCCESS", "NEUTRAL", "SKIPPED"].includes(c.conclusion)) sum.pass++;
    else sum.fail++;
  }
  return sum;
}

const firstLine = (text) => (text || "").split("\n").map((l) => l.trim()).find(Boolean) ?? "";
function errorText(text) {
  const line = firstLine(text);
  if (/auth login|not logged|gh_token|authentication/i.test(text)) return "gh is not logged in";
  if (/command not found|not found: gh|no such file/i.test(text)) return "gh is not installed";
  return line.length > 90 ? line.slice(0, 89) + "…" : line || "gh failed";
}

// One look at a place: its branch, then its PR. Resolves to a cache entry.
async function lookup(cwd, on) {
  const at = Date.now();
  try {
    const b = await exec("git", ["branch", "--show-current"], { cwd, on, timeout: 15000 });
    if (b.code !== 0) return { at, kind: "skip" };
    const branch = b.stdout.trim();
    if (!branch) return { at, kind: "skip", detached: true };
    const r = await exec("gh", ["pr", "view", branch, "--json", FIELDS], { cwd, on, timeout: 30000 });
    if (r.code !== 0) {
      if (/no pull requests? found/i.test(r.stderr)) return { at, kind: "none", branch };
      if (/not a git repository|no git remotes|none of the git remotes/i.test(r.stderr)) return { at, kind: "skip", branch };
      return { at, kind: "error", branch, error: errorText(r.stderr || r.stdout) };
    }
    const pr = JSON.parse(r.stdout);
    return { at, kind: "pr", branch, pr, checks: summarize(pr.statusCheckRollup) };
  } catch (e) {
    return { at, kind: "error", error: errorText(String(e?.message ?? e)) };
  }
}

const REVIEW = { APPROVED: "Approved", CHANGES_REQUESTED: "Changes requested", REVIEW_REQUIRED: "Review required" };

export default class PrStatus extends View {
  init(_props, cx) {
    this.cache = new Map();   // JSON [machine, cwd] -> entry
    this.running = new Set(); // keys with a lookup in flight
    this.known = [];          // [{space, key, cwd, on}] from the last render
    if (checking()) return;
    cx.timer.every(TICK_MS, (cx) => this.tick(cx));
    this.tick(cx);
  }

  // Looks up every place that is due. While the window is in the background, only places never seen get a first look.
  tick(cx) {
    const idle = window()?.active === false;
    const now = Date.now();
    const due = [...new Map(this.places().map((p) => [p.key, p])).values()]
      .filter((p) => !this.running.has(p.key) && !(idle && this.cache.has(p.key)) && now - (this.cache.get(p.key)?.at ?? 0) >= POLL_MS);
    if (!due.length) return;
    for (const p of due) this.running.add(p.key);
    cx.spawn(async (cx) => {
      let next = 0;
      await Promise.all(Array.from({ length: Math.min(AT_ONCE, due.length) }, async () => {
        while (next < due.length) {
          const p = due[next++];
          const entry = await lookup(p.cwd, p.on);
          this.cache.set(p.key, entry);
          this.running.delete(p.key);
          cx.notify();
        }
      }));
    });
  }

  places() {
    const all = panes();
    return spaces().map((space) => {
      const cwd = place(space, all), on = space.machine ?? null;
      return { space, cwd, on, key: JSON.stringify([on, cwd]) };
    }).filter((p) => p.cwd);
  }

  openUrl(url, cx) {
    const platform = window()?.platform;
    const [cmd, args] = platform === "windows" ? ["cmd", ["/c", "start", "", url]] : [platform === "linux" ? "xdg-open" : "open", [url]];
    cx.spawn(async () => { try { await exec(cmd, args); } catch {} });
  }

  pill(text, color, t) {
    return div().flex_none().px(6).py(1).rounded(4).border_1().border_color(color).text_size(10.5).text_color(color).child(text);
  }

  row({ space, key }, entry, t, cx) {
    const color = { OPEN: t.ansi2, MERGED: t.ansi5, CLOSED: t.ansi1 };
    const head = (...extra) => h_flex().gap(8).items_center()
      .child(div().flex_1().min_w(0).truncate().font_medium().text_color(space.active ? t.foreground : t.muted).child(space.name))
      .when(Boolean(space.machine), (e) => e.child(div().flex_none().text_size(10.5).text_color(t.dim).child(space.machine)))
      .children(extra);
    const branchLine = (text) => div().min_w(0).truncate().text_size(11.5).text_color(t.dim).child(text);
    const shell = () => v_flex().id(`pr-${space.id}`).flex_none().px(10).py(7).gap(3).rounded(7).cursor_pointer()
      .when(space.active, (e) => e.bg(t.selected)).when(!space.active, (e) => e.hover((s) => s.bg(t.hover)))
      .on_click(() => run("space.select", { id: space.id }));

    if (!entry) return shell().child(head()).child(branchLine("Checking…"));
    if (entry.kind === "error") return shell().child(head()).child(branchLine([entry.branch, entry.error].filter(Boolean).join(" · "))
      .text_color(t.ansi1));
    if (entry.kind === "none") return shell().child(head(div().flex_none().text_size(11).text_color(t.dim).child("No PR"))).child(branchLine(entry.branch));

    const { pr, checks } = entry;
    const state = pr.isDraft && pr.state === "OPEN" ? ["Draft", t.dim] : [pr.state[0] + pr.state.slice(1).toLowerCase(), color[pr.state] ?? t.muted];
    const review = REVIEW[pr.reviewDecision];
    const reviewColor = pr.reviewDecision === "APPROVED" ? t.ansi2 : pr.reviewDecision === "CHANGES_REQUESTED" ? t.ansi1 : t.ansi3;
    const total = checks.pass + checks.fail + checks.pending;
    const link = div().id(`pr-open-${space.id}`).flex_none().text_size(11.5).text_color(t.accent).cursor_pointer()
      .on_click((_e, cx) => { cx.stop_propagation(); this.openUrl(pr.url, cx); })
      .child(`#${pr.number} ↗`);
    return shell()
      .child(head(link, this.pill(state[0], state[1], t)))
      .child(div().min_w(0).truncate().text_size(12).text_color(t.muted).child(pr.title))
      .child(h_flex().gap(10).items_center().text_size(11.5)
        .child(div().flex_1().min_w(0).truncate().text_color(t.dim).child(entry.branch))
        .when(total === 0, (e) => e.child(div().flex_none().text_color(t.dim).child("no checks")))
        .when(checks.pass > 0, (e) => e.child(div().flex_none().text_color(t.ansi2).child(`✓ ${checks.pass}`)))
        .when(checks.fail > 0, (e) => e.child(div().flex_none().text_color(t.ansi1).child(`✗ ${checks.fail}`)))
        .when(checks.pending > 0, (e) => e.child(div().flex_none().text_color(t.ansi3).child(`● ${checks.pending}`)))
        .when(Boolean(review), (e) => e.child(div().flex_none().text_color(reviewColor).child(review))));
  }

  render(cx) {
    const t = theme(), bare = props()?.bare === true;
    const places = this.places();
    this.known = places;
    // A new space or a changed folder is looked up on the next tick, not on every render.
    const rows = places.filter((p) => this.cache.get(p.key)?.kind !== "skip");
    return v_flex().id("pr-status").size_full().min_h(0).overflow_hidden().text_size(13).text_color(t.foreground)
      .when(!bare, (el) => el.rounded(10).bg(t.background).border_1().border_color(t.border))
      .child(h_flex().h(bare ? 32 : 42).flex_none().px(14).gap(8).items_center()
        .when(!bare, (el) => el.border_b(1).border_color(t.border))
        .child((bare ? div().font_medium() : div().font_semibold()).child("Pull requests"))
        .child(div().flex_1())
        .child(div().text_size(11).text_color(t.dim).child(this.running.size ? "Updating…" : "")))
      .child(v_flex().id("pr-list").flex_1().min_h(0).overflow_y_scroll().p(6).gap(2)
        .children(rows.map((p) => this.row(p, this.cache.get(p.key), t, cx)))
        .when(!rows.length, (e) => e.child(div().p(8).text_color(t.dim).child(!places.length ? "No spaces" : places.every((p) => this.cache.has(p.key)) ? "No space is in a git repository" : "Checking spaces…"))));
  }
}
