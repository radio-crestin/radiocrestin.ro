# Dashboard theme: design system

The full reference of the dashboard theme: every token, layout measure, component, pattern, motion and copy rule.
Open it when you design or build a screen in this theme, or need a value; the short working rules are in
[CLAUDE.md](CLAUDE.md).

Sources: Stripe's live dashboard (layout, type and motion read from its stylesheets, measured at 1512 px wide), its
Stripe Apps component and pattern docs, the `@stripe/ui-extension-sdk` 9.4 types, and published screenshots of the
redesign. Values are Stripe's own wherever it published or rendered them; the dark palette is zinc with Stripe's
status colours, and the accent is cobalt (§2).

**Contents:** 1 Principles · 2 Tokens · 3 Type · 4 Space and shape · 5 Elevation · 6 Motion · 7 Shell · 8 Page
templates · 9 Components · 10 Data tables · 11 Forms and inputs · 12 Charts · 13 Feedback and states ·
14 Notifications · 15 Settings · 16 Copy · 17 Responsive · 18 Accessibility · 19 Performance

---

## 1. Principles

An admin dashboard runs a business: people come to check a number, find a record or fix something. The design
gets out of the way of that.

- **Quiet surfaces, loud data.** White page, slate text, a single accent. Colour carries meaning (status, the one
  primary action, links), never decoration. Numbers and statuses are what the eye lands on.
- **One primary action per view.** Exactly one cobalt button is visible: the most likely next step. Everything
  else is secondary (white, bordered) or a link.
- **Progressive disclosure.** Overview first, then drill down: list, record, detail section. Rare options sit
  behind "…" menus, "Show more" and collapsed sections, so the default view stays short.
- **Recognition over recall.** Saved views as count cards ("Succeeded 1,204"), filters as chips that show their
  value, keyboard hints on buttons (`N`), breadcrumbs of ancestors. People see where they are and what they can do.
- **Instant and steady.** The shell paints at once and never moves; content swaps in place. Skeletons have the
  shape of what is coming, so nothing jumps. Charts keep a fixed height in every state.
- **Calm confidence.** Plain, short, specific words. No exclamation marks, no promotion, no blame. Errors say what
  happened and what to do next.
- **Dense but breathable.** 14 px text on a 4 px grid, 40 px table rows, generous 40 px page margins. Density is
  a person's choice (comfortable / compact), not the page's.

## 2. Tokens

Defined in [tokens.css](tokens.css); components use only these names (Tailwind: `bg-bg-sub`, `text-text-3`,
`border-border-strong`, `shadow-pop`, `rounded-card`, ...). Never write a colour value in a component.

### Colour: light / dark

**Stripe's light palette, a zinc dark, Stripe's status colours, a cobalt accent.** Light mode is Stripe's dashboard
as measured (slate neutrals and text, its borders, status pairs, notes, code and terminal colours, charts 2-6,
shadows, rings and scrim). Dark mode is near-neutral zinc for surfaces, text and lines, with Stripe's dark status
colours on top. Stripe's blurple is replaced in both by cobalt `#314EF4`: OKLCH L 0.521 C 0.247 h 268, against
blurple's L 0.521 C 0.268 h 277, so the same lightness and nearly the same chroma, moved to a blue; a white label reads
at 5.95:1 on it (blurple 6.19:1). Every accent token is what `colors.accent_tokens("#314EF4")` derives (a test holds
tokens.css to it), so a project that sets `SUPERAPP_THEME_ACCENT` gets the same rules for its own colour.

Why: Stripe's light palette is a proven, quiet base for dense business data, and its status colours read as
professional in both modes; the zinc dark has more contrast than Stripe's navy (text 18.07:1 against 16.39:1) and
casts no blue onto a project's own colours; cobalt keeps the accent's weight while no longer being Stripe's brand.

| Token | Light | Dark | Use |
|---|---|---|---|
| `--bg` | `#FFFFFF` | `#111113` | the page, the sidebar, cards |
| `--bg-sub` | `#F4F7FA` | `#18181B` | hover, the search field, panels, the offset container |
| `--bg-sub2` | `#F9FAFC` | `#141416` | a faint band (table header on hover, code) |
| `--raised` | `#FFFFFF` | `#1C1C1F` | popovers, dialogs, drawers |
| `--offset` | `#F4F7FA` | `#141416` | the grey frame around a group of cards (overview modules) |
| `--text` | `#1A2C44` | `#FAFAFA` | headings, values, table cells |
| `--text-body` | `#273951` | `#E4E4E7` | running text, form values |
| `--text-2` | `#3C4F69` | `#D4D4D8` | subdued text, icons in controls, group labels |
| `--text-3` | `#50617A` | `#A1A1AA` | captions, column headers, timestamps |
| `--placeholder` | `#62728D` | `#83838C` | placeholders only |
| `--border` | `#E1EAF3` | `#27272A` | dividers, card outlines, table rows |
| `--border-strong` | `#D4DEE9` | `#3F3F46` | controls (inputs, secondary buttons), popovers |
| `--border-hover` | `#95A4BA` | `#52525B` | a hovered control |
| `--control-edge` / `-hover` | `#818FA5` / `#6E7C91` | `#676770` / `#83838C` | the edge of a checkbox or radio (3:1); the Unfold theme uses `--border-strong` / `--border-hover` |
| `--tag-bg` / `--tag-hover` | `--bg-sub` / `--border` | `#27272A` / `#3F3F46` | a tag's fill and its ×'s hover (a tags input's, an autocomplete's chips): in dark a step above `--raised`, so a tag shows on its field; the Unfold theme's dark is `#374151` / `#4B5563` |
| `--divider` | `--border` | `--border` | a line inside a raised surface (a dialog's header and footer, a form's sections); the Unfold theme's dark uses `--border-strong` there |
| `--bg-inset` | `--bg-sub` | `--bg-sub` | the grey body inside a raised surface (a dialog of fields, the locked strip); the Unfold theme's dark uses `--offset` |
| `--primary` | `#314EF4` | `#314EF4` | the primary button, selected states, focus |
| `--primary-hover` / `-pressed` | `#273BE2` / `#202AD4` | `#4064FB` / `#293FE6` | |
| `--primary-text` | `#314EF4` | `#7FA0FB` | links, active nav item, accent text (≥ 4.5:1) |
| `--primary-soft` | `#F3F7FF` | `#182448` | selected row, accent wash |
| `--danger` / `-text` | `#E61947` / `#C0123C` | `#E61947` / `#FA7E91` | destructive buttons and text |

Feedback (badge, banner, notice): background / text / border, Stripe's in both modes.

| Kind | Light | Dark | Means |
|---|---|---|---|
| `ok` (positive) | `#D1FAB3` / `#217005` / `#A8F170` | `#112A0D` / `#7CD548` / `#184310` | succeeded, active, paid |
| `bad` (negative) | `#FDE9EE` / `#C0123C` / `#FBD3DC` | `#3A0A1C` / `#FA7E91` / `#4E0322` | failed, blocked, overdue |
| `warn` (attention) | `#FCEEB5` / `#B13600` / `#FBD992` | `#3A1E05` / `#FCAF4F` / `#4A0F02` | needs a look (action optional) |
| `info` | `#CBF5FD` / `#045AD0` / `#A7E7FC` | `#0A2156` / `#6DC9FC` / `#0D3485` | neutral news, pending |
| `neutral` | `#ECF1F6` / `#50617A` / `#D4DEE9` | `#27272A` / `#D4D4D8` / `#3F3F46` | draft, refunded, canceled |
| `brand` | `#E3EBFF` / `#314EF4` / `#C8D7FD` | `#1D2A56` / `#7FA0FB` / `#30447D` | new, beta, selected (the accent's tints) |

Status dots, light / dark: `--ok-dot #3DA00B / #58BA27`, `--bad-dot #E61947 / #FA4A67`, `--warn-dot #E46602 /
#F7870F`, `--info-dot #088EF9 / #3BABFD`, `--neutral-dot #95A4BA / #71717A`. A pinned note: `--note-bg #FDF8C9`,
`--note-border #FBD992` (dark `#2A2410` / `#4D4115`). Shared by both themes
([themes/base/css/tokens.css](../base/css/tokens.css)): the toast (Stripe's gray-700 `#414552` with a white icon; zinc `#3F3F46` in the dark theme), the approve
button `#0A7D46`, and the label colours. Stripe's full hue scales (slate, blue, green, orange, red, magenta: steps 0,
25, 33, 50, 66, 100-1100) and Tailwind's zinc are the sources of these values; pick from them, never a new colour.

### Contrast

WCAG 2 ratios from `colors.contrast()`; the test `DashboardTokensTests` in
[tests/test_themes.py](../../tests/test_themes.py) checks the text rows, the badges, the placeholders and the
checkbox edges.

| Pair | Light | Dark |
|---|---|---|
| `--text` on `--bg` / `--bg-sub` (dark: and `--raised`) | 14.12 / 13.13 | 18.07 / 16.97 / 16.29 |
| `--text-body` on `--bg` / `--bg-sub` | 11.73 / 10.91 | 14.86 / 13.96 |
| `--text-2` on `--bg` / `--bg-sub` | 8.35 / 7.77 | 12.76 / 11.99 |
| `--text-3` on `--bg` / `--bg-sub` (dark: and `--raised`) | 6.30 / 5.86 | 7.36 / 6.91 / 6.63 |
| `--placeholder` on `--bg` / `--bg-sub` (dark: and `--raised`) | 4.87 / 4.53 | 5.02 / 4.72 / 4.53 |
| `--primary-text` on `--bg` / `--bg-sub` | 5.95 / 5.54 | 7.48 / 7.02 |
| `--danger-text` on `--bg` / `--bg-sub` | 6.19 / 5.76 | 7.60 / 7.14 |
| white on `--primary` / `--danger` | 5.95 / 4.57 | 5.95 / 4.57 |
| badge text on its background: ok / bad / warn / info / neutral / brand | 5.33 / 5.32 / 5.31 / 5.33 / 5.55 / 4.99 | 8.43 / 6.82 / 8.32 / 8.36 / 10.08 / 5.48 |
| checkbox edge on `--bg` / `--bg-sub` (dark: and `--raised`) | 3.28 / 3.05 | 3.37 / 3.16 / 3.04 |
| focus ring and `--ring-primary` line on `--bg` | 5.95 | 7.48 (focus) / 3.98 (ring) |

Two light values are a touch darker than Stripe's so they meet WCAG: the placeholder (Stripe's `#667691` read 4.28:1
on the grey search field) and the checkbox and radio edge (Stripe's `--border-strong` read 1.36:1; WCAG asks 3:1 for a
control's outline), both in Stripe's slate. Lines that only separate (`--border`, `--divider`) stay light on purpose.

### Charts

`--chart-1` is the accent's series (`colors.accent_tokens`, its lightness moved into the dataviz method's series band:
`CHART_BANDS`); 2-6 are Stripe's categorical colours, its blue moved last so it never sits next to the cobalt.
Light: `#314EF4`, `#00A1C2`, `#ED6804`, `#B3063D`, `#3DA00B`, `#0055BC`; dark: `#4C71FB`, `#22C7E0`, `#F7870F`,
`#FA4A67`, `#58BA27`, `#3BABFD`. The comparison series
`--chart-compare` (`#BAC8DA` / `#52525B`, dashed), gridlines `--chart-grid`, the hovered column's band `--chart-band`.

Cobalt next to Stripe's blue measured ΔE 9.2 (the dataviz floor for neighbours is 15), so the blue is the last series:
charts of two to five series never show the two blues side by side. Stripe's own dark series sit above the dataviz
method's dark lightness band, and its green and red are close for colour-blind readers (ΔE 5.5); they are kept as
Stripe's. Charts carry legends with words, so no
series is told by colour alone.

### Custom colour

`SUPERAPP_THEME_ACCENT = "#RRGGBB"` replaces cobalt. [themes/colors.py](../colors.py) derives `--primary`, `-hover`,
`-pressed`, `-text`, `-soft`, `--on-primary`, `--brand-*`, `--focus`, `--ring-primary`, `--term-sel`, `--term-focus`
and `--chart-1` for light and dark in OKLCH, and checks each against WCAG: accent text reads at 4.5:1 on `--bg` and
`--bg-sub`, and the button's label at 4.5:1 on the button (a too-light colour is darkened, hue kept). `--code-key`
and `--term-src` follow `--primary-text`. When the accent's series then looks like one of the theme's other series
(OKLab ΔE under 15, the dataviz floor for neighbours: an orange brand beside the orange chart-4), that series takes the
theme's own chart-1 instead, so no two series look alike (`colors.series_swap`, the theme's `chart_series`). The
pickers offer `colors.PRESETS` (cobalt first).

## 3. Type

The system font: `-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Ubuntu, sans-serif`
(nothing to download). Code, IDs and keys: `Menlo, Consolas, "Roboto Mono", monospace`. Numbers in tables and
metrics: `tabular-nums`.

| Role (SDK name) | Size / line | Weight | Use |
|---|---|---|---|
| Display | 40 / 48 | 700 | a first-run hero ("Start collecting payments") only |
| Page title (`title`) | 28 / 36 | 700 | one per page (`--title-*` tokens) |
| Section heading (`heading`) | 16 / 24 | 700 | a module or card title ("Recommendations") |
| Subheading (`subheading`) | 14 / 20 | 600 | a group inside a card, a popover's list title |
| Body (`body`) | 14 / 20 | 400 | everything else |
| Emphasised (`bodyEmphasized`) | 14 / 20 | 500-600 | labels, active tab, a table's key column |
| Metric (`subtitle`) | 20 / 28 | 400-600 | a KPI's value; 28-32 px on a hero metric |
| Caption (`caption`) | 12 / 16 | 400 | timestamps, help text, column headers (sentence case) |
| Kicker (`kicker`) | 11 / 16 | 600 | the rare uppercase eyebrow; avoid |

Sentence case everywhere, never all caps (column headers included). Letter-spacing normal.

## 4. Space and shape

- **Spacing scale** (SDK names): `xxsmall 2` · `xsmall 4` · `small 8` · `medium 16` · `large 24` · `xlarge 32` ·
  `xxlarge 48` px. Inside a card 16; between cards 8 (in an offset frame) or 16-24; between sections 32; page
  margin 40 (`--page-px`; 16 on a phone).
- **Radius**: badges 4 (`--r-badge`), controls and nav items 6 (`--r-control`), cards, popovers, search field 8
  (`--r-card`), dialogs 12, sheets 16, avatars and pills full.
- **Icons**: Lucide's outline drawings (`ui/icons.py`, from lucide-static 1.89.0, ISC: `ui/icons_LICENSE.txt`) on a
  24 grid, round caps and joins, in `currentColor`, always through `{% icon "name" size=16 %}`. 16 px in controls,
  menus and tables, 20 in the top bar, 12 in small buttons and badges. The stroke follows the size, so every icon has
  Stripe's line weight: 1.25 px up to 16 px (`stroke-width` 2.5 at 12, 1.875 at 16), 1.5 px at 20 (1.8), 1.75 px at
  24 (1.75); `icons.stroke_for` sets it, for Unfold's Material Symbols glyphs too, so templates never pass a stroke.
  To add an icon, copy the shapes inside the Lucide SVG's `<svg>` element into `PATHS` under a short lowercase name,
  with the Lucide name as a comment (a Material Symbols name Unfold writes maps to one of ours in `MATERIAL`); the
  tests render it, and fail on any name a template or module uses that isn't there. The gallery's Icons section
  shows the set.
- **Hit areas**: at least 32 × 32 px on desktop, 44 × 44 on touch.

## 5. Elevation

Flat by default; depth only where something floats.

| Token | Value | Use |
|---|---|---|
| `--ring` | `0 0 0 1px #D4DEE9, 0 1px 1px rgba(16,17,26,.12)` | inputs, secondary buttons (a border with a hairline shadow) |
| `--ring-primary` | `0 0 0 1px #314EF4, 0 1px 1px rgba(16,17,26,.24)` | the primary button |
| `--ring-hover` | `0 0 0 1px #95A4BA, 0 1px 1px rgba(16,17,26,.12)` | a field or secondary button under the pointer |
| `--ring-danger` | `0 0 0 1px #E61947, 0 1px 1px rgba(16,17,26,.12)` | an invalid field |
| `--press` | `0 -1px 1px rgba(16,17,26,.12)` | a pressed button (the shadow flips up) |
| `--lift` | `0 1px 1px rgba(16,17,26,.12)` | the drop under a danger button |
| `--focus` | `0 0 0 4px rgba(49,78,244,.28)` | keyboard focus, added to the control's own ring |
| `--sh-1` | small | a card that lifts on hover |
| `--pop` (`--sh-2` + border) | `0 3px 6px rgba(0,0,0,.12), 0 7px 14px rgba(48,49,61,.08)` | menus, popovers, the notification panel, tooltips |
| `--sh-3` | large | the floating setup guide, toasts |
| `--modal` | `… 0 50px 100px rgba(48,49,61,.08)` | dialogs and drawers |
| `--scrim` | `rgba(186,200,218,.7)` (dark `rgba(9,9,11,.6)`) | behind a dialog: a light slate veil, not black |

## 6. Motion

Fast, purposeful, interruptible; never blocking. Everything honours `prefers-reduced-motion` and the person's
"Reduced" motion preference (`html[data-motion="reduced"]`): transitions drop to none, shimmer stops.

- **Durations** (Sail): `80` (fast out), `120` (fast: hover, press), `160` (out: closing), `240` (base: opening a
  popover, a tab's underline), `320` (slow out), `400` ms (slow: a drawer, a chart drawing in).
- **Easing**: controls `cubic-bezier(0.2, 0, 0.1, 1)` (`--ease-ui`); things that enter `cubic-bezier(0.16, 1, 0.3,
  1)` (`--ease-out`); things that leave ease-in, shorter than they entered.
- **Choreography** (keyframes found in Stripe's stylesheets):
  - popover/menu: fade + 4 px slide from its anchor + scale .98 → 1, 160 ms; closes in 80-120 ms.
  - dialog: fade + scale .95 → 1, 120 ms; closes in 200 ms.
  - drawer/sheet: slides in from the edge 240 ms `--ease-out` while the scrim fades; out in 200 ms.
  - toast: fades in at the bottom, 300 ms `ease-in-out` (Stripe's `.Toast`); stays 4 s (6 s with an action); fades
    out in 300 ms.
  - row inserted: height 0 → row height + fade (`scale-in`); removed: the reverse.
  - bell: a damped swing (±35° decaying to 0 over 1 s) when a notification arrives; its unread row's background
    fades from `--bg-sub` to `--bg` once seen.
  - skeleton: a 1.2 s shimmer (a light band moving across `--skeleton`); none with reduced motion.
  - charts: lines draw in left to right (a clip-path reveal, 400 ms), areas and bars rise (scaleY 0 → 1), values fade in.
  - numbers that change count to the new value (300 ms) rather than jump.
  - a horizontally scrolling table shows soft inset shadows at the edge that has more columns.
- **Page change** (Stripe's): a page shows the moment it arrives, already at its top, as a full page load would
  (Back and Forward: where it was left), fading in over 120 ms (`cubic-bezier(0, 0, .4, 1)`; none with reduced
  motion). When the page's box changes (a list's full width, a record's centred box), the top bar's row fades in
  with it, so the search never slides or jumps in sight. No scroll anyone sees; nothing waits for the fade. Only an
  answer slower than 300 ms shows the page's skeleton first. A pager's "‹ ›" (§10 "Pagination") changes the page
  the same way. Popovers are placed (x-anchor) only once they open, so a page of closed menus costs nothing to show
  (`themes/base/js/components/anchor.js`).
- **Don't** animate layout on page load, loop anything but a spinner or shimmer, or delay a click's result.

## 7. Shell

```
┌──────────────┬────────────────────────────────────────────────────────────┐
│ [■] Acme   ▾ │ [⌕ Search                    ⌘K]          (?) (🔔•) (⚙) (+) │  top bar 60 px
│              ├────────────────────────────────────────────────────────────┤
│ ⌂ Home       │  Customers                         [⇪] [▥] [+ Add customer N]│  page header
│ ⇄ Payments   │  ────────────────────────────────────────────────────────── │
│ ☺ Customers  │  page content (40 px margins; lists fill, others max 1280)   │
│              │                                                            │
│ Shortcuts    │                                                            │
│ ☆ Invoices   │                                                            │
│ Products     │                                                            │
│ ▤ Billing  ▾ │                                                            │
│              ╎ (the handle: ‹ / › on hover)                               │
│ [A] Account ⇕│                                                            │
└──────────────┴────────────────────────────────────────────────────────────┘
  240 px (64 px collapsed)
```

- **Sidebar** 240 px, `--bg`, padding 20 px, ending in a 1 px `--border` hairline down its right edge, the
  window's full height (Stripe's; `--side-border`, an inset shadow, so it takes no width); the top bar's hairline,
  once the page scrolls under it, meets it. Top: the account switcher (24 px square mark, the site name 14/20 600,
  the environment 12/16 below; a chevron and its menu only when there are other places to switch to:
  `SITE_DROPDOWN`). Then the navigation, scrolling on its own with fading edges. Bottom: the person's account.
- **Nav item**: 30 px tall, radius 6, 16 px icon + 12 px gap + 14/20 label in `--text`. Hover: `--bg-sub` pill,
  120 ms. **Active: accent text and icon, weight 600, no pill.** Counts right-aligned in caption grey; a badge for
  things waiting (accent pill, 11 px).
- **Groups**: a caption label (12/20, `--text-2`, sentence case, no uppercase) 26 px tall with 16 px above it.
  Product groups expand inline with a chevron (accordion, 160 ms height + fade). A group stays as the person left
  it and the current page's is open; every page is drawn that way by the server, so a page change never closes a
  group and opens it again (and never animates one).
- **Collapsed sidebar** (Stripe's; `[` key, or the handle; remembered per person): a 64 px rail of centred icons,
  the brand mark on top; labels as tooltips on hover/focus after 300 ms; groups set apart by 24 px of space (no
  headings); "All applications" last as "…"; the account becomes its avatar; the hairline runs down the rail's
  edge. The column slides to its new width (240 ms `--ease-ui`, at once with reduced motion), its hairline and the
  handle with it (the page draws no edge of its own, so there is only ever one line), and everything in the page
  lays itself out again under it, clipped sideways while it moves; once it settles, charts redraw at their new
  size (a window `resize`: ApexCharts and Chart.js listen for it).
- **The handle** ("Toggle navigation menu", Stripe's): a 40 × 56 button on the sidebar's right edge, in the page's
  gutter, vertically centred; its mark is a 2 × 14 bar (`--control-edge`) 7 px off the hairline that bends into a
  chevron (`--text-3`, 100 ms) on hover and keyboard focus: ‹ to collapse, › (12 px out) to expand, with the
  tooltip "Collapse" / "Expand" to its right; `aria-expanded` is the full sidebar. Phones keep the sheet.
- **Page width** (Stripe's, measured at 1920 px): 40 px gutters (16 on a phone). A **list** (a change list, a
  history) fills the window, no cap (`--list-max: none`): 1,585 px of content beside the 240 px sidebar. A
  **record** is a 1440 px content box (`--record-max: 1520px` counts the gutters; its skeleton too), a step wider
  than **every other page** (the overview, settings: 1280 px, `--page-max: 1360px`), because its main column and
  its rail both need the room. Each is **centred** in the space beside the sidebar (a record x 353–1793 at 1920; the
  overview x 433–1713, as Stripe's), so a page reads in the middle of the screen instead of leaving a wide empty
  strip on the right; below 1760 px wide (1600 for the overview) the box fills the space and every page starts at
  the same edge. The Unfold theme keeps one width, 1440 px with its gutters, for all three. **Centred lists**
  (opt-in, per person): an app whose people have a few short rows a list (a partner's portal) puts
  `el-lists-centred` on `<html>` (`ui/layers.py`: `register_html_class(...)` returning `layers.LISTS_CENTRED` for
  them), and their lists sit in the overview's 1280 px box, so the width doesn't change between their pages; staff's
  lists still fill the window. A person who prefers it picks Full width in Settings > Appearance (§15): every page
  then as wide as a list, centred lists too. The settings index's cards stop at 1200. The scrollbar's gutter is
  always kept, so a short page and a long one sit on the same line. The title sits
  16 px under the top bar on a list (`--list-pt`), 24 elsewhere (`--page-pt`: the record's breadcrumbs, the overview's
  title).
- **Nothing that opens moves the page**: drawers, dialogs, menus, the palette and the phone's sidebar lock the
  page's scroll with the scrollbar's gutter kept (`html { scrollbar-gutter: stable }`; no padding on top of it), so
  the content stays where it was to the pixel (`tests/test_shell_layout.py`).
- **Top bar** 60 px, `--bg`, sticky, a hairline only once the page scrolls under it, in the page's own box (Stripe's):
  the search starts at the content's left edge and the buttons end at its right one, on a list and on a centred
  page alike; when the box changes, the row fades in with the page (§6 "Page change"). Search: 360 px, 36 px tall,
  `--bg-sub`, radius 8, no border, icon at 12 px, `⌘K` hint; it opens the palette. Right: help, notifications,
  settings as 32 px icon buttons (20 px icons; the gear in the accent on every settings page), then the **create
  button**: a 28 px accent circle with "+" opening the "Create" menu (New customer, New invoice, …, each with a
  one-line description and its chord, `c c`, `c i`).
- **Keys**: `?` opens the keyboard shortcuts drawer (385 px, from the right): an "Enable keyboard shortcuts" switch
  kept per person, then Application, Navigation (`g` then a key: generated from the sidebar), Create (`c` then a key)
  and In search; each row the action on the left, its keys on the right as kbd chips with "then" between.
- **Phone** (< 900 px): the sidebar becomes a drawer from the left over a scrim (hamburger in the top bar), edged
  as every drawer is (`--modal`: its 1 px ring and shadow) instead of the hairline; search becomes an icon; the
  create button stays.

**In this admin** (every measure a token, so the Unfold theme draws the same markup: 288 px, a border, the active
item on a grey pill; CSS in `themes/base/css/components/shell.css`, behaviour in `themes/base/js/components/shell.js`):

| Part | Template | Classes and behaviour |
|---|---|---|
| Frame | `themes/base/template_overrides/admin/base.html` | `#page.el-app` (grid: `--side-w`, or `--side-w-rail` with `.el-rail`), `.el-main-col` (`--page-cap`: `--list-max` when `#content` holds a list `.el-dt-page` or the table skeleton (`--page-max` under `html.el-lists-centred`), `--record-max` a record `.el-record` or its skeleton `.el-skel-record`, else `--page-max`; Full width: `--list-max` everywhere), `#main-content.el-main`, `#content.el-page` (`--page-cap`, `--page-px`, `--page-pt` / `--list-pt`); Alpine `elShell` (`sideOpen`, `openSide()`, `closeSide()`, `toggleRail()`) |
| Sidebar | `themes/base/template_overrides/admin/nav_sidebar.html` | `#nav-sidebar.el-side` (`--side-bg`, `--side-px`, `--side-border`: the right edge's hairline, `--border` here), `.el-side-nav` (`elSideNav`: own scroll, fading edges `.more-above` / `.more-below`), `.el-nav-group`, `.el-nav-label`, `a.el-nav-item` (`--nav-h`; current: `aria-current="page"`, `--nav-active-*`), `.el-nav-text`, `.el-nav-count`, `.el-nav-badge`, `.el-side-foot` |
| Accordion | same | `.el-nav-tree[data-tree]` (`.open`, `.current`), `.el-nav-row`, `.el-nav-chev` / `button.el-nav-item[data-nav-toggle]`, `.el-nav-sub` > `.el-nav-sub-in` > `a.el-nav-subitem`; the groups open on screen in the `ui_nav_open` cookie (shell.js), which the server draws them from (`sites.py` `ui_open`, `ui_current`); the current page's group always open, opened at once in a page change |
| Account switcher | `themes/base/templates/ui/shell/switcher.html` | `.el-switch`, `.el-switch-btn`, `.el-switch-mark` (24 px), `.el-switch-txt` (name; `ENVIRONMENT`, `SITE_SUBHEADER` or "Admin"), menu `.el-switch-pop` (only with `SITE_DROPDOWN` links: tenants, other admins): Overview, then those; without them a link to Overview |
| Account | `themes/base/templates/ui/shell/account.html` | `.el-acct`, `.el-acct-btn`, `.el-acct-av` (24 px), `.el-acct-txt` (one line each, ellipsis), menu `.el-acct-pop` (208 px: the sidebar bounds it): "Theme" and three 30 px icon buttons `.el-theme-seg` in one row (a pick closes the menu), the languages, the account's pages, Sign out |
| Rail | base.html + `shell.js` | the `ui_sidebar=rail` cookie (`SameSite=Lax`, `path=/`, a year) read by base.html, so the first paint has it; `button.el-rail-handle` (after the sidebar: `aria-expanded`, `data-tip-right`, `.el-rail-handle-bars`) or `[`; the column slides (`grid-template-columns`, `.is-resizing` while it moves, then a window `resize`); labels → `data-tip` tooltips (`data-tip-rail`), group labels hidden (24 px between groups), "All applications" → `.el-nav-rail-ic` "…", badges → dots; desktop only |
| Top bar | `themes/base/template_overrides/unfold/helpers/header.html` | `#ui-top.el-top` (`--top-h`, `--top-bg`; `.scrolled` adds the `--border` hairline, `--top-border` always), `.el-top-in` (the window's width, the page's gutters), `.el-menu-btn` (phone), `.el-search` (360 × 36, ⌘K) / `.el-search-icon` (phone), `.el-top-actions`: help (`SUPERAPP_HELP_URL`, else `admin:help`), `{% include "ui/shell/notifications.html" %}`, the Settings gear (`a.el-top-settings`, `admin:settings`; `aria-current="page"` and `--primary-text` under it: `ui_within`, kept by `shell.js` after a boosted page change), then the create button |
| Create menu | `themes/base/templates/ui/shell/create_menu.html` | `.el-create-btn` (28 px accent circle), `elCreateMenu`, `.el-create-pop` (296 px): "New <model>" in the accent for every model the person may add (`{% ui_create_entries %}`, `search.creatable`; the sidebar's models first, at most 8), each with its line in `.el-opt-sub` (the admin's `ui_create_description`) and its chord (`.el-chord`, `data-chord="c i"`; hidden on a touch screen), opening in the add drawer (`data-ui-drawer`; a page for `ui_editor = "document"`); the page's own create action marked with `N`, "Search all" opens the palette |
| Page header | `themes/base/templates/ui/components/page_header.html`, `themes/base/templates/ui/shell/page_title.html` (Unfold's pages) | `.el-page-header` (`.el-ph-divided`: the 1 px line under it), `nav.el-crumbs` > `ol` > `li` (`ui/components/breadcrumbs.html`, the `ui_breadcrumbs` tag, in every header: the record's, the editor's top bar too; trails from `ui/crumbs.py`: a model admin's page takes its list's section or name with the person's filters, a sub-page adds the record, a crumb the person may not open is words alone, more than three crumbs keep the ends with "…" (a menu) between; ancestors only: `ui_ancestors`, `ui_heading`; Stripe's: links 14/20 in the accent at `--crumb-fw` (600), 8 px either side of a 12 px `--text-3` chevron, wrapping; on a phone only the nearest ancestor, as a back link "‹ Settings" (`.el-crumb-back`); 44 px targets on touch), `.el-ph`, `h1.el-title` (`--title-*`), `.el-ph-actions`, `.el-ph-desc`, then Unfold's tabs (`#tabs-items`: as Stripe's page tabs, `--tab-gap` under the title (4 px), `--tab-h` tall (36), labels in `--tab-fw` (600), active in `--text` with a 2 px accent underline, a full-width divider; `ui_unfold_tabs` on pages that draw their own header) |
| Keys | `shell.js`, `themes/base/template_overrides/unfold/helpers/shortcuts.html` (the map: `#ui-keys`), `ui/shortcuts.py`, `themes/base/templates/ui/shell/shortcuts.html` | `/` and ⌘K search, `[` the rail, `N` the page's create action (`data-hotkey="n"`, or the list's `data-ui-primary`), chords within 1.5 s: `g` + a key clicks that sidebar page's link (`{% ui_go_shortcuts %}`: `g h` home, `g ,` Settings, a key per page from its words, `"shortcut"` on a sidebar item names its own; `chord_keys`), `c` + a key the Create menu entry; `?` opens `admin:ui_shortcuts` in the small container drawer (`.el-keys`, `.el-keys-list`; a page without JavaScript), whose switch (`#ui-keys-on`, `UserPreference.shortcuts`, saved at once) turns the single keys off before any script sees them (`?` and ⌘K stay); never while typing in a field or under a dialog |
| Search palette | `themes/base/template_overrides/unfold/helpers/command.html`, `command_results.html`, `themes/base/templates/ui/shell/palette_list.html` | rows grouped by kind (`ui_rows`: "Go to" first, the rest in the order they come, numbered in display order for the keys), a heading per group (`.el-pal-head`), a path title as a breadcrumb (`.el-pal-path`: quiet `.el-pal-crumb`s, a 12 px chevron, the page `.el-pal-name` 500), the words typed in bold (`ui_highlight`, `.el-pal-mark`); `shell.js` points the keys at the results when they come in |
| Favicon | `ui/favicon.py`, `SuperAppAdminSite.each_context` | without `SITE_FAVICONS`: `admin:ui_favicon`, the switcher's mark as an SVG (`SITE_SYMBOL` stroked in `--on-primary` on a radius 7 tile in `--primary`), cached a day |
| Page change | `themes/base/templates/ui/shell/skeletons.html`, `motion.js` | a boosted link's page shows the moment it arrives, scrolled to the top before it paints (Back and Forward: to where it was left) and fading in over 120 ms, the top bar's row with it when the page's box changed; after 300 ms without an answer the content shows the skeleton of that kind of page (`data-skeleton` = `table`, `detail` or `overview`, the sidebar's from `ui_skeleton_for`; else `page`) |
| Sign-in, errors | `themes/base/templates/admin_portal/layouts/auth.html`, `login.html`, `errors/base.html` | `.el-auth-wrap`, `.el-auth-col`, `.el-auth-brand`, `.el-auth-card` (on `--bg-sub`), `.el-auth-title` (`--title-*`), labels above `.el-input.el-input-lg`, `.el-auth-submit` (full width); the card is the page under 640 px |

## 8. Page templates

Every page is one of these. Build new pages from them; never invent a new layout.

**Overview** (home, an app's first tab, never named "Home" inside an app: "Overview"):
title + one primary action → optional banner (setup, an incident) → KPI strip or filter chips ("Date range |
Last 7 days ▾", "Daily ▾", "Compare | Previous period ▾") → modules in an offset frame (`--offset`, radius 8,
8 px gap, white cards radius 8, padding 16) → a right rail (≈ 30 %) of supporting modules (balance, payouts,
recommendations on `--bg-sub`).
Built as a **dashboard** (`ui/dashboard/`, `themes/base/templates/ui/dashboard/`,
`themes/base/{css,js}/components/dashboard.*`): "Your overview" at the page title's size (`--title-*`), a toolbar that
sticks under the top bar (`.el-dash-bar`: the shared date range control, the interval and Compare chips, 24 px tall and
6 px apart, labels 500 and values 600 in the accent, then "+ Add" and "Edit" small buttons on the right; 12 px above and
16 px below them, a hairline), then the person's widgets in a 6-column grid (`.el-dash-grid`, each cell `.el-span-2`,
`-3`, `-4` or `-6`: a third, a half, two thirds or the row, and `.el-rows-1`, `-2` or `-3`: 300 px rows, a taller
card's chart stretching to its height; 8 px gaps; 2 columns when the well is under 760 px, 1 under 520, where every
card is one row: container queries) in an offset well (`.el-dash-well`, `--offset`, radius 12, padding 8).
**Edit** → **Done**: the cards lift (`--sh-1`), each gets a 28 px × top right, a 28 px size button left of it (a menu:
Width: Small, Medium, Large, Full width; Height: 1 row, 2 rows, 3 rows; the current ones ticked) and grips on its right
and bottom edges (pills half in the gap; dragged, the card snaps to the nearest size, with a 2 px accent ring, Esc puts
it back; the width on the 6-column grid only), and becomes one sortable handle (`aria-roledescription="sortable"`): drag
it (it follows the pointer with `--sh-3` and a slight tilt, a dashed `--bg-sub2` place shows where it lands, the
others slide 160 ms), or Space, the arrows, Space (Esc puts it back), each step read out. Every change is kept at once,
so Done only leaves edit mode. **+ Add** opens "Add charts" in the large container dialog (944 px; a sheet on a
phone): a grey (`--offset`) body of live preview cards, three a row (280 px tall, `.el-dcat-card`), grouped by app
under 14/20 600 headings, each with a 22 px tick top right (⊕ outlined; ✓ accent filled with a 2 px accent ring on
the card); Cancel / Apply, the leave guard while ticks changed. An empty dashboard: a dashed well with "No charts on
your overview." / "Add the numbers you check most." / [Add charts]. The showcase's Overview puts its Today strip and
balance rail above it; its defaults are Stripe's: Payments (the breakdown), Gross volume, Net volume / Latest failed
payments, New customers, Top customers by spend / Payments by method, Recent payments.
**Phone** (< 640 px, the iPhone app's Home): "+ Add" and "Edit" on the title's row, the chips in one row that
scrolls sideways (36 px; their menus open as sheets from the bottom), the toolbar not sticky, one widget a row.

**List** (Stripe's current list): title + header actions (export and import as 30 px icon buttons, "…", then the
create button with its `N` hint) → in a section of lists (`ui_section`, Stripe's Transactions: "Payments |
Payouts"), the section's title and its tabs right under it (36 px links 14/20 600 in `--text-2`, 12 px either side,
the first one's words under the title's; the current one in `--text` with a 2 px `--text` underline under its
words; a 1 px `--border-strong` rule under them all; no summary line) → optional dismissible notice (`--bg-sub`, the
bulb, one line, its action as a link (verb + noun, §16), ×, all centred on the line) → saved views as tabs ("All", the list's own,
the person's; "+ Save as" while the search or filters differ from the view; "⋯" for the rest) → toolbar (search
across, then "Filter" and the Table settings icon) → the applied filters as pills (+ "Clear filters") → table →
"Viewing 1–20 of 844 results" with Previous / Next; a dark bar floats at the bottom while rows are ticked. A review
queue keeps count cards in place of the tabs (`ui_view_counts`). See §10.

**Detail** (a record; read-only: every change opens a container over it): the breadcrumbs (Stripe's, no uppercase
eyebrow: the list's section or name, "Transactions", back to the list with the person's filters; a record under a
parent shows the parent's trail, "Products › Pro plan"; `ui/crumbs.py`) → title (the record's name, 28/36; an amount as "€102.94" with a lighter "EUR") with its status badge →
one line of key facts in 14/20 `--text-2` ("Charged to <customer> · pi_3N… ⧉", copy buttons on IDs and emails) →
actions on the right (up to three 28 px buttons, the primary first, then "…" "More actions": the rest, grouped under
headings, destructive last in red; no key chips on them: the shortcut is in the tooltip and in the menu) → the next
step, when it comes before anything else (`ui_next_step_first`: a review; else it opens the main column), a band
across the page 32 px over what follows → an optional strip of 3-5 key facts
(label 12/16 over value 14/20, divided) → a 12-column grid from 1200 px, **main** 9 / **right** 3, 48 px apart (1068 /
324 in the 1440 px box); below 1200 px one column: the rail, main, then the activity; never sticky.
Main: a module per fieldset (title 20/28 700, a pencil on the right that opens that fieldset in a dialog; label
14/20 600 over value, two columns on a wide module, "—" for nothing), related records and inlines as compact tables
(five rows, the first cell links, "…" on hover with the row's actions, "N results" to the list filtered by the
record, "+" to add one for it; none: an 84 px dashed box "No payments"; an **ordered list** instead, every row in its
order: the count by the title, a box per row where rows can be removed, a 24 px grip and the row's place number
before its cells, "+ Add station" under the rows). Right (titles 20/28 with a rule under them): the rail (the newest
pinned note as a yellow card, "Insights", "Details" (label 14/20 600 over value, a small icon before an ID, "Edit ✎"
after a value with its own one-field dialog, a pencil that opens the whole form in the drawer, "Show more" after 6),
more sections ("Customer"), the `ui-aside` fieldsets, "Metadata" (keys and values, its own dialog)), then "Recent
activity" (a timeline: notes, events, the creation; its "+" opens an inline composer: "Cancel [Esc]" / "Add note
[⌘↵]") and "Events" (the admin's edits); `ui_activity_aside = False` keeps those two at the end of main ("+ Add note"
there). A payment (Stripe's "Payment detail"): "Timeline" first
(notes and every edit), then "Payment breakdown" (amount, processing fees with an info tooltip, the refunded
amount opening to its refunds, the net amount bold under a rule); only "Refund" and "…" in the header.
On a phone: the rail first (as below 1200 px), the activity last, the key facts as a grey `--bg-sub` band of rows
(label left, value right, 600), and the actions in a bar stuck to the bottom above the safe area (the first action
that can be done now wide and filled, then "…"; a disabled action never leads, since a tap can't show its reason: it
goes into "…" with the reason under its label; when none can be done, the menu alone fills the bar as "More actions"
in words). So a record's own numbers (a station's listeners, an account's usage) go in the rail, a
`ui-aside` fieldset or an `aside` card (`get_ui_cards`): on a phone they then sit right under the header, with no
class to add.
Built as `ui/admin/detail_form.html` (`#ui-detail`: re-renders itself on `ui:saved`; `.el-record-cols` >
`.el-record-main` + `.el-record-side` > `aside.el-record-rail` + `.el-record-activity`) with `_detail_head.html` (`.el-record-head`, `.el-facts`),
`ui/record/` (`module.html` `.el-module`, `table_module.html` `.el-dt-related`, `key_facts.html` `.el-keyfacts`,
`activity.html` `.el-tl-*` + `elNoteComposer`, `rail_note.html` `.el-note-card`, `events.html`, `metadata.html`,
`actions_menu.html`, `dialog.html` on the container frame), `ui/record.py` (modules, tables, rail rows: only fields
the page shows and records the person may view, related rows from the related admin's queryset),
`ui/record_actions.py` (`ObjectAction`, `header_actions`, `row_menu`), `ui/timeline.py`, `ui/record_views.py`
(notes, metadata, dialogs), `themes/base/js/components/record.js` and `themes/base/css/components/detail.css`.

**Settings** (§15): a grid of setting cards → one settings page = sections of label / control rows, each section
with its own Cancel and Save (or choices that apply at once).

**Form / create** (a container over the page, so people keep their place; `ui/containers.py`):
- **Drawer** from the right, full height (673 px; `sm` 385, `md` 730, `lg` 1119): "Add customer" and "Edit
  customer" (the whole form). Header (20/28 title, optional summary line, ✕) with a divider, a body that scrolls,
  a sticky footer: Cancel · the primary that says what happens ("Add customer", "Update customer") with its `⌘↵`
  hint. No "Save and continue".
- **Dialog**, centred (496 px; `sm` 368 for a short confirmation, `md` 648, `lg` 944): one section's edit ("Edit
  billing information" / "Save": a part of the record, saved where it is; the drawer's whole form says "Update
  customer"), a record added from a picker, small object actions and every confirmation.
  Anatomy (Stripe's Export payments, Add funds): a white header with the title 16/24 600 and a divider, the body of
  a form on `--bg-sub`, a white footer with a divider, Cancel + the primary at the right (28 px buttons). A short
  confirmation is white throughout, without dividers (frame.html `body="sub"|"plain"`; the default follows the
  form). Option cards in a dialog: full width, a bare icon, the title with its amount at the right, the description
  under it, the chosen one outlined 2 px in the accent.
- **Never a second layer** but a dialog above a drawer (a picker's "+ Add “Jane”"). A record's rows (prices of a
  product) are summary rows inside its drawer: "+ Add another price" or a row's Edit swaps the drawer's body to that
  row's form (Back / Next), all saved with the record.
- **After it**: a created record's page opens (no toast); an edit closes the container, the page shows the change
  where it was, a "Changes saved" toast says it saved, and focus goes back to what opened it; a row added from a
  parent's "+" appears on the parent's page.
- **Unsaved changes**: Esc, ✕, the scrim or Back on a changed form ask "Your progress will be lost" (Cancel focused,
  Exit red); the footer's Cancel discards at once.
- **Every edit in its container**, whatever its widgets: a rich-text editor's or a select2 picker's scripts and
  stylesheets load once before the form shows (the frame's widget media, `containers.widget_media`) and set the
  widgets up there. An admin's form has "Open as page" (a ghost `maximize` icon button before ✕; none on a phone)
  for the same form as a full page; `ui_edit_in_page = True` keeps an admin's edits on pages.
- **Phones**: the drawer is a full-screen sheet (Stripe's app: the title centred, × at the right, no dividers, one
  full-width 48 px primary at the bottom, × closes), the dialog a bottom sheet with its buttons full width (48 px).
- **Opens at its final size**: while the form loads, the container shows a skeleton shaped like it: the locked strip,
  each section's heading (a divider before the next), a closed section's line, and each row of fields as tall as its
  widget draws it (a label line over a 32 px box; a two-box selector, a rich-text editor or a text area as tall as
  theirs; a checkbox one line; a widget of a project's own as tall as it says, `skeleton_px`: px under its label
  line, an int or (wide, phone), `containers.field_height`), and the primary's place; a confirmation's title and its lines of text. Its shape is
  the one the same form had, else the opener's (`data-ui-rows`: the record page's pencils, Edit and Delete, a list's
  Add, a related list's add; `containers.form_rows`), else 4 plain rows. A dialog opens at the height that form last
  took on this kind of screen (every record's form alike); the drawer is full height anyway. The form replaces the
  skeleton in place, and a dialog's change of height (a form back with its errors) moves in 180 ms, none with reduced
  motion. What is kept between opens is the form's shape only, for this browser tab, never what was typed.
- **Two-box selector** (`filter_horizontal`): its panels side by side share the form's width, shrinking to fit a
  496 px dialog; a phone stacks them.
- Multi-step: steps in the footer, the last step's button primary.

**Editor** (a document with an output: an invoice, a quote; `ui_editor = "document"`, ui/editor.py): the whole
window, no shell. A 68 px top bar (white, 1 px bottom border): ✕ (to the record's page, or the
list), a divider, the title 14/20 500 ("Create invoice" → "Edit invoice"), then on the right the autosave status
in `--text-3` ("Draft saved at 14:20"), "Hide preview" (secondary) and the primary "Review invoice" (⌘↵). Two panes
that scroll on their own: the form (sections 20/28 700 with a 14/20 `--text-2` line, fields as §11, a column of at
most 608 px centred) and the preview on `--bg-sub` (tabs, then the document on white paper with `--sh-2` in an
iframe; "Loading preview…" after 200 ms). Fields after the key field are dimmed (.5) and inert until it is set.
Line items: summary rows ("Design retainer × 1 …… €1,200.00 ✎"), then the "Find or add an item" combobox (first
option "+ Add “<typed>” as a new line item", then catalogue matches with their price); a line opens in place as
"Item details" with the live sum on the right ("€1,200.00 × 1 = €1,200.00"), Remove item (red link) left, Cancel ·
"Add and add another" · "Add item" right, while every other section fades behind an 80 % overlay (300 ms). The
primary waits (disabled) until the key field is set and while a line is open. On a phone the preview is a pane of
its own behind "Show preview"; under 480 px the title leaves the bar. Built as `ui/editor/editor.html` (`.el-ed`,
`.el-ed-top`, `.el-ed-panes`, `.el-ed-section`, `.el-ed-line`, `.el-ed-finder`) with `js/components/editor.js`
`elEditor` / `elPreview`. **Review** (before it goes out): a 944 px dialog, the options on the left (300 px) as a
segmented control over the chosen one's description in a bordered panel, the preview on the right on `--bg-sub`;
Cancel and the primary, whose words follow the choice ("Finalise" / "Finalise and send"); sending is never the
default. **Preview documents** extend `ui/editor/document.html` and use only `.el-doc-*` (`el-doc-paper`, `-head`,
`-title`, `-meta`, `-mark`, `-parties`, `-amount`, `-table`, `-totals`, `-memo`, `-foot`; an email: `el-doc-mail`,
`-mail-card`, `-mail-amount`, `-button`).

**Derived document** (made from another: a credit note from an invoice): a page in the shell, the page header
(crumbs to the source, the title, one line of purpose), then one card of at most 880 px: a grey body in sections
divided by 1 px lines (the source: "Invoice ACME-0042 [Open]" + "Billed to Orbit Labs · €1,500.00"; the reason,
required; the items as a table with a box per row and the header box for all, quantity and amount inputs, live
totals right-aligned: "Credit note total", then "Invoice balance" with "Amount due", "−total", "Amount due after
credit note" bold; the memo; email, unticked), and a white footer: what is wrong (the same errors as under the
fields, in a critical banner), Cancel · the primary (disabled while errors stand). After it, the source's page.
On a phone the unit price and the currency code leave the table. `.el-derived*`, `elDerivedTotals`.

**First run**: a hero (40/48 title, 20/28 lead, primary "Continue setup") plus 3 cards of ways to start, and the
floating setup guide (bottom right: title, progress bar in accent, "Next: <link>", expand/close).

## 9. Components

Our templates are in `themes/base/templates/ui/components/` and `themes/base/templates/components/`; the gallery
(`/<admin>/ui/gallery/`) shows each with sample data. Names in brackets are the Stripe Apps equivalents.

| Component | Anatomy and rules |
|---|---|
| **Button** [Button] | primary (accent fill, `--ring-primary`), secondary (white, `--ring`), destructive (red fill), link. Sizes small 28 / medium 32 / large 40 px, radius 6, 14/20 600, icon 16 left. Pressed: `--press` shadow. Pending: spinner replaces the icon, disabled, label stays. Keyboard hint chip at the right (`N`). One primary per view. |
| **Icon button** | 30-32 px square, secondary style in page headers (export, chart), bare in the top bar; always an `aria-label` and a tooltip. |
| **Badge** [Badge] | Stripe's current chip: a tint with a 1 px border of the same family (neutral: `--bg-sub`, `--border-strong`, `--text-2`; positive: `--ok-bg`, `--ok-border`, `--ok-fg`; the same for negative, warning, info, brand; urgent: solid red), 20 px tall, radius 4, 12/16 400, padding 0 6; the word alone. A 12 px icon after the word only where an admin asks (`ui_status_icons`: ✓ positive, × negative, ⏱ neutral, ! warning; or per value, "Refunded ↩"). One per row. Everywhere a status shows: the list's status column, the record's header, Unfold's `@display(label=...)`, `{% pill %}` (`ui/status.py`). |
| **Banner** [Banner] | default / caution / critical; icon, title 14 600, description, actions right, dismiss ×. Persistent, at the top of what it is about. A promo banner sits on `--bg-sub` with a lightbulb and a link ("Start free trial"). |
| **Setup banner** | dark navy (`--text` as background) radius 8: icon in a circle, "3 steps remaining to set up Billing", "Next up: <link>", "Dismiss" link, "View all ›" white button. |
| **Card / module** [PageModule] | title 16/24 700, optional subtitle, actions right (links or small buttons), body. No shadow; border only when it sits on white. |
| **View tabs** (saved views) | 38 px bordered tabs (radius 8, 1 px `--border`, 14/20 600), the current one with a 2 px `--text` border; no counts. One row that scrolls sideways: an edge that hides more tabs fades out (40 px, `data-fade`), so no tab ends in a hard cut before "⋯", and the current tab is scrolled into sight. "+ Save as" (2 px accent outline) appears while the search or filters differ from the view and turns into "Name your view" with Cancel and Save in place; "⋯" lists every view (✓ on the current one) and renames or deletes (asks "Delete?" first) the person's own, which drag into another order (mouse, or Alt + ← / →). `ui/list/views.html` (`.el-vtabs`, `.el-vtab`, `.el-vsave`, `.el-vmore`; `elViews`). |
| **Count cards** (a review queue's views) | a row of 38 px cards (radius 8, 1 px `--border-strong`, padding 7 × 11): label 14 500 + count; selected = 2 px `--text` border (or accent in the notifications panel). Click filters the list; the count is the number of rows behind it. `ui/components/count_cards.html` (`.el-ccards`, `.el-ccard`); a list shows them in place of tabs with `ui_view_counts = True`. |
| **Filter** (popover) | one "Filter" button (36 px; "2 filters" in the accent while any is on) opens a 320 px popover: "Filter" and the list's filters (searchable past 8), an applied one with its value as a pill; a filter drills into its own view: ‹ back, the operator, the value, a full-width Apply that waits for a value. Dates: is in the last N days / weeks / months, is equal to, is between (the date range control), is on or after, is before or on; numbers: equal, between, greater, less; choices and Yes / No: boxes; related records: a search with boxes; text: contains / is equal to. Esc closes from any level; a phone gets a bottom sheet. `ui/list/filter.html`, `filter_field.html` (`.el-filter*`; `elFilterPop`, `elFilterField`). |
| **Filter pill** | the applied filters above the table: 28 px, radius full, on `--primary-soft` with a `--brand-border` ring: "Status \| Succeeded, Refunded" (title `--text-2`, value accent) and ⊗; the name reopens the popover at that filter. A lookup no filter covers (a "View all" link's `?customer__id__exact=12`) is a pill with only its ⊗ (`ui/lookup_chips.py`). `ui/list/pills.html` (`.el-fpill*`). |
| **Chip** [Chip] | 28 px, radius full, 12-14 px. Suggested (no value): dashed border, "⊕ Status". Active: "Status \| Succeeded" (label grey, value accent) with a dropdown to change and × to clear. `ui/components/filter_chips.html` (`.el-fchip`, `elChipMenu`), for pages other than lists (an overview's filters). |
| **Tabs** [Tabs] | 14 500 labels, 16-24 px apart, active 600 with a 2 px underline in accent (moves 240 ms), a full-width 1 px divider below. In the URL. |
| **Segmented control** | a pill track on `--bg-sub` with a white sliding thumb (`--sh-1`), 28 px. |
| **Menu** [Menu] | `--raised`, `--pop`, radius 8, padding 4; items 32 px with 16 px icon, shortcut right in caption; groups divided; destructive items in red at the end. |
| **Tooltip** [Tooltip] | dark (`--text` background) 12/16, radius 6, after 300 ms, never interactive. Any element with `data-tip="Words"` gets one below it (`data-tip-rail`: to its right, only in the rail); one shared `.el-tip` on `<body>` (`tooltip.js`). |
| **Setup guide** | the floating card bottom right (`.el-guide`, `--sh-3`, radius 8): title, "1 of 4 done", a `<progress class="el-guide-bar">` in the accent, "Next: <link>", expand (the steps as a task list, `.el-guide-step` `.done` / `.next`) and close; the choice kept per guide (`localStorage["ui-guide:<id>"]`, `elSetupGuide`). Shown only while a step is left. On a phone, collapsed, it is a one-line pill (the title and the bar, 44 px; a tap anywhere opens the card); it sits above the safe area, and above a page's sticky bottom bar (mark the bar `data-ui-bottom-bar`: the guide leaves it 64 px). `{% include "ui/components/setup_guide.html" with guide=guide %}`, or put `setup_guide` in a page's context (admin/base.html draws it). `guide = {"id": "billing", "title": _("Set up billing"), "steps": [{"title": _("Add a product"), "url": "...", "done": True, "description": _("optional")}, ...]}`. |
| **Property list** [PropertyList] | label (14/20 600 `--text`) above value (14/20 `--text-body`), or side by side in a 2-column grid on wide cards; "—" for nothing; IDs mono with copy; "Show more" after 6 (3 on a phone). `ui/components/property_list.html` (`.el-plist`, `elPropertyList`), rows of `DetailRow`. |
| **Object actions** | A record's actions, the same in its header and its list row's "…": up to three buttons (primary first), then "More actions" with group headings (12/16 600 `--text-3`) and destructive items last in red. They follow the record's state: Refund only while it can be refunded, Capture / Cancel only while uncaptured; one that can't apply now is disabled with the reason (tooltip, and under its label in the menu). `ui/record_actions.py` `ObjectAction`; `{% object_actions_menu obj %}` (`ui_record`). |
| **Timeline** | "Recent activity" or "Timeline": a 14 px icon per entry on a 1 px line, coloured by its tone (green ok, red bad, amber warn, blue info, grey neutral), title 14/20 400, body 14/20 (a note's on `--bg-sub`), "View details" (600, dotted underline) when it has a page, then "<name> · <date>" 12/16 `--text-3`. Newest first. The composer: the text box, then "@mention **bold** _italic_" on the left, Cancel [Esc] / Add note [⌘ + ↵] on the right, a rule under it. `ui/timeline.py` `TimelineEntry` (`icon`); `ui/record/activity.html` (`.el-timeline`, `.el-tl-*`). |
| **Breakdown** | An amount and what made it: title with a rule under it, rows of label and amount (right, tabular) split by hairlines, an info icon with a tooltip, a row that opens with its chevron to its own lines (`<details>`), the total 600. `ui/record.py` `breakdown_card`, `BreakdownRow`; `ui/record/breakdown.html` (`.el-bd*`). |
| **Card brand mark** | The brand's short name as a neutral chip before "•••• 0722": 16 px tall, 9 px 700 capitals, `--bg-sub` with a `--border-strong` ring; never a brand's own logo. `.el-brand-mark`. |
| **Note card** | The newest pinned note in the rail: `--note-bg` with a 1 px `--note-border`, radius 8, the text 14/20, "Note by <name> · <date>" 12/16, "View in activity". Tokens in both themes, light and dark. `ui/record/rail_note.html` (`.el-note-card`). |
| **Date with its conversion** | A date in a record has a dotted underline; hovering or focusing it shows a small popover: "Time conversion", then the time and date in the project's zone, in UTC and on the person's computer. `{% ui_time value %}` (`ui_record`), `ui/record.py` `time_html`; one shared `.el-time-popover` (`record.js`). |
| **Accordion** [Accordion] | chevron + 14 600 title rows separated by dividers; opens with height + fade. |
| **Task list** [TaskList] | status circle (not started / in progress / blocked / complete ✓), title, sub-tasks indented. |
| **Empty state** | page-level: 52 px rounded tile with an outline icon, title 20/28 700 ending in a period, one-line description, "Learn more" link, one action that repeats the title. Section-level: dashed 1 px border, radius 8, padding 24, centred caption text. |
| **Skeleton** | `--skeleton` blocks with radius 4 (text: 12 px tall, rounded) shaped like the real layout; the shimmer moves over all of them together. |
| **Spinner** [Spinner] | small 12 (cells, buttons), medium 20 (a section), large 32 (a page); appears only after 200-300 ms. |
| **Avatar** | initials on `--brand-bg`, 24 / 32 px, radius full (people) or 6 (accounts). |
| **Kbd** | 18 px chip, `--bg-sub`, 11/16 500 mono-ish, radius 4. A chord: its keys side by side ("c" "i"), or "g then h" in a list. |
| **Widget card** | a dashboard's card (`.el-wcard` on `.el-mcard`: white, radius 8, padding 16): title 16/24 600 with an (i) tooltip, the body (a metric card, a chart, or rows: `.el-wlist`, 56 px rows: the amount or name 600, "6 Dec, 00:41 · email" 13/18 `--text-3` under it, a badge or an amount 600 on the right, a divider under each), foot "View more" left (a list of `Rows`: "5 of 10 results", the count a link) and "Updated 11:05" right. Loading: the skeleton of its kind (metric, chart, list) at its final size; no data: a shaded chart of its kind (`ChartPlaceholder`, or the widget's own `placeholder=`: a line, an area, bars, a meter, a ring, a number, three rows; border greys at low opacity, aria-hidden, no data colour) under a pill centred in it that says what is missing (the widget's `empty_text`, words or a callable of its data when the reason can differ; default "No data"). |
| **Toast** (§13) | dark, bottom centre. |
| **Dialog / drawer** [FocusView] | `--raised`, `--modal`, radius 12 (dialog) / 0 on its edge (drawer), over a light scrim; header with a divider (20/28 700 in the drawer, 16/24 600 in a dialog), body scrolls (on `--bg-sub` in a dialog with fields), sticky footer: actions right, Cancel left of the primary, `⌘↵` presses the primary. Focus moves in (the first error, else the first field), stays in (Tab goes round) and returns to the trigger. Sizes, behaviour and when to use which: §8 Form. The delete confirmation: "Delete customer Jane Diaz?", what goes with it ("This also deletes 3 invoices."), "This can't be undone.", Cancel focused, red "Delete customer"; a record in use of an archivable admin says "Products that are in use can only be archived." and offers Archive. |
| **Wizard** (status change) | A change with consequences, step by step in the right drawer: 385 px, 730 px on the last step with the summary column (345 px on `--bg-sub`, full height: the record, what it adds "✓ €1,200.00 payment applied", "Status: [Open] to [Paid]", rows "Unpaid balance €0.00"). Header: the eyebrow 12/16 `--text-3` "Change invoice status · Step 2 of 3", the step's title 20/28 700, ×. Choices as radio cards with a line each; a caution (warn banner) above the footer where it can't be undone ("Voiding is permanent."). Footer right: Cancel on the first step, then Back; Next, and Confirm on the last (⌘↵). After Confirm the drawer closes and the record page shows the change and its timeline event; no toast. On a phone the whole screen, the summary under the fields. |
| **Pending toast** | A dark toast with a spinner for a request whose result opens elsewhere ("Duplicating…", under 30 characters); it stays until the next page. |
| **Dirty form** (unsaved changes) | A form that knows it was changed: its Save and Cancel are disabled until then, Cancel puts the starting values back. While one on the page has changes, leaving (a link, the sidebar, a boosted page change, Back or Forward, another form that loads a page) asks in a small centred dialog (400 px, radius 12, the scrim): "Leave without saving changes?" / "If you leave this page now, you will lose your changes." / "Resume editing" (secondary, focused; also Esc and a click beside it) and "Leave page" (destructive; "Leave settings" on settings pages). A reload or closing the tab gets the browser's own question. A form that comes back with errors starts as changed, and Cancel still returns to what was saved. |

Where each one is (the gallery shows them with their arguments):

| Component | Template or class |
|---|---|
| Button, icon button | `{% component "unfold/components/button.html" with variant="primary\|default\|danger\|ghost\|link" size="sm\|lg" icon= icon_end= kbd= %}`; no text + `title=`: an icon button with its `aria-label` and tooltip. Classes `el-btn el-btn-primary\|-danger\|-ghost\|-link el-btn-sm\|-lg el-btn-icon`. |
| Badge | `{% pill "positive" _("Succeeded") %}`; with a trailing icon `ui/components/badge.html` (`tone`, `text`, `icon`). Tones `positive`/`ok`, `negative`/`bad`, `warning`/`warn`, `urgent`, `info`, `neutral`, `brand`. A model's statuses: `@display(label={...})` (+ `ui_status_icons` on the admin). |
| Banner | `ui/components/callout.html`: `tone="default\|caution\|critical\|info\|ok\|promo"`, `heading`, `text`, `action`, `dismiss=1`. |
| Next step | `ui/components/next_step.html` with `ui.pages.NextStep(title, text, action, tone, progress=, percent=)`: the one thing to do, its button at the end; one step of several says how far along under its words ("3 of 5 stations checked", 13/18 `--text-2`) with a 6 px bar at `percent`, a `progressbar` named by the title. |
| Setup banner | `ui/components/setup_banner.html`: `title`, `next_label`, `next_href`, `all_href`, `dismiss`. |
| Card / module | `unfold/components/card.html`; `.el-card` (`.el-card-head`, `.el-card-body`); cards on grey: `.el-offset`. |
| Tabs | `<nav class="el-tabs">` of links, the current one `aria-current="page"`. |
| Segmented control | `ui/components/segmented.html`; in a form `components.inputs.SegmentedControl`. |
| Menu | `ui/components/menu.html` with `ui.pages.MenuItem(label, href=, icon=, shortcut=, hint=, danger=, separator=)`. |
| Tooltip | `data-tip="…"` on the element (js/components/tooltip.js: one shared label, below it); name an icon-only one with `aria-label` too. |
| Accordion | `ui/components/accordion.html` (`items`: title, text, open) or `accordion_item.html` rows. |
| Task list | `ui/components/task_list.html` (`tasks`: title, status `todo\|doing\|blocked\|done`, text, href, children). |
| Empty state | `ui/components/empty_state.html`: `icon`, `title`, `text`, `learn_more`, `action`; `section=1` for the dashed kind. |
| Spinner | `ui/components/spinner.html` `size="sm\|md\|lg"`; in a button, `aria-busy="true"` or htmx's request turns its icon into one. |
| Avatar | `ui/components/avatar.html`: `name`, `size=24`, `account=1`. |
| Kbd | `<kbd class="el-kbd">K</kbd>`; on a button `kbd="N"` (hidden on phones and touch screens, `(hover: none)`: any kbd in a button); a chord `<span class="el-chord"><kbd>c</kbd><kbd>i</kbd></span>`. |
| Widget card | `ui.dashboard.register_widget(...)` (ui/dashboard/); drawn by `themes/base/templates/ui/dashboard/widget.html`, skeletons `themes/base/templates/ui/dashboard/skeletons/{metric,chart,list}.html`, rows `.el-wlist`. |
| Toast | `ui/components/toast.html` (from Django messages; `ui/utilities/toasts.py` for one with an action). |
| Dialog / drawer | A link opens its href in one: `<a href="…" data-ui-drawer>` or `data-ui-dialog` (`data-ui-size="sm\|md\|lg"`; `ui.containers.opens(kind, size)` gives the attributes; a new tab or no JS gets the page). The view answers `X-UI-Container` requests with `{% component "ui/containers/frame.html" with title= summary= eyebrow= size= action= submit= danger= foot= guard= %}` (body as children) and a form post with the form again (422), `saved()` (close + re-render), `created(obj)` (a picker selects it) or `go(url)`. In JS: `openContainer(kind, url, {opener})` (`js/components/containers.js`). Unfold's modal (`#modal-content.el-dialog`) stays for import and export; `ui/components/drawer.html` for a static drawer. |
| Editor | `ui_editor = "document"` on the admin (ui/editor.py): `ui/editor/editor.html`, `form.html`, `lines.html`, `line.html`, `preview_frame.html`, `review_dialog.html`; previews extend `ui/editor/document.html`. |
| Wizard | `ui_wizards` + a `ui.wizard.Wizard` (ui/wizard.py): `ui/wizard/body.html` (a container frame), `_step.html`, `summary.html`; `wizard_action()` for the record's actions. |
| Derived document | `.el-derived` form > `.el-derived-body` > `.el-derived-sec`s, `.el-derived-foot`; the items table `.el-derived-table` inside `x-data="elDerivedTotals"` (`data-currency`, `data-base`; rows `data-derived-row data-unit`, `[data-derived-pick]`, `[data-derived-qty]`, `[data-derived-amount]`; outputs `[data-derived-total]`, `[data-derived-minus]`, `[data-derived-after]`; `[data-derived-summary]`, `[data-derived-submit]`). |
| Pending toast | `data-ui-pending="Duplicating…"` on a form or its submit button (`js/components/pending.js`). |
| Dirty form | `<form data-dirty-guard x-data="elDirtyForm">` with `[data-dirty-save]` and `[data-dirty-cancel]` buttons (Cancel may be `type="reset"`: it works without scripts), and `{% include "ui/components/leave_guard.html" %}` once on the page (`leave=_("Leave settings")` renames its button). `data-dirty-start`: came back with errors (an htmx 400 answer to the form's own request is swapped in; it keeps the starting values of the form it replaced); `[data-dirty-errors]` hide on Cancel; `data-dirty-skip` on a link or form that never asks. In a component's own JS (`js/components/dirty_form.js`): `isDirty(scope)`, `confirmLeave(scope)` → a promise of true (nothing changed, or the person chose to leave) or false. A native modal `<dialog>` (`dialog.el-leave`, `themes/base/css/components/dirty-form.css`, unlayered to beat Unfold's `dialog` rules). |

## 10. Data tables

- **Toolbar**: view tabs → (search input with "Search by name, email, etc." across, "Filter", Table settings) →
  filter pills. Views, filters, sorting and rows per page live in the URL as plain Django lookups
  (`?status__in=succeeded,refunded&created__date__gte=2026-12-05`).
- **Search** is instant (debounced, `?q=`): the old rows stay while the new ones come (the magnifier turns into a
  spinner), the matching words are marked in the rows, ✕ clears it.
- **Table settings** (the sliders icon): "Wrap cells", the columns as boxes that apply at once and drag into another
  order (the first stays first), rows per page (`ui_per_page_choices`, with the list's own), "Reset to default"; per person.
- **Header**: 40 px, 12/20 600 `--text-2`, padded 16 px, sentence case, no background, 1 px divider below; a sortable column shows a
  small ⇅ on hover and ↑ / ↓ when it is the sorted one. Sticky under the top bar on long lists.
- **Rows**: 44 px (32 compact), 14/20, cells padded 16 px, 1 px `--border` divider, hover `--row-hover`, **the whole row opens the
  record** (a real link on the first cell, so it can be opened in a new tab). Selected: `--primary-soft`.
- **Width** (Stripe's Transactions): columns keep their natural width and nothing wraps; long text stops at 300 px,
  an email at 250, with "…" and the whole value as the title (`.el-dt-clip`, the key column too unless it is a
  number). Narrower than the frame, the **primary column** (the record's name, a post's title: the key column when
  its value is text, else the first text column; `ui_primary_column` names another, False none) takes what is left,
  from 10rem (less than its one line of 300 px: it makes no table scroll), its text wrapping to 2 lines
  (`ui_primary_lines`, 1-4) before "…", so the table fills the page with no empty band at its right; without one,
  the last column (the row's "…") takes it. Wider (too many columns: hide some by default,
  `default_hidden_columns`), the table scrolls sideways inside its frame (the scrollbar under the rows) with the
  tick boxes and the key column staying put.
- **Columns** (each type as Stripe's Payments, Invoices and Subscriptions tables, 14/20 in `--text`, 16 px either
  side): the key column first (the record's link, 600; an amount there is 600 with its currency code after it in
  `--text-2` at 400, "€24.00 EUR"); other amounts and counts right-aligned at 400, header too (`is-num`;
  `@display(formatting="price")` marks a method column as an amount); the status badge; IDs and numbers 12 px mono
  in `--text-2` in Stripe's chip (`.el-mono`: 26 px, `--bg-sub`, a 1 px `--border`, radius 6, padding 2 6); text, names and emails left; dates left (a date field without a time: "25 Dec"); a
  related record (email, linked),
  date in the project's format ("24 Feb, 10:44"; the year only when not this year), then the row's quick actions:
  "Edit" (the record's form in the drawer, for whoever may change it) and the "…" menu (32 px icon buttons, shown
  on hover or focus, always on touch screens; "…" opens: Open, the admin's row actions, Copy ID, destructive last;
  the list has one menu, filled from the server when a row's "…" opens: `ui/list/row_menu_host.html`, elRowMenu,
  `<object>/row-menu/`).
  Numbers right-aligned.
- **Selection**: a 40 px checkbox column (48 on touch screens), always there in the header (select all) and every row: a 16 px box, radius
  4, `--bg-sub` with a 1 px `--border-strong` border, accent with a white check when ticked (hidden on phone cards);
  a dark bar floats at the bottom centre (`--toast-bg`, white, radius 12: "3 selected · Select all 844 | Export · Delete | ✕"; Esc clears).
- **Empty cells** show "—" in the text's colour (`get_empty_value_display`, unless the admin or its site chose another).
- **Pagination** (Stripe's): under the table on the left, "‹ ›" (ghost 28 px buttons, disabled where there is no
  previous or next page), then "1 – 20 of 844 results" in `--text-2`. Cursor-like: no page numbers. Rows per page in
  Table settings. "‹ ›" turn the page as a page change does (§6 "Page change"): the next rows show at the page's
  top, fading in (their skeleton rows too, after 150 ms); Back returns to where the person was.
- **Export** (a dialog, md; Stripe's 07): a white header with a divider (the title, what it covers as the summary:
  the view's rows, with its search and filters), the fields on `--bg-sub`, a white footer with a divider (Cancel,
  Export ⌘↵). The fields: "Time zone" (the project's, "Europe/Berlin (UTC+01:00)", the default, or UTC; absent on a
  project in UTC); the format; the date range as radios with their dates in `--text-2` ("Last 7 days  5 Dec–11 Dec",
  the year only when not this one; All, Custom with the date range control); "Columns": a select "Default (5)" (the
  visible ones) or "All columns (12)" with the column names as plain text under it, or "Custom" (boxes grouped by
  the record's sections, each with "Select all"). Date-time columns are in the chosen zone and say so ("created
  (UTC)"); CSV streams.
- **Import** (a dialog, lg): step 1 the file (drop zone, format, template files, what goes in each column), step 2
  the preview with Back and "Confirm import" in the same dialog; the file's problems come back in it (422).
- **Horizontal overflow**: the table scrolls sideways inside its card, its scrollbar visible under the rows (before
  the pagination), with inset edge shadows; the tick boxes and the first column stay put.
- **States**: skeleton rows (8, bars of varied width) while loading; empty with no data → the empty state with the
  create action; empty because of a search, filters or a view → a grey panel (`--bg-sub`, radius 8) in the table's
  place: "No results" / "Try searching by ID, description or email." and "Clear all" (back to the view as saved),
  never the create action; error → a critical banner above the table with "Try again".
- **Phone**: the header is Stripe's app's: the title on the left (a long one wraps in its column), the icon buttons
  and a compact 32 px "+" (the primary, its words kept for screen readers) on the right of the same row, the summary
  under them; rows become stacked cards (key value + status on top, two secondary facts below, chevron), the tabs
  scroll sideways, the toolbar is search (its placeholder ends in "…" where it doesn't fit) + "Filter" (a bottom
  sheet); Table settings stay on wider screens.
- **Touch screens** (`pointer: coarse`): the 32 px look stays, but every button, tab, pager chevron, row "…" and tick
  box answers a 44 × 44 area (an invisible centred `::after`, `max(100%, 44px)`; the tick box's label), never
  overlapping a neighbour's: 32 px buttons 12 px apart, 28 px ones 16 px apart, rows and the header 44 px tall.
- **On a record page** (related records, inlines): the compact kind (`.el-dt-mini .el-dt-related`): the same header
  and rows, at most five, no toolbar, no pager; "N results" under it opens the full list filtered by the record, the
  "…" shows on hover or focus. Its rows come from the related admin's own queryset, in one query, with its columns.
- **Ordered list** (a record's rows in an order of their own: a station group's stations; `ui_related` with
  `order_field`, ui/related_lists.py): every row, no "N results". A row's grip (`--text-3`, 24 × 32, 32 × 44 on touch)
  drags it: the row lifts (`--raised`, `--sh-2`) and follows the pointer, the rows it passes slide out of its way
  (160 ms), the page scrolls by itself near the window's edges, faster the longer it stays; on the focused grip ↑ ↓
  move it, Home / End to either end, each move said aloud. While the order differs from the saved one the dark bar
  says "Order not saved" with Cancel and "Save order" (accent), "Add" waits and leaving asks first; one POST saves it
  and the page re-renders, the focus back on the moved grip. With `remove`: a box per row and in the header, the bar
  "2 selected · Remove | ✕" (Esc), "Remove 2 stations?" names them in a small dialog (Cancel focused; it keeps the
  boxes ticked) and says the stations themselves stay. "+ Add station" under the rows opens the add form in a dialog
  (the record locked, only stations not in it yet, the new row last). `.el-ordered`, `.el-grip`, `.el-dt-place`,
  `.el-ordered-bar`, `.el-ordered-add`; `elRelatedList` (js/components/related_list.js).

**Built as** (every list of a `SuperAppModelAdmin`; options in themes/dashboard/CLAUDE.md "Lists and records"):

- `ui/admin.py` `UIChangeList`: `ui_tabs` (alias `ui_views`: "All", `ui_quick_filters`, `ui_views`, the person's
  `SavedView`s; `ui_current_tab`, `ui_dirty`; with `ui_view_counts` every view's count in one conditional-aggregation
  query, cached `ui_count_cache` seconds under a key made from the scoped query, only when counting was slow),
  `ui_filters` / `ui_pills` / `ui_clear_filters`, `ui_table`, `ui_pager`, `ui_any_rows`; every foreign key in
  `list_display` joined when `list_select_related` isn't set.
- `ui/list_views.py` (tabs, "+ Save as", rename / delete / order: POSTs to the list, the person's own views only),
  `ui/filters/` (`fields.py`: `DateFilter`, `NumberFilter`, `ChoicesFilter`, `BooleanFilter`, `TextFilter`,
  `RelatedFilter`, Django `FieldListFilter`s writing plain lookups; `popover.py`: what the popover and pills show),
  `ui/columns.py` (Table settings: `ColumnChoice` hidden, order, wrap), `ui/list_export.py` (the export's time
  zone, range, column groups, streamed CSV).
- `ui/table.py` `build(cl)`: `Table` of `Column` / `Row` / `Cell`, kinds `check`, `key`, `status`, `number`, `date`,
  `bool`, `text`; `short_date` (the language's DATETIME_FORMAT without this year), `row_menu` (Open, the admin's
  row actions, Copy ID, History, destructive last).
- Templates `ui/admin/change_list.html` (partials `ui-views`, `ui-tools`, `ui-pills`, `ui-results`: a search, a
  filter or a tab swaps only the results, the rest out of band), `ui/list/` (`views.html`, `filter.html`,
  `filter_row.html`, `filter_field.html`, `pills.html`, `table_settings.html`), `results.html` (`table.el-dt` in
  `.el-dt-scroll`; the row's quick actions `.el-dt-quick`), `pager.html` (`.el-dt-pager`, `.el-dt-pg`, `.el-dt-viewing`), `bulk_bar.html`
  (`.el-dt-bulk`), `list_empty.html` (`.el-dt-noresults`, `.el-dt-empty-state`), `list_notice.html`,
  `export_container.html` / `export_form.html` / `export_body.html`; `ui/components/row_menu.html`.
- `themes/base/js/components/data_table.js`: `elDataList` (selection, bulk bar, skeleton after 150 ms, "Try again"),
  `elListSearch`, `markMatches`, `elNotice`, `initTableEdges` (edge shadows); `filters.js` (`elFilterPop`,
  `elFilterField`), `list_views.js` (`elViews`, `sortable`), `table_settings.js` (`elTableSettings`),
  `exchange.js` (`elExportFields`); CSS in `themes/base/css/components/list.css` (`.el-dt*`, `.el-vtab*`, `.el-ccard`,
  `.el-xp*`), `filters.css` (`.el-filter*`, `.el-fpill*`), `columns.css` (`.el-tset*`) and `detail.css`.
- Density: `html[data-density="compact"]` sets `--row-h` to 32 px. The header sticks under the top bar only while
  the table fits its width (a table that scrolls sideways keeps its header in place).
- Unfold's own list (`ui_list = False`): the same header, rows, hover and selection from the tokens
  (`themes/base/css/unfold-skin.css`, `#result_list:not(.el-dt)`).

## 11. Forms and inputs

- **Field anatomy** (`themes/base/templates/ui/forms/field.html`, every admin form in a container): label above (14/20
  600), help between label and input (12/16 `--text-3`), the input, then the error under it: a 1 px red ring
  (`--ring-danger`), ⚠ and a 12/16 message in `--danger-text`, the input `aria-invalid` and `aria-describedby` its
  message. The first error gets focus and scrolls into view; editing a field clears its error; errors that belong to no
  field are a banner at the top. "(required)" after the label only when a form mixes required and optional fields; on a
  phone the optional ones carry an "Optional" chip instead (12/16 500, `--bg-sub`, radius 4).
- A fieldset with `classes=("collapse",)` is an accent "<Name> ▾" disclosure, closed until opened or one of its
  fields has an error. Fields that can't change (read-only on an edit, a parent's locked key) are a locked strip at
  the top (labels and values with a lock), never greyed inputs. Dates and times are the browser's own fields
  (`DateInput`, `TimeInput`, `SplitDateTimeInput`).
- While it saves the primary shows its spinner and the form is disabled; `⌘↵` (Ctrl ↵) submits.
- **Field**: 32 px (in drawers and dialogs too), radius 6, `--ring` (1 px `--border-strong` + hairline shadow), padding 0 10,
  14/20 `--text-body`; hover `--ring-hover`; focus `--ring-primary` + `--focus`; invalid `--ring-danger`; disabled
  `--bg-sub` with `--text-3`. 16 px text and 44 px boxes on touch screens. A widget with a box of its own round an
  input is one field: an autocomplete's (select2) container and Unfold's file box take the ring, the focus and the
  invalid ring, and what is inside (the search box among the chips or atop the dropdown, the file's name) draws
  nothing; each list of the two-box selector shows them in its panel's border (`unfold-skin.css`). An autocomplete
  is 32 px too (Unfold's is 38), and so is the "⋮" beside a related field on a form page; a multiple's chips are the
  tags' (24 px, `--tag-bg`, 13/500, "×" first), 4 px apart, each row 28 px more. The two-box selector's panels are
  on the tokens in both modes: `--raised`, `--border` lines, `--text-body` rows without stripes, a picked row
  `--primary-soft` with `--primary-text`. An autocomplete's dropdown too: `--raised`, `--border` lines, a `--bg-sub`
  search box, `--text-body` options, the highlighted one `--primary-soft` with `--primary-text`.
- **Inputs in components/inputs/** (one row each with an example: [components/README.md](../../components/README.md)):
  affixed text `AffixInput` (prefix/suffix "€", "%", "https://"), search `SearchInput` (icon, clear, `/`), currency
  `CurrencyInput` and `CurrencyAmountWidget` / `CurrencyAmountField` (amount + currency code, right-aligned
  tabular), `PercentInput`, `DateInput` and `DateRangeWidget` / `DateRangeField` (presets: Today, Last 7 days, Last 4
  weeks, Last 3 months, Month to date, Year to date, All time), `SelectInput` (native with a chevron; searchable from
  12 options), searchable combo `ComboSelect` / `ComboSelectMultiple`, `SwitchInput` (instant settings only),
  `CheckboxInput`, `RadioCards` and `CheckboxCards` (title + description, an icon and an amount per choice), `SegmentedControl`, tags
  `TagsInput` / `TagsField`, colour `ColorInput` / `ColorField` (swatches + hex), one-time code `OTPInput` (6 boxes,
  paste fills all), `FileDropInput` (dashed zone, list with progress), `AutoTextarea` (grows, with a counter).
  A field's label, "Optional", error and help: `themes/base/templates/components/inputs/field.html`.
- **Date range** (Stripe's period picker; `DateRangePickerField`, or `date_range_picker()` + the template
  `components/inputs/date_range_picker.html` outside a form; Alpine `elDateRangePicker`, CSS
  `date_range_picker.css`): a 28 px pill chip "Date range | Last 7 days ▾" (label 13/16 600 `--text-2`, a 1 px
  divider, the value in `--primary-text`) → a popover (radius 12, `--pop`): a periods column (132 px, rows 28 px,
  the chosen one on `--brand-bg` in `--primary-text`; the list is chosen per use), Start / End date fields (typed in
  the reader's date order), two months (‹ › at the outer corners; day circles 32 px in 40 px cells; the ends filled
  `--primary`, the band between them `--brand-bg`, today bold, days after today disabled unless `allow_future`), a
  hover preview after the first click, then Clear (secondary) · Apply (primary). Nothing changes until Apply; the
  chip then reads the period's name or "1 Dec 2026 → 8 Dec 2026"; the dates travel as ISO in the query string.
  Inline (one month, no chip or footer) inside a filter popover; a bottom sheet with one month on a phone.
- Group related fields in sections with a 16/24 heading; two columns only for short pairs (city / postcode).
- Validate on submit (Django's form), never while typing; keep what was typed. A row's form inside a drawer checks
  its required fields on Next; the whole form is validated when it is saved.
- The primary button says what happens ("Add customer", "Update customer"), pending while it saves; Cancel is
  secondary.

## 12. Charts

Server-rendered SVG ([components/charts/](../../components/charts)), drawn from tokens, no chart library on the
page: `LineChart`, `AreaChart`, `BarChart`, `Sparkline`, `MeterChart`, `DonutChart`, `MetricCard` and
`ChartSkeleton`, fed `Series` and read through a `Format`; `{% load ui_charts %}{% chart obj %}` or `{{ obj }}` (one
row each with an example: [components/README.md](../../components/README.md)). Series colours are `chart-1` …
`chart-6` and `chart-compare`.

- **Line**: 1.5-2 px stroke `--chart-1`, rounded joins; a dashed `--chart-compare` series for the previous period;
  faint horizontal gridlines (`--chart-grid`), y-axis labels on the **right** in caption grey ("$1.5K"), x labels
  only at the ends or every few ticks; the live point as a dot with a soft halo.
- **Area**: the line plus a fill fading from 16 % to 0.
- **Bars**: stacked or grouped, 2 px radius on top, 4-8 px gaps; hover highlights the column with `--chart-band`
  and puts the x label in a pill. The x labels are the ends and a few between, the middle ones hidden under 420 px;
  a chart in a narrow column names its own (`x_ticks`: indexes, or {index: text}), shown at every width, the first
  and last inside the plot's edges, the tooltip keeping the category's name.
- **Tooltip**: `--raised`, `--pop`, radius 8: header (the date, 12 600), a row per series (colour square, label,
  value right, tabular), a divider and "Total".
- **Sparkline**: 24-32 px tall, no axes, in KPI cards and table cells.
- **Meter**: one bar of segments with a legend of colour squares, values and shares. A **breakdown**
  (`MeterChart(rows=True)`, Stripe's "Payments" widget): a 16 px bar, then a row per part between dividers (a 10 px
  colour square, the label in `--text`, the value 600 on the right), no shares.
- **Metric card** (Stripe's "Your overview"): title 16/24 600 with an (i) tooltip and the change as a 20 px badge
  beside it (+2.45 % on `--ok-bg` / `--ok-fg`, −0.34 % on `--bad-bg` / `--bad-fg`, "+∞" from a previous value of
  zero, grey when flat); the value 20/28 400 with "€14,775.00 previous period" 14/20 `--text-3` beside it; the chart
  16 px below, its y labels only at the ends (`LineChart(y_axis="ends")`: the highest at the top left, the lowest just
  above the baseline, which runs under them; the line starts after them); the foot "View more" (accent, 500) left and
  "Updated 06:23" (`--text-3`) right, no rule above. Selectable cards get a 2 px accent border.
- Fixed height in every state (e.g. 180 px); legends as colour squares; never a pie with more than 5 slices.

## 13. Feedback and states

- **Order**: loading → error → empty → content. A page never shows blank: the shell and the page's skeleton paint
  first.
- **Toast** (result of the person's own action, when they can't see it where they are), as Stripe's: `#414552`
  (a raised zinc in dark mode), white 14/20 at 400, radius 4, its medium shadow, 8 px above the bottom, centred; a
  white ✓ in a circle (a coloured ⏱ pending, ⚠ caution); an optional action as its own segment at the end
  ("Product created | View product"); no ×, it leaves by itself; under 30 characters
  ("Payment refunded"). 4 s, 6 s with an action; hover pauses. Adding needs none (the new record's page opens); an
  edit saved in a drawer or a dialog (a section, one field, Metadata) says "Changes saved" while the page shows the
  change in place; a dialog opened from a list row says what it did ("Payment refunded").
- **Banner** (persistent condition): at the top of what it concerns; critical only when something is broken.
- **Inline** (one field or one row): next to it.
- **Confirm** before anything costly or irreversible: a small dialog (368 px) naming the thing ("Delete customer
  Jane Diaz?"), what happens ("This also deletes 3 invoices." "This can't be undone."), Cancel (focused) + a
  destructive button repeating the verb ("Delete customer"). Something that can be undone (archive) gets the
  accent button and a sentence of what it hides ("Archived products can't be sold.").
- **Errors** say what failed and what to do ("The payment provider didn't answer. Try again in a minute.").
- **Saving as you go** (an editor with autosave): the top bar says "Saving…", then "Draft saved at 14:20", or "Couldn't
  save. Check the highlighted fields." with the fields marked; never a toast. Leaving needs no question.
- **Pending** (a request whose result opens elsewhere: Duplicate): a pending toast with a spinner ("Duplicating…")
  until the next page.
- **A step that can't run** (a wizard on a record in the wrong status): the drawer says why in a critical banner and
  offers no Next; the record's action shows disabled with that reason as its tooltip.
- **No results** (a search or filters that leave nothing): a quiet grey panel where the content was, "No results",
  what to try, and one way back ("Clear all"); never an empty-state illustration or a create action.
- **Dashboard widgets** load one by one as fragments: each shows the skeleton of its kind at its final size until its
  numbers arrive (the first six with the page, the rest as they scroll into view); one with nothing to show keeps its
  card and title with its empty sentence over a shaded chart of its kind; one the person may not see is never drawn.

## 14. Notifications

- The bell in the top bar with an accent dot while anything is unread; it swings once when a new one arrives.
- Panel: 450 px popover from the bell, `--pop`, radius 8: header "Notifications" 18/28 600 with "Mark all as read",
  then count cards (All · Action required · Updates); rows (padding 16 × 24): title 14 600, body 14 `--text-2`,
  time caption, accent unread dot on the right, the whole row a link; dividers. Footer link "View all".
- Kinds: **action required** (something must be done: a failed payout, a verification) and **updates** (news,
  completed jobs). Action required sorts first.
- A full page lists them with the same count cards, read/unread, and a per-kind preference on the settings page
  (in-app, email).
- **Where it lives.** Apps create them only with `notify(recipients, title, *, body, kind, level, link)`
  (`notifications/services.py`); `kind` is `action_required` or `update`, `level` `info` / `success` / `warning` /
  `critical` (a critical "action required" shows its badge red, otherwise amber). The bell is
  `themes/base/templates/ui/shell/notifications.html` (Alpine `elBell`, `themes/base/js/components/notifications.js`),
  its body `notifications/panel.html` from `admin:notifications_panel`, rows `notifications/_row.html`, count cards
  `notifications/_cards.html` (`.el-ncard`), the page `admin:notifications` (`NotificationsPage`). Styles:
  `themes/base/css/components/notifications.css` (`.el-bell`, `.el-bell-dot`, `.el-bell-pop`, `.el-notif-row`).
- **Live, without websockets.** Every 30 s while the tab is visible the bell asks `admin:notifications_poll` with
  the state it has as `If-None-Match` (ETag `<unread>-<newest id>`): 304 while nothing changed; otherwise the dot
  and the button's label out of band, a toast per new one (at most 3), and `ui-notified`, which swings the bell.
  The poll is not activity (`X-UI-Live`): it never keeps an idle session alive.
- Opening a row marks it read (a POST that outlives the page, `admin:notifications_read`); a row without a link is
  a button that marks it read in place. A × beside each row (28 px, on hover or focus; always, 40 px, on a touch
  screen; `.el-notif-item`, `.el-notif-x`) dismisses it: `admin:notifications_dismiss` removes it and draws the panel
  (with the bell's new state) or the page again. A phone shows the panel as a sheet under the top bar, full width.

## 15. Settings

- **Index**: the title "Settings", no breadcrumb (it is the root), then sections ("Personal settings", then each
  group's heading) of cards in a 3-column grid (2 on a tablet, 1 on a phone, 12 px gaps, 40 px between sections):
  a 32 px icon tile (`--bg-sub`, radius 20 %, the icon in the accent; it melts into the card on hover), the title
  16/24 700 in the accent, a description of two lines at most; the whole card is a link, transparent, `--bg-sub` on
  hover (320 ms). Our search at the top filters the cards (Stripe has none on the index; its global search finds
  settings, and so does ours: "Go to" results as breadcrumb paths, "Settings › Mail").
  Ours: `admin:settings` (`SettingsIndexPage`, `admin_portal/settings_groups/index.html`; `.el-set-card`,
  `.el-set-card-ic`); the search filters as you type (`elSettingsSearch`) and is a `?q=` GET without scripts. The
  palette's results: `search.py` `_settings_pages` from `settings_groups.views.settings_links(user)`, only the pages
  the person may open.
- **A settings page**: the breadcrumb "Settings" (ancestors only, never the page; a deeper page lists each
  ancestor, "Settings › Billing"), the 28/36 title, one line under it, then sections: a 16/24 heading and its description on top, then rows with the label on the left (a 340 px
  column, 240 px on a tablet, above the control on a phone) and the control on the right (480 px at most; help or
  the error under it), 1 px hairlines between rows. A group with several independent areas gets tabs that are links
  with their own URLs (none needs them yet).
- **Personal details** (Stripe's page of that name; `admin:settings_profile`), Stripe's measures: no cards, 32 px
  between sections (with the list's 8 and a row's 16: 56 px of white from one section's last line to the next
  title). Each section has its 20/28 700 title, an optional 14/20 `--text-2` line under it, and its actions on the
  right of that row, centred on the heading: Stripe's small outlined buttons, 28 high, 14/20 600, 8 px a side, a
  12 px icon before the label ("✎ Edit" opens the section's form in the dialog, "+ Add passkey", "Sign out all other
  sessions"; a destructive one filled red, "Disconnect Google account"; an inline section's "Save" waits disabled
  until it changes). 16 px from the title's row to the body. The body is a list 800 px wide (8 px above and under) of
  label / value rows, each 16 + 28 + 16 (60 px apart): the label in a 208 px column (196 px and 12 of padding), 14/20
  500, with an optional 12 px (i) tooltip; the value 14/20 with its hint and badge; a row's action at its end, except
  in a section edited in the dialog, which offers its rows' actions there under its fields (Stripe's User: one
  "Edit"). Or the record page's compact table (12/16 600 headers, a sortable column's header a link with its arrow,
  hairlines between rows, badges after the first cell, the "…" menu at the end and always in sight, as Stripe's (other
  tables bring it in on hover); on a phone each row is its first
  cell over the others, each named), or an inline form (the same rows, a 240 px select), or a section's own body (a
  connected account: a 40 px round picture or initials, the name 600 over the email). A line with links may end it
  ("Recovery codes: 8 left. View codes · Generate new codes"). Confirmations open in the small dialog. On a phone a
  row's label goes over its value (12 px above and under) and the title row's buttons are 40 high. The portal's
  sections are User (Name; the sign-in name when it isn't the email; Password with its (i); Email: read only; no line
  under the title) and Language (when the project has more than one); other apps register theirs
  (`settings_groups/profile.py`: order, permission, visibility, actions, rows, table, note, a form, `expand` for one
  per thing, `image_sources` for its pictures), a section under a taken key replaces it, and an app adds rows and
  title-row actions to another's section (`extend_profile_section`): a row with the key of one of the section's own
  takes its place (the authentication component's Password and Email, with "Change password" and "Change email" in
  User's dialog).
- **Three ways to save**, never mixed in one section:
  1. **Per section** (a group's page): at the end of each section a right-aligned Cancel and Save (small,
     28 px; 40 px on a phone), both disabled until that section changes; Cancel puts its values back; Save posts only
     that section and a toast says so ("General saved."). Errors show under their fields in that section, with
     "Couldn't save" beside its buttons. No sticky bar, no "Unsaved changes" text. Leaving with a changed section
     asks first (§9 "Dirty form", the button says "Leave settings").
  2. **At once** (Appearance, Notifications, any single choice): radio tiles, boxes, a select or a switch apply when
     changed, with a "Saved" toast ("Couldn't save" puts the choice back); without scripts, a Save.
  3. **One "Save changes"** for a page whose controls drive a preview (none yet): a sticky bar at the bottom, white,
     `0 -6px 16px` shadow.
- **Locked**: without the change permission, the controls are disabled (grey `--bg-sub`, `--text-3`), each row with
  a tooltip saying why ("Ask an administrator to change this."), and a callout on top: "You can view these settings.
  Ask an administrator to change them." No buttons. (A value set by the server's configuration would say "Set by the
  server configuration"; settings groups have no such fields yet.)
- **Ours**: a group's page `admin:settings_group` (`SettingsGroupPage`, `group.html`, a form per fieldset
  `_group_section.html`: `_section=<n>`, htmx swaps only it, target `section-<n>`), Personal details
  `admin:settings_profile` (`profile.html`, a section each `_profile_section.html`, target `section-<key>`; a
  section's form at `admin:settings_profile_edit`), Appearance `admin:settings_appearance`, Notifications
  `admin:settings_notifications` (`personal_pages.py`; `admin:settings_personal` goes to Personal details); rows `_row.html` (label, control, hint or errors, `locked`) and
  `_field.html` (a bound field as a row; a checkbox with its help beside it), the buttons `_section_actions.html`
  (`data-dirty-cancel`, `data-dirty-save`). Styles in `themes/base/css/components/settings.css`: `.el-set-page`,
  `.el-set-section`, `.el-set-head`, `.el-set-rows`, `.el-set-row` (`-label`, `-control`), `.el-set-actions`, the
  tiles `.el-set-tiles` / `.el-set-tile` with their pictures `.el-set-art-<value>` (Light, Dark, System half and
  half; Comfortable and Compact lines), the notification matrix `.el-set-table`, Personal details' `.el-pro-sec`,
  `.el-pro-head` (`-heading`, `-title`, `-desc`, `-actions`), `.el-pro-list` / `.el-pro-row` (`-label`, `-value`,
  `-act`, `.el-pro-info`), `.el-pro-table`, `.el-pro-empty`, `.el-pro-note`, `.el-pro-fields` and a dialog's choices
  `.el-pro-choices` (choice cards that are links). Yes/no fields of a group are
  checkboxes: they apply with their section's Save. At once: `elInstantForm` (`js/components/settings.js`), each row
  `hx-post` to its apply URL with `hx-params` naming its one field; mode, density, motion and page width go on
  `<html>` at once.
- Personal: personal details (the name, how you sign in, the language, and the sections of other apps: passkeys,
  two-step authentication, sessions), mode (light / dark / system), density, motion, page width (Centred, Stripe's,
  the default; or Full width: every page as wide as a list, `html[data-page-width="full"]`), notification
  preferences; the project's theme is shown, never chosen here. Account-wide settings need the permission and are recorded in the
  audit trail.
- Personal details never change how a person signs in on their own: the portal's Password and Email rows are read
  only, with "Change in account settings" (in User's dialog) to the account pages, and an app's rows lead to its own
  flows, which confirm who is asking, so a stolen session can't take the account over.

## 16. Copy

- **Voice**: plain, calm, specific, active, second person. Say what something does, not how great it is.
- **Sentence case** for every title, label, button, tab, column and menu item. Proper nouns keep their capitals.
- **Buttons**: verb + noun ("Add customer", "Send invoice", "Export payments"); one word when obvious (Save,
  Cancel, Done, Delete). No punctuation, no "Click here", no "Submit", no "Get started".
- **Titles**: nouns for places ("Customers", "Payouts"), never "Manage …" or "Home" inside an app ("Overview").
- **Empty states**: title states what's missing and ends with a period ("No customers yet."); a description under
  14 words on when data appears ("Customers appear here after their first payment."); the action echoes the title
  ("Add customer").
- **Errors**: what happened + what to do; never blame ("That email is already used by another account. Use
  another one or sign in.").
- **Toasts**: under 4 words, past tense ("Invoice sent", "Changes saved").
- **Confirmations**: a question naming the thing ("Delete 3 customers?"), the consequence in one sentence, the
  verb repeated on the button.
- **Numbers**: currency with its symbol and code where currencies mix ("€24.00 EUR"), thousands separators,
  percentages with one decimal at most in tables, short forms in charts ("$1.5K", "12.4M").
- **Dates**: in the project's formats (`FORMAT_MODULE_PATH`; the component's default is day first with a 24-hour
  clock in every language: "3 Jan 2026", "3 Jan, 15:25"). Stripe's rule on top: the year only when it isn't this one;
  relative for the recent past in feeds ("5 min ago"). A project that wants Stripe's US form ("Jan 3, 3:25 PM") sets
  its own `FORMAT_MODULE_PATH`.
- **Avoid**: exclamation marks, "please" in buttons, jargon, "simply/just", ALL CAPS, emoji.

## 17. Responsive

Mobile-first, fluid between: `sm 640` · `md 900` (the sidebar becomes a drawer) · `lg 1200` (the detail rail sits
beside the main column). A list grows with the window (unless an app centres it, §7); a record stops at a 1440 px
content box, other pages at 1280 (§7).

- Page margins 16 px under 900 px, 40 from there; titles 24/32 on a phone.
- Tables become cards (§10); count cards scroll sideways in one row; chips wrap; the toolbar becomes search + a
  "Filters" sheet; dialogs become full-height sheets from the bottom; drawers full width.
- Touch targets 44 px, no hover-only actions (the row menu stays visible), inputs 16 px font (no zoom on iOS),
  `env(safe-area-inset-*)` respected.

## 18. Accessibility

WCAG 2.2 AA: text 4.5:1 (large 3:1), controls and focus 3:1; every interactive element reachable by keyboard with a
visible focus ring (`--focus`); `aria-current="page"` on the active nav item; icon buttons labelled; tables keep
real table semantics (the phone cards are the same rows restyled); motion reduced on request; colour never the only
signal (badges carry words, deltas a sign).

## 19. Performance

The dashboard has to feel instant.

- One stylesheet and one script bundle, content-hashed (`?v=`), cached for a year; no web font in this theme (the
  system font); no chart library (SVG from the server); icons inline.
- The shell and page skeleton paint from the first response; boosted navigation swaps only the content (htmx) and
  keeps the shell; links the pointer rests on are prerendered.
- Slow parts (charts, counts, feeds) load as their own fragments after the page, each with a skeleton of its final
  size, each cached server side (per user where it differs) and sent with `ETag` so a repeat is a 304.
- Querysets use `select_related` / `prefetch_related`, list pages count once, and nothing in a template hits the
  database per row.
- Nothing per row that waits for a click: a list draws only each row's "…" button and fills one shared menu when it
  opens; its Filter popover and Table settings make their contents when first opened (`<template x-if>`); the row's
  icons are CSS masks. Payments (25 rows): 3,431 → 1,523 nodes, 332 → 178 KB.
