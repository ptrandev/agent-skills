# Cached grounding: PointsGPT web app (`/app`)

Owns the starting file, the token source and the five shell facts for the PointsGPT web app,
`pointsgpt/site/web/app/app`. Use this file instead of Route A when the surface is in that app.

The skeleton was captured from PointsGPT `main` at `c0b58870f`, with the visual-test fixture
(account `pro`, "Dana") at 390x844 and 1440x900. **Re-read the source when the skeleton and the
app disagree, or when the run needs a part the skeleton does not carry.** The source files are
listed under [Source files](#source-files).

## Start from the skeleton, not from `shell.html`

[pointsgpt-skeleton.html](pointsgpt-skeleton.html) is `shell.html` with every `FILL:` block
filled. It carries the compiled app CSS, the real markup of the app shell as render functions,
the fixture data, and ten walkable states. Copy it in place of the `cp` in `SKILL.md` Phase 4:

```bash
cp "$MOCKUP_DIR/references/pointsgpt-skeleton.html" "$OUT"
```

Then edit `DATA`, `UI`, `STATES` and `ACTIONS` for the change. Keep the part functions and
compose new states from them, for example `page(chatFrame({ empty: false }), drawer())`.

| Function | Draws |
|---|---|
| `page(inner, overlay, after)` | Every state. Sets the theme, sizes the frame, then runs `after()` once the markup is in. |
| `chatFrame({ empty, sidebarOpen, menuOpen })` | The fixed chat layer: top bar, sidebar on wide, thread, composer. |
| `topBar`, `sidebar`, `historyPanel` | The top bar, the 256 px sidebar, and the content the sidebar and the drawer share. |
| `thread`, `userBubble`, `sortChips`, `fareCard`, `moreOptions`, `fareRow`, `answerActions`, `watchRoute` | The answer and its parts. |
| `composer({ empty })` | The pill composer, plus the starters on an empty chat. |
| `drawer`, `searchOptions`, `chatMenu` | The phone drawer, the anchored search options popover, the wide "..." menu. |
| `settings(page)` | The full-page Settings sheet. `page` is `root`, `account` or `travel`. |
| `ic(name, extra)` | A Lucide icon, markup copied from the app. Add a new icon to `ICONS` from the app's own `lucide-react` version. |

`wide()` is true at 1024 px and up. Branch on it where the app branches on `WIDE`, because the
app renders different markup there, not only different classes.

## Tokens: the inlined CSS is the token source

The `<style id="product-tokens">` block is the app's compiled stylesheet: Tailwind 4.3.3 over
`app/globals.css`, with the mockup file as one more source. It holds every token as a custom
property, every utility the app uses, and every class the mockup uses.

**After you add markup, run the compile mode on your mockup:**

```bash
node "$MOCKUP_DIR/references/pointsgpt-css.mjs" --site <pointsgpt>/site/web "$OUT"
```

It needs `npm ci` in `site/web`, and no build. Until it runs, a class the app does not use has no
rule and renders as nothing. The app removes Tailwind's stock palette, so a colour utility exists
only for a token below. **Never edit the token block by hand.**

Key tokens, from `app/globals.css`, light first. `[data-theme="dark"]` on the frame swaps them.

| Token | Use |
|---|---|
| `--color-background`, `--color-sidebar`, `--color-card`, `--color-popover` | Page, sidebar and drawer, cards, menus and the composer |
| `--color-foreground`, `--color-muted-foreground`, `--color-subtle-foreground` | Text, secondary text, text on hover |
| `--color-primary`, `--color-primary-foreground` | The primary button and the send button |
| `--color-border`, `--color-input` | Hairlines, switch tracks and route lines |
| `--color-tint`, `--color-tint-strong` | Hover, the current row, secondary buttons |
| `--color-bubble`, `--color-bubble-foreground` | The user's message |
| `--color-good`, `--color-good-fill`, `--color-good-ink` | Verdict chips, checks, the on switch |
| `--color-destructive`, `--color-destructive-fill`, `--color-notice` | Delete, errors, warnings |
| `--color-thorough-deep` | The PRO plan pill |
| `--color-cabin-business-edge`, `--color-cabin-first*`, `--color-cabin-premium` | Cabin edges and tags on fare cards |
| `--font-sans` | `"PointsGPT Sans"`, the app's Inter variable file |

The Light and Dark control in the bar sets `UI.theme`. The app is light and dark, so a mockup
shows both.

## Component recipes

Copy these from the skeleton by their constant in `C`. The names follow `data-slot` and
`data-variant` in the app.

| Part | Constant | Rule |
|---|---|---|
| Primary button | `C.chipOn`, `C.sendButton` | `bg-primary text-primary-foreground`, fully round. One per state. |
| Outline button | `C.chipOff` | `border border-border`, fully round. Unselected sort chips. |
| Secondary button | `C.secondary` | `bg-tint`, 36 px tall. Every control in a settings row. |
| Ghost icon button | `C.ghostIcon` | 36 px round, `hover:bg-tint`. Top bar, sidebar head, sidebar foot. |
| Sidebar row | `C.row`, `C.rowCurrent` | 36 px, `rounded-lg`, `bg-tint` when current. Nav, chats, Settings nav. |
| Top pick fare card | `C.fareCardBusiness` | Business cabin: dark 3 px top edge, `--color-cabin-business-edge` border. |
| Fare tags | `C.tagGood`, `C.tagNeutral`, `C.tagCabinBusiness` | Verdict (green), Top pick (tint), cabin (inverted). |
| More options rows | `C.fareRows`, `C.fareRow` | One rounded card, rows split by 1 px rules, a container query per row. |
| Settings group | `settingsRow()`, `C.settingsListRow` | `rounded-2xl border` groups. A row is a title, an optional note, one control. |
| Switch | `C.switch`, `C.switchThumb` | `bg-input` off, `bg-good-fill` on. The last cabin that is on is disabled. |

## Breakpoints

Tailwind's default scale: `sm 640`, `md 768`, `lg 1024`, `xl 1280`. The skeleton fills
`BREAKPOINTS` with it, and `DEVICES` with 390, 834 and 1440.

**The frame is a CSS container named `pg`.** The skeleton rewrote every width and height `@media`
query in the app CSS into `@container pg`, and every `dvh` into `cqh`. The app's own `lg:` classes
therefore follow the dragged frame width, so do not branch the CSS on `[data-bp]`. A phone frame
is 844 px tall, and `md` and up are 900 px.

## The five shell facts

Source: `app/app/chat/chat-shell.tsx`, `app/app/core/wide.ts`, `components/ui/sheet.tsx`.

1. **The nav changes form at 1024 px**, `WIDE` in `wide.ts`, the same as `lg:`. Both the markup
   and the classes switch there.
2. **From 1024 px the sidebar is pinned**: `aside#chat-history`, 256 px (`w-64`), `bg-sidebar`,
   `border-e`. Close sidebar shuts it to `w-0`. Below 1024 px there is no sidebar, only the drawer.
3. **The header exists at every width but differs.** Phone: 56 px in the flow, Menu on the left,
   New chat on the right, and "PointsGPT" in the middle on an empty chat only. Wide: it floats
   transparent over the thread and shows only the open chat's "...". With the sidebar shut, Open
   sidebar and New chat appear at its top left.
4. **Content offset:** the chat frame is `fixed inset-x-0` and moves to `lg:start-64` while the
   sidebar is open. The thread is centred at `max-w-3xl` (768 px). The composer is a pill of the
   same width, 16 px from the edges on a phone.
5. **The drawer opens from the left**: 288 px (`w-72`), full height, `bg-sidebar`, over a 40%
   black backdrop. The X, the backdrop and Escape close it. Widening past 1024 px closes it.

## Settings path

Phone: Menu, then the gear or the name in the drawer foot, then the Settings list. Tap Travel for
the Travel page. Wide: the gear or the name in the sidebar foot opens Settings over the whole app,
with a 256 px nav on the left and Account shown first. The back arrow closes Settings.

## Source files

All under `site/web` in the PointsGPT repository.

| Part | File |
|---|---|
| Shell, top bar, sidebar, drawer, composer wiring | `app/app/chat/chat-shell.tsx`, `components/ui/top-bar.tsx`, `app/app/chat/side-panel.tsx`, `components/ui/sheet.tsx` |
| Sidebar rows and the chat menu | `components/ui/sidebar-row.tsx`, `app/app/chat/chat-actions.tsx` |
| Fare card, board, rows, sort chips | `app/app/fares/fare-card.tsx`, `fare-board.tsx`, `fare-controls.tsx`, `fare-order.ts`, `components/ui/fare-rows.tsx` |
| Answer actions, bubble, watch row | `components/ui/answer-actions.tsx`, `components/ui/message-bubble.tsx`, `app/app/watches/watch-chip.tsx` |
| Composer and search options | `components/ui/composer.tsx`, `app/app/chat/filter-bar.tsx` |
| Settings | `app/wallet/you-panel.tsx`, `components/ui/settings.tsx` |
| Tokens and design rules | `app/globals.css`, `DESIGN.md` at the repository root |

## Refresh the skeleton from a newer main

1. Run the compile mode on the skeleton against the newer checkout. It also writes the commit.
2. Open the app at 390x844 and 1440x900 on the visual-test fixture, in light and dark.
3. Open the skeleton from `file://` at the same sizes and compare each state side by side.
4. Where the markup changed, copy the new class strings from the rendered app into the matching
   part function. Keep the `data-testid`, `data-slot` and `aria-*` attributes.
5. Update the commit in the token block header and in this file.
