# agent-skills

Personal agent skills shared by Claude Code and Codex.

Canonical skill source lives under `skills/`. Generated symlinks expose the same files to both
agents, so a `git pull` updates every linked copy.

- Claude Code: invoke a skill as `/skill-name`.
- Codex: invoke a skill as `$skill-name` or select it from the skills UI.

## Skill catalog

| Skill | What it does | Common forms |
|---|---|---|
| [`full-send`](skills/full-send/SKILL.md) | Takes a Linear ticket or idea through implementation, review, CI, and UI and behavior evidence. Per-repo tracker routes and verify commands in [`repos.md`](skills/full-send/repos.md). | `/full-send [ticket\|idea]`<br>`/full-send interactive <ticket\|idea>`<br>`/full-send loop <ticket\|idea>`<br>`/full-send fan <ticket\|idea>` |
| [`phillip`](skills/phillip/SKILL.md) | Reviews the current diff against a senior engineering rubric and fixes verified findings. | `/phillip [thorough]` |
| [`phillip-sync`](skills/phillip-sync/SKILL.md) | Updates the Phillip rubric from recurring patterns in resolved PR reviews. | `/phillip-sync` |
| [`babysit-prs`](skills/babysit-prs/SKILL.md) | Handles safe review feedback on open PRs you authored and leaves ambiguous threads open. Verify commands and the auto-resolve bar in [`repos.md`](skills/babysit-prs/repos.md). | `/babysit-prs [PR# ...] [--repo owner/name]` |
| [`review-pr`](skills/review-pr/SKILL.md) | Reviews PRs awaiting your review, posts inline findings, and manages the verdict. Target repos and verify commands in [`repos.md`](skills/review-pr/repos.md). | `/review-pr [PR#\|URL] [quick]`<br>`--repo owner/name`<br>`--draft`, `--no-approve`, `--no-live`, `--no-resolve-bots` |
| [`mockup`](skills/mockup/SKILL.md) | Builds a self-contained interactive HTML mockup before implementation. Cached tokens per product in [`atllas-agents-portal.md`](skills/mockup/references/atllas-agents-portal.md), [`neema-simple-hyzl.md`](skills/mockup/references/neema-simple-hyzl.md) and [`pointsgpt.md`](skills/mockup/references/pointsgpt.md). PointsGPT `/app` mockups start from [`pointsgpt-skeleton.html`](skills/mockup/references/pointsgpt-skeleton.html), and [`pointsgpt-css.mjs`](skills/mockup/references/pointsgpt-css.mjs) compiles its CSS. The self-check is [`sweep.js`](skills/mockup/references/sweep.js). | `/mockup [ticket\|plan.md\|description]`<br>`--variants=N`, `--out=path`, `--publish` |
| [`ui-walkthrough`](skills/ui-walkthrough/SKILL.md) | Tests a PR's UI at several widths, demonstrates its behavior claims, and posts evidence to the repository-approved destination. Behavior demo in [`behavior.md`](skills/ui-walkthrough/behavior.md). Evidence routes are in [`evidence-hosting.md`](skills/ui-walkthrough/evidence-hosting.md). Windows uses [WSL2](skills/ui-walkthrough/windows.md) for the stack. Video is [OpenCap](skills/ui-walkthrough/opencap.md) on macOS and a [browser page recording](skills/ui-walkthrough/browser-video.md) on Windows, converted and validated by [`browser-video.mjs`](skills/ui-walkthrough/scripts/browser-video.mjs). Target rules in [`target-selection.md`](skills/ui-walkthrough/target-selection.md), the fixture preview and demo server contract that `neema-simple-hyzl` and `pointsgpt` implement in [`preview-contract.md`](skills/ui-walkthrough/preview-contract.md). | `/ui-walkthrough [PR#\|URL]`<br>`--author\|--reviewer`, `--target=e2e\|dev`, `--no-post` |
| [`gemini`](skills/gemini/SKILL.md) | Uses Gemini for an independent review, challenge, or large-context consultation. | `/gemini review [focus]`<br>`/gemini challenge [focus]`<br>`/gemini <question> [--flash]` |
| [`claude`](skills/claude/SKILL.md) | Uses Claude from Codex for an independent review, challenge, or consultation. Codex only. | `$claude review [focus]`<br>`$claude challenge [focus]`<br>`$claude <question>` |
| [`debrief`](skills/debrief/SKILL.md) | Audits a completed session for unchecked assumptions and remaining risks. | `/debrief [deep] [topic]` |
| [`decisions`](skills/decisions/SKILL.md) | Collects every decision that waits for you, shows one short summary, then goes through them one at a time and acts on each answer. | `/decisions` |
| [`merge-master`](skills/merge-master/SKILL.md) | Merges `origin/master` into the current branch, resolves conflicts, and pushes. | `/merge-master` |
| [`sync-prs`](skills/sync-prs/SKILL.md) | Merges the default branch into every open PR you authored, resolves conflicts, and pushes. Conflict contract in [`resolver.md`](skills/sync-prs/resolver.md), cloud schedule in [`routine.md`](skills/sync-prs/routine.md). | `/sync-prs [PR# ...]`<br>`--repo owner/name`, `--dry-run`, `--ready-only` |
| [`launch-summary`](skills/launch-summary/SKILL.md) | Summarizes daily or weekly Atllas launches for non-developers, grouped by product and credited to who built and merged each change. | `/launch-summary [daily\|weekly]` |
| [`pointsgpt-support`](skills/pointsgpt-support/SKILL.md) | Runs the member issue workflow of PointsGPT for the support and the feedback channel: diagnose, get one yes, ship the fix, text the member, close the case. [`setup.md`](skills/pointsgpt-support/references/setup.md) sets it up on a machine and says what is missing. References: [diagnosis.md](skills/pointsgpt-support/references/diagnosis.md) and [text.md](skills/pointsgpt-support/references/text.md). Templates are in [`templates/`](skills/pointsgpt-support/templates). A test with made-up members is in [`dry-run/`](skills/pointsgpt-support/dry-run/README.md). | `/pointsgpt-support [round \| permalink \| text <case> \| setup \| check \| dry] [--no-post]` |
| [`plain-english`](skills/plain-english/SKILL.md) | Extracts claims, caveats, omissions, and implications from dense text. | `/plain-english <text>` |
| [`copy-edit`](skills/copy-edit/SKILL.md) | Turns a transcript or rough draft into a polished post without adding claims. | `/copy-edit <text\|path>` |
| [`skill-edit`](skills/skill-edit/SKILL.md) | Rewrites one skill to match this repository's house style. | `/skill-edit [skill\|path]` |
| [`orchestrator`](skills/orchestrator/SKILL.md) | Hands every request to Claude Code or Codex workers in their own worktrees, triages their questions, and reports status. It does no other work. The cleanup worker follows [`cleanup.md`](skills/orchestrator/references/cleanup.md). A new ledger starts from [`ledger-template.md`](skills/orchestrator/references/ledger-template.md). Timers live in the file that [`timers.md`](skills/orchestrator/references/timers.md) defines. See [Herdr setup and automatic takeover](herdr/README.md). | `/orchestrator` |
| [`delegate`](skills/delegate/SKILL.md) | Tells the agent to use subagents while it stays the orchestrator and verifier. Recording agents read the machine-scoped [personal preferences](global/recording.md). | `/delegate` |

Brackets mark optional input, and pipes mark alternatives. The linked `SKILL.md` files contain
specialized flags and exact behavior.

## Setup

To set up a whole machine with the Herdr orchestrator, give [`herdr/SETUP.md`](herdr/SETUP.md) to an
agent. The steps below install only the skills.

To run the same setup in T3 Code, see [`t3/README.md`](t3/README.md).

Bootstrap a fresh clone with generated repository-local and user-level symlinks:

```bash
git clone https://github.com/ptrandev/agent-skills.git ~/Git/agent-skills
cd ~/Git/agent-skills
./scripts/link-skills
```

The repository-local adapters live under `.agents/skills/` and `.claude/skills/`. Git ignores
both directories. The user-level adapters live under `~/.agents/skills/` and
`~/.claude/skills/`. The linker refuses to replace a real directory or a symlink that points
elsewhere. It updates links that point to the former top-level skill directories.

Use `./scripts/link-skills --scope repo` to create only repository-local adapters. Use
`--scope user` to create only user-level adapters. The `--host` flag limits either scope to one
host.

To turn off Claude skills on one machine, list them in `~/.config/agent-skills/disabled`. Put
one shell glob per line, for example `gstack-*`. A line can name a bundled skill too, for
example `dataviz`. The linker matches each glob against the folder names and `name:` values in
`~/.claude/skills`. It sets each match to `"off"` under `skillOverrides` in
the `settings.json` of `~/.claude` and of each Claude login folder. The file owns every `"off"` entry,
so the linker removes an `"off"` entry that the file does not name. Codex skills stay on.

On a Herdr machine, the linker also applies [`global/claude-skills-disabled`](global/claude-skills-disabled),
[`global/claude-settings.json`](global/claude-settings.json), and [`global/codex-config.toml`](global/codex-config.toml).
It keeps each setting that these files do not name. A Herdr machine is one with `~/.config/herdr-core/local.env`.

1. To turn a skill back on, delete its line from the file.
2. Run `./scripts/link-skills --scope user --host claude`.
3. Run the same command after a gstack upgrade, because an upgrade can add new skill names.

`skills/shared/` holds reference files that more than one skill reads. It is not a skill.
The linker exposes it beside installed skills so `../shared/<file>` paths resolve. A Routine setup
script must copy `shared` next to each skill it installs.

| File | Owns |
|---|---|
| [`github-transport.md`](skills/shared/github-transport.md) | Picking `gh` or the GitHub MCP tools, and degrading when one is dead. |
| [`repos.md`](skills/shared/repos.md) | The repo set, each clone path and default branch, and the command that verifies a change in it. |
| [`default-branch.md`](skills/shared/default-branch.md) | The one ladder for resolving a repo's default branch, and each skill's policy when it comes back empty. |
| [`routine-preflight.md`](skills/shared/routine-preflight.md) | The per-repo toolchain block every Routine setup script pastes in. |

Each skill states its own **policy** over those facts in its own `repos.md`: verdict depth for
`review-pr`, the auto-resolve bar for `babysit-prs`, tracker routes for `full-send`.

To install the global Claude Code instructions too:

```bash
ln -s ~/Git/agent-skills/global/CLAUDE.md ~/.claude/CLAUDE.md
```

For a complete Mac setup for `/phillip`, use
[`docs/phillip-agent-setup.md`](docs/phillip-agent-setup.md). See
[`docs/phillip-agent-usage.md`](docs/phillip-agent-usage.md) for day-to-day use.

### Optional dependencies

- `/gemini` needs the authenticated Gemini CLI. Follow
  [`skills/gemini/references/setup.md`](skills/gemini/references/setup.md). No other skill calls
  it. `/phillip` and `/review-pr` run Codex plus a blind Claude reviewer.
- `$claude` needs an authenticated Claude Code CLI.
- `/phillip-sync` needs an authenticated `gh` CLI. `/phillip` still works from the existing
  rubric when GitHub is unavailable.
- The `/phillip` rubric is two files. [`skills/phillip/RUBRIC.md`](skills/phillip/RUBRIC.md)
  holds the shareable core and is tracked. `skills/phillip/RUBRIC.private.md` holds the rows
  tied to a private repo, plus the candidate queue, and is gitignored. `/phillip` and
  `/review-pr` read both. `phillip-sync` routes each mined row by its Repo column: a lesson that
  holds anywhere goes to `RUBRIC.md`, and anything naming a repo, path, product, or PR goes to
  `RUBRIC.private.md`. Review the `RUBRIC.md` diff before you commit it, because this repository
  is public. A host without the private file, such as a Routine sandbox, reviews on the core alone.
- UI workflows can use `skills/full-send/dev-credentials.md` and
  `skills/ui-walkthrough/dev-credentials.md`.
  Both are gitignored. Start with
  [`skills/ui-walkthrough/dev-credentials.example.md`](skills/ui-walkthrough/dev-credentials.example.md).

### Count tokens

`scripts/share-sessions` lets each Claude Code login on one machine list and continue the same local sessions.
[`herdr/README.md`](herdr/README.md) owns the details. After a change to it, run `python3 -m unittest discover scripts/tests`.

`scripts/token-usage` counts the tokens of the Claude Code sessions on one machine by login folder, model,
and main session or subagent. It reads the local transcripts, prints numbers only, and changes nothing.
The default period is 24 hours. For the last 7 days, run `scripts/token-usage --hours 168`.

## Maintaining the repository

The rules for writing skills live in [`AGENTS.md`](AGENTS.md). In short:

1. Edit only canonical skill directories under `skills/`.
2. Keep instructions brief, imperative, and unambiguous.
3. Run `scripts/lint-style <skill>` for every changed skill.
4. Run `node --test skills/ui-walkthrough/scripts/` after a change to the browser video script.
5. Run `scripts/validate-skills` before committing.

### Add a skill

1. Create `skills/<skill-name>/SKILL.md` with valid frontmatter.
2. Add the skill to the catalog above.
3. Run `scripts/lint-style <skill-name>` and `scripts/validate-skills`.
4. Run `scripts/link-skills` to refresh generated links.
5. Run `scripts/validate-skills --links` to verify generated links.

Add a `claude` exclusion to the linker for each Codex-only skill.

### Keep the global writing rules in sync

[`global/CLAUDE.md`](global/CLAUDE.md) is the versioned user-level instruction file for Claude
Code. Four headless skills include its Writing style block because they cannot access the global
file: `babysit-prs`, `full-send`, `review-pr`, and `ui-walkthrough`.

When that block changes, copy it verbatim into all four skills and run:

```bash
for f in skills/babysit-prs skills/full-send skills/review-pr skills/ui-walkthrough; do
  diff <(sed -n '/^When you write technical text/,/backticks instead\.$/p' global/CLAUDE.md) \
       <(sed -n '/^When you write technical text/,/backticks instead\.$/p' $f/SKILL.md) >/dev/null \
    && echo "$f ok" || echo "$f DRIFTED"
done
```

The longer rationale and refresh procedure live in
[`global/ai-tells.md`](global/ai-tells.md).
