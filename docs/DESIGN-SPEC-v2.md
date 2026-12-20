# Recourse v2 — Design Spec

For Claude Code. I looked at the running app at localhost:8000 and Kiaan is
right: it reads as a generic form, not a product. This spec says what to change
and why.

**Copy `state_data.py` from the old OneDrive folder into the project first.**
It's new and everything below depends on it.

---

## The core problem

The homepage shows a **four-card scrolling form** and nothing else. A person
lands, sees a survey, and has to fill out the whole thing before getting any
value at all.

That's backwards. The good parts of this product — the deadline countdown, the
odds, the real cases, the evidence patterns — are all hidden behind a wall of
inputs. The page never shows what it *does*.

Kiaan's question was "what is this app actually doing for people?" The interface
currently doesn't answer that, which is why it feels like a database with a
form bolted on.

---

## Fix 1: one question at a time (highest impact change)

Replace the four stacked cards with a **single question per screen**, with a
progress indicator and a back button.

Why this matters more than any styling change:
- Each screen is a small commitment instead of one large one
- It feels like being guided by someone who knows what they're doing, which is
  exactly the emotional job here
- You can show reassurance between steps ("Good — that wording means you likely
  have a real case")
- It reads as a product, not a Google Form

Roughly seven screens:

1. What does your denial letter say? (the routing question)
2. Is this urgent? (yes/no, large tap targets)
3. What state are you in? (all 50 now)
4. What kind of plan?
5. Have you appealed to the plan already? + date of denial
6. What type of care? + optional age/sex
7. Describe what happened (free text)

**Bail out early when you can.** If someone picks "billing or coding problem"
on screen 1, don't make them answer six more questions. Route them immediately.
That's the whole triage thesis, and honoring it in the flow proves the point.

---

## Fix 2: three tabs

Persistent top navigation.

### Tab 1 — Check a denial
The guided flow above, plus results.

### Tab 2 — Explore the data
An interactive view of all 103,606 decisions. This is the tab that makes judges
sit up, and it's the one thing no competitor has.

Needs a precomputed aggregates file (see "Data to generate" below). Show:
- Overturn rate by treatment category, sortable
- Overturn rate by insurer (**gated** — see the warning below)
- The trend line from 2001 to 2026, showing the rise from ~33% to ~72%
- Overturn rate by coverage type, where long-term care at 81.6% stands out
- A filter by state and year

Use Chart.js from a CDN. Every chart needs a one-sentence plain-English caption
saying what it means, not just what it shows.

**Warning, do not skip this:** insurer names were merged from spelling variants
and are unverified. Fidelis Care (11,601 cases) and Healthfirst (11,288) may be
genuinely separate corporate entities. **Do not ship an insurer chart until
Kiaan verifies those merges.** Build it, hide it behind a flag.

### Tab 3 — Know your rights
Plain-English reference, useful even if you never use the tool:
- The three-step ladder: internal appeal, then external review, then done
- What's appealable vs. what isn't (the eligibility table from the domain brief)
- Your ERISA rights: the three documents you can demand in writing
- Deadlines by state, from `state_data.py`
- The July 2026 federal outage notice (see below)
- What to do if you're on Medicaid

---

## Fix 3: the settings menu

A three-line (hamburger) button in the header opening a panel with:

- **Appearance** — light / dark / system. Dark mode is genuinely useful here;
  people deal with this at 1am.
- **Data & sources** — where the 103,606 cases come from, links to both state
  portals, last updated date, the noncommercial license note.
- **Methodology** — how the odds are calculated, the calibration table, what
  "limited evidence" means, and the explicit statement that the letter is
  template-generated rather than written by a language model.
- **How to use this** — short instructions.

Methodology being one click from anywhere is a real credibility signal. Most
tools bury it.

---

## Fix 4: all 50 states

`state_data.py` has every state, DC, and the territories, sourced from CMS.

Two things it enables:

**Correct routing.** 45 states plus DC and Puerto Rico run their own external
review. Five — Alabama, Florida, Georgia, Texas, Wisconsin — plus four
territories use the federal process.

**The urgent one.** CMS's page says:

> "As of July 1, 2026, the HHS-Administered Federal External Review Process
> (FERP) is temporarily unavailable."

Anyone in those five states or the territories should see a prominent warning
telling them not to assume their right has lapsed, to file in writing anyway to
create a dated record, and to call their state insurance department. **No
competitor surfaces this.** It's a live public service and it should be
impossible to miss.

On deadlines: only California and New York are verified. Everywhere else uses
the federal four-month floor. That errs early on purpose, which is the only
safe direction. Say so in the UI rather than hiding it.

---

## Fix 5: visual direction

Kiaan wants **calm base, sophisticated, bold in places**. Concretely:

**Typography does most of the work.** The single biggest reason it looks
generic is the default system sans everywhere. Use a real serif for headlines
and numbers, sans for body and UI. That one change removes most of the
template feel. Self-host or use a system serif stack; no Google Fonts call if
you can avoid the dependency.

**Color.** Move off the blue-tinted background to a warm off-white (around
`#FAF9F6`). One deep, considered accent instead of default bootstrap blue —
something like a deep teal or ink blue. Reserve a genuine alert color for
deadlines only, so it means something when it appears.

**The two bold moments.** Everything else stays quiet so these land:
1. **The deadline countdown.** Large, typographic, unmissable. "94 days" should
   be the biggest thing on the results screen.
2. **The odds number.** Big serif numeral with the confidence label beside it.

**Reduce nesting.** Right now it's cards inside cards. Use whitespace and rules
to separate sections instead of stacking bordered boxes.

**Specific bugs from the current build:**
- The urgent checkbox renders 13×13px. Minimum 44×44 touch target. Better:
  replace it with two large yes/no buttons.
- **Remove the case counts from the category dropdown.** "Prescription drugs
  (23,385 cases)" is noise at the moment of choosing. Kiaan flagged this and
  he's right — the counts belong in the Explore tab, not the form.

---

## Data to generate

Write `build_explorer_data.py` producing `explorer_data.json` (target under
200 KB so it ships to the browser) from `unified_harmonised.parquet`:

```
by_category      category, n, overturn all-time, overturn 2019+
by_year          year, n, overturn rate            (both states, and each)
by_coverage      coverage type, n, overturn        (NY only)
by_state_year    state, year, n, overturn
by_age           age band, n, overturn
by_insurer       insurer, n, overturn              (build, but gate behind a flag)
headline         the handful of numbers for the homepage
```

Keep the existing hard-abort assertion on verdict-language scrubbing anywhere
text is touched.

---

## What must not change

From `HANDOFF.md`, restated because a redesign is exactly when these get lost:

1. Reviewer text is never a model feature.
2. The appeal letter stays a template, not an LLM.
3. Eligibility stays rules-based.
4. Nothing is stored.
5. All 68 tests keep passing. Add tests for the new state logic.

---

## Order of work

1. Copy `state_data.py` in, wire 50-state support, add tests
2. Rebuild the flow as one question per screen
3. Add tab navigation and the settings panel
4. Typography and color pass
5. Generate explorer data, build Tab 2
6. Write Tab 3 content
7. Accessibility pass — labels, focus states, contrast, screen reader, 44px
   targets throughout
8. Mobile pass on a real phone

Do 1 through 4 before 5. A polished two-tab app beats a rough three-tab one,
and the Explore tab is worthless if the core flow still feels like a form.
