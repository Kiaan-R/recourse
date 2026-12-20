# Recourse: Project Log and Decision Record

**This file is the memory.** I don't retain anything between sessions, so if it
matters and it isn't written here, it's gone. Keep appending. Start any future
session by pointing me at this file.

Last updated: August 18, 2026 (P2-10 shipped — photo/OCR privacy, verified before building anything)

---

## What this is

A free tool that tells someone whether their health insurance denial is actually
appealable, how long they have, what their real odds are, and what evidence has
historically won cases like theirs. Built on 103,606 adjudicated independent
review decisions from California and New York.

Target competitions: Congressional App Challenge, Samsung Solve for Tomorrow,
Prudential Emerging Visionaries, NFTE World Series of Innovation, Diamond
Challenge, Blue Ocean, Conrad, Paradigm.

---

## Talking points (memorize these, they're all from primary data)

| Claim | Number | Source |
|---|---|---|
| CA overturn rate, 2025 | **72.3%** | computed, 2,730 cases |
| Long-term care plans overturned | **81.6%** | NY MLTC, 5,350 cases |
| Home health care overturned | **79%** | NY, 7,883 cases |
| Worst single plan | **85.7%** | Centers Plan for Healthy Living, 1,632 cases |
| Autism/ABA overturned | **69.5%** | CA, 1,040 cases |
| Patients who appeal | under 11% | KFF / industry reporting |
| Commercial inpatient claims denied → finally denied | 21% → 3% | KFF |
| Corpus size | 103,606 cases | CA 42,749 + NY 60,857 |
| Model | AUC 0.732, calibrated | 8 bins, all within a few points |
| Retrieval validity | 76.4% neighbour agreement | vs 50.3% chance |

**The single best line:** across all six treatment categories analyzed
independently, appeals lost on the same thing — *"the record does not show,"*
*"fails to demonstrate,"* *"lack of documentation."* Not clinical merit.
**Appeals lose on documentation gaps.** That's the thesis and it emerged six
separate times without being looked for.

**The second best line:** in the r/MedicalBill thread, a denial letter said
"your stay was short, your health was stable." *"Hemodynamically stable"* is the
single most predictive phrase for a denial being upheld in the largest category
in the dataset (23,295 inpatient cases). The letters are formulaic and the
formula is now measurable.

**The physician quote** (r/MedicalBill): *"How the HECK is the PATIENT supposed
to know what the guidelines are ... when even I as the bedside physician have no
idea what the mysterious United Healthcare 'guidelines' are??"* — and 60,854 of
our 60,857 NY cases contain the exact guidelines the reviewer cited.

---

## Q&A ammunition (things judges will probe)

**"How did you handle data leakage?"**
The reviewer write-ups were written *after* the decision and literally state the
outcome ("The health plan's determination is upheld"). Using them as features
would have produced ~99% accuracy and a worthless product, because real users
arrive before any reviewer has written anything. So: prediction uses only
pre-decision facts (diagnosis, treatment, denial reason, plan type, insurer,
age, sex, year). Reviewer text is used only for retrieval and language analysis,
and is scrubbed at the sentence level first — verdict language went from 69.8%
of texts to 0.00%.

**"Did anything go wrong?"** (Answer this honestly, it lands well.)
Yes. An early run of the evidence-extraction script silently loaded an
unscrubbed data file because an upstream save had failed, and "discovered" that
appeals which won contain the word "overturned." 111 contaminated terms. We
caught it by checking output rather than trusting the pipeline, and the fix was
to scrub inside the script every time and **hard-abort** if verdict language
survives. There is now an assertion that kills the build if it recurs.

**"Why is the eligibility check rules-based instead of AI?"**
Eligibility is determined by law and plan documents, not statistical patterns. A
rule engine is explainable to the user, auditable by an advocate, and correct at
the edges where ML would guess. All 20 tests encode real cases we researched.

**"Isn't your model just predicting the base rate?"**
No. Range is 2.8% to 98.4%, and calibration holds across eight bins. AUC 0.732.

**"Who else does this?"** (updated after a full teardown — see
competitor-teardown.md)

Say exactly this, because every clause is checkable:

> "Three tools will write your appeal letter. None of them will tell you
> whether you should be appealing at all, how many days you have left, or what
> your actual odds are."

- **Counterforce Health** — free forever, NIH + Univ. of Pennsylvania grants,
  10,000+ appeals, claims 70-75% success, NBC coverage, "Maxwell" voice AI, a
  literal mobile-clinic truck, and a B2B motion selling to clinics.
- **Claimable** — paid, claims 80% success in ≤10 days, and notably went
  *narrow*: 85+ specialty medications across migraine, GLP-1s, asthma/eczema,
  rheumatology. They also mail and fax the appeal for you.
- **Fight Health Insurance** — free/pay-what-you-want, 10,000+ appeals, Forbes
  and CBS, 50-state, on-device OCR. Ships an "Explain My Denial" tool that is
  the closest thing on the market to our triage.
- **Persius** — a NY dashboard for analysts and policymakers, explicitly
  "research, advocacy and educational purposes only." Last scrape May 27, 2025.

**DO NOT say "nobody uses data."** All three claim to be trained on real
appeals. The true distinction: *they use appeal letters to write; we use
adjudicated outcomes to predict.*

**The structural advantage:** all three exist to generate appeals, so none has
any incentive to route someone AWAY from appealing. Our triage tells a Medicaid
patient "you owe nothing, do nothing." Their business model can't.

**The segment gap (the real opening):** all three are built around medications
and specialty drugs. None targets home health, long-term care, or the elderly
and disabled — which is exactly where our data is strongest (79-81% overturn)
and where the fighter is an unpaid family caregiver. 53 million of them.

**"Does Persius have better data?"** Their last scrape was May 27, 2025. Ours
runs through 2026 — 18,269 cases they don't have.

---

## Decisions made (and why)

| Decision | Rationale | Revisit? |
|---|---|---|
| Working name **Recourse** | Real word, calm, not overpromising | Under review |
| Nonprofit / free tool | CA data license: noncommercial free, commercial needs OPA approval | No |
| **Cut the denial-letter parser from v1** | Hardest piece, most likely to break on stage, guided form demos better | v2 roadmap |
| Triage = rules, not ML | Explainable, auditable, legally grounded | No |
| Train on 2019+ only | Base rate drifted from ~33% (2005) to 72% (2025) | No |
| Exclude reviewer org from model | Assigned after filing; don't imply patients can shop reviewers | No |
| Product order: triage → deadline → odds → precedent → draft | Research showed most "denials" aren't appealable; triage is the real product | No |
| Story leads with home health / long-term care | 79% and 81.6% are the strongest numbers and the highest human stakes | No |
| ISEF deprioritized | User's call. Note: it's the highest-prestige item and the research muscle compounds | User's call |
| No native iOS before Oct 26 | CAC explicitly allows any platform; native means rewriting the frontend in React Native, a $99/yr Apple account, App Store review risk, and the Python model/103k-index backend is needed either way. Six weeks to satisfy a requirement that doesn't exist | After competition season, if there are real users |
| PWA instead of native | Installable, full-screen, home-screen icon, ~2 days of work, satisfies "looks like an app" for judges at near-zero cost | No |
| Letter scanning: on-device OCR (Tesseract.js) for v1, not a cloud LLM | pypdf can't read scanned/photographed letters (real gap). An LLM would fix that plus structured extraction, but sending denial letters to a third party breaks the strongest privacy claim ("nothing leaves your device") for a population with good reason to be paranoid about exactly that | LLM extraction as explicit opt-in v2, never default |
| VS Code integration skipped | User doesn't read code; the integration's value (inline diffs, file tree, terminal) is wasted until that changes | Revisit if user starts wanting to read what's written |

---

## Open questions

1. **Positioning:** general "insurance denials" vs. "the tool family caregivers
   use when the plan says no." The caregiver framing sits on top of the two best
   numbers and matches YC's Fall 2026 "AI for the Aging Population" RFS (53M
   unpaid family caregivers). Decide after user interviews.
2. **Final name.**
3. Entity structure (fiscal sponsorship is faster than incorporating).

---

## Known technical debt

1. **Category labels aren't harmonized across states.** CA says "Pharmacy," NY
   says "[Pharmacy/ Prescription Drugs]." Currently modeled as separate. Needs a
   crosswalk.
2. **Insurer merges are unverified.** Fidelis Care (11,601) and Healthfirst
   (11,288) were merged from name variants. Some may be genuinely separate
   corporate entities. **No insurer-level number goes in a deck until confirmed.**
3. **The reviewer-organization effect is uncontrolled.** NY IROs range 38.9%
   (IMEDECS) to 52.1% (Acentra/Kepro). Could be case-mix confounding. Do not
   claim it publicly until controlled for diagnosis, treatment, coverage type.
   If it survives, it's a real fairness story.
4. TF-IDF retrieval is a floor. Sentence embeddings would be better.
5. Writing large files to the OneDrive-synced folder is slow and can fail
   silently. Write intermediates to /tmp.

---

## Week 3 log: three bugs, and the lesson from each

All three were found by testing realistic cases end to end, not by any metric
going red. Worth telling this story in a Q&A; it's the difference between
"we built a model" and "we know what our model does."

**Bug 1 — the comparison was lying.**
The model trains on 2019+ because the overturn rate drifted from ~33% (2005)
to 72% (2025). But the category base rate shown beside the prediction was
computed over all years. So an autism case read: "53%, below the typical 69%."
Both numbers correct, sentence wrong; the real 2019+ rate is 54.9%. Category
stats are now computed on the same window as the model.
*Lesson: any two numbers shown side by side must come from the same window.*

**Bug 2 — the two states didn't speak the same language.**
California writes ages as "0 to 10", New York as "0-9". California says
"Pharmacy", New York says "[Pharmacy/ Prescription Drugs]". The model learned
the same effects twice from half the data each time, and zero categories
spanned both states. Harmonised: 160 treatment labels to 18 canonical, 17 age
buckets to 8. Now 16 of 18 categories span both states.

**Bug 3 — the dangerous one. Categorical features encoded as numbers.**
Scenario: an 84-year-old on a NY managed long-term care plan has her home
hours cut. Truth for that subgroup: **80.5% overturned across 4,906 cases**,
one of the strongest categories in the data. The app told her **46%**.

Cause: `OrdinalEncoder` turns categories into arbitrary integers, and
`HistGradientBoostingClassifier` then treats them as numbers on a line. It can
only split on "less than 6.5", which is meaningless when the ordering is
alphabetical accident. Isolating one category costs many splits, and with 89
insurers and 1,380 diagnoses it runs out of budget.

**Overall AUC was 0.728 the whole time.** That's what made it dangerous: the
aggregate metric looked fine while an important subgroup was 35 points wrong,
in the direction that talks someone out of a case they'd win.

Fix: sklearn's native `categorical_features` for true set-membership splits,
with high-cardinality columns capped to top-N plus "Other". Result: that case
now reads 73-75%, AUC improved to **0.735**, calibration still clean.

*Lesson, and this is the one to say out loud: aggregate metrics hide subgroup
failures. Always test the specific sympathetic cases you plan to demo.*

**What came out of it: a confidence signal.**
After the fix, four of five test subgroups landed within 8 points. The fifth
was 20 points off on a 135-case cell, where the observed rate is itself
uncertain by roughly ±8 points. Rather than tune until a noisy yardstick
matched, the app now shows how much evidence backs each estimate:
"75%, based on 4,906 closely matching decisions (strong)" vs "78%, based on
135 (limited evidence)". 156 of 233 cells are labelled limited.

## Current state of the build (end of week 3, in progress)

Working and tested:
- Triage + deadline engine, 20/20 tests, each encoding a real researched case
- Harmonised corpus, 103,606 cases, both states aligned
- Model: AUC 0.735, calibrated across 8 bins, range 3.0%-97.9%
- Retrieval: 103,586 cases, 83.6% neighbour agreement, portable 3-file index
- Evidence checklists, 17 categories, contamination-free
- Confidence/support signal
- Template-based letter generator in insurer voice
- FastAPI app + single-page frontend, end-to-end tested on 6 scenarios

Not done: deployment, and the app has never been seen by a human.

**Design decision to defend: the appeal letter is a template, not an LLM.**
A language model writing a medical-legal document for a sick person can invent
a citation or a clinical claim, which the user then sends to their insurer
under their own name. A template can only say what we put in it, and every
number traces to a query over 103,606 real decisions. Less impressive-sounding,
much more defensible. LLM polish is a reasonable v2 with facts still pinned to
retrieved data.

## Files

| File | What it is |
|---|---|
| `PROJECT-LOG.md` | This file. The memory. |
| `competition-project-ideas.md` | Original 4 ideas + winner analysis |
| `app-ideas-round-2.md` | Ideas 5-7 + graveyard (moved out of the repo 2026-12-20, kept privately) |
| `idea5-execution-plan.md` | Month plan, viability case, deadlines |
| `domain-brief-appeals.md` | How appeals actually work. Read before any user contact. |
| `user-interview-guide.md` | Scripts for the 5 conversations |
| `research-findings-users-and-competitors.md` | Reddit + competitor findings |
| `week1-findings.md`, `week1-final-results.md` | Dataset validation |
| `week2-results.md` | Model + retrieval + evidence patterns |
| `week1_analysis.py`, `week2_build.py`, `week2_retrieval.py` | Data pipeline |
| `recourse_triage.py` | Eligibility + deadline engine, 20 tests |
| `recourse_evidence.py` | Evidence checklists + deployable index |
| `evidence_checklists.json` | 25 category checklists |
| `appeal_model.joblib`, `recourse_index.joblib` | Trained artifacts |

---

## Standing action items for Kiaan (only he can do these)

1. **Email Persius** — info@persius.org. Volunteers, unfunded, invite contact.
   Ally not rival. Fifteen minutes.
2. **User interviews** — zero done. Clinic billing person and a disease-specific
   advocacy org are the two highest value. This is the difference between
   placing and winning; judges ask directly.
3. **Real users before January.** "We helped 47 people appeal, 29 overturned"
   beats any deck.

---

## 2026-08-14 — Find Help tab: fixed a real accuracy bug, added more local resources

Live-tested "detect my state" against 10 major US cities and found the first
implementation (one geometric centroid per state) got 5 of 10 wrong,
including New York City itself — NYC, Buffalo, Chicago, Houston, and
Philadelphia all matched to the wrong neighboring state. Not shippable with
just a disclaimer; a wrong regulator contact during a health crisis is a
real harm.

Fixed by replacing `STATE_CENTROIDS` (1 point/state) with `STATE_ANCHORS`
(1-4 real population-center points/state, ~150 points across all 56
jurisdictions) and matching against every point, not just one per state.
Re-tested the same 10 cities plus added them as a permanent regression test
in `test_recourse.py` — all 10 now correct.

Also added two more "always available, every state" resources to Find Help,
both real and independently verified, neither requires a database of local
orgs to build honestly:
- **211** — the FCC-designated national line (call or text) that connects
  callers to genuinely local help; covers 99% of the US, run by United Way
  in most areas.
- **LawHelp.org** — national free/low-cost legal aid directory by state, for
  the subset of appeals that are really a legal dispute.

A geographic map for this tab was requested but deliberately not built this
pass — accurate US state-boundary path data isn't something to hand-author
from memory (same class of risk as the centroid bug above). Worth doing
properly with a real mapping library later if wanted.

---

## 2026-08-15 — Feature 1 shipped: Appeal Builder, ten sections

`ROADMAP.md` and `cac-winner-research.md` copied in from the shared folder
(replacing an earlier, thinner draft mid-session — the roadmap grew from a
4-item checklist to a 10-section spec partway through the build; the work
below reflects the final version). `CLAUDE.md` added at the project root so
the roadmap survives context compaction going forward.

Built all ten sections from `ROADMAP.md`'s Feature 1 spec, replacing the
earlier 3-item evidence checklist:

1. The denial itself — echoes the exact reason picked in Check, asks for
   the letter's exact quoted wording.
2. Clinical documentation — the original per-category evidence checklist
   (17 categories, all real guidance, verified earlier the same day).
3. Letter of medical necessity — new: a prescriber-facing checklist keyed
   by denial reason (medical_necessity / level_of_care / experimental),
   with an actual "Print this checklist" button (`window.print()` + a
   dedicated off-screen `#print-area`, not just a styled `<div>`).
4. Treatment history, 5. Functional impact — new, broadly-applicable
   checklists with category-interpolated howto text.
6. Criteria rebuttal — new, gated off for denials that aren't a clinical-
   criteria question (`not_covered_benefit`) since it wouldn't be honest
   guidance there.
7. Procedural failures — the ERISA three, extracted into one `ERISA_RIGHTS`
   constant reused by both this section and the letter's existing
   "INFORMATION I AM REQUESTING" block, so they can't drift apart. Rewrote
   the wording to be phrasing-neutral (works unmodified as a checklist
   question and inside a first-person letter) rather than string-replacing
   pronouns at render time.
8. Supporting evidence — new `overturned_citations()` method: same
   retrieval mechanics as the existing precedent-matching, filtered to
   `state == NY` and `overturned == True` *before* ranking, so nothing
   upheld or from another state is ever shown. Real excerpts or nothing —
   never a fabricated citation when no match exists.
9. Personal statement — a free-text field, included in the letter
   character-for-character. No AI rewriting built this pass (the roadmap
   allows it for helping articulate rough notes, but that needs an LLM
   integration decision — provider, cost, and specifically whether sending
   a personal health narrative to a third-party API is compatible with the
   "nothing leaves your device" claim — that deserves its own conversation
   with Kiaan, not a silent addition).
10. Submission mechanics — where to send, how to prove delivery, what to
    keep.

**The `have` parameter changed shape**: flat list of confirmed indices ->
`{section_id: [indices]}`, since evidence can now be confirmed across three
different sections (documentation, treatment_history, functional_impact),
all of which feed the letter's evidence list. `EVIDENCE_SECTIONS` on
`RecourseEngine` is the single place that list of three lives.

**Bug found and fixed while wiring this up**: the initial Check-form submit
was still sending `have: []` (a list) against the new dict-shaped field,
which FastAPI correctly rejected with 422 — caught immediately via live
browser testing, not by the unit tests (which called the engine directly
and never exercised the actual request shape). Fixed to `have: {}`. This is
the same category of gap as the earlier `have=None`-includes-everything bug
from the 3-item version: engine-level correctness and the actual wire
contract are two different things, and only one of them showed up without
opening a browser.

**Spanish: reversed course mid-session.** Built full Spanish translations
for the 3-item version (100+ strings, `LETTER_EVIDENCE_ES` /
`EVIDENCE_HOWTO_ES`, a working language switcher) before `ROADMAP.md`'s
Feature 1 section was updated with an explicit rule: scaffold the
translation layer now, but produce zero actual Spanish strings until every
other feature ships, since a moving target gets translated twice otherwise.
The already-written Spanish content was removed from the shipping code
(not left in as dead weight, per the roadmap's own "no partial
implementations" stance) — the `tr()`/`I18N.en` wrapping stayed, every
string in the Build tab goes through it, and `I18N.es` simply doesn't exist
yet. If the earlier Spanish work is wanted for reference later, it existed
in this session's transcript, not in the repo.

**What's genuinely NOT done**: screen-reader testing used the accessibility
tree (confirmed correct roles, names, and labels throughout) rather than an
actual VoiceOver/NVDA pass — same caveat HANDOFF.md already carries for the
rest of the app. No visual screenshots this session — the Browser pane's
screenshot tool failed consistently (a client-side rendering condition, not
a code issue); verified mobile layout instead via programmatic checks (no
horizontal overflow at 375px, all touch targets >=44px measured directly).

---

## 2026-08-16 — Feature 0 shipped: visual identity pass, ink/grouped-gray/Geist

Kiaan stopped all other roadmap work mid-session: "the app currently looks
AI-generated," escalated a full visual-identity pass above every other
feature ("Nothing else gets built until this is signed off"). Full banned/
required brief in `ROADMAP.md` — banned Inter/Roboto/system fonts, purple/
blue-to-purple gradients, Tailwind default grays, three-equal-cards, one
uniform shadow everywhere, emoji icons, off-white base color; required a
real display face + distinctive sans, a non-white/gray base color, real
shadow depth, two deliberately bold moments (deadline + odds), a
three-line hamburger settings button, elevated tabs. Process required:
show 2-3 directions before committing, then one full-pass restyle, no
half-converted screens.

**Mockup rounds** (all published as Artifacts, not built into the app
until approved): an initial 3-direction desktop-card set (serif/dark,
serif/green, serif/clay) — rejected wholesale, Kiaan pasted 3 reference
app screenshots and said to model off those instead, plain white/light
gray, not "vibe coded." A second desktop-card round modeled on the
references was still rejected — wrong format ("this is a mobile app make
it look like a mobile app"), italics disliked, off-white disliked. First
real phone-frame mockup had a genuine CSS bug (`.p1 .screen` written as a
descendant selector when both classes were on the same element — never
matched, which is why Kiaan saw solid black). Fixed, refined to bottom
tabs + grouped gray + Geist-only, then Kiaan gave a six-point calibration
review of the near-final version: state-dependent deadline color needed
(a 41-day deadline was rendering in alarm red — "crying wolf"), red/green
alone fails colorblind users on the two bold numbers, arbitrary bullet
colors, a too-subtle active-tab indicator reading as disabled, no
case-context identity on the results screen, and a hedge ("by about...")
visually fighting the confident number above it. Rebuilt addressing all
six — approved: "okay now well keep this for now and refine later do the
rest of the raodmap startig with the next step."

**Then implemented into the live app** (not another mockup):

- Self-hosted Geist WOFF2 (400/500/600/700) under `static/fonts/`, fetched
  via curl with a browser UA to get real woff2 (not TTF) from Google's
  CDN — zero third-party network call at runtime, same stance as the
  self-hosted Tesseract.js OCR.
- Full `:root` token rewrite — see `design-system/recourse/MASTER.md` for
  the complete WCAG-verified table. `--font-serif`/`--font-sans` kept as
  token *names* but both repointed to Geist, so no call site needed
  touching.
- Topbar, tab track, bottom nav, `.icon-btn`, `.case` cards, and
  `details.section` (the 10 Appeal Builder sections) all converted from
  flat/bordered to real elevated surfaces (shadow + radius). This
  deliberately reverses the old system's "no cards inside cards" rule —
  disclosed as an intentional reversal, documented in both the CSS and
  `MASTER.md`.
- Settings icon: gear → three horizontal lines (hamburger), per spec.
- Deadline clock: now state-dependent using `recourse_triage.py`'s
  existing `urgency_for()` thresholds (≤14d critical, ≤45d soon, else
  calm) instead of a static red — reused, not reinvented, so there's one
  source of truth for urgency. Caught and fixed a real pre-existing gap
  while there: `expired` (past-due) was never mapped to the red CSS class,
  so a missed deadline rendered in plain ink instead of red, inconsistent
  with a 3-day-left case. Added icon + text badge (`Urgent`/`Act soon`/
  `Comfortable`) alongside the color, for colorblind redundancy. Split the
  old single hedge line into a labeled "Estimated filing date" field
  instead of undercutting the number above it.
- Odds gauge: added icon + `Favorable` text badge, shown only when the
  band is actually favorable (non-favorable bands stay neutral ink, no
  badge — matches the product's "always worth filing" stance, doesn't
  manufacture a false-negative signal).
- New case-context line on the results screen (`treatment_category` +
  `plan_type`, both real fields already collected by the Check form —
  confirmed `insurer` is a `Case` model field but not actually collected
  by the UI, so it was left out rather than fabricated or newly solicited).
- Regenerated all 5 PWA icons (Pillow, ink bg / light "R" glyph) and
  `manifest.json`'s `background_color`/`theme_color` to match the new
  tokens.

**Two real bugs found only through live verification, not visual
inspection:** the settings button computed to 52×44px instead of 44×44px
— a flex-item `min-width:auto` folding inherited `padding:13px 26px` into
its minimum size despite an explicit `width:44px`; fixed with
`padding:0`. And the expired-deadline color gap above. Both are the same
lesson as the `have: []`/`have: {}` bug from Feature 1: compute the
actual rendered/wire state and check it, don't assume from the code.

**Verified live**, not just visually: `/api/assess` hit directly via
`fetch()` with crafted payloads to force each deadline band (critical/
soon/calm) and each odds band (favorable/neutral), then
`getComputedStyle()` confirmed the exact hex actually applied in each
state. Swept every screen (Check, Build, Explore, Rights, Find Help,
Settings) for leftover old-palette hex values and inconsistent font —
none found. `python test_recourse.py`: 526 passed, 0 failed, twice.

**One disclosed deviation from the approved mockup**: the mockup gave
each of the 4 bottom tabs a persistent identity hue (ink/green/amber/
red). Shipped version uses a single ink accent + soft pill for whichever
tab is active, no per-tab color at rest — decided that spending green/
amber/red as decorative nav color would dilute the "red means genuinely
urgent" principle the whole calibration pass was about. Flagged to Kiaan,
not shipped silently.

**Not done this pass, by design**: dark mode, Spanish translation, and a
dedicated colorblind mode/toggle are all still deferred — see
`design-system/recourse/MASTER.md`'s Open items. The baseline colorblind-
safe redundancy rule (icon + text badge alongside color) is live now, not
deferred; only a further dedicated mode is what's postponed.

Per both `ROADMAP.md`'s standing order rule and Kiaan's explicit "Then
stop and show me again before continuing down the roadmap": work stops
here for his review. Feature 2 (deadline tracking) does not start without
his sign-off on this implementation.

Kiaan reviewed the shipped bottom nav and asked for the mockup's per-tab
identity colors exactly as approved, not the simplified single-ink-accent
version flagged above as a deviation. Reverted: Check/Build/Explore/Rights
each carry ink/green/amber/red respectively, dimmed at rest, full color +
a small dot when active. The literal flat-opacity dimming from the mockup
fails WCAG's 3:1 floor for meaningful icons on the green/amber/red hues
(computed, not assumed -- e.g. green at 55% opacity measured 2.73:1), so
the dimmed tints are hand-computed replacements that clear 3:1 with a
small margin; the text label stays neutral gray/ink rather than tinted,
since a dimmed label would fail the 4.5:1 text floor outright. Visually
reads the same as the mockup; verified live via computed styles on both
the resting and active state, not just written and assumed.

---

## 2026-08-16 — Feature 2 shipped: deadline tracking with real Web Push

Next roadmap item after Feature 0's sign-off. Missed deadlines are the
#1 reason people lose an appeal, and the app previously calculated a
deadline and did nothing with it.

**A real architecture fork surfaced before writing any code**, flagged to
Kiaan directly: the roadmap's own Feature 2 text says "no server-side
storage of health data," but its acceptance criteria also demands
notifications that "actually fire on a real phone" -- and genuine Web
Push (the kind that reaches a phone even when the browser's closed)
technically requires the server to remember a push subscription address
and a wake-up time. Not case details, not the denial reason -- just
"notify this device at this date." But it's a new category of server
storage against a zero-exception privacy claim used as a competition
talking point. Asked Kiaan to choose between real Web Push (narrow,
disclosed server exception) versus local-only reminders (zero new
storage, but can't reach a closed browser). **He chose real Web Push.**

**What got built:**

- `push_store.py` (new module) -- VAPID keypair generation, persisted to
  a local PEM file (or `VAPID_PRIVATE_KEY`/`VAPID_PUBLIC_KEY` env vars in
  production, so redeploys don't silently invalidate every existing
  subscription) via `pywebpush`/`py-vapid`. A JSON-file-backed reminder
  store where `add_reminders()` only ever writes the fields in its own
  `REMINDER_FIELDS` allowlist (id, endpoint, keys, sendAt, title, body) --
  enforced in code, not just documented, so a case/health field literally
  cannot reach storage even by accident. A reminder is deleted the moment
  it's sent or found un-sendable (expired subscription), nothing lingers.
- A daemon thread (`push_store.scheduler_loop`), started on FastAPI
  startup, polls every 30s (`PUSH_POLL_SECONDS`) for due reminders and
  sends them via `pywebpush.webpush()`. A 404/410 (dead subscription) is
  pruned; any other failure is left for the next tick, not silently
  dropped.
- Four endpoints: `GET /api/push/public-key`, `POST /api/push/subscribe`,
  `POST /api/push/cancel`, `POST /api/push/test` (an immediate manual
  send, since waiting 30 real days to prove the pipeline works isn't
  practical -- this is what actually made real-device verification
  possible at all).
- `sw.js` gained `push` and `notificationclick` listeners -- shows the
  generic {title, body} payload as an OS notification, focuses or opens
  the app on click.
- Client: a "Track this deadline" button on the Check results screen
  (only requests Notification permission from this explicit click, never
  on page load -- ROADMAP.md's own "never on first load" requirement).
  Computes the 4 reminder times (deadline minus 30/14/3/1 days, 9am
  local, skipping anything already past) client-side, subscribes via
  `PushManager`, POSTs the schedule. Saves the case to
  `localStorage` (`recourse_saved_cases_v1`) regardless of whether push
  succeeds -- category and plan label only, the same fields already shown
  on screen, nothing new solicited. A new "Your tracked deadlines" panel
  on the Check tab lists every saved case with a live-computed days-left,
  colored using the same crit/soon thresholds as the results screen's own
  deadline clock, and a Remove button that deletes locally and cancels
  any pending server-side reminders.
- Handles both required degraded paths without erroring: permission
  declined (case still saves, a plain-language note explains reminders
  are off) and Push API unsupported entirely (same fallback).
- Privacy copy (Settings panel) and `HANDOFF.md`'s "Store nothing"
  principle both rewritten to state the exact, narrow exception -- what
  is and isn't kept -- rather than leaving the old absolute claim in
  place next to code that no longer fully matches it.

**Test suite**: widened `test_privacy()`'s persistence sweep from just
`recourse_app.py` to every first-party module actually in the live
app's import chain (`recourse_engine.py`, `recourse_triage.py`,
`state_data.py`) -- and immediately caught two real, pre-existing gaps
the original narrower test never covered: `recourse_engine.py` opens
files (turned out to be legitimate read-only static-asset loading, fixed
by asserting "never write mode" there instead of "never open at all")
and `recourse_evidence.py` also has file writes (confirmed it's an
offline pipeline script never imported by the live app, same category as
`build_index.py`, so excluded from the sweep on that basis, not silently
ignored). Added a new "11. PUSH NOTIFICATIONS" section: the reminder
allowlist is tested behaviorally (attempt to smuggle `treatment_category`
etc. through `add_reminders()`, assert it never reaches storage), plus
the full add/due/cancel lifecycle, three `webpush()` failure branches
(success, 410-prune, transient-retry) via a monkeypatched `webpush` so
nothing here makes a real network call in CI, and that the page/service
worker actually wire up the endpoints they claim to. 577 passed, 0
failed.

**Live verification, not just unit tests**: restarted the server after
every change and drove it directly. Confirmed `/api/push/public-key`
returns a real key; confirmed the actual click-through flow in a browser
where `Notification.permission` was hard-`denied` (a sound sandbox
default) -- the case still saved, the UI showed the correct "reminders
are off" explanation, no exception thrown; confirmed delete/cancel
removes the local case and clears its section. Then, separately, proved
the *live server's own background thread* -- not the test suite, which
shares the same `push_reminders.json` file and had to be run at a
different time to avoid cross-contaminating this check -- actually polls
and sends: one malformed test subscription produced a real, caught,
logged "Invalid p256dh key" warning and correctly stayed queued for
retry; one well-formed-but-unregistered subscription got a real HTTPS
POST, real VAPID JWT auth, and real RFC 8291 encryption sent to Google's
actual FCM push endpoint and was accepted (2xx) -- about the strongest
proof obtainable without a real subscribed phone.

**What's explicitly NOT verified, and needs Kiaan**: an actual OS-level
notification arriving on a real phone. `localhost` isn't reachable from a
phone, and the Push API requires a secure context, so real-device testing
needs either an HTTPS tunnel (e.g. ngrok) to this dev server or an actual
deploy (render.yaml already exists and now has `VAPID_PUBLIC_KEY`/
`VAPID_PRIVATE_KEY`/`VAPID_SUBJECT` documented, generated locally via
`python3 push_store.py`). This is flagged, not silently skipped -- it's
one of Feature 2's own explicit "Done when" items.

---

## 2026-08-16 — Feature 3 shipped: Community (structured outcome reports + moderated free text)

Next roadmap item after Feature 2. No existing patient community
(PatientsLikeMe, Inspire, HealthUnlocked) organizes around the fight with
the insurer instead of the diagnosis -- ROADMAP.md's Feature 3 is that.

**A real decision surfaced before writing code, put to Kiaan directly**:
this is the first feature to store real, self-disclosed case *outcome*
data server-side -- category, plan type, state, won/lost/waiting -- a
bigger step than Feature 2's minimal push subscription, and the roadmap
itself says "ask Kiaan before building" for exactly this reason. Asked
three multiple-choice questions:

1. **Scope this round**: structured-only (phase 3a) vs. structured + one
   moderated free-text field (phase 3a+3b). **He chose 3a+3b.**
2. **Who writes the community guidelines** the roadmap requires published
   before anything goes live: me drafting for his review, or him writing
   them himself. **He chose to write them himself.**
3. **What happens when someone clicks Report**: log-only, or auto-hide
   after a few reports pending review. **He chose auto-hide** (3 distinct
   reports, matching the number floated in the question).

**What got built:**

- `community_store.py` (new module) -- JSON-file store, same pattern as
  `push_store.py`. `add_report()`'s intake allowlist has no field for a
  name, insurer, or contact info in the first place -- there's no code
  path that could collect them even by accident, verified behaviorally in
  the test suite (tried to smuggle `name`/`insurer`/`ip_address`/`email`
  through, confirmed none reach storage). Structured fields (category,
  plan type, state, outcome, days to resolution, which of the Appeal
  Builder's ten sections were used) publish immediately -- "nearly
  unabusable," the roadmap's own phrase, since there's no free text to
  moderate. The one free-text field (~500 chars, optional) starts
  `pending` and is never in `list_public_reports()`'s output until
  `admin_approve_free_text()`.
- **Guidelines are a hard gate, not a UI hint**: `community_guidelines.md`
  ships as an explicitly-marked placeholder (contains the literal word
  "PLACEHOLDER"). `guidelines_published()` checks for that marker, and
  `add_report()` itself refuses to store anything while it's true --
  confirmed live by POSTing directly to `/api/community/report` with the
  UI bypassed entirely, got the same 400 refusal. The Community tab shows
  a "Coming soon" stub instead of the form until Kiaan replaces the file.
  **Kiaan's own task now**: write and commit real guidelines to
  `community_guidelines.md`, removing the word "PLACEHOLDER" -- nothing
  else needs to change for the feature to go live.
- **Report button + auto-hide**: `flag_report()` dedupes by a random
  per-browser token (`localStorage`, not identity) so one person looping
  the endpoint from devtools can't single-handedly hide something --
  `REPORT_HIDE_THRESHOLD = 3` distinct tokens hides a report pending
  review, matching Kiaan's choice.
- **Small-sample guard**: `aggregate()` withholds a percentage below
  `SMALL_SAMPLE_MIN = 20` resolved reports (roadmap: "no percentages
  under ~20 reports"), returning raw counts instead so the UI never
  implies false precision from 2 reports.
- **Admin moderation**: `/admin/community`, a small standalone page
  (deliberately NOT built with Feature 0's visual identity -- that pass
  was scoped to the product surface, this is an internal tool only Kiaan
  uses). Gated by `admin_key()`, a shared secret generated once and
  persisted like the VAPID keys (local file, or `ADMIN_KEY` env var in
  production -- same pattern, same reasoning). Lists everything pending
  free-text review or auto-hidden; approve/reject the free text, unhide,
  or delete the entire report.
- **Nav placement, not covered by any of Kiaan's answers, decided and
  disclosed rather than guessed silently**: didn't touch the 5-item
  bottom nav he just finished calibrating in Feature 0 -- added Community
  as its own `#community` view reachable via a card at the bottom of the
  Explore tab ("What happened to people like you") and a link in
  Settings. Worth revisiting once/if the roadmap's "Tab structure
  (revised)" 4-tab plan actually gets approved.
- Privacy copy (Settings) and `HANDOFF.md`'s "Store nothing" principle
  both extended to name this as the second, different-in-kind exception
  -- publishing self-disclosed outcomes is the feature, not an
  unfortunate side effect of it, and the copy says so plainly.

**Test suite**: new "12. COMMUNITY REPORTS" section -- the guidelines gate
refuses storage before publish (both the flag AND a direct `add_report()`
call), the identifying-field-smuggling check above, unknown
`evidence_sections` ids get silently dropped, free text stays non-public
until approved and stays gone after rejection, the small-sample guard
withholds a percentage below 20, the 3-distinct-token auto-hide/unhide
cycle, the admin key accepts/rejects correctly, and the page/admin-page
actually wire up the routes they claim to. Every row the test creates is
deleted and the guidelines placeholder is restored in a `finally`, so a
test run never leaves real-looking state behind in the shared JSON store.
615 passed, 0 failed.

**Live verification, not just unit tests**: restarted the server,
confirmed the Community tab shows "Coming soon" and the API refuses
`POST /api/community/report` directly while the shipped placeholder is
still in place. Temporarily swapped in test guidelines text, then via the
live running server: submitted a real report through the actual form
(not a direct API call), confirmed it appeared in the public list
immediately with the free text withheld, opened `/admin/community` with
the real generated key, approved the free text, confirmed it went public
on a fresh page load, flagged the report with 3 distinct tokens via
direct API calls and confirmed it vanished from the public list while
still showing in admin, unhid it, then deleted every test row and
restored the real placeholder file -- confirmed `guidelines_published()`
false and the store empty before finishing.

Per `ROADMAP.md`'s standing order rule, work stops here for Kiaan's
review -- and specifically, the feature does not have real content until
he writes and publishes the actual guidelines himself.

---

## 2026-08-16/17 — Feature 4 shipped: Maps (state choropleth + find-help map)

Next roadmap item after Feature 3. Two separate needs per ROADMAP.md, two
separate solutions: 4a (overturn rates and deadline/process by state,
outage states visually distinct) and 4b (pins for state regulator
contacts). Kiaan asked specifically whether to use Google Maps, Apple
Maps, or a free alternative -- Google needs an API key and a billing
account with a credit card even on the free tier; Apple's MapKit JS needs
a paid ($99/yr) developer account plus server-side JWT signing. The
roadmap had already ruled both out for exactly this reason. Built
**Leaflet + OpenStreetMap tiles** instead: free, no key, no account.

**A real data-integrity constraint shaped both maps, surfaced to Kiaan
before building rather than discovered after**: `state_data.py` already
has a deliberate rule that only California and New York get an
individually-verified regulator contact (real phone/agency/website) --
every other state points to NAIC's own directory instead, because a wrong
number during someone's actual health crisis is a real harm, not a
cosmetic bug. Rather than break that discipline to put a pin on all 56
jurisdictions, both maps reuse exactly what already exists: real-city
anchor coordinates from `STATE_ANCHORS` (already used for browser-side
"detect my state") and `contact_info()`'s existing, honest per-state
output. Nothing new was fabricated for this feature.

**What got built:**

- Self-hosted (no CDN, matching the project's standing zero-third-party-
  script stance): `us-atlas`'s `states-10m.json` TopoJSON (public domain,
  114KB), `topojson-client`, `d3-array`, `d3-geo` (small UMD bundles,
  ~60KB combined -- enough for `d3.geoAlbersUsa()`'s correctly-inset
  Alaska/Hawaii projection, the standard tool for exactly this, rather
  than hand-rolling a composite projection and risking a visibly wrong
  Alaska), and Leaflet (147KB JS + 15KB CSS).
- `state_data.FIPS_TO_STATE` -- the standard Census FIPS reference table,
  reproduced in full, joining the TopoJSON's boundary data to the app's
  own `STATES` table. `states_for_map()` assembles everything both maps
  need per jurisdiction from data that already existed -- nothing
  invented, so the maps can never disagree with the deadline calculator
  or Know Your Rights' table. New `GET /api/states` endpoint exposes it.
- **4a**, added to the Explore tab: an SVG US map, real boundary paths
  (not hand-drawn), colored by the same tokens the rest of the app
  already uses for these meanings (`--good` for verified overturn data --
  CA/NY only, since that's genuinely all the outcome data there is --
  `--deadline` for a real FERP outage, neutral gray for "no outcome data
  here but real deadline info still applies"). Every state is a
  keyboard-focusable, clickable target showing its real deadline/process/
  overturn info. `d3.geoAlbersUsa()` has no defined position for the 5
  territories (a real, disclosed limitation, not a bug) -- they're in the
  accessible data table below the map instead, with a note explaining why
  rather than silently dropping them.
- **4b**, added to the Find Help tab: a Leaflet map with a pin per
  jurisdiction at its real-city anchor coordinate, custom SVG `divIcon`
  markers (no default marker image files needed) colored the same
  verified/not-verified way as everywhere else. Clicking or keyboard-
  activating a pin opens a popup with the real contact info AND syncs the
  existing state dropdown + result panel below -- one answer reachable
  two ways, not two answers that could drift apart.
- **The one disclosed exception to "self-host everything"**: map tile
  images themselves come from OpenStreetMap's live tile servers at
  `{s}.tile.openstreetmap.org` -- there's no practical way to self-host a
  global tile pyramid for a school project. Stated plainly in the Find
  Help tab's own copy, with the required OSM attribution kept intact, and
  the map only initializes (so the tile request only fires) once someone
  actually opens that tab, not on every page load.

**Real bugs found and fixed through live verification, not assumed
correct from the code:**

1. `d3.geoAlbersUsa()` returns `null` (not a valid path string) for
   geometries outside its defined domain -- the 5 territories. Rendering
   `d="${path(f)}"` without checking for that produced literal `d="null"`
   attributes and real SVG parse errors in the console. Fixed by skipping
   any feature where the projector returns nothing, with a code comment
   explaining why rather than a silent `if(!d) continue`.
2. A genuine temporal-dead-zone bug: `showView()` runs synchronously at
   page load and, with this feature, can now call into code that reads
   `findHelpMapInstance` and `FIND_HELP` -- both declared with `let`
   further down the script than `showView()`'s own eager call site.
   Referencing a `let` binding before its declaration line has executed
   throws, even from inside a function body that only runs later. Fixed
   by moving all the loosely-related `let ... = null` top-level state
   (`EXPLORE`, `FIND_HELP`, `lastAssessBody`, `lastCaseLabel`,
   `lastDeadlineInfo`, `findHelpMapInstance`) up above `showView`'s call
   site as a group, closing off the same class of bug for any future
   caller too, not just patching the one that happened to be found first.
3. Leaflet's own keyboard handling (`keyboard: true` on a marker) checks
   `Enter` and calls `_openPopup()` **directly** -- verified by reading
   Leaflet's actual source, not assumed -- meaning a real `click` event
   never fires for a keyboard user. The marker's sync-to-dropdown logic
   was wired to `'click'`, so keyboard users would see the popup but the
   dropdown/result panel below would silently fail to update. Fixed by
   moving that logic to `'popupopen'`, the one event both a mouse click
   and a keyboard activation actually share.
4. The custom SVG pin's real tappable area measured 26x34px live --
   under the app's own 44px touch-target floor, the same class of gap
   caught once before on the Feature 0 settings button. Fixed by keeping
   the visual pin's teardrop shape at its natural size but wrapping it in
   a 44x44 bottom-anchored tappable box, re-measured live at exactly
   44x44 after the fix.

**Test suite**: new "13. MAPS" section -- `FIPS_TO_STATE` is bijective and
covers exactly the same 56 jurisdictions as `STATES`, `states_for_map()`'s
anchor and contact data match `STATE_ANCHORS`/`contact_info()` exactly (a
parity check against drift, same pattern as Feature 2/3's), the 5
FERP-outage states carry a warning through the map data too, all 6
self-hosted assets exist and are non-trivial size, the page references
every one of them and never a CDN host, and the accessibility/touch-
target markers (role, tabindex, 44px icon size) are present in the served
markup. 649 passed, 0 failed.

**Live verification, not just unit tests**: every check above (the two
render bugs, the TDZ bug, the keyboard-sync bug, the touch-target bug)
was caught by actually driving the running app in a browser -- fetching
real tiles from OpenStreetMap's real servers (confirmed via `naturalWidth:
256` on loaded `<img>` tiles, not just "no console error"), clicking and
keyboard-activating real markers and state paths, checking synced state
across the map and the pre-existing dropdown, and re-measuring the fixed
touch target's actual rendered size. Also hit, and want on record since it
cost real debugging time: `read_console_messages` in this environment
accumulates across navigations rather than resetting per-load, which
produced several rounds of chasing what looked like a persistent bug that
had, in fact, already been fixed -- the DOM state itself (`querySelectorAll`
for bad paths, actual computed sizes) was the reliable signal, not that
log.

---

## 2026-08-17 — Nav restructure: Community promoted to its own tab, Explore + Rights merged

Kiaan's direct instruction, following up on the tentative direction he'd
given the day before (saved to memory, not yet built): "the community tab
should be its own tab and the explore and rights tab should be combined
with the explore at the top."

**Changed**: the 5-item bottom nav (and matching desktop `.tabs` nav) is
now Check / Build / Explore / Community / Find Help. Rights' entire
content (three-step ladder, appealable-vs-not, ERISA rights, the 56-
jurisdiction deadline table, Medicaid note) moved into the `#explore`
view, appended after Explore's existing content -- Explore's charts and
map now literally come first on the page, per the explicit instruction.
The standalone `view-rights` section is gone; `#rights` is no longer a
valid route. Community's two secondary entry points from when it shipped
as Feature 3 (a teaser card at the bottom of Explore, a shortcut in
Settings) were both removed as redundant now that it's a primary tab like
every other one.

**One open decision, disclosed rather than silently invented**: the old
per-tab color scheme gave Rights the reserved `--deadline` (red) token.
Removing Rights as a standalone tab freed that slot, but red was
deliberately NOT handed to Community -- `--deadline` stays reserved for
the actual deadline clock only, per Feature 0's own design-system rule,
and no other verified hue existed to give Community instead without a
fresh WCAG pass nobody asked for. Community's bottom-nav active state
uses the same neutral ink treatment as Check for now. Same treatment for
the merged tab's label: "Explore & Rights" on desktop, "Explore" on the
space-constrained mobile bottom nav -- both placeholders pending an
actual naming decision, not treated as final.

**Test suite**: new "14. NAV STRUCTURE" section -- exactly one
`view-explore` section (Rights merged in, not duplicated), no
`view-rights` section remains, `view-community` exists, Explore's own
heading provably appears before Rights' content within the merged view
(an order check, not just a presence check, since "combined... at the
top" was the explicit instruction), both nav bars link to Community and
neither still links to a standalone Rights tab, and the redundant
Settings shortcut is gone. Caught one real test bug while writing this:
an early version of the "no standalone Rights link" check searched for
the bare text "Know your rights" anywhere on the page, which incorrectly
flagged the in-page heading that's supposed to still be there -- fixed to
check specifically for a `<a href="#rights">` nav anchor instead. 658
passed, 0 failed.

**Live verification**: navigated directly to `#explore` and confirmed via
the actual rendered DOM that Explore's charts/map appear before the
Rights content and the removed teaser card is gone; navigated to
`#community` and confirmed it's now reachable and highlighted as a
primary tab (ink icon, accent-soft pill, `aria-current="page"`) rather
than needing a secondary link. One transient false alarm during this
pass -- a `navigate()` call appeared to leave the wrong view active on
first read, but immediately re-verifying showed the hash, `currentView()`,
and visible section all correct; treated as a test-tooling timing quirk
this time, since the DOM state was unambiguous on retry, not as a real bug
to chase further.

---

## 2026-08-17 — Feature 5 shipped (core scope): Advocate mode

Last item in `ROADMAP.md`'s original build order (0 through 5). Its own
"Done when" checklist flags "validated against a real advocate's
workflow, ideally after Kiaan interviews one" -- surfaced that directly
before building anything, alongside three scoping questions, all answered
by multiple choice:

1. **Build now, or hold for that validation?** Build now -- react to
   something concrete later rather than an empty spec.
2. **Case storage?** Browser localStorage only, same discipline as
   Feature 2's saved cases -- no server-side advocate identity/login,
   which nothing in this app has ever needed before.
3. **Entry point?** A Settings toggle, off by default, not a 6th tab --
   protects the default single-patient experience from any clutter.
4. **Scope?** Core only this round: caseload management, urgency sort,
   aggregate stats. Batch letter generation raises its own real questions
   (export format, what happens to a per-case personal statement) and was
   deliberately deferred to its own pass.

**What got built:**

- A "Advocate mode" toggle in Settings (`localStorage`, key
  `recourse_advocate_mode_v1`, off by default) drives `ADVOCATE_MODE`.
  When off, nothing anywhere in the app looks or behaves differently from
  before this feature existed -- no banner, no extra button, no new tab.
- When on: a quiet status strip below the topbar ("Advocate mode · N
  cases") on every screen, linking to a new `#caseload` view that
  deliberately has no matching bottom-nav/`.tabs` entry -- reachable, not
  omnipresent.
- **Adding a case deliberately reuses Check's own triage output** rather
  than a second intake form: after running a real assessment for a
  client, an "Add to caseload" block appears (advocate mode on only) next
  to the existing "Track this deadline" button, asking only for a client
  label (the advocate's own reference, never sent anywhere) before
  storing category/plan/state/deadline alongside it. One set of triage
  logic instead of two that could drift, and the advocate is looking at
  that client's actual denial letter anyway.
- Caseload storage is its own separate key
  (`recourse_advocate_caseload_v1`) from Feature 2's saved-cases --
  deliberately not merged, since a patient's own 1-2 tracked deadlines and
  an advocate's caseload of other people's cases are different concepts
  that would just confuse each other's views if combined.
- The caseload view: aggregate stats (total / open / urgent-≤14-days),
  sortable by urgency (default) / client label / type of care, a
  status tracker per case (open / filed / resolved), and a remove path.
  No push reminders wired into caseload entries this round -- kept
  separate from Feature 2's push mechanism rather than conflating two
  features in one pass.
- Privacy copy (Settings) states plainly that the caseload -- including
  the client label -- never leaves the device, same as everywhere else in
  this app's privacy story.

**Two real bugs found live, not assumed correct from the code:**

1. `render()` rebuilds the Check results screen's HTML from scratch on
   every assessment, including a fresh `#advocate-add-block` with `hidden`
   baked into the template -- so even with advocate mode on, the block
   silently reverted to hidden after every single assessment, since
   nothing re-applied the current toggle state afterward. Fixed by calling
   `applyAdvocateModeUI()` at the end of `render()`, not just on toggle
   change and page load.
2. The caseload view's sort chips reused the existing `.chip` class from
   Explore's category-sort buttons -- which measured 36px tall live, under
   this app's own 44px touch-target floor. Not something Feature 5
   introduced; a pre-existing gap in a shared class that just hadn't been
   caught before. Fixed globally (`min-height:36px` to `44px`), which also
   corrected Explore's original sort chips as a side effect -- re-verified
   both live afterward, 44px on each.

**Test suite**: new "15. ADVOCATE MODE" section -- toggle exists and is
off by default, the caseload view exists with no matching primary nav
entry, the banner and add-block both start hidden, all three sort options
and the three-way status tracker are present, the privacy disclosure
exists, and the add-flow genuinely reads Check's own `lastDeadlineInfo`
rather than a separate path. 670 passed, 0 failed.

**Live verification**: toggled advocate mode on and confirmed the banner
appears and persists across reload; ran a real assessment and confirmed
the add-to-caseload block was hidden until the `render()` bug above was
found and fixed; added a client, then seeded two more at different
urgency bands directly into storage to check real sorting math (5 days /
90 days / 117 days all sorted correctly by default); verified label-sort
and category-sort; changed a case's status and confirmed the aggregate
stats recomputed correctly (a resolved case stops counting toward "open"
and "urgent"); removed a case; turned advocate mode back off and
confirmed the banner disappeared while the caseload data itself stayed
intact in storage (turning the mode off hides the view, it doesn't delete
anything); re-measured both the new and the pre-existing sort chips at
375px mobile width after the touch-target fix.

**What's explicitly not built this round, by design**: batch letter
generation and aggregate-stats-across-a-caseload's export/print path, and
the real-advocate workflow validation the roadmap itself calls for. Both
flagged, not silently skipped.

This closes out `ROADMAP.md`'s original Feature 0-5 build order.

---

## 2026-08-17 — Community goes live for real: guidelines published, self-delete built

Kiaan supplied the real community guidelines text (both the public-facing
copy and an internal moderation policy) and said go. This is the day the
Community tab's "coming soon" gate actually opens.

**Published**: `community_guidelines.md` replaced with the real text --
the file no longer contains "PLACEHOLDER," so `guidelines_published()`
now returns `True` and the live gate in `add_report()` accepts real
submissions. The internal moderation policy (Kiaan's Part 2) is not
user-facing -- appended to `HANDOFF.md` instead, since publishing it
alongside the public guidelines would be publishing Recourse's own
moderation playbook to the people it's meant to moderate.

**Went through the "before a single post goes live" checklist item by
item, not just published and moved on:**

- **Guidelines at a permanent URL, linked from every posting screen.**
  Neither existed before today. Added `GET /guidelines` (renders
  `community_guidelines.md` server-side via a small hand-rolled
  block-level markdown-to-HTML step -- safe because this file is
  Recourse's own controlled content, never user input) and linked it from
  both the Community tab's header and directly above the submit button
  ("By posting, you agree to...").
- **A real gap caught before shipping, not after**: the guidelines text
  itself promises "you can delete anything you've posted at any time."
  That wasn't true -- only admin-side deletion existed. Built real
  self-service delete: the browser's existing flag-dedup token now also
  gets recorded as `owner_token` on the row at post time (never returned
  in the public view), and a new `delete_own_report()` /
  `POST /api/community/report/{id}/delete-own` only succeeds if the
  token matches. The client remembers which report ids are its own
  (`recourse_my_community_reports_v1`, localStorage) so a "Delete my
  post" button only shows on someone's own posts, next to the existing
  "Report" button.
- **COPPA age gate (13+) for posting** -- not previously built. A
  required checkbox on the form, checked client-side for a fast message
  and again in `add_report()` itself (`age_confirmed` defaults `False`,
  so a request that omits it fails closed) -- the client checkbox alone
  is trivially bypassable and can't be the only enforcement. Reading
  stays open to everyone; only posting is gated.
- **3b review standard surfaced where it's used**: added directly to
  `/admin/community`'s own page, not left in a doc Kiaan would have to
  remember while actually moderating.
- **Exact honest privacy framing**: Settings' Privacy section now leads
  with Kiaan's specified sentence verbatim -- "We don't store anything
  from the Check or Build tools. If you post to the Community, we store
  what you post." -- with the existing fuller detail (push reminders,
  advocate mode, what exactly gets stored) kept below it as elaboration,
  not replaced.
- **Report button, removal process, privacy test**: already built and
  tested when Feature 3 shipped -- reconfirmed still correct, not rebuilt.
- **A place Kiaan checks daily**: this is the one item that's a process
  gap, not a code gap, and said so plainly in `HANDOFF.md` rather than
  papering over it -- `/admin/community` has no notification hookup, so
  moderation only works if he actually visits that page on a routine.

**Test suite**: rewrote `test_community_reports()`'s guidelines-gate
section, since it was built around the assumption that the shipped file
is always a placeholder -- now that real content ships permanently, the
test instead confirms the live file IS published, then temporarily swaps
in a placeholder to prove the negative case (posting blocked) still
works, and restores the real text afterward. Added: age-gate rejection
(missing and explicit-False), the full self-delete lifecycle (wrong
token rejected, correct token succeeds, already-deleted report raises
rather than silently no-opping), `/guidelines` renders real content, the
admin page's review-standard text, and the exact privacy sentence
(whitespace-normalized, since the source wraps it across lines for
readability -- caught this as a real false-fail during the pass, not
before). Also caught and fixed: my own explanatory comment in
`recourse_app.py` literally contained the substring `open()` while
explaining that the file doesn't call it -- tripped the privacy sweep's
blunt substring check on itself. Reworded rather than weakened the
check. 688 passed, 0 failed.

**Live verification**: confirmed the Community tab shows the real form
instead of "Coming soon"; confirmed `/guidelines` renders the actual
shipped text; submitted a report without the age checkbox (blocked with
the right message), then with it (succeeded); confirmed "Delete my post"
appears only on that browser's own post and actually removes it;
confirmed `/admin/community` shows the review standard.

**A pre-existing but newly-relevant note, not fixed today**: this
Community work reused `render_page()`'s existing pattern, and separately,
P2-1's new worked-example card calls `engine()` on every "/" load. Locally
that's free -- `recourse_app.py`'s own `__main__` block pre-warms the
engine before serving -- but `render.yaml`'s actual start command
(`uvicorn recourse_app:app`) skips that block entirely, so a real Render
deploy would lazily warm the engine on whatever request hits it first.
Worth fixing before the real Sept 1 deploy (P2-4 territory), flagged here
so it doesn't get lost, not fixed as a detour from what was asked today.
**Fixed same session, not deferred**: added a proper `@app.on_event("startup")`
hook that calls `engine()` -- FastAPI's own startup event fires regardless
of how uvicorn is invoked, unlike the `__main__` block, so this now
actually covers the real deploy path too. The `__main__` block's own
pre-warm print statement was left in place -- harmless, `engine()` is an
idempotent singleton, and it's a nice local-dev message either way.

---

## 2026-08-17 — P2-1 shipped: value before effort

Kiaan's revised plan (after reviewing actual build speed against the
Oct 26 deadline): Phase 2, Tier 1 and 2, in a specific order. First up,
and explicitly the highest priority of the batch: **P2-1**. The research
behind it: 70-80% of health-app users never return after the first
session, and the dominant cause is requiring effort before delivering
any value. The app previously gated everything behind a full multi-field
form before showing a single number.

**Built, against P2-1's own "Done when" list:**

- **Something useful within 15 seconds, no typing.** A new worked-example
  card sits above the form, always visible, computed server-side and
  baked into the page at load (`render_worked_example()`) -- no client
  fetch has to finish first. Not invented numbers: the category shown is
  whichever has the most real cases (`engine().categories()[0]`), and the
  deadline is run through the exact same `state_data.deadline_from()`
  math the real Check flow uses, for a concrete synthetic scenario (NY,
  denied 20 days ago) rather than a vague range. Clearly labeled "Real
  example, not a demo" so it can't be mistaken for the user's own result.
- **The first question alone produces a real result.** Reordered the
  form -- type of care now leads (previously buried after the letter
  paste, the denial-reason dropdown, state, plan, and internal-appeal
  fields). Picking one instantly shows a real historical rate from
  `META.categories`, already loaded in `boot()`, so there's no server
  round trip at all -- genuinely instant, not just fast.
- **Refinement framing, not prerequisites.** New copy directly under the
  category picker ("This alone gets you a real number below") and above
  the rest of the form ("each one makes your deadline and odds more
  precise") reframes every remaining field as sharpening, not gating.
- **Choice paralysis cut on a first visit.** All bottom-nav/desktop tabs
  except Check hide (`display:none`) the first time someone lands, via a
  `localStorage` flag (`recourse_has_engaged_v1`) that flips permanently
  the moment they either finish a real check or follow a link straight to
  another tab -- so a shared `#explore` or `#community` link never breaks,
  and a returning visitor never sees a stripped-down nav again.

**A real bug found and fixed while building this, not after**: the
worked example's "Check your own denial ↓" button was first built as a
plain `<a href="#cat-field-anchor">`. This app hijacks the URL hash
entirely for its own view routing (`#check`, `#build`, etc.) -- clicking
that link would have set `location.hash` to a value `showView()` doesn't
recognize, falling back to the check view (harmless) but *also* firing
`showView()`'s own `window.scrollTo(0, 0)`, which would have immediately
cancelled the native browser scroll the link had just performed. Fixed
by making it a real `<button onclick="scrollToCheckForm()">` that drives
`scrollIntoView()` and focus directly, never touching the URL hash.

**Test suite**: new "16. P2-1 VALUE BEFORE EFFORT" section -- the worked
example's numbers are checked against the same live computation Check
itself would produce (not hand-typed expectations), DOM order confirms
type-of-care genuinely leads the form, the instant-estimate wiring reads
`META.categories` rather than hitting an endpoint, and the choice-
reduction logic never hides Check itself. 705 passed, 0 failed.

**Live verification**: a fresh browser (all storage cleared) showed only
the Check tab, with the worked example and category-led form rendering
immediately; picking a category showed a real instant estimate with no
network request; a genuine navigation-state mixup during this pass (a
leftover `#community` hash from earlier testing in the same tab made the
Check view *legitimately* report zero-size elements) was caught, traced
to its real cause via `location.hash`, and confirmed as correct behavior
given that state rather than logged as an app bug; completing a real
check revealed the full nav and persisted that across reload.

Per Kiaan's instruction ("stop and show me after each one, but don't
wait around -- if I say go, keep moving"): this is P2-1, done. Next in
his specified order is P2-4 (hardening pass).

---

## 2026-08-18 — P2-4 shipped: hardening pass

Next in Kiaan's specified order after P2-1. The roadmap's own premise for
this one: "every real bug in this project was found by testing, not by a
failing metric... that pattern means more exist." It held again -- two of
the ten checklist items surfaced real bugs, one of them severe.

**Worked through item by item, each with its own live verification:**

- **Zero-match category+state combination.** `_support_for()` in
  `recourse_engine.py` fell through its exact -> cat_state -> cat ->
  overall fallback ladder all the way to the whole 103k-case corpus for a
  genuinely unrecognized category, reporting misleadingly high "strong
  confidence" for something that isn't tracked at all. Fixed by explicitly
  nulling `cat` when `_checklist_for(cat)` returns `None`. Separately
  confirmed the *actual* concern on the roadmap -- a real category and
  state with zero exact matches -- was already handled correctly by the
  existing fallback chain (`Chiropractic & alt.` x `WY`: 194 matching
  cases, moderate confidence, not a crash).
- **Future-dated and 20-year-old denial letters.** A 2050 date previously
  computed "8658 days left, normal urgency" with no error signal.
  `_parse_date()` now rejects (400, clear message) anything more than a
  day in the future; a matching client-side `max` on the date input is a
  first line of UX defense, real enforcement stays server-side. A 20-year-
  old date was already handled correctly (`urgency: expired`) -- no fix
  needed, confirmed by direct testing rather than assumed.
- **Free text length, emoji, pasted HTML.** `description` and
  `personal_statement` had no server-side cap at all (unlike Community's
  `free_text`, which already had one). Added `MAX_DESCRIPTION_CHARS`
  (4,000) and `MAX_PERSONAL_STATEMENT_CHARS` (8,000), enforced server-side
  with matching client `maxlength` attributes as the UX layer. Confirmed
  the app was already safe on the injection side -- every render path uses
  `esc()` or `.textContent`, never raw `innerHTML` -- by deliberately
  pushing `<script>alert(1)</script>` and emoji all the way through
  `engine().assess()` into a real drafted letter and confirming it lands
  as inert text.
- **fetchJSON hardening across every remaining call site.** P2-1 had
  already built the pattern (`FetchError`, `fetchJSON()`,
  `friendlyFetchError()`) for the Check form; this pass applied it
  everywhere else -- `boot()`'s meta/explore/find-help/map loads, letter
  reading (PDF and the paste-suggestion path), push subscribe/cancel,
  and all of Community's report/delete/flag/list calls. One bare `fetch()`
  now remains in the whole client script: `fetchJSON`'s own
  implementation (a regression test in "17. P2-4 HARDENING" enforces
  this going forward). Real side effect worth naming: several of these
  were previously un-timed-out `fetch()` calls awaited sequentially inside
  `boot()` -- a single hung connection anywhere in that chain would have
  stalled the entire boot sequence indefinitely, not just degraded one
  tab. They now time out at 20s like everything else. `loadCommunityReports()`
  also gained its own inline error+retry UI, since it's reachable from four
  different places (initial load, submit, delete, filter change) and
  previously had no failure handling of its own.
- **localStorage disabled or blocked -- the severe one.** `ADVOCATE_MODE`
  and `HAS_ENGAGED` (P2-1) were read directly off `localStorage` at
  top-level script scope, no try/catch. `communityToken()` had the same
  gap on its read. `localStorage` can throw just from being touched, not
  only on write -- private browsing in older Safari, some corporate
  policies, a blocking extension. Confirmed live: with
  `Storage.prototype.getItem`/`setItem` patched to throw, the *entire app
  failed to load* before this fix, since the throw happened before a
  single function definition or event listener was ever reached. Fixed
  with one shared `safeLocalGet()` helper; confirmed live afterward that
  the same blocked-storage browser boots normally, `communityToken()`
  still returns a usable (session-only) token, and a full Community post
  submits successfully end to end.
- **Back button and refresh mid-flow.** Confirmed live: Check ->
  Explore -> Community -> back -> back correctly lands on Explore then
  Check at each step (the existing `hashchange` listener was already
  correct, just previously unverified). Refresh mid-flow on the Build tab
  -- after typing a personal statement and confirming some evidence --
  restored everything (`restoreAppealProgress()` already ran
  unconditionally on load). Refresh mid-flow on the Check form clears
  typed fields, which is expected: the roadmap's bar is "no blank screen
  or spinner forever," not "preserve every field," and there's no draft-
  save for that form.
- **aria-live on loading states -- a real accessibility gap.** The Check
  form's loading spinner and the results container were both completely
  silent to screen readers: nothing announced that loading had started or
  that results had landed. Same gap on the letter-reading status line
  (PDF upload and on-device OCR) and the "detect my state" geolocation
  status. Fixed the status lines with `role="status" aria-live="polite"`.
  Deliberately did *not* add `aria-live` to the results container itself
  -- blasting an entire rich results section through a live region is the
  kind of overwhelming announcement screen reader users actively complain
  about. Instead gave `#out` `tabindex="-1"` and moved focus there after
  every submit, success or failure, so a screen reader user's reading
  cursor follows the content instead of silently staying on the submit
  button. Confirmed live that `document.activeElement` is `#out` after
  submit, and that the focus move draws no visible ring (the app's
  `:focus-visible` pattern doesn't fire for programmatic `.focus()`).
  A full screen-reader-voice pass is P2-5, not this.
- **Network throttled and network off.** Confirmed live on the real
  production code paths, not just unit-level: a genuinely offline Check
  submission produces the clear "Couldn't reach the server" message with
  a working Try Again that recovers once the network returns; a
  connection that never resolves at all times out via `fetchJSON`'s
  `AbortController` and produces the "taking too long" message; a slow-
  but-eventually-successful connection (3s delay) keeps the spinner
  visible and the submit button disabled throughout, then resolves
  cleanly -- no premature error, no hang. No dangling requests left
  behind afterward.
- **Two tabs open at once.** No dedicated test needed beyond the above --
  the app has no shared in-memory or socket state between tabs, every
  request is independent, and `localStorage` writes are safely serialized
  by the browser. Nothing in this architecture can deadlock or corrupt
  state across tabs; the worst case is a stale list until the other tab
  refreshes, which is within the roadmap's stated bar.

**Test suite**: "17. P2-4 HARDENING" grew alongside each item above rather
than being written after the fact -- date validation, free-text caps and
their exact client/server wiring, a regression guard that fails if any
future change reintroduces a bare `fetch()` outside `fetchJSON`, the
`safeLocalGet()` fix and confirmation every other `localStorage.getItem`
call is still inline-guarded, the `hashchange`/`restoreAppealProgress()`
wiring, and the aria-live/focus-management wiring. 734 passed, 0 failed.

Per Kiaan's specified order, next is P2-5 (accessibility, with real
screen reader testing).

---

## 2026-08-18 — P2-5 shipped: accessibility (everything but the one thing only Kiaan can test)

Next in Kiaan's specified order after P2-4. Some of this list was already
done (44px targets, 4.5:1 contrast, focus rings, 200% zoom, no mobile
overflow); this pass closed out the rest of it -- landmarks and heading
hierarchy, keyboard-only navigation, `prefers-reduced-motion`, form errors
announced to assistive tech, and the map's data-table alternative. Real
screen reader testing (VoiceOver/NVDA) is the one item that genuinely
needs a human on a real device -- see ROADMAP.md's P2-5 section for the
exact checklist left for Kiaan, including what to specifically listen for
given everything below.

**Two real bugs found, both by testing, not by inspection:**

- **No `<h1>` existed anywhere in the app.** Each of the six views
  (Check, Build, Explore, Find Help, Community, Caseload) is shown one at
  a time -- the rest are `display:none`, so only the visible one's
  headings ever reach the accessibility tree -- and each jumped straight
  to `<h2>` with nothing above it. This is exactly what screen reader
  "jump to next heading" navigation flags as broken: no page-level
  heading to orient from, and multiple sibling `<h2>`s with no parent.
  Fixed by promoting each view's own top header to a real `<h1>`, and its
  direct-child section headings from `<h3>` to `<h2>` so nothing skips a
  level (the "Know your rights" sub-view inside the merged Explore tab
  correctly stayed `<h2>` as a genuine sibling section, not a child, so
  its own `<h3>` children needed no change). Deliberately kept this a
  semantics-only change: this app's CSS styles headings by tag
  (`h1{font-size:38px}` vs `h2{font-size:23px}`), so promoting the tag
  without also decoupling visual size would have been an unrequested
  visual redesign riding along with an accessibility fix -- exactly the
  kind of scope creep Kiaan has said not to do unprompted. Two new CSS
  classes, `.view-h1` and `.subhead`, keep every promoted heading
  rendering at its exact original size and weight; confirmed live via
  computed styles (not just eyeballing) that this is byte-identical to
  the pre-fix appearance.
- **The Settings modal's keyboard focus trap silently skipped the
  advocate-mode checkbox.** The trap's "list of focusable elements" only
  queried `button, a[href]`. The checkbox (`<input type="checkbox">`)
  sits after the last link in the panel's DOM order and is neither a
  button nor a link, so the trap treated the last *link* as the true last
  element. A keyboard user tabbing forward from that link hit the trap's
  wrap-around logic and got bounced straight back to the close button --
  confirmed live, before the fix, that the checkbox was **completely
  unreachable** by forward Tab. Fixed by expanding the selector to
  `button, a[href], input, select, textarea, [tabindex]:not([tabindex="-1"])`.
  Confirmed live afterward in both directions: Tab from the checkbox
  correctly wraps to the close button, and Shift+Tab from the close
  button correctly wraps to the checkbox -- the checkbox is now a real
  stop in the cycle instead of a hole in it. Escape-to-close and
  focus-return-to-opener were already correct and were re-confirmed live,
  not assumed.

**Everything else on the list, confirmed rather than assumed:**

- **Keyboard-only navigation.** No positive `tabindex` anywhere (natural
  DOM-order tab flow throughout -- nothing needed a hand-maintained
  custom order). No clickable `<div>` built without keyboard support --
  every custom interactive element in the app is a real button, link, or
  form control, except the state map's SVG `<path role="button">`, which
  already had explicit Enter/Space handling from Feature 4 (re-verified
  here, not re-built).
- **`prefers-reduced-motion`.** Both motion sources in the entire client
  script -- the shared `scrollTo()` helper and the worked-example CTA's
  direct `scrollIntoView()` call -- already gate on
  `matchMedia('(prefers-reduced-motion: reduce)')`. No CSS `@keyframes`
  exist anywhere in the stylesheet to sidestep it, and the loading
  spinner (`.spin`) is static text/padding, not an animated graphic. Nothing
  to fix; confirmed rather than assumed.
- **Form errors announced to assistive tech.** Community's submit-status
  line (validation messages like "choose a type of care," the age-gate
  message, and server errors alike) is `role="status"`; every network/
  server error path built in P2-4 is `role="alert"`. Both were already in
  place from earlier work -- this pass confirmed the coverage rather than
  re-doing it.
- **Landmarks and heading hierarchy.** Both persistent nav bars are
  labeled (`aria-label="Main"`), page content sits in a `<main>` landmark,
  and the heading fix above closes out the hierarchy half of this item.
- **The map has a data-table alternative.** The Explore choropleth's
  "See this as a table instead" disclosure (built in Feature 4) is still
  present and still functional, and explicitly tells the reader where to
  find the 5 territories AlbersUsa can't place on the projection. Find
  Help's map has a different but equally real alternative: its state
  dropdown and its map markers both resolve through the exact same
  `showStateHelp()` function, so skipping the map produces identical
  content, not a lesser version of it -- confirmed by reading the code
  rather than assumed from the existing copy that claims it.

**Test suite**: new "18. P2-5 ACCESSIBILITY" section -- exact-string
checks for every view's `<h1>`/`<h2>` promotion (including a regression
guard that the old unclassed `<h2>`s are gone, not just that the new ones
exist), the focus-trap selector fix, the reduced-motion wiring, the
aria-live/landmark coverage, and the no-positive-tabindex /
no-clickable-div-without-keyboard-support sweep. 763 passed, 0 failed.

Per Kiaan's specified order, next is P2-2 (status pipeline).

---

## 2026-08-18 — P2-2 shipped: status pipeline

Next in Kiaan's specified order after P2-5. The product previously ended
at "here's your letter" -- real appeals run for months across multiple
stages, and there was no reason to come back. This adds an explicit
6-stage tracker (Denied -> Internal appeal filed -> Internal decision
-> External review filed -> External decision -> Resolved) to every
saved case, in both Feature 2's Saved Cases and Feature 5's Advocate
Caseload.

**Design decision made before writing any code**: one shared
implementation, not two. `STAGES`, `stageObligation()`, `advanceStage()`,
and `stageBlockHTML()` are used by both trackers rather than duplicated --
same reasoning already established for `ERISA_RIGHTS` (shared between the
letter and the checklist so the two can't drift apart).

**The part that actually mattered: getting the deadlines right.** Every
stage's "the plan/reviewer must respond by X" claim is a new legal
assertion this app makes to a real person, at the same stakes level as
the external-review deadline calculator that already had a two-month-wrong
bug as this project's own cautionary tale. Rather than invent plausible-
sounding numbers, every deadline traces to a specific, cited federal
regulation:

- Internal appeal filing window: ERISA's claims-procedure regulation, 29
  CFR 2560.503-1(h)(2)(i) -- "not less than 180 days," a floor.
- The plan's internal-appeal decision window: the same regulation, 29 CFR
  2560.503-1(i) -- 72 hours for urgent care, 30 days for other pre-service
  claims. The app doesn't currently distinguish pre- from post-service, so
  the non-urgent copy states the 30-day figure and notes it can run up to
  60 days for care already received, rather than picking one and hiding
  the other case.
- The external reviewer's decision window: the federal external-review
  regulation, 45 CFR 147.136(d) -- 45 days standard, 72 hours expedited.
  States running their own process must be at least this protective, so
  it's disclosed as a floor -- the same "federal floor estimate" framing
  the deadline map already uses for unverified states, extended to a new
  kind of estimate rather than inventing a new disclosure standard.
- The external review *filing* deadline is not re-derived -- it reuses
  Check's own already-verified `deadline_from()` output directly.

**Built:**

- `stageObligation(entry)`: given a case's current stage and the date it
  entered that stage, returns what's owed, by when (or null once nothing
  further is owed -- external_decided and resolved), and the regulatory
  note, with `isUrgent` correctly switching between the day-count and
  hour-count versions of each rule.
- `stageIsOverdue(entry)`: true once a computed deadline has passed.
  Rendered as an explicit banner, not just a color change -- "an
  unanswered appeal is itself grounds for escalation," directly from the
  roadmap's own wording, with a concrete next action (call the plan or
  reviewer directly, or the state regulator via Find Help).
  `caseloadStats()` now surfaces an overdue count in the Caseload view's
  stat row, so an advocate managing several cases sees it at a glance
  instead of having to open each one.
- `advanceStage(entry, outcome)`: moves to the next stage and records the
  date, refusing to advance past `resolved`. The transition into
  `resolved` specifically requires an outcome (won/lost) in the same
  click -- two explicit buttons ("Mark resolved -- won" / "-- lost")
  instead of one generic "advance" button, so the win/lose fact can't be
  skipped the way a separate follow-up step could be.
- `startOutcomeReportFromCase(id, store)`: the "feeds directly into
  outcome reporting" requirement. Jumps to Community, opens the report
  form, and prefills category, state, plan type, and outcome from the
  resolved case. Free text and the age-gate checkbox are deliberately
  left for the person -- the free text is supposed to be in their own
  words, and age confirmation has to be an active choice. Required adding
  `categoryValue`/`stateValue`/`planValue` (the raw `<select>` option
  values) alongside the case's existing display-text fields
  (`category`/`state`/`plan`, which hold friendly text like "Through an
  employer" for on-screen labels) -- a real gap caught while building
  this: prefilling a `<select>`'s `.value` with display text silently
  selects nothing, since it doesn't match any option's actual value.
- **Migrated, not broken**: the Advocate Caseload's old 3-value `status`
  field (open/filed/resolved) is replaced by the new stage model, with
  `migrateCaseloadEntry()` translating any pre-existing entry on read
  (open -> denied, filed -> external_filed, resolved -> resolved) so
  upgrading doesn't silently discard an advocate's in-progress caseload.
  No real users yet, so a lossy-but-reasonable mapping was an acceptable
  call rather than something needing sign-off.

**Test suite**: new "19. P2-2 STATUS PIPELINE" section. Client-side logic
has no Python equivalent to call directly, so presence/wiring is checked
the way this file always has (the six stages exist in order, every
deadline's regulatory citation is present, the shared-not-duplicated
wiring, the migration, the Community handoff's exact field mapping). The
part that actually needed proving -- the date arithmetic -- was verified
live in a real browser by calling `stageObligation()` and `advanceStage()`
directly with controlled inputs and checking the returned dates:
`denied` + 180 days, `internal_filed` + 30 days (and the urgent 72-hour
branch), `external_filed` + 45 days (and its urgent branch),
`internal_decided`/`external_decided`/`resolved` correctly returning no
further obligation, overdue detection correctly true/false on past/future
dates, and `advanceStage()` correctly walking all six stages in order and
refusing to advance past `resolved`. Also live-verified: a real Check
submission through to a tracked Saved Case, clicking the actual rendered
"Mark 'Internal appeal filed'" button and confirming the stage persisted;
the same for a real Advocate Caseload entry through `addToCaseload()`
and the rendered Caseload view; the full "Mark resolved -- won" ->
"Report this outcome to Community" flow landing on `#community` with the
form visible and all four fields correctly prefilled; and a synthetic
old-format caseload entry (`status: 'filed'`) correctly migrating to
`stage: 'external_filed'` on load. 778 passed, 0 failed.

Per Kiaan's instruction, next up: three new roadmap items he added
directly -- P2-8 (rebuild the Appeal Builder around the specific reasons
extracted from the actual denial letter, the flagship rebuild and top
priority), then P2-9, then P2-10, one at a time with a stop after each.

---

## 2026-08-18 — P2-8 shipped: Appeal Builder v2 (the flagship rebuild)

Kiaan's own framing: "the most important thing left to build... the
difference between a well-organized checklist and a tool that does what
an advocate does." The ten sections were generic by treatment category --
everyone appealing the same kind of denial saw the same checklist,
regardless of which specific reason the plan actually gave. A real
advocate reads the letter, finds the two or three specific rationales,
and rebuts each one directly. This is that: extract the stated reasons,
match each against corpus cases where a reviewer addressed that same
rationale, build one real rebuttal block per reason, and let the letter
itself argue point by point instead of generically.

**Extract, match, rebut -- built exactly in that order:**

1. **Extraction is rule-based, not model-based, on purpose.** Running the
   letter through an LLM would mean sending it to a model -- directly at
   odds with this app's own "nothing from Check or Build is sent to or
   stored on our servers" claim and its explicit no-AI-generated-content
   policy (Settings: "The letter is a template, not AI"). Instead,
   `extract_denial_reasons()` splits the letter into sentences and keeps
   the ones containing a known `DENIAL_PHRASE_CUES` marker -- the same
   phrase list `detect_denial_language()` already used, just applied per
   sentence instead of once for the whole letter. Tested against a real
   two-reason sample letter: correctly pulled both the medical-necessity
   sentence and the coding-error sentence as two separate reasons.
   Deliberately conservative -- it will miss a real reason phrased
   without one of the known cue words (confirmed: "failure of
   conservative therapy" language doesn't match anything), which is
   exactly why confirmation, editing, and manual entry are required parts
   of the design, not an afterthought bolted on.
2. **Matching reuses `precedents()`'s existing TF-IDF retrieval entirely**
   -- called once per confirmed reason instead of once for the whole
   free-text description. `reason_rebuttal()` splits the result by
   outcome and reports an overturn rate among that matched set,
   small-sample guarded (fewer than 8 matches: no numeric rate shown).
   The real payoff, confirmed against the live corpus: two different
   reasons from the same test letter got genuinely different rates (5%
   vs. 50%), proving this is actually differentiating between reasons --
   the old corpus-wide category rate would have shown the identical
   number for both.
3. **One rebuttal block per reason**, rendered in a new section kind
   (`'rebuttal'`) and quoted point-by-point in the letter itself
   (`"1. THE PLAN STATED: \"...\""`, each followed by its real matched
   case and rate, or an honest "no closely matching case was found"
   when nothing does -- never a fabricated citation, same discipline
   Section 8 already had).
4. **The ten sections as scaffolding**: Section 1 ("The denial itself")
   is now the confirm-your-reasons step -- extracted candidates shown
   as editable, checkable rows, with an explicit "+ Add a reason" manual
   path for anyone who won't paste a letter at all, and a "Skip -- use
   general guidance instead" escape hatch. Once confirmed, Section 1
   lists the actual reasons as recorded items and Section 6 (renamed
   "Reason-by-reason rebuttal") shows the real per-reason blocks --
   replacing its old behavior of hiding entirely for denial types like a
   flat "not covered benefit" exclusion. Confirmed live: that exact case
   now gets a real rebuttal section once a specific reason is confirmed,
   where the old category-only gate would have shown nothing at all.

**Backward compatible by construction, not by accident.** `sections()`
and `draft()` both take an optional `reasons` parameter; `None` or `[]`
produces the exact original output byte-for-byte (confirmed via direct
comparison) -- this only activates once someone has actually confirmed
reasons, never changes behavior for anyone who skips it.

**The photo/OCR path needed its own extraction**, same constraint
`detectDenialLanguageClientSide()` already has: a photographed letter's
text can never reach the server at all (see P2-10), so
`extractDenialReasonsClientSide()` is a structural JS port of the same
algorithm, reading the same server-injected `DENIAL_PHRASE_CUES` so the
two can't drift apart.

**Two real bugs found while testing, both fixed:**

- **A stray `\r` leaking mid-sentence into extracted text.** Real-world
  letters can carry Windows-style `\r\n` line endings (pasted from Word,
  Outlook, a Windows-originated PDF); the extraction code only replaced
  `\n`, leaving a literal carriage return sitting inside the extracted
  sentence. Fixed by normalizing all whitespace runs, not just newlines,
  in both the Python function and its JS mirror.
- **A genuine timing race in the confirm-reasons UI.** The letter-reading
  handlers are async (a server round trip for paste/PDF, on-device OCR
  time for a photo), so a fast user could reach Build tab's confirmation
  step before extraction actually finished, seeing zero candidates when
  there should have been some. Fixed with `refreshReasonDraftIfOpen()`,
  called after each extraction path resolves -- but deliberately guarded
  to only refresh while the step is still untouched (no rows typed,
  none unchecked), so it can never silently discard something the person
  already edited by hand.

**A design constraint worth naming**: TF-IDF similarity in this corpus
has no clean threshold separating a genuinely relevant match from a
coincidental one -- confirmed directly by comparing a real reason's best
matches (similarity ~0.13-0.26) against a deliberately nonsensical
query's matches (~0.08-0.16), which land in essentially the same range.
`reason_rebuttal()` therefore relies on the same word-count floor
`precedents()` already has (a reason needs at least 4 words to search on
at all) rather than an invented similarity cutoff that wouldn't actually
distinguish good matches from noise.

**Test suite**: new "5b. P2-8 APPEAL BUILDER V2" and "5c. P2-8 API
WIRING" sections -- extraction correctness against a real sample letter
(including the now-fixed `\r\n` case), `reason_rebuttal()` against the
live corpus (confirmed two reasons get different rates, confirmed the
word-count no-match path is honest rather than fabricating), both
`sections()` and `draft()` in both modes (with/without reasons) including
the not-covered-benefit case that used to hide Section 6 entirely, and
the full client-side wiring (extraction mirror, confirm UI, manual entry,
rebuttal renderer, the reasons-aware rebuild path, the skip fallback).
One flawed test assumption caught and fixed along the way: a "nonsense"
query was expected to match nothing, but TF-IDF has no such floor here --
switched that assertion to the real no-match trigger (a too-short
reason), rather than papering over the failure. 811 passed, 0 failed.
Live-verified end to end in a browser: paste a real two-reason letter,
confirm extracted reasons, watch Section 6 and the letter both populate
with real, differentiated overturn rates, "Edit reasons" reopen correctly
pre-filled, a real page refresh persist everything, and "Skip" correctly
fall back to the original generic behavior.

Per Kiaan's instruction, next up: P2-9 (generate the requests, not just
recommend them).

---

## 2026-08-18 — P2-9 shipped: generate the requests, don't just recommend them

Next in Kiaan's specified order after P2-8. The app used to just say "ask
your plan for the clinical rationale" and "get a letter of medical
necessity" -- telling someone to do something hard, not helping them do
it. This generates three real, sendable documents and tracks them where
the status pipeline already lives, not in a separate list.

**Two new standalone letters, both single-source-of-truth reuses, not new
hand-typed content:**

- `draft_erisa_request()` -- addressed to the plan, demands the same
  three `ERISA_RIGHTS` items already used in the main appeal letter's own
  request section and Section 7's checklist, cited to the actual
  regulation (29 CFR 2560.503-1). Meant to go out on its own, often
  before the appeal itself is ready, since what it gets back is what the
  appeal should rebut.
- `draft_medical_records_request()` -- addressed to the provider's
  records department, requesting the exact category-specific documents
  Section 2's own `evidence_items` already names, reframed from a
  self-check ("do you have this?") into a request ("please provide
  this"). Both generated once inside `assess()`, alongside the main
  letter -- cheap, no extra corpus lookup.

**The third document didn't need building from scratch.** Section 3
(Letter of medical necessity) was already a printable prescriber
checklist; P2-9's actual work was making it carry P2-8's confirmed
reasons when they exist, so the prescriber's office answers the plan's
exact words instead of describing the condition generally --
`sections()` now attaches a `stated_reasons` field to Section 3 (and
`printSection()` prints them at the top of the handoff page) whenever
reasons have been confirmed, with the same backward-compatible `None`
fallback pattern P2-8 already established.

**Tracking is integrated by construction, not by convention.**
`requestBlockHTML()` is called from inside `stageBlockHTML()` -- P2-2's
own shared render function -- so a request's sent date and follow-up
status render in the exact same card as the case's appeal stage, for
both Saved Cases and the Advocate Caseload automatically, since both
already go through that one function. Deliberately did NOT give the
10-day follow-up threshold a regulation citation the way
`stageObligation()`'s real legal deadlines get one -- it's a practical
nudge, not a legal claim, and dressing it up as one would have been
dishonest in the other direction from under-claiming. Calibrated to the
roadmap's own "it's been 11 days" example; confirmed live that 9 days
stays silent and 10-11 days nudges.

**Test suite**: new "5d. P2-9 READY-TO-SEND REQUESTS" and "5e. P2-9
CLIENT WIRING" sections -- both letters' addressing and content-reuse
correctness, `assess()`'s extended response shape, Section 3's
reasons-aware vs. original behavior (with an explicit no-regression
check for the no-reasons path), and the client-side persistence/render/
tracking wiring. 829 passed, 0 failed. Live-verified end to end: a real
Check submission through to both new documents rendering correctly in
Build tab, "Mark sent" persisting to the actual tracked case and
re-rendering, the follow-up nudge appearing exactly at the 10-day
boundary and not before, and the same tracking rendering correctly in
both Saved Cases and a real Advocate Caseload entry.

Per Kiaan's instruction, next up: P2-10 (photo and OCR privacy
verification) -- the one item on his list with an explicit instruction to
verify before building anything: confirm OCR is genuinely client-side and
the image is never written to storage or a cache, test with airplane
mode on, and if it holds up, say so plainly in the UI.

---

## 2026-08-18 — P2-10 shipped: photo/OCR privacy, verified before building anything

The last of the three items Kiaan added directly, and the one with an
explicit process instruction attached: verify first, build the UI claim
second, in that order. Followed literally -- and the verification pass
itself found a real, previously-undiscovered bug before a single line of
UI copy changed.

**The bug.** Tesseract.js spins up its own Web Worker internally and
calls `importScripts()` with the self-hosted `langPath`/`corePath`/
`workerPath` values *from inside that worker*. A root-relative URL
(`/static/tesseract/worker.min.js`) doesn't resolve against the page's
origin inside that context the way it does everywhere else in this app
-- confirmed directly via the console: `Uncaught SyntaxError: Failed to
execute 'importScripts' ... The URL ... is invalid`. This silently broke
every real photo-OCR attempt from the moment the feature was built,
surfacing to a user only as the generic "Couldn't read that photo" catch
-- no console access, no way to know the actual cause. Found by testing
with a real image (a canvas-rendered synthetic denial letter, not a
placeholder assumption that OCR already worked), not assumed away.
Fixed by building all three paths from `location.origin` instead of
root-relative strings.

**Verification, each step a real check:**

- Instrumented `fetch`/`XMLHttpRequest` on `window` and ran the real,
  fixed `handleImageOCR()` against a synthetic image embedding a fake
  "secret" marker string (`XJ4471829-SECRET`) -- **zero network requests
  fired**, and the extracted text (including the marker) landed correctly
  in the letter field, entirely client-side.
- Inspected IndexedDB, Cache Storage, and `localStorage` before and after
  -- no trace of the image or its extracted text anywhere. The one
  IndexedDB entry that exists (`keyval-store` -> `./eng.traineddata`) is
  Tesseract's own generic English language model, identical for every
  user and unrelated to any specific photo -- confirmed by reading its
  actual contents, not assumed from the key's presence.
- Read the service worker's own source directly rather than trusting its
  intent: `return cached || network` -- genuinely cache-first, not
  network-first-with-a-cache-fallback. All four Tesseract assets
  (`tesseract.min.js`, `worker.min.js`, `tesseract-core.wasm.js`,
  `eng.traineddata.gz`) are listed in its pre-cached `APP_SHELL` and
  confirmed present in live Cache Storage after a page load. This is the
  actual mechanism that makes "works in airplane mode" true, not an
  aspiration.
- Confirmed `navigator.serviceWorker.controller` is active and controlling
  the page -- the cache-first fetch handler is genuinely in effect, not
  just registered.

**Only then, the UI update.** Both existing privacy-claim locations (the
Check form's photo-upload hint, and Settings' Privacy section) already
stated the architecture correctly, written when the feature was first
built -- but that claim had never actually been true for a real user
attempting a photo, since OCR was silently failing 100% of the time
before this pass. Strengthened both to point at how a skeptical user can
verify the claim themselves: try it in airplane mode. Not a new claim,
the same one made provable.

**Test suite**: new "5f. P2-10 OCR PRIVACY VERIFICATION" section --
confirms the `location.origin`-based fix landed, that `handleImageOCR()`
still has no `fetch()` call anywhere in it, that Tesseract.js is
self-hosted rather than CDN-loaded, that the service worker's `SW_JS`
constant pre-caches all four assets and uses the cache-first strategy,
and that both UI copy locations carry the strengthened, verifiable claim
without blurring it into the separately-disclosed paste/PDF server round
trip. What can't be expressed as a Python string check -- the live
network/storage verification above -- was done directly in a browser, not
simulated. 837 passed, 0 failed.

Per Kiaan's instruction, this closes out all three items he added
directly (P2-8, P2-9, P2-10). Next up: P2-3 (export and share), the last
item from the original Phase 2 list, then P2-6 (the demo video), then
deployment ahead of the September 1 target.

---

## Deadlines

| Competition | Deadline |
|---|---|
| Samsung Solve for Tomorrow | ~Oct/Nov 2026 |
| **Congressional App Challenge** | **Oct 26, 2026** — corrected from "early Nov" after checking congressionalappchallenge.us/students/rules/ on 2026-08-12. Any platform (PC, web, tablet, mobile) is explicitly allowed — a web app is a fully valid submission, native mobile is not required. Teams up to 4. |
| **Prudential Emerging Visionaries** | **Nov 4, 2026** |
| NFTE World Series of Innovation | Sept 9 – Dec 15, 2026 |
| **Diamond Challenge** | **Jan 14, 2027** |
| **Blue Ocean** | **Feb 21, 2027** |
| Conrad Challenge | May 1, 2027 |
| Paradigm Challenge | May 1, 2027 |
