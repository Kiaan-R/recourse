# Recourse — Design System (Master)

> **LOGIC:** When building a specific page, first check
> `design-system/recourse/pages/[page-name].md`. If it exists, its rules
> override this file. Otherwise, follow the rules below.

**Status:** live, shipped in `recourse_app.py`. This is the **second**
design system this project has had. It supersedes the navy/serif/teal
system below (kept as history at the bottom, not to be reapplied) after
Kiaan flagged that version as "looks AI-generated" and ran a full Feature 0
visual-identity pass: `ui-ux-pro-max` skill consulted (again rejected, see
bottom), 5 rounds of phone-frame mockups reviewed and critiqued directly by
Kiaan, one approved direction ("Recourse Phone Calibrated"), then
implemented screen-by-screen into the real app and verified live via
`getComputedStyle`/`getBoundingClientRect`/`fetch`-driven state tests, not
just visual inspection.

---

## Product type & audience

Unchanged from the original system: a **civic/legal utility used at a
moment of stress**, not a SaaS or marketing product. Audience skews older,
disabled, includes unpaid family caregivers. The app opens directly into
Check a Denial — no hero/pitch page. Four tabs on the bottom now (Check,
Build, Explore, Rights), plus a hamburger settings panel.

## What changed and why

Kiaan's review process (verbatim highlights, full detail in `PROJECT-LOG.md`):
- Rejected serif/italic "editorial" typography outright — "keep it clean
  like apple font something that looks natural made by a large company."
- Rejected the desktop-card format — "remember this is a mobile app make it
  look like a mobile app."
- Rejected off-white/cream backgrounds — wanted grouped gray (iOS Settings–
  style) with white content cards on top, not a single flat canvas.
- Moved navigation from a top segmented control to bottom tabs — "for the
  app we will go the tabs on the bottom... whenever you present something
  for me it should be in the ios like view so the 4 tabs on the bottom and
  the hamburger for settings."
- Six-point calibration pass on the near-final mockup caught: false urgency
  (a 41-day deadline rendered in alarm-red), a colorblind-unsafe red/green-
  only signal on the two bold numbers, arbitrary-looking bullet colors, a
  too-subtle active-tab indicator, missing case-context on results, and a
  confident number undercut by a hedge ("by about..."). All six fixed —
  see the redundancy pattern below.

## Priority order (unchanged from the skill's own table, still applied in order)

1. Accessibility — contrast, touch targets, zoom tolerance, real labels,
   visible focus.
2. Touch & interaction — 44×44px minimum.
3. Layout & responsive — mobile-first, no horizontal scroll.
4. Style selection matched to product type.
5. Typography & color.
6. Everything else (animation, charts) — deliberately minimal.

## Tone

**Calm, sophisticated, trustworthy** — same as before, but now expressed
through elevation and restraint (grouped-gray canvas, raised white cards,
one ink accent) instead of an institutional-navy/serif idiom. Two bold
moments only (deadline count, odds percentage); everything else stays quiet
ink or muted gray so the two numbers that matter are unmistakably the two
numbers that matter.

---

## Typography

- **Font:** Geist, self-hosted as WOFF2 under `static/fonts/geist-{400,500,600,700}.woff2`,
  loaded via `@font-face` in `recourse_app.py` — zero third-party network
  call, same stance as the self-hosted Tesseract.js OCR. Fallback stack:
  `-apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif`.
- **One typeface, weight does the work.** `--font-serif` and `--font-sans`
  token *names* both point at Geist now (existing call sites didn't need
  touching) — there is no second display face. No italics anywhere; Kiaan
  flagged italic display type explicitly as reading as "vibe coded."
- The two bold-moment numerals (deadline count, odds percentage) are
  Geist 600 at 72–76px — the largest text in the app by a wide margin, on
  purpose.
- Base body size 16px minimum, line-height 1.5–1.6, sizes in `rem`/`px`
  chosen so 200% browser zoom reflows instead of clipping.

## Color

Every pair below is **computed**, not eyeballed (WCAG 2.1 relative-
luminance formula). Text pairs target ≥4.5:1 normal / ≥3:1 large
(18.66px+, or 14px+bold — covers the bold-moment numerals). UI-component
boundaries target ≥3:1. These are the live values in `recourse_app.py`'s
`:root` block — grep the file before trusting this table on anything
load-bearing.

| Token | Hex | Role |
|---|---|---|
| `--ink` | `#111113` | Headings, primary text, the single default accent |
| `--body` | `#3f3e43` | Body copy |
| `--muted` | `#6e6e73` | Captions, hints, secondary text, inactive nav |
| `--border` | `#75757c` | Form-control boundaries (needs 3:1) |
| `--line` | `#e4e4e8` | Decorative dividers, track backgrounds (no floor) |
| `--bg` | `#f2f2f5` | Page background — grouped gray, iOS-Settings-style |
| `--card` | `#fff` | Raised content surfaces |
| `--accent` | `#111113` | Ink itself is the accent now — no separate hue |
| `--accent-soft` | `#e7e7ea` | Accent tint background |
| `--good` | `#175c39` | Success / favorable odds |
| `--good-soft` | `#deeee3` | |
| `--warn` | `#8a5a0f` | Caution / less-favorable |
| `--warn-soft` | `#f3e8d6` | |
| `--deadline` | `#93291b` | **Reserved for genuinely urgent deadlines only** (critical/expired bands). Not a permanent alarm color — see state-dependent rule below |
| `--deadline-soft` | `#f8dfda` | |

**State-dependent deadline color (not static red):** the deadline clock
reuses `recourse_triage.py`'s existing `urgency_for()` day thresholds
(≤14 days = critical, ≤45 = soon, else normal) rather than inventing a
client-side rule. `critical` or `expired` → `--deadline`; `soon` → `--warn`;
otherwise → plain `--ink`. A 60-day deadline is not red. This directly
answers Kiaan's calibration note that a 41-day deadline rendering in alarm
red was "crying wolf."

**Colorblind-safe redundancy (not deferred — applies now):** color is never
the only signal on the two bold-moment numbers. Each carries an icon +
text badge (`Urgent` / `Act soon` / `Comfortable` for the deadline;
`Favorable` badge only when the odds band is favorable, otherwise neutral
ink with no badge) so a red/green-blind reader still gets the state from
shape and text. A dedicated colorblind *mode/toggle* is a separate,
deferred item — see Open items.

Verified pairs (all pass their required threshold; recompute before
reusing a hex in a new context rather than assuming):

| Pair | Ratio |
|---|---|
| ink / bg, ink / card | ~15.9:1, ~16.9:1 |
| body / bg, body / card | ~8.1:1, ~8.6:1 |
| muted / bg, muted / card | ~5.7:1, ~6.0:1 |
| border / bg, border / card (UI, needs 3:1) | ~3.3:1, ~3.5:1 |
| deadline / deadline-soft (badge text) | re-darkened to `#93291b` after an initial pick measured 4.08:1 against its soft background — see Anti-patterns |
| good / good-soft (badge text) | re-darkened to `#175c39` for the same reason |

**Rule:** any new color usage must be checked against this table before
shipping, not assumed. `--deadline` in particular: grep for it before
adding a new usage and ask whether the thing you're marking is actually a
deadline.

## Layout & elevation

- **Grouped-gray canvas, raised white cards.** `--bg` (`#f2f2f5`) is the
  page; every distinct content block is a `--card` (`#fff`) surface with a
  real shadow, not a flat divider. This is a deliberate reversal of the
  old system's "no cards inside cards" rule — see Anti-patterns below.
- **Two shadow depths, not one uniform value everywhere:**
  - Resting cards / `details.section` / `.case`:
    `0 1px 2px rgba(17,17,19,.04), 0 10-14px 22-28px -18 to -20px rgba(17,17,19,.25-.3)`
  - Topbar / bottomnav (edge elevation, directional): a single offset
    shadow (`0 1px 0 var(--line), 0 10px 24px -18px …` for topbar; `0 -8px
    24px -18px …` for bottomnav) instead of the card shadow, since these
    sit at a screen edge, not floating mid-page.
- **Bottom tabs, not top.** Four tabs (Check, Build, Explore, Rights) live
  in a `.bottomnav` at the bottom of the screen; the active tab gets a
  raised `--accent-soft` pill behind its icon (`.navicon`), not just a
  color change — this fixed Kiaan's "Build tab looks disabled" note, where
  the old active-state signal was too subtle to read as selected.
  Settings lives behind a three-line hamburger icon in the topbar, not a
  fifth tab or a gear icon.
- **Tab track:** the `.tabs` control (used inside Explore, not the bottom
  nav) sits in a `--bg`-colored track with 4px padding; the active tab is
  a raised `--card` pill with its own shadow — same "elevation shows
  state" logic as the bottom nav.

## Spacing & density

Spacious, not dashboard-dense. Generous padding, generous line-height, one
primary action visible at a time where possible.

## Touch targets

44×44px minimum on every interactive element, including the *tap area*
(padding counts, not just the visible border box). Caught and fixed a real
regression this pass: `.icon-btn` (the hamburger settings button) computed
to 52×44px because it inherited generic `button{padding:13px 26px}` while
sitting as a flex item — flex items' default `min-width:auto` folds
padding into the minimum content size, so it grew past its explicit
`width:44px`. Fixed with an explicit `padding:0` on `.icon-btn`. Lesson:
any icon-only button placed inside a flex container needs an explicit
`padding:0` checked, not assumed from its declared `width`/`height`.

## Anti-patterns (do not reintroduce)

- Static/permanent alarm-red on the deadline number — it must be
  state-dependent (see Color above). A calm deadline should look calm.
- Color as the only signal for deadline or odds state — always pair with
  an icon and a text badge.
- Italic display type, or any serif — this system is one sans (Geist)
  throughout, no exceptions, per Kiaan's explicit "I don't like the
  italics either."
- Off-white/cream page background — the canvas is grouped gray (`#f2f2f5`),
  not a warm neutral.
- Top segmented navigation as the primary nav — primary nav is the bottom
  tab bar; a top `.tabs` control is only for in-page sub-navigation
  (Explore's chart switcher), not top-level screens.
- A subtle/low-contrast active-tab indicator — active state must be a
  visibly raised pill (background + shadow), not just a color shift.
- Publishing a new badge/soft-background text color without recomputing
  contrast — this pass caught two real failures (deadline badge text at
  4.08:1, inactive tab-bar text at 3.44:1) that looked fine by eye and
  failed the math.
- Fixed-px containers or `max-width` that clips at 200% zoom.
- Disabling pinch-zoom or setting `user-scalable=no`.
- A marketing/landing hero before the app's actual function.
- Any third-party network call (fonts, chart libraries, OCR) without
  self-hosting first — Geist is self-hosted for the same reason Tesseract.js
  is.

**Deliberately reversed from the old system:** "no cards inside cards" was
an explicit anti-pattern in the previous design system. It's gone —
`.case` (precedent/contact/citation entries) and `details.section` (the 10
Appeal Builder sections) are now real raised cards on the gray canvas,
matching the reference apps Kiaan modeled this direction on. Nested
elevation is now intentional hierarchy, not clutter, in this system
specifically.

## Known, disclosed deviation from the approved mockup

The approved "Recourse Phone Calibrated" mockup gave each of the 4 bottom
tabs its own persistent identity hue (ink/green/amber/red, dimmed at rest).
The shipped implementation simplifies this to a single ink accent +
`--accent-soft` pill for whichever tab is active, with no per-tab color at
rest. Reasoning: `--good`/`--warn`/`--deadline` are reserved-meaning tokens
elsewhere in the app (favorable odds, caution, genuine urgency) — spending
green/amber/red as decorative tab-identity color would dilute the "red
means genuinely urgent" principle the whole calibration pass was about.
Flagged to Kiaan for explicit sign-off, not shipped silently.

## 2026-09-02 — First color/logo pass ("an idea, nothing too good")

Kiaan's own framing when he asked for this, kept verbatim on purpose: "keep
it like this but add a dash of color so its not too white and add a logo
idea next to where it says recourse... remember the UI should be good but
only change that for now with an idea nothing too good." A first draft for
him to react to on his planned second walkthrough, not a signed-off
direction the way the rest of this system is.

**What shipped:** a small checkmark badge (inline SVG, no new asset) next
to the "Recourse" wordmark in the topbar, replacing the old plain `.dot`,
plus a 3px accent stripe across the top edge of the topbar. Both use
`--info` / `--info-soft` — the teal-blue pair that already existed in this
system (see Color table above) but, until now, was spent on exactly one
thing: the Explore tab's active-state icon on mobile. Deliberately reused
rather than inventing a new hex: it's already WCAG-verified against both
themes, and `--info`/`--pink` were already on record as "decorative tab
identity, not a meaning-bearing pair" — safe to extend to a second
decorative use without touching what `--good`/`--warn`/`--deadline` mean.
`manifest.json`'s `theme_color` and the page's `<meta name="theme-color">`
were updated to match (`#17475a`, the light-mode value), so the OS/browser
chrome tint is consistent with the new mark.

**Deliberately NOT touched, to keep this small and reversible:** every
button, link, form focus ring, the two bold-moment numerals, the active
bottom-nav pill, and all reserved-meaning colors stay exactly `--ink`/
`--good`/`--warn`/`--deadline` as before. This is two new call sites for an
existing token, not a palette change -- "keep it like this" was explicit.

**Open question for Kiaan, not decided here:** whether this reads as
"enough" color, too much, the right hue, or the right mark concept at all
(a checkmark, evoking "resolved"/"upheld," was the concept chosen -- other
directions like a shield or a monogram were not built). Flagging rather
than assuming, matching this file's own established pattern of disclosing
open questions instead of shipping silently.

**Revised same day, his actual reaction:** "i dont like the checkmark..
additionally get rid fo the thin blue strip i mean add some splash of
color somewhere like rn we are at 5% color i need 15-20% color not overly
over the top." Both open questions above got answered -- wrong mark
concept, and the scope was too small, not too big.

- **Logo mark:** checkmark replaced with a bold "R" monogram (inline SVG
  `<text>`, self-hosted Geist, no new asset) -- a monogram carries no
  metaphor to reject a second time. Badge went from a soft tint to a solid
  fill (`--accent`/`--accent-contrast`), since it's no longer the only
  colored thing on the page and can afford real weight.
- **The topbar stripe is gone** -- deleted outright, not replaced.
- **The real fix for "15-20%, not 5%": `--accent`/`--accent-soft`
  themselves were repointed** from ink (`#111113`/`#e7e7ea`) to the same
  teal as `--info`/`--info-soft` (`#17475a`/`#dce9ee` light,
  `#7ec2dd`/`#122c36` dark) in all three live `:root` blocks (default,
  `prefers-color-scheme: dark`, `[data-theme="dark"]`). `--accent-contrast`
  untouched -- still white/`#111113`, still passes at 10.07:1 / 9.56:1
  against the new hue (recomputed, not assumed). This single change reaches
  every existing `var(--accent)`/`var(--accent-soft)` call site at once --
  primary buttons, links, pressed chips/choice-buttons, the evidence
  progress bar fill, sparkline charts, the state-map hover/focus color,
  plain-list bullet dots, and the `.stat` info-strip background -- without
  editing each site individually. Deliberately left as ink, still: `--ink`
  itself (headings/body text), page/card backgrounds, borders, and the two
  protected bold-moment numerals (`.gauge`, a different class from `.stat`,
  never read `--accent` at all). The print stylesheet's own `--accent` was
  deliberately left at ink too -- a printed appeal letter is a formal
  document; no reason to spend a reader's color ink on it.
- Verified: full test suite still 1069 passed 0 failed; live in the
  browser, `getComputedStyle` on the primary submit button confirms
  `background-color: rgb(23, 71, 90)` (`#17475a`) with white text, matching
  `--accent`'s new value exactly, in light mode. Dark mode's values were
  computed with the same WCAG rigor and are present in both required
  blocks (confirmed by direct inspection of the source), but a live pixel
  check in dark mode specifically didn't complete this pass -- the
  sandboxed preview pane's own dark-mode toggle kept resetting mid-test,
  unrelated to the app. Worth a real device check on the next walkthrough.
- **Not reused for this:** `--good`/`--warn`/`--deadline` stay exactly what
  they were -- this pass never touched a reserved-meaning color, only the
  one token whose entire job was already "the app's one non-semantic
  accent."

**Round 3, same day, his reaction to the reaction:** "i still dont like the
recourse [mark]... i mean different colors not all just teal... but this
isnt bad just change the R worst case we just use a check but not a boring
one... maybe take some inspiration from too good to go." Two distinct
notes: the monogram didn't land either, and the request was never really
"more teal," it was "more than one hue."

- **Logo, third attempt:** back to a checkmark (per his own fallback), but
  redrawn -- thicker stroke (3.4 vs the original 2.75), a fuller sweep, and
  a circle instead of a rounded square, closer to the round friendly-badge
  language he pointed at in Too Good To Go. Filled with `--pink`, not
  `--accent` -- deliberately a different hue from the now-teal buttons, so
  the app's single most-seen element (every screen, top of page) is itself
  proof a second color exists.
- **Real multi-hue variety: the 10 Appeal Builder sections now cycle a
  4px left-border accent** through `--accent` (teal) / `--good` (green) /
  `--warn` (amber) / `--pink` (rose), one section each, repeating --
  `details.section:nth-of-type(4n+1..4)` in the stylesheet, zero JS/template
  changes (the ten sections are already consecutive siblings). Chosen
  because Build is the most-scrolled-through screen in the app, so this is
  where visible variety pays off most. Purely decorative categorization
  (which section you're in), not a status signal -- consistent with the
  existing, narrower precedent of `--good`/`--warn` already coloring
  Build/Community's bottom-nav tab icons elsewhere in this file. `--pink`'s
  contrast against both surfaces it's now used on (the logo fill, white
  text at 9.18:1 light / dark text at 9.96:1 dark) recomputed, not assumed.
- Verified: full suite still 1069 passed 0 failed; live in the browser,
  confirmed the section border color-cycles correctly (teal/green/amber
  visible in sequence) and the new circular pink checkmark renders cleanly
  in light mode. Dark-mode pixel check still outstanding for the same
  sandboxed-pane reason as the round-2 entry above.

**Round 4, 2026-09-05: three more fixes/changes from his phone.**

- **The logo mark's fill is `--pink` -> `--accent`** ("dont like ht epink
  just make it teal for the check mark"). Circle + checkmark shape
  untouched, only the fill color changed.
- **The status-bar/browser-chrome tint was reported still teal.** The code
  was already right (`theme-color` and `manifest.json` were fixed to
  `#ffffff` in round 2) -- this was stale cache, not a live bug, most
  likely from the PWA's own service worker (which had never had a reason
  to invalidate before) or from an already-installed home-screen icon,
  which OS-level PWA installs cache separately and don't reliably re-check
  on a normal reload. Bumped `CACHE_NAME` (`recourse-shell-v2` ->
  `-v3`) so the service worker script itself changes and the browser's
  normal update mechanism actually fires, instead of relying on
  stale-while-revalidate to eventually catch up. **The PWA icon files
  themselves were also still the old, twice-rejected black "R" monogram
  design** (`icon-192/512`, `icon-maskable-512`, `apple-touch-icon`,
  `favicon-32`) -- never regenerated since Feature 0, completely out of
  sync with every logo change this week. This is very likely what "i cant
  see it in phone app shape" was actually about: a home-screen icon add
  would have shown a black square with a white R, not anything resembling
  the app's actual current branding, and/or an already-installed one would
  keep showing whatever was cached at install time regardless of later
  manifest changes. Regenerated all five with PIL
  (`scratchpad/gen_icons.py`, kept for reference) drawing the exact same
  checkmark path the in-app SVG uses, teal fill, so they're pixel-
  consistent with the real logo rather than a separate reinterpretation.
  The maskable variant specifically keeps the checkmark within the ~80%
  safe-zone convention with the teal fill going full-bleed to the canvas
  edge, since Android crops the background to its own mask shape but not
  foreground content placed outside the safe zone. **A home-screen icon
  already added before this fix needs to be removed and re-added to pick
  up the new artwork** -- OS-level install caching doesn't reliably
  re-fetch a changed manifest/icon on its own; flagged to Kiaan directly,
  not assumed fixed by a reload.
- **Bottom-nav layout, his explicit spec:** Check ("the main feature") is
  now a raised, fixed-size (64px) solid-teal circle with a white icon and
  no text label, positioned `top:-18px` so it visually pokes above the
  bar -- the same "center action button" pattern he pointed at (Too Good
  To Go, and other apps that do this). Pulled entirely out of the shared
  per-tab dim-at-rest/colored-when-active rules the other four tabs use
  (`--nav-check-dim` removed as now-dead code) since it's meant to read as
  a constant anchor, not a normal tab. Reordered left-to-right: Community,
  Explore, **Check**, Build, Find Help -- Build directly right of Check
  and the two lowest-traffic tabs (Community, Find Help) on the far
  corners were his explicit instruction; **Explore directly left of Check
  was my own judgment call** (the other "informational" tab most tied to
  Check's own function), not something he specified -- flagged in both the
  CSS comment and here, trivial to swap if he meant a different tab there.
- Verified: full suite 1072 passed 0 failed (3 new checks: tab order,
  Check excluded from the shared dim/active rules, Check's own raised/
  circular/teal/white/no-label styling); live in the browser, confirmed
  the reordered layout, the raised teal circle, and that tapping Build
  still shows its own green active state while Check stays visually
  constant -- exactly the "anchor, not a tab" behavior intended.

---

## Open items / not yet built

- **Dark mode** — approved by Kiaan 2026-08-22, no longer gated. **Built
  the same day, awaiting verification.** Settings → Appearance now has a
  System/Light/Dark toggle. Architecture: every color in `:root` is now a
  token (8 hardcoded `#fff` surfaces, one border color, and the 5 per-tab
  dimmed nav-icon colors were tokenized to make this possible, zero visual
  change in light mode); dark values are freshly computed against WCAG
  2.1 for a dark background, not carried over from the light-mode hexes
  (contrast is context-dependent). `prefers-color-scheme` covers "System"
  (the default, stores nothing); an explicit choice sets `data-theme` on
  `<html>` via a synchronous inline `<head>` script, before first paint.
  Print is forced back to the light palette regardless of active theme.
  The Leaflet map's tile imagery gets an invert+hue-rotate filter, scoped
  to `.leaflet-tile-pane` only so markers/popups keep their real colors.
- **Spanish (i18n)** — scaffolded (`tr()` wrapper exists) but not
  translated; translate last, not as-you-go.
- **Dedicated colorblind mode/toggle** — approved alongside dark mode,
  2026-08-22. **Built the same day, awaiting verification** — Settings →
  Appearance, a checkbox independent of the theme buttons (combines with
  either light or dark). Deliberately narrow: only `--good`/`--warn`/
  `--deadline` change (the one real "traffic light" signal in the app --
  deadline urgency, the odds gauge, evidence checklist yes/no), shifted to
  a blue/gold/vermillion triad (Okabe-Ito inspired, recomputed for this
  app's own backgrounds) since red/green is specifically the pair
  protanopia and deuteranopia confuse. `--info`/`--pink` (decorative tab
  identity, not a meaning-bearing pair) are untouched. Distinct from the
  baseline colorblind-safe redundancy rule above, which was already live
  before this.
- Explore tab currently ships category/year/coverage/state charts, plus
  (as of 2026-08-22) a single verified-insurer callout (Fidelis Care
  only — see ROADMAP.md's P3-3 item 2). General insurer-level and
  reviewer-org breakdowns are still withheld: Healthfirst's insurer merge
  is still unverified, and the reviewer-org spread turned out to be a
  data-fragmentation artifact, not a real 13-point effect worth its own
  feature (P3-3 item 4).

---

## Tool output considered and rejected (this pass)

`ui-ux-pro-max --design-system` run again during Feature 0, this time
tagged with mobile/civic-utility keywords for this product. Recommended
EB Garamond + Lato typography and a slate-gray/navy palette. **Rejected**
— directly conflicts with Kiaan's explicit banned list for this pass
(serif display type, blue/navy/gray-slate palettes) and with the
mobile-app, Geist-only, ink-accent direction he approved from real mockup
review. Consistent with the first rejection below: this tool's suggestions
need verification against actual product decisions, not blind application.

---

## History: superseded system (2026-08-14 → 2026-08-16, do not reapply)

The original design system used deep navy (`#1d3557`) on cool near-white
(`#f7f9fa`) with a serif (`Iowan Old Style`/Palatino/Georgia) for headlines
and the bold numbers. Kiaan judged the shipped result "looks
AI-generated" and escalated a full visual-identity pass (Feature 0) above
every other roadmap item. That review is what produced the system
documented above. The navy/serif tokens, the original tool-rejection
record, and the original anti-pattern list are preserved in git history
(this file, prior to 2026-08-16) rather than duplicated here.
