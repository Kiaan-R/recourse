# Recourse Roadmap

**Rules for whoever is building this:**

1. **One feature at a time.** Do not start the next one until the current one meets every acceptance criterion and Kiaan has signed off.
2. **No partial implementations.** A half-built feature is worse than no feature, because it looks finished in a demo and falls apart under a judge's question.
3. **The three standing requirements below apply to every feature as it is built**, not as a cleanup pass at the end. Retrofitting translation and accessibility is far more painful than doing it inline.
4. Update `docs/PROJECT-LOG.md` when a feature ships.

---

## Standing requirements (apply to everything)

**Spanish — scaffold now, translate last.** This is a deliberate two-part rule, follow both halves.

*From the first line of new code:* every user-facing string goes through a translation function. Never hardcode English into a component. Retrofitting internationalization across a finished app is genuinely painful and always produces worse results.

*Do NOT produce actual Spanish translations until every other feature is finished.* Strings will keep changing while features are being built, and translating a moving target wastes effort twice. The Spanish pass is the last thing before launch, not the first.

When it does happen: roughly 42 million Spanish speakers in the US, and language barriers correlate strongly with never appealing at all. Legal and medical terms need real translation reviewed by a fluent speaker, not machine output. Flag anything uncertain rather than guessing.

**Accessibility.** Text must scale to 200% without breaking layout. All touch targets 44×44px minimum. Contrast 4.5:1. Visible focus rings. Real labels, never placeholder-only. Screen reader tested. This audience skews older and disabled; this is the core user, not an edge case.

**iOS-ready.** Everything goes through the JSON API. No business logic in the frontend that a React Native client would have to reimplement. Assume a second client is coming.

---

## Feature 0 — Visual identity pass (DO THIS FIRST, BEFORE ANYTHING ELSE)

**Status: top priority. Nothing else gets built until this is signed off.**

**Why it jumped the queue.** The app currently looks AI-generated, and there's a well-documented reason. LLMs return the median of their training data, and the median web design since 2019 is Tailwind defaults. So every AI-built app converges on the same fingerprint: Inter, an indigo-to-purple gradient, three rounded cards in a row, uniform soft shadows, slate-gray backgrounds. Recourse has most of these.

Design is one of three equally weighted Congressional App Challenge criteria. And every feature added from here makes the eventual restyle bigger, so this is the cheapest it will ever be.

**The banned list — do not use any of these:**

- Inter, Roboto, Open Sans, Lato, Arial, Helvetica, or any system font stack
- Purple, indigo, or blue-to-purple gradients
- Tailwind default palette (slate, zinc, gray-50 backgrounds)
- Three equal cards in a row as a layout device
- The same shadow value on every surface
- Emoji as icons
- Untouched shadcn or component-library defaults
- Off-white or cream as the base (Kiaan's explicit call)

**What's required instead:**

- **Real typefaces with character.** A display face with personality for headlines and big numbers, paired with a distinctive body sans. Candidates: Fraunces, Instrument Serif, Newsreader, Gambarino for display; Bricolage Grotesque, Geist, Satoshi, General Sans, Public Sans for body. Not the safe choice.
- **A base color that isn't white, off-white, or gray.** The app needs an actual identity. Explore a deep ink, a saturated deep green, a warm clay, or a considered dark mode. It should be recognizable at a glance.
- **Real depth, used with intent.** Tactile surfaces, deliberate shadows that vary by elevation, actual hierarchy. Not one uniform 4px blur on everything.
- **Two bold moments, everything else quiet.** The deadline countdown and the odds number carry the visual weight. Nothing competes with them.

**Specific components Kiaan called out:**
- Settings opens from a clean three-line (hamburger) button
- Tabs carry real shadow and elevation
- The whole app needs a personality, not neutrality

**Done when:**
- [x] A persisted design system exists in the repo, generated with the ui-ux-pro-max skill (`design-system/recourse/MASTER.md`)
- [x] Zero banned items remain anywhere in the codebase
- [x] Custom typefaces loaded and applied consistently (Geist, self-hosted)
- [x] Every screen restyled in one pass — no half-converted screens
- [x] Three-line settings button implemented
- [x] Tabs have elevation
- [x] Deadline and odds are visibly the boldest elements
- [x] Contrast still 4.5:1 minimum, 44px touch targets preserved, 200% zoom unbroken
- [ ] **Kiaan has seen it and approved — his own call, not something a checklist can verify.**

**Checked against the codebase 2026-08-23**, same stale-checklist cleanup
as Features 1/2 above -- this one had never been checked off despite
being the foundation every later feature (including today's dark mode
and colorblind mode) was built on top of.

**2026-09-02, Kiaan's first real reaction to it: a logo idea and "a dash of
color so it's not too white," explicitly a first draft, not a final call
("nothing too good... I'll do a second walkthrough tomorrow").** First
attempt: a small checkmark-badge logo mark plus a thin top accent stripe on
the topbar. His actual reaction, same session: "i dont like the
checkmark... get rid of the thin blue strip... rn we are at 5% color I need
15-20%." Revised: checkmark -> a bold "R" monogram badge (solid fill, not
soft tint); stripe deleted outright; and, the real fix for the coverage
complaint, `--accent`/`--accent-soft` themselves repointed from ink to the
same teal, in every theme block -- reaching every button, link, pressed
chip/choice, progress bar, chart line, and list bullet in the app at once,
since they all already read that one token. Headings, body text,
backgrounds, and the two protected bold-moment numbers stay ink, untouched.
Full reasoning, exact hex values, and contrast numbers in
`design-system/recourse/MASTER.md`'s dated entries. Last checklist item
above is still open on purpose -- this is a draft for his reaction, not the
sign-off itself.

**Round 3, same day:** the monogram didn't land either ("i still dont like
the recourse... worst case we just use a check but not a boring one"), and
the real complaint was never "more teal" -- it was "different colors not
all just teal." Logo: back to a checkmark, redrawn bolder, in a circle
filled with `--pink` instead of teal, so the app's most-seen element proves
a second hue exists. Real variety: the 10 Appeal Builder sections (the
most-scrolled screen in the app) now cycle a colored left-border accent
through teal/green/amber/pink, pure CSS, no template changes. Full detail
in MASTER.md's round-3 entry.

**Round 4, 2026-09-05, from his phone:** logo fill pink -> teal (pink
rejected too). The "still teal" status-bar complaint turned out to be
stale cache, not a live bug -- fixed properly this time by bumping the
service worker's cache version so it can't silently linger again. Bigger
find: the actual PWA icon files (home-screen icon, favicon) were never
updated through any of this week's logo changes -- still the original
black-square "R," which is almost certainly what "I can't see it in phone
app shape" meant. Regenerated all five icons to match the real checkmark
mark. **Also shipped: the bottom-nav layout he asked for** -- Check raised
into a solid teal circle in the center (his explicit "main feature," like
other apps' center action button), Build directly to its right, Community
and Find Help pushed to the far corners, all per his spec; Explore
directly left of Check is a judgment call on my end, not confirmed by him.
Full detail, including the one open question (does he mean Explore there,
or something else) in MASTER.md's round-4 entry.

---

## Feature 1 — Appeal Builder (its own tab)

**Why.** The research finding this whole project rests on: appeals lose on documentation gaps, not medical merit. Proven six independent times across six categories. A static letter doesn't act on that. An interactive builder does.

**This must be substantially deeper than the current 3-4 item checklist.** A real appeal has ten distinct components. Build all ten as sections, showing only the ones relevant to the user's category and route.

**The ten sections:**

1. **The denial itself** — what exact criteria did they cite? Pull the specific wording. Everything else responds to this.
2. **Clinical documentation** — records, test results, imaging, dates. What specifically is needed for this category.
3. **Letter of medical necessity** — the highest-leverage item. Give a prescriber-facing checklist they can hand their doctor, addressing the plan's stated reason point by point.
4. **Treatment history** — what was tried, when, for how long, why it failed or wasn't tolerated. Our data shows specificity here is decisive.
5. **Functional impact** — what the person can't do. Concrete daily activities, not adjectives.
6. **Criteria rebuttal** — the plan's own guideline (MCG, InterQual, internal policy). Did they apply it correctly to *this* patient?
7. **Procedural failures** — the ERISA three. Did the plan supply the clinical rationale, the guideline used, and a statement of what would get it approved? If not, that's independent grounds and almost nobody uses it.
8. **Supporting evidence** — clinical guidelines and literature. Our New York corpus has the actual citations reviewers relied on in 60,854 cases. Surface the ones used in similar overturned cases.
9. **Personal statement** — the patient's own account. The one place their voice belongs.
10. **Submission mechanics** — where to send it, how, what to keep, confirmation of receipt.

**How each section works:**
- *Do you have this?* Yes / No / Not sure
- If no: exactly how to get it. Who to call, what to ask for, the words to use.
- Section-level and overall completeness meter
- Assembles the letter from what they actually have, and names the gaps

**On using AI here.** Allowed for one thing only: helping the user articulate something they already told you, such as turning rough notes about functional impact into clearer prose. **Never** to generate clinical claims, citations, guideline references, or facts the user didn't supply. The template still assembles the document. This line exists because a fabricated citation gets mailed to an insurer under a sick person's name.

**Done when:**
- [x] Its own tab, reachable without redoing the triage flow
- [x] All ten sections implemented, filtered by relevance to category and route
- [x] Every category has real how-to-get-it guidance, not placeholder text
- [x] Section 3 produces a printable prescriber-facing checklist
- [x] Section 8 pulls real citations from the NY corpus for similar overturned cases
- [x] Completeness meter reflects actual answers, per section and overall
- [x] Generated letter only claims evidence the user said they have
- [x] Progress survives a page refresh
- [x] Strings go through the translation layer (no Spanish yet)
- [x] Fully accessible (P2-5)
- [x] Tests cover letter generation for at least three categories

**Checked against the actual codebase 2026-08-23** (these had never been
checked off even though the feature shipped in Phase 2 -- exactly the
kind of stale-checklist confusion Phase 3 exists to prevent, so worth
fixing rather than leaving ambiguous). All eleven verified directly:
`printSection()`/`printFullPacket()` (Section 3, and P2-3's later
full-packet version), `overturned_citations()` (Section 8),
`saveAppealProgress()`/`restoreAppealProgress()` (survives refresh),
`have` gating in `draft()` (letter never overclaims evidence), `tr()`
wrapper used throughout, and `test_appeal_builder()`'s own multi-category
coverage in test_recourse.py.

---

## Feature 2 — Deadline tracking with notifications

**Why.** Missed deadlines are the number one reason people lose this. The app currently calculates the deadline and then does nothing about it.

**What it does.**
- Save a case locally (browser storage — still no server-side storage of health data)
- Live countdown on open
- Web Push notifications at 30, 14, 3 and 1 days out
- Log what was sent and when
- Multiple cases at once

**Done when:**
- [x] Cases persist across browser restarts
- [ ] **Push notifications actually fire on a real phone, tested — Kiaan-only.** Everything the code can verify (subscription flow, permission handling, the send path) is confirmed; whether a push actually lands on a real device needs an actual device.
- [x] Permission requested at a sensible moment, never on first load
- [x] Works if notifications are declined (`Notification.permission === 'denied'` handled explicitly, not just unhandled)
- [x] Clear delete path for any saved case (`deleteSavedCase()`)
- [x] The privacy claim is still true and the test still passes (`test_privacy()`, `test_push_notifications()`)

**Checked against the codebase 2026-08-23**, same stale-checklist cleanup
as Feature 1 above.

---

## Tab structure (revised)

Four tabs. Find Help merges into Know Your Rights to make room for Community.

1. **Check** — triage, deadline, odds
2. **Build** — the Appeal Builder
3. **Community** — outcome reports and shared experience
4. **Guide** — know your rights, local resources, find help, the map

Explore-the-data lives inside Guide, or as a section of Community. Settings menu holds appearance, language, accessibility, methodology, sources.

---

## Feature 3 — Community (research-backed design)

### What already exists, and the gap

PatientsLikeMe (400,000+ members), Inspire, HealthUnlocked, and MyHealthTeam are the major patient communities. **Every one of them organizes by diagnosis.** Living with MS. Living with Crohn's.

**None organizes around the fight with the insurer.** A parent appealing autism therapy and a 70-year-old appealing home health hours have nothing clinically in common, but they face the same company, the same criteria, and the same process. Existing communities organize by *condition*. This one organizes by *adversary and process*. That axis is genuinely empty.

### What the research says about doing this safely

- **Anonymity cuts both ways.** It increases honest disclosure about stigmatized experiences, which matters here. But it also erodes social context and empathy, and anonymous users engage in riskier, more aggressive speech.
- **Section 230 protection is conditional.** US platforms are shielded from liability for user content *only when* they moderate in good faith under clear, published policies.
- **Health posts escalate quickly** and personal disclosure can lead to real-world discrimination.
- Some platforms verify identity (school or work email) while still displaying generated usernames — disclosure benefits without full anonymity costs.

### The design: structured first, free text second

A free-form health feed moderated by one high schooler during competition season is a real risk. This gets most of the value with a fraction of the exposure, and it's more novel than another forum.

**Phase 3a — Structured outcome reports (build this first)**

Not "post anything." A short structured form:
- What was denied (category, treatment)
- What you submitted (checked against the Appeal Builder's ten sections)
- What happened: won / lost / still waiting
- How long it took
- Your state and plan type

Browsable and filterable. *"Show me home health denials in New York that were overturned."*

Why this is the right first step:
- Nearly unabusable. There's no free text to moderate.
- **It builds the moat.** Every report is data no state publishes and no competitor has. The model improves as people use it.
- It's immediately useful to the next person in the same situation
- Aggregates become your headline: *"347 outcomes reported. 71% overturned."*

**Phase 3b — One short free-text field, pre-moderated**

Add a single optional field: *"What would you tell someone in your situation?"* Capped at ~500 characters. Held for review before publishing. One field is moderatable by one person; a forum is not.

**Phase 3c — Threaded discussion (only if there's capacity)**

Real replies. Do not build this without a written moderation policy, a reporting mechanism, and an honest answer to who reviews reports daily. **Do not ship this before October.**

### Rules regardless of phase

- Anonymous by default, no account needed to read
- Never display anything that could identify a person or their provider
- Published community guidelines before a single post goes live
- A report button from day one
- Small-sample guard: no percentages under ~20 reports
- No medical advice. Community members share experience, not treatment recommendations. State this in the UI.

### Done when
- [x] Structured reporting takes under 60 seconds
- [x] Browse and filter by category, state, outcome
- [x] Aggregates use real counts, never seeded or fabricated
- [x] Documented exactly what is and isn't stored
- [x] Published community guidelines — real text shipped 2026-08-17, at a permanent URL (`/guidelines`), linked from the posting screen
- [x] Report mechanism functional
- [x] Free text (3b) is held for review, not auto-published
- [x] Privacy copy and the privacy test both updated to match reality

**Live as of 2026-08-17.** Also built beyond the original checklist, since
the guidelines text itself promises it: self-service delete for your own
posts, and a COPPA age gate (13+) on posting. See docs/PROJECT-LOG.md's
"Community goes live for real" entry.

**The process gap is closed — built 2026-08-23, awaiting verification.**
`/admin/community` now has a "Notify me when a report needs review"
button. It registers a standing Web Push subscription (its own store,
`admin_push_subs.json` — separate from Feature 2's one-shot deadline
reminders, gated by the same `admin_key()` every other moderation
endpoint already requires) and fires the moment a report actually needs
a human: a new report with free text pending approval, or a report
crossing the auto-hide flag threshold. Deliberately generic push payload
(no category, state, or the free text itself), and wrapped so a failed
or unconfigured push can never break the report/flag request that
triggered it — verified live by actually breaking the push send (an
invalid test key) and confirming the report still saved successfully.
Structured-only reports (no free text) never page anyone, matching that
they're "nearly unabusable" and don't need review to begin with.

**Asked Kiaan before building** (per this section's own original rule —
crossing the project's "store nothing" line). His call, made, and the
copy became truthful the moment it shipped.

---

## Feature 3-OLD — Outcome reporting (superseded, see above)

**Why.** This is the highest-value item on the list and Kiaan's own insight is the reason: **there is no specialized community for insurance denials.** People end up in generic Facebook groups and Reddit threads asking the same questions with no shared memory. The 2025 CAC national winner (BoostT1D) won on exactly this kind of human layer.

It also builds the only real moat: **every reported outcome is data no state publishes and no competitor has.** The model improves as people use it.

**What it does.**
- After a saved deadline passes, ask what happened: won, lost, still waiting
- Optional: what evidence they ended up submitting, how long it took
- Aggregate results shown back: *"347 people have reported outcomes. 71% were overturned."*
- Anonymous by default. No names, no account required.
- Later: opt-in to see anonymized notes from people who won similar cases

**Done when:**
- [ ] Reporting takes under 30 seconds
- [ ] Aggregates displayed with real counts, never fabricated or seeded numbers
- [ ] Genuinely anonymous — document exactly what is and isn't stored
- [ ] Small-sample guard: don't show a percentage under ~20 reports
- [ ] Clear, plain-language explanation of what happens to a submission
- [ ] This is the first feature that stores anything server-side. Update the privacy copy and the privacy test to match reality, and be honest about the change.

**Ask Kiaan before building:** this crosses the "store nothing" line the project has held so far. It's worth it, but it's his call and the copy must be truthful.

---

## Feature 4 — Maps

**Why.** Two separate needs, two separate solutions. Do not use Google Maps — it requires an API key and a billing account with a credit card even on the free tier.

**4a. State data map.** Overturn rates by state, and the five states plus territories affected by the July 2026 federal outage. Use **`us-atlas` TopoJSON** rendered as SVG. Public domain, no API, no key, no account. Do not hand-author boundary paths.

**4b. Find-local-help map.** Pins for state insurance departments and nearby advocacy resources. Use **Leaflet with OpenStreetMap tiles.** Free, no key.

**Done when:**
- [x] Real boundary data, not hand-drawn (`us-atlas` TopoJSON, self-hosted)
- [x] Every state is clickable and shows its own numbers
- [x] Outage states visually distinct
- [x] Accessible: keyboard navigable, and a data table alternative for screen readers (`#state-map-table`)
- [x] Works on a phone
- [x] Loads without blocking the rest of the page

**Checked against the codebase 2026-08-23**, same stale-checklist cleanup
as the Features above. Also extended today, beyond this original
checklist: the Find Help (Leaflet) map is now dark-mode-aware (tile-pane
filter, themed popups), part of the separately-approved dark mode work
(not P3-4, which is still gated -- see that section).

---

## Feature 5 — Advocate mode

**Why.** Dual-sided products stand out (RoadWatch won Top Creative serving both drivers and transportation departments). It's also the realistic distribution channel: one patient advocate brings dozens of patients.

**What it does.**
- Manage several cases at once
- Sort by deadline urgency
- Batch-generate letters
- Aggregate stats across a caseload

**Done when:**
- [ ] **Genuinely useful for 10+ simultaneous cases — real usage, not something code alone proves.** The caseload view, stats, and urgency sort all exist and work; whether it's actually *good* at 10+ real cases needs someone actually running that many through it.
- [x] Deadline triage view sorted by urgency (`renderCaseloadView()`'s default sort, by days left on the deadline)
- [x] Doesn't clutter the patient experience — separate mode, not extra buttons everywhere (`applyAdvocateModeUI()`'s own comment: "no banner, no extra button anywhere, nothing rendered differently" when off)
- [ ] **Validated against a real advocate's workflow, ideally after Kiaan interviews one — his own research task, not a code check.**

**Checked against the codebase 2026-08-23**, same stale-checklist cleanup
as the Features above. Note: this section's own "what it does" still
lists "batch-generate letters," which P2-7 later explicitly decided
against ("real open questions about format and per-case personal
statements... after October") -- worth knowing this description predates
that decision, not a live promise.

---

---

# PHASE 3 — FINISH IT PROPERLY

**Read this before anything else. It changes how work gets accepted.**

## The problem this phase fixes

Features have been marked done that were not done. The clearest example: **only the Check tab is visible. Four shipped features are unreachable.** That passed an acceptance checklist.

The cause is structural, not careless. The agent building this cannot take screenshots, so it verifies through DOM queries, computed styles and numeric checks. That reliably catches logic bugs. It cannot catch "the tabs don't render," "this is unreadable," or "this feels wrong."

## New rule: nothing is done until Kiaan verifies it on a real phone

From here on there are three states, not two:

- **BUILT** — code written, tests pass, agent's own checks pass
- **VERIFIED** — Kiaan has used it himself, on a phone, and confirmed it
- **DONE** — verified, and refined based on what he found

**Only Kiaan can move something to VERIFIED.** The agent must report "built, awaiting your verification" and must not proceed to the next item until told to. No more self-certification.

**Stop optimizing for speed.** Fewer things, finished properly, beats more things half-built. If something takes three passes to get right, that's three passes.

---

## P3-0 — CRITICAL BUGS (before anything else)

- [ ] **Tab navigation is invisible or broken.** Only Check is reachable. Diagnose why: CSS, z-index, render order, or the nav never mounting. Four features are currently dead.
- [ ] Audit every other view for the same class of failure. Load each tab directly and confirm it renders.
- [ ] Verify on a real phone, not a resized desktop browser.

**Nothing else proceeds until Kiaan confirms he can reach all four tabs on his phone.**

---

## P3-1 — Copy pass: cut the words

The Check page is far too wordy. Every screen needs the same treatment.

**Rules:**
- No paragraph over two sentences
- Cut every sentence that explains what the next thing does instead of just doing it
- Helper text only where a real person would actually be confused
- Headline, one line of context, then the control. That's it.
- If a sentence can be deleted without losing meaning, delete it

Do a full pass across every screen. Then read each screen out loud — anything that sounds like documentation gets cut.

---

## P3-2 — Appeal crafter: two entry paths

The crafter must work for someone who will never photograph their letter.

**Path A — Scan.** Photo or PDF, on-device OCR, extract the stated reasons, show them for confirmation, always correctable.

**Path B — Type.** No letter needed. A short guided form: what was denied, what reason they gave, what you have. Same quality of output.

Both paths converge on the same rebuttal engine (P2-8) and produce a complete letter. Path B must never feel like the degraded option — most people will use it.

- [ ] Both paths reach a finished letter
- [ ] Path B requires no document at all
- [ ] The choice is offered plainly at the start, neither one hidden
- [ ] Switching between paths doesn't lose work

**Built 2026-08-22, awaiting verification.** Path A (scan) shipped earlier
this session on both Check and the Build tab's empty state. Auditing
against this section's own checklist surfaced a real gap: Build's scan
detected treatment_category, but Check's own three letter-reading paths
(paste, PDF upload, photo) -- the far more common entry point -- stopped
at the denial reason and never attempted category detection at all.
Fixed: all three now pass a detected category through `applySuggestion()`,
the one function they already shared for the reason suggestion, with the
same non-destructive guard (never overwrites a category already chosen).
Live-verified: pasting a chemotherapy-denial letter now fills in both
"Cancer care" and "not medically necessary" from one paste; a category
already picked by hand survives a subsequent scan untouched.
Path B (the guided Check form, no document required) already existed and
already satisfies "requires no document at all" and "reaches a finished
letter" -- it's the app's main flow, not a separate build. Not yet done:
a real UI audit of "the choice is offered plainly, neither hidden" (scan
is present and labeled on Check, not a dedicated up-front choice screen --
deliberately, so far, to avoid undoing P2-1's "one question first" design)
and confirming edge cases in "switching doesn't lose work" beyond the
category/reason guards already in place.

---

## P3-3 — Algorithm refinement

Real gaps, in priority order:

1. **Retrieval is TF-IDF**, which is a floor. Sentence embeddings would match on meaning rather than shared words, and would materially improve the P2-8 reason matching. This is the highest-value algorithm change -- also the riskiest to just start on: it means a new dependency (a real embedding model) and reprocessing all 103,606 cases, not a contained code change. Flag before starting.

   **Built 2026-08-22, Kiaan's explicit go-ahead after flagging the risk twice.** `recourse_engine.py`'s `_similarity()` now blends TF-IDF with embedding cosine (all-MiniLM-L6-v2, quantized ONNX, self-hosted under `index/embed_model/` -- same "self-host, don't rely on a live third-party network call" rule as Tesseract.js and Geist) whenever the embeddings artifact and the optional `onnxruntime`/`tokenizers` packages are present; falls back to pure TF-IDF, silently and correctly, otherwise. `build_embeddings.py` is the one-time offline build (embeds every row's already-scrubbed `snippet` from `index/meta.parquet`, trivially row-aligned by construction, no separate alignment step to get wrong). A real bug caught while building this, not assumed: onnxruntime fails to import on Windows if numpy/pandas load first -- a native-DLL clash, confirmed by testing both import orders directly -- fixed by import order, not a try/except band-aid.
   Deliberately shipped as **opt-in**, not deployed: `requirements-embeddings.txt`, kept out of `requirements.txt`, because the real, measured cost is ~170 MB steady-state on top of an app docs/HANDOFF.md already puts at 500 MB-1 GB. Turning this on live is a hosting-tier decision, not just a pip install -- see docs/HANDOFF.md's own flag. Test coverage (`test_p3_3_embeddings`) verifies the fallback path unconditionally and the real semantic behavior (two paraphrases with almost no shared vocabulary scoring as related) whenever the built artifact is present.

   **The corpus embedding itself finished 2026-08-22** -- `index/embeddings.npz` (73.3 MB, all 103,586 rows) is built, committed, and live-verified: a paraphrased query ("coverage for cancer treatment was refused for lack of medical necessity") now retrieves real Cancer care precedents that share almost no vocabulary with the query, which pure TF-IDF alone would very likely have missed entirely. Took 41 minutes of real CPU time on this machine (a synthetic benchmark on short repeated text had suggested ~2 minutes -- real, varied, full-length case text was meaningfully slower; noted so the next person doesn't assume the wrong number). **Built, awaiting Kiaan's verification -- and separately, his call on whether/when to actually deploy it given the hosting-tier question above.**

   **Measured 2026-08-26, per Kiaan's explicit request** ("measure it against the current TF-IDF on the same neighbour-agreement test, and report the actual quality gain plus real memory and hosting cost. Then I'll decide with numbers."). New script, `eval_embeddings.py`, reuses `week2_retrieval.py`'s own neighbour-vote-agreement methodology (sample cases, find each one's k=10 nearest neighbours by similarity excluding itself, vote by the neighbours' mean outcome, check if the vote matches the case's real outcome) but runs it against the actual production index and the actual production blend (`recourse_engine.py`'s `_similarity()`, embedding weight 0.35) rather than inventing a new test. Not directly comparable to the older 76.4%/83.6%/79.6% figures elsewhere in this repo -- those used a different, pre-harmonization corpus, full untruncated case text on both sides of a symmetric fit, and no top-80-terms pruning; this run is on the current harmonized corpus, the real asymmetric production setup (unpruned query vs. pruned corpus, same as a live request), and the real embedding corpus (built from `meta.snippet`, not full text). The TF-IDF-vs-embeddings comparison within this run is apples-to-apples, which is what the decision actually needs.

   At n=300 (matching the original script's sample size): TF-IDF alone 68.7%, embeddings alone 66.3%, blended 69.0% -- a +0.3 point gain, and only 41 of 300 cases even changed answer either way (21 flipped to correct, 20 flipped to wrong). At n=2,000, to get a real read past sample noise: TF-IDF alone 71.7%, embeddings alone 69.7%, blended 71.1% -- a **-0.6 point** change, i.e. the blend is very slightly worse than TF-IDF alone on this test, and a paired McNemar test on the 250 cases that flipped either way gives p=0.487 (not remotely significant -- consistent with the blend doing nothing measurable, not with it helping or hurting). Chance (always guessing the majority class) is 50.3% either way, so both methods clear chance by a wide margin -- the corpus's TF-IDF vocabulary alone already carries most of the retrievable signal; embeddings do not add to it on this test, at the current 0.35 weight, on this corpus.

   Real memory cost, unchanged from the earlier build: ~170-180 MB steady-state (~34 MB import overhead + ~65 MB model/tokenizer + ~73-80 MB embedding matrix) on top of an app docs/HANDOFF.md already puts at 500 MB-1 GB, pushing a Render/Fly free-tier deploy meaningfully closer to its ceiling for a change this test cannot show a measurable quality benefit from. The anecdotal paraphrase win from 2026-08-22 (the Cancer care example above) is real and still true -- embeddings do catch specific vocabulary-mismatch cases TF-IDF structurally can't -- but this systematic test says those cases are rare enough, or already reachable through some other shared term, that they don't move the aggregate number. **Built and measured, Kiaan's call on hosting tier per the standing P3-3 note above -- the numbers now say the safer default is to leave it opt-in/off rather than turn it on, unless he weighs the anecdotal paraphrase win as worth the memory cost on its own.**
2. **Insurer merges: Fidelis Care verified, Healthfirst still not, checked 2026-08-22.** "Fidelis Care" and "Fidelis Care New York" (the two raw name variants `week2_build.py`'s `INSURER_ALIASES` collapses into one) are the same single legal entity -- New York Quality Healthcare Corporation, d/b/a Fidelis Care. NY State's own Open Data portal titles the identical public dataset "Fidelis Care New York." Sources: [Wikipedia](https://en.wikipedia.org/wiki/Fidelis_Care), [fideliscare.org/About-Us](https://www.fideliscare.org/About-Us), [health.data.ny.gov/Health/Fidelis-Care-New-York/cf4c-6yca](https://health.data.ny.gov/Health/Fidelis-Care-New-York/cf4c-6yca). **Fidelis Care's number (49.6% overturned, n=11,601) can be published.**
   Healthfirst is genuinely unresolved, not just uninvestigated: Healthfirst, Inc. really does operate through multiple separately NAIC-licensed subsidiaries (Healthfirst Health Plan, Inc. -- NAIC 95284; Healthfirst Insurance Company, Inc.), per DFS's own company directory. No source found confirms "Healthfirst New York" (the raw variant merged into plain "Healthfirst") is one of those actual legal names rather than an inconsistent label in DFS's own filings -- and `unified_harmonised.parquet` only keeps the already-merged 11,288-case total, so the raw pre-merge strings are gone; this can't be checked further without either the original NY DFS source file or asking DFS/Healthfirst directly. **Healthfirst's number (38.3%, n=11,288) stays withheld.**
   Publishing Fidelis Care's number specifically (while still withholding Healthfirst's) is a real product decision, not just a data one -- a partially-populated insurer breakdown needs its own honest framing, not a silent asterisk. `recourse_engine.py`'s `explore_data()` (~line 726) is where the blanket exclusion currently lives.

   **Built 2026-08-22, awaiting verification:** the Explore tab now shows Fidelis Care's number in a single spotlighted callout (`#verified-insurer`), with copy that explicitly says every other insurer is still unverified and unshown -- not a general breakdown reopened.
3. **The "Other" treatment category is a dumping ground.** 6,000+ cases with no useful guidance.

   **Built 2026-08-22, awaiting verification:** pulled the 8 largest real sub-types out of "Other" (from `treatment_sub`, the field that was always in the source data but never used) -- Skilled Nursing Facility, Genetic Testing, Physical Therapy, Radiofrequency Ablation, TMS, Inpatient Rehabilitation, Nursing Services, Ambulance -- each with genuine `document_this`/`watch_out_for` derived from the same log-odds signal method (`recourse_evidence.py`'s `distinguishing()`) already used for the main 17 categories. A real bug caught while building this: the first pass used `unified_harmonised.parquet`'s `clean_text` directly and got 67.2% verdict-language leakage (signals like "overturned" and "upheld" showing up as the *strongest* wins/losses, which is exactly the mistake `week2_build.py`'s and `recourse_evidence.py`'s own docstrings warn is "the single most common way student ML projects fall apart under questioning") -- fixed by reusing `recourse_evidence.py`'s own `scrub()`/`VERDICT` regex before computing signal words, verified down to 0.00% leakage after. Sub-types with too little signal or support (Advanced Imaging, General Anesthesia, Infertility, Lab Work, Cancer Screening, Infusion Therapy -- all under the 150-case floor used here, itself already looser than the 500-case floor the main 17 categories required) stay under the existing generic "Other" guidance rather than getting invented-sounding advice. Selecting a sub-type is optional (Check form, shown only when "Other" is picked) and never changes `treatment_category` itself -- only which checklist is shown. New data lives in `evidence_checklists.json`'s `other_subtypes` key.

   **Re-checked 2026-08-26, per Kiaan's item 4** ("6,000+ cases with generic guidance. See whether they can be split into real categories or whether the guidance can at least be made specific."). The "Advanced Imaging... under the 150-case floor" claim above was wrong, not just conservative: CA and NY wrote the identical `treatment_sub` value with different punctuation -- `"...Pet/ Mri/ Ct)"` (381 cases) vs `"...Pet, Mri, Ct)"` (35 cases) -- the same class of harmonization bug README already documents for age buckets and treatment labels, just missed here because `treatment_sub` was never fed through a harmonization pass the way `treatment_cat` was. Normalizing punctuation before grouping found **416 usable cases (203 won / 213 lost)**, comfortably over both the 150-case floor and the 60/60 won-and-lost floor `distinguishing()` needs. Added as a 9th sub-type, `advanced_imaging`, built the same way as the other 8 and live-verified end to end (`/api/meta` lists it; `/api/assess` with `treatment_subtype: "advanced_imaging"` returns its own label/n_cases/rate and checklist, not the generic one). The other 5 candidates were re-checked the same normalized way and genuinely did not clear the floor -- General Anesthesia 148, Infertility 142, Lab Work 137, Cancer Screening 129, Infusion Therapy 100 -- so they correctly stay under generic guidance; this wasn't a blanket miss, just one specific punctuation collision.
   Also checked: whether the remaining ~3,215 usable cases that don't match any of the 9 named sub-types (123 distinct `treatment_sub` values in that residual pool) could get sharper guidance than the fully-generic `GENERIC` block. Ran the same `distinguishing()` signal check across the whole residual pool -- it's genuinely heterogeneous, not one more category hiding under a size floor: continuous glucose monitors and feeding-related devices are the strongest wins, prostate/melanoma genomic assays (Oncotype DX and similar) are the strongest losses, with sedation/anesthesia and prosthetics/hearing aids mixed in between. One real pattern did surface -- genomic/molecular cancer assays losing far more often -- but it isn't new: it's the same thing the "Diagnostic imaging" category's own `watch_out_for` already says ("Newer genomic and advanced-panel tests are upheld far more often than conventional imaging"). Writing one "sharper" message across a pool this mixed would either be too vague to add anything or actively wrong for the cases it doesn't fit, so this stays on the generic block by design, not by omission -- 9 named sub-types plus an honestly-generic fallback is the right stopping point here, not a gap.
   Test suite: 2 new checks (`advanced_imaging`'s label and real n_cases/overturn_rate), full suite 1032 passed, 0 failed.
4. **The reviewer-organization effect is uncontrolled** for case mix. Interesting, unpublishable as-is.

   **Checked 2026-08-22 -- the original number itself was wrong, not just uncontrolled.** The "38.9% to 52.1%" spread (`docs/HANDOFF.md`) came from treating NY's raw `reviewer_org` field as 6 distinct organizations. Three of those six -- "Imedecs" (2019-2021), "Kepro Dba Imedecs" (2021-2024), "Acentra Health/Kepro" (2022-2026) -- are one continuous corporate lineage, not three reviewer orgs: Kepro [acquired IMEDECS in May 2021](https://www.prnewswire.com/news-releases/kepro-acquires-imedecs-301282557.html), then rebranded to [Acentra Health in 2023](https://acentra.com/news/cnsi-and-kepro-are-now-acentra-health/) (the CNSI+Kepro merger). The years in the data chain almost exactly with the real acquisition/rebrand dates. A fourth label, "Mcmc Services" (n=3), is an obvious spelling variant of "Mcmc."
   After merging correctly (down to the real 3 entities -- IPRO n=21,096, MCMC n=15,522, Kepro/Acentra Health incl. IMEDECS n=24,239) and case-mix-adjusting by treatment category x coverage type (direct standardization: what would each org's rate be if it saw the NY-wide average mix of cases, versus what it actually saw): **the real spread is about 1.6 points, not 13.** A small residual survives adjustment -- IPRO +0.8pt, Kepro/Acentra Health -0.9pt (95% bootstrap CI excludes zero for both; MCMC's +0.2pt does not) -- real but small, and not something an individual appealing their own denial can act on (you don't choose your reviewer org). Conclusion: **not worth its own Explore-tab feature** the way Fidelis Care's number was -- the value here was fixing the wrong number, not surfacing a new one. `docs/HANDOFF.md`'s claim is corrected to match.
5. **Model is AUC 0.735.** Fine, not spectacular. Text features might help, but only if leakage stays at zero.

*(This list used to have a sixth item, "reason-level matching doesn't exist yet (P2-8), it's the flagship and it's unbuilt." That was stale -- P2-8 shipped 2026-08-18, reason-level retrieval included, and this list wasn't updated after. Corrected 2026-08-22.)*

---

## Security pass (2026-08-23)

Kiaan's own framing, verbatim: "you're about to have user-generated content and a public API and nobody has looked at this adversarially... this is the category of thing that's genuinely bad to find after launch rather than before." Requested first, ahead of the install test, the embeddings comparison, and the "Other" category work -- **built, awaiting verification**, same as everything else in Phase 3.

**XSS in community free text and anywhere user input is rendered.** Audited by hand across every render site (community free text/category/state/outcome, the personal statement, extracted reasons, saved-case labels, the admin moderation page). `esc()` was already used consistently everywhere -- no fix needed, the existing discipline held. Real defense in depth added anyway: `category`/`state`/`plan_type` on Community reports previously accepted *any* string up to 100 characters with zero validation, relying entirely on every render site remembering to escape. Now a real allowlist (`community_store.valid_categories()`, read from the same `evidence_checklists.json` the rest of the app uses, plus `state_data.STATES` and a fixed `VALID_PLAN_TYPES` set) -- rejected at the source, not just escaped at render time.

**Injection anywhere input reaches a query.** No SQL database anywhere in this app (JSON files + pandas/parquet). Audited for the equivalents that matter: zero `eval`/`exec`/`subprocess`/`os.system` calls anywhere in the server code, and no user input is ever used to build a file path (`report_id` etc. are only ever dict/list lookup keys against already-loaded JSON, never `os.path.join` arguments). Clean -- nothing to fix.

**Rate limiting on assess/OCR/community endpoints.** There was none. Added a small, dependency-free, in-memory sliding-window limiter (`rate_limit.py` -- no accounts anywhere in this app and one process, same assumption `community_store.py`/`push_store.py` already make with their own locks, so a real library would be solving a problem this deployment doesn't have). `/api/assess` (20/min), `/api/read-letter` (10/min), and the Community flag endpoint (10/min) are covered. Verified live over real HTTP: the 21st `/api/assess` call in a minute gets a real 429, the 20 before it don't.

**Abuse of the report button to auto-hide legitimate posts.** Real, exploitable: the flag-dedup token is entirely client-generated and was never verified, so a script could fabricate `REPORT_HIDE_THRESHOLD` (3) fake tokens and silently auto-hide any post it didn't like in three trivial API calls. Fixed by additionally requiring that many *distinct hashed IPs*, not just distinct token strings. The hashing matters on its own: this app has an explicit, repeated "never store IP address" commitment (this module's own docstring, docs/HANDOFF.md's data-minimization section), and storing raw IPs to fix this would have quietly broken that promise. A salted one-way SHA-256 hash (`community_store._hash_ip()`, salt generated once and persisted like the admin key) resolves the tension -- the real address is never written anywhere, not even somewhere only Kiaan could read, but the same IP still always hashes to the same value, which is all the dedup actually needs. Verified live: three fabricated tokens from the same real browser session no longer auto-hide a test post; three from genuinely distinct IPs still do.

**File upload limits and type validation.** Two real gaps in `/api/read-letter`. First, the 5 MB size check ran *after* `await file.read()` had already pulled the entire upload into memory -- an oversized upload was fully read before ever being rejected. Fixed with a chunked read that aborts the moment it crosses the cap. Second, no file-type check at all -- any bytes were handed straight to `pypdf`. Now checked against the real PDF magic bytes (`%PDF-`) before parsing, not the client-supplied (trivially spoofable) Content-Type header. Verified live: a non-PDF file gets a clear rejection instead of reaching the parser.

**Whether any error message leaks internals.** Audited every exception handler in `recourse_app.py`. All of them either return a hand-written, safe message or (in the three broadest `except Exception:` blocks) don't capture the exception object at all, so there's nothing to leak even by mistake. FastAPI's debug mode is off. Clean.

**Also fixed, found along the way, not on the original checklist:**
- A global request-size limit (8 MB) on every endpoint, not just the PDF path -- the same "check after full read" problem existed for any JSON body, since Pydantic has to parse a request fully before any field-level length check runs. Checks the declared Content-Length before the body is read at all; a client that lies about it or streams via chunked encoding without one isn't caught by this specific guard, a known and disclosed limit rather than a claimed-complete one.
- The interactive API docs (`/api/docs`) were public, enumerating every route including the admin/moderation endpoints. Off by default now; opt in locally with `RECOURSE_API_DOCS=1`.
- Pydantic-level `max_length` constraints on Community's request fields, so an oversized field is rejected before FastAPI finishes parsing it, not just truncated afterward.
- Two pre-existing test bugs the new category/plan_type validation caught immediately: several community tests used `"Inpatient hospital admission"`, which was never a real category (the real one is `"Inpatient hospital"`), and one used `"ppo"` as a Community `plan_type`, which is real for the Check form's *different* plan-type vocabulary but not Community's. Both fixed.

Added 40 tests across `rate_limit.py`'s own logic, the request-size middleware, the PDF chunked-read cap, the flag-abuse fix (both the blocked-abuse case and the still-works legitimate case), and the category/state/plan_type allowlist. Full suite: 1030 passed, 0 failed.

---

## Find Help state contacts (2026-08-27)

Found during Kiaan's own live phone testing, not flagged by anything automated: Find Help only ever had a real, verified agency name and phone number for California and New York (`state_data.STATE_CONTACTS`). Every other state and all 5 territories fell through to a generic "{state}'s state insurance regulator" line with no phone number, just a link to NAIC's directory to go look it up yourself. Kiaan's own words testing it: "there is just basic info not specific stuff." Not a bug -- the two-tier design was deliberate, this module's own docstring is explicit that "getting this wrong is a real harm, not a cosmetic bug" -- but genuinely too thin to ship as the final state.

**Built and verified 2026-08-27.** Researched and added a real agency name, phone number, and website for all 54 remaining jurisdictions, each sourced directly from that state or territory's own official `.gov` page -- same bar CA/NY were already held to, not a lowered one. Two states (Alaska, Massachusetts) block automated page fetches with a 403; those two rely on a web search that quoted the same official domain rather than a direct fetch, and are marked as such in `state_data.py`'s own comments rather than silently presented as equally certain. Two territories (Guam, the Northern Mariana Islands) had a stale number in a secondary source that didn't match the number on the live official page -- the live page won both times, noted inline. Virginia's Bureau of Insurance doesn't actually accept complaints by phone (portal/mail only) -- kept the number since it's real and used for questions, but flagged so it isn't mistaken for a complaint line.

All 56 real jurisdictions (50 states + DC + 5 territories) now return `verified: True` from `state_data.contact_info()`. Live-verified: `/api/assess` for a Texas case now returns "Texas Department of Insurance, 1-800-252-3439" instead of the old generic NAIC-directory fallback.

Also fixed in the same live-testing pass: the "detect my location" button gave a generic "couldn't detect your location" failure message with no explanation. Real cause: browser geolocation is blocked entirely on a plain `http://` origin unless it's literally `localhost` (a browser-enforced security rule, not something fixable in this app's own code) -- which is exactly what happens testing over a phone hitting this server's LAN IP. The button now checks for that specific case up front and explains it ("needs a secure connection... will work once the site is live") instead of implying something is broken. Will work correctly once actually deployed behind HTTPS.

Test suite: 4 new checks (the fallback path re-verified via a temporarily-removed real entry rather than a since-fixed "unverified" example state, plus a check that all 56 jurisdictions are verified) plus 1 for the geolocation message. Full suite: 1034 passed, 0 failed.

---

## P3-4 — UI, after the algorithm

Do not restyle while the underlying content is still changing. Once P3-1 through P3-3 are verified, one full visual pass across every screen. Consistency matters more than any individual screen being clever.

---

## P3-5 — Translation

Only after the UI is final and verified. Strings will keep moving until then. Real translation of legal and medical terms, reviewed by a fluent speaker.

**Overridden 2026-08-27, Kiaan's explicit call, out of order on purpose:** "lets finish all the small fixes and we can even translate in into spanish and get it into settings... just do all of it the entire thing." The "after the UI is final" reasoning above is still real (a redesign pass can still mean re-translating moved/changed strings later) -- he chose to accept that risk rather than wait, not a case of it being forgotten.

**Built 2026-08-27, awaiting verification.** Two layers:

1. **Frontend UI shell -- every screen.** `I18N` (previously ~30 keys, Build tab only) now covers the full app: Check, Explore, Community, Find Help, Settings (including the new Language switcher itself), Caseload, and the results-screen chrome (deadline card, odds gauge, evidence/precedent section headers, contact cards). `tr()`/`data-i18n`/the new `data-i18n-placeholder` (added this pass, since `applyI18n()` only ever set `.textContent`, which can't reach a `<textarea>` placeholder) cover roughly 250 strings between the two languages. A Settings toggle (English/Español) persists to its own `localStorage` key, sets `<html lang>`, and re-runs `applyI18n()` -- verified live in both directions, including that switching correctly hits nested-markup labels (e.g. "Type of care — start here", where the trailing span is a separate translated node so `.textContent` replacement doesn't wipe it).
2. **Backend evidence guidance -- the "what wins and sinks cases like yours" text.** `evidence_checklists.json`'s 17 categories, 9 "Other" sub-types, and the generic fallback each carry a parallel `label_es`/`document_this_es`/`watch_out_for_es` (83 unique underlying strings, several reused across categories -- e.g. the generic "ask in writing" sentence appears in 18 categories and was translated once, not 18 times inconsistently). `RecourseEngine.checklist()`/`categories()`/`other_subtypes()` take a new `lang` parameter, falling back to English exactly like the frontend's own `tr()` whenever an `_es` value is missing. `AssessRequest` carries `lang`; `/api/assess` passes it through to `out["checklist"]` only -- appeal_sections and the letter still call `checklist()` internally with the default `lang="en"`, so the generated letter stays English regardless, by design. `/api/meta?lang=es` translates the Check/Community category and "Other" sub-type dropdown labels the same way; the `value` each option submits back to the server is always the English lookup key, never translated, since translating it would silently break every request built on it.

**Deliberately excluded, and disclosed rather than silently skipped:**
- **The generated appeal letter itself.** Kiaan's own instruction ("translate everything but the letter") -- it's addressed to an English-speaking insurer regardless of which language the person building it reads in. Settings says this explicitly.
- **The triage/odds explanation sentences** (`t.explanation`, `t.headline`, `o.plain`, `o.comparison`, `o.confidence_note`, `t.next_steps`, `t.caveats`, `t.deadline_note`) -- generated by `recourse_triage.py` and this engine's own sentence-template functions, not simple string lookups. A real, larger, separate translation pass (every routing/explanation template needs its own Spanish variant), not started.
- **State regulator contact info** (`state_data.py`'s `contact_info()` -- agency names, the "not individually verified yet" note, the FERP outage notice) -- same category of work as above, not started.
- **Precedent excerpts.** These are verbatim quotes from real government adjudication documents (California DMHC / New York DFS decisions) -- translating a primary-source quote would misrepresent it, the same reasoning that excludes the letter. These stay in their original English regardless of the UI language, on purpose.
- **Live mid-session dropdown refresh.** Switching language after the page has already loaded updates every static string immediately, but the treatment-category/subtype dropdown *options* (populated once from `/api/meta` at boot) only pick up the new language on the next page load/reload. Not attempted this pass -- re-populating those dropdowns without losing whatever the user already selected is real, separate UI work, and forcing it into this pass risked a rushed, buggy version of something that's a minor rough edge as-is.

**The caveat that matters most, repeated on purpose:** every Spanish string in this pass -- UI and evidence guidance alike -- is a first machine-drafted translation, not reviewed by a fluent speaker. This project already held itself to "wrong = real harm, not a cosmetic bug" for the state regulator phone numbers; the same bar applies here, more so, since this is medical/legal guidance people may act on. Built and tested for correctness of *mechanism* (does the right string show up, does nothing silently fall through to a blank) -- not verified for translation *accuracy*. Do not treat this as shippable until that review happens.

**Second pass, same day:** a real screenshot in Spanish (not just spot-checking individual strings) caught what the string-by-string pass missed -- the Explore stat cards ("real decisions analyzed", "overturned since 2019", "of patients ever appeal"), the source note, the disclaimer, "View caseload", the advocate-mode banner, and all four chart captions (category/year/coverage/state) were still English, because they're built in JS from template strings combining translated data with English sentence fragments (`${top.label} has the highest overturn rate...`), not simple `data-i18n` targets. Fixed the same way as the results-screen chrome earlier -- `tr()` with function-valued keys for the parts that interpolate a number or a translated data value. Lesson worth keeping: a visual check catches composition gaps a pure string audit doesn't.

Test suite: 10 new checks (frontend en/es key-parity, backend checklist/categories/other_subtypes translation, generic-fallback translation, every category+subtype has complete Spanish guidance at matching length, `/api/assess`'s `lang` field exists) plus the earlier UI-shell checks from the same day; the en/es key-parity check picked up the second pass's new keys automatically, no test changes needed for those. Full suite: 1052 passed, 0 failed.

**Third pass, same day, per Kiaan's follow-up ("translate the instructions for the build letter all 10 or whatever steps"): the Appeal Builder's ten sections themselves.** `sections()` (the function behind the Build tab -- section titles, intros, checklist items, and "how to get this" instructions for all 10 steps) now takes the same `lang` parameter, threaded from `/api/assess` exactly like `checklist()`. New `_ES` module constants next to each existing one (`ERISA_RIGHTS_ES`, `PRESCRIBER_CHECKLIST_ES`, `PRESCRIBER_HOWTO_ES`, `TREATMENT_HISTORY_ITEMS_ES`/`_HOWTO_ES`, `FUNCTIONAL_IMPACT_ITEMS_ES`/`_HOWTO_ES`, `CRITERIA_REBUTTAL_ITEMS_ES`/`_HOWTO_ES`, `SUBMISSION_ITEMS_ES`/`_HOWTO_ES`, `DENIAL_REASON_LABELS_ES`); section titles and the dynamic intro sentences (the ones that interpolate a reason count, a category label, or a citations-found flag) are translated inline since a static constant per language wouldn't have been reusable as-is. Both grammar branches of section 1's reason count are handled explicitly and tested (`"1 motivo declarado"` singular vs. `"3 motivos declarados"` plural, not just interpolating an "s"). `draft()` -- the actual letter -- is untouched and explicitly NOT passed `lang`, so it stays English regardless, verified live (`lang: "es"` in the request, `out.letter` still starts `"[Date: ...]\n\n[Your name]..."` in English).

Test suite: 9 more checks (all 10 sections present and titled differently in both languages, structure/ids/numbers identical across languages so the frontend's rendering logic doesn't need to know which language it got, item-level translation spot-checked, the `{cat}` placeholder filled with the Spanish category label in the Spanish version, both singular/plural reason-count grammar branches, and a source-inspection check that `assess()`'s call to `draft()` never receives `lang=`). Full suite: 1061 passed, 0 failed.

**Fourth pass, same day: a full self-review, per Kiaan's request ("do a self-review pass, check everything").** Wrote an automated scanner (regex over the JS for template literals containing likely English prose not wrapped in `tr()`) rather than relying on more spot-checking, since the earlier three passes had each caught real things a manual read missed. Found and fixed a genuine cluster:

- **A real structural bug, not just a missing translation:** `applyI18n()` sets `.textContent` per `[data-i18n]` element. An element whose own descendant also carries `[data-i18n]` gets that descendant wiped when the ancestor's `.textContent` is set (destroys child nodes), before the descendant's own translation ever runs on what's now a detached node. The "Beta" tag next to the letter-upload hint silently vanished in Spanish this way. Fixed by restructuring the one instance into sibling spans instead of nested ones. **Added a permanent structural test** (stdlib `html.parser`, no new dependency) that walks the whole page checking no `[data-i18n]` element has a `[data-i18n]` descendant, so this class of bug can't quietly come back.
- Untranslated UI chrome the scan turned up: the Build tab's "Scan your denial letter" empty-state (missed because it predated this session's i18n pass entirely), the Explore stat cards' state-map click-through detail panel and its table alternative, the geolocation success message (only the failure messages had been done), the letter-scan reason-detection status messages, the Caseload empty state, Community's guidelines gate/aggregate stats/empty state/delete-post button, and -- the biggest cluster -- the Appeal Builder's Section 6 rebuttal rendering (per-reason rate lines, "Reason N:" labels, the "overturned" tag, "Edit reasons") and the whole stage-tracking UI (stage names, "Expected by"/"overdue", the two mark-resolved buttons, the ERISA/medical-records request tracker). All fixed the same way as everything else this session -- `tr()` at the render site, matching en/es pairs added to `I18N`.
- **One more disclosed, not-yet-translated gap found in the process, same category as the triage/odds sentences already flagged:** the stage-tracking obligation text (`stageObligation()`) cites specific federal deadline regulations (29 CFR 2560.503-1, 45 CFR 147.136(d)) with exact day-count math per stage. Translating that carelessly in the same sweep as UI labels risked the exact kind of error this project has treated as real harm throughout, not cosmetic -- so only the chrome around it (stage names, buttons, "Expected by") was translated; the obligation text itself stays English in both languages until it gets the same dedicated, careful pass as the rest of the legally-precise content.
- **Added a second permanent regression test:** every `tr('key')` call site in the page's JS (138 of them) is checked against `I18N.en`'s actual keys -- `tr()` has no error path for a missing key, it silently returns `undefined`, which would render as the literal text "undefined" in the browser with nothing in the console to catch it. (This check's own first draft had a regex bug and reported false positives on keys declared several-per-line -- fixed before trusting its "clean" result.)

Test suite: 4 more checks. Full suite: 1064 passed, 0 failed.

**Fifth pass, 2026-09-02, from Kiaan's own phone walkthrough (real bugs a fluent-speaker review wouldn't have caught, since these are mechanism bugs, not translation-accuracy ones):**

- **The real bug behind "even when I turn off Spanish mode, it still says 5 de 19 confirmadas": the client never actually sent `lang` to the server.** All three `/api/assess` call sites (initial form submit, `rebuildWithReasons()`, `regenerateLetter()`) built their request bodies without a `lang` field. The server defaults to English when `lang` is absent -- so in real usage, through the real UI, the Build tab's server-generated checklist/section content was *always* English, regardless of the Settings toggle. This was invisible to every earlier translation pass because all of that testing called `/api/assess` manually with `lang: 'es'` hardcoded, never through the actual toggle-driven UI flow -- a real gap in "test the mechanism," worth naming plainly since the whole translation effort's own stated bar is mechanism-correctness. Fixed: all three call sites now include `lang: currentLang`, read fresh at call time (not baked into the reused `lastAssessBody`, since language can change between calls).
- **`applyLang()` now actually re-renders, not just re-labels.** Previously it only reran `applyI18n()` (static `[data-i18n]` swaps) and left everything server-derived and JS-composed stale until the next full reload -- which is what actually produced the "5 de 19" staying stuck after switching back to English (the number was real, from a prior state, but the sentence around it was frozen in whatever language was active at the last `/api/assess` call, and the dropdown lists populated at boot never updated either). `applyLang()` is now `async` and calls a new `refreshDynamicContentForLanguage()`: re-fetches `/api/meta?lang=X` and rebuilds the category/"Other" dropdown options via a new `populateCategoryDropdowns()` (preserving whatever was selected), re-renders the four Explore charts if that tab has loaded, and -- only if a Build session is already in progress (`lastAssessBody && currentSections`) -- re-POSTs `/api/assess` with the new language and refreshes just `currentSections`/`currentLetter`/the two request-letter variants, explicitly *not* touching `evidenceState`/`personalStatement`, so switching language mid-appeal doesn't lose confirmed progress. Also refreshes the saved-cases list, the caseload view (if visible), and the community list (if visible), each independently try/caught so one failing fetch doesn't block the others.
- **Live-verified today, not just by the test suite** (since this exact class of bug -- correct in isolated tests, broken through the real UI flow -- is precisely what slipped through four earlier passes): ran the real flow end to end -- submitted a Check assessment, confirmed 5 of 19 Build-tab evidence items, switched to Spanish (confirmed "5 de 19 confirmadas en todas las secciones"), switched back to English (confirmed "5 of 19 confirmed across every section" -- count preserved, not reset), then swept the full visible text of the Build, Explore, and Community tabs for leftover Spanish words after reverting: zero found on any of them.
- **No semicolons in Spanish copy** (Kiaan's rule, going forward, not just retroactive): found and fixed the three Spanish strings that had them (`explore_map_intro`, `result_call_regulator_today`, `disclaimer_text`) -- split into separate sentences or substituted `--`.
- **No em-dashes, anywhere, ever** (Kiaan's rule, permanent, going forward): all 60 literal `—` characters in `recourse_app.py` (English and Spanish strings, the `<title>` tag, static HTML, JS template literals alike) replaced with `--`, matching the codebase's existing double-hyphen convention. **A second one turned up today**, missed by the original sweep because it only scanned `recourse_app.py`: `recourse_engine.py`'s letter-drafting code had `f"RE: {kind} — denial of coverage"` in the generated appeal letter's own header line -- found by actually reading a live-generated letter rather than grepping the frontend file alone, fixed, verified zero em-dashes remain across `recourse_app.py`, `recourse_engine.py`, and `evidence_checklists.json`.
- **Removed the redundant "(optional, but helps)" label** next to "Your denial letter" -- the section right below it already opens with "The rest is optional," making the inline qualifier repetitive.
- **Fixed the cramped spacing** between "The rest is optional" and the letter-upload field -- a negative bottom margin (`-8px`) was pulling the next field up against it; changed to a normal positive margin.

Test suite: full suite re-run after all of the above, no new tests needed (existing assertions didn't hardcode the changed characters/text). 1064 passed, 0 failed.

---

## P3-6 — Accessibility, completed

Screen reader testing on a real device is the outstanding item and Kiaan has to do it: iPhone → Settings → Accessibility → VoiceOver, then complete a full appeal without looking at the screen. Everything that frustrates you will frustrate them.

Also: keyboard-only navigation through every flow, form errors announced to assistive tech, correct heading hierarchy on every view.

**2026-09-02, from Kiaan's own VoiceOver walkthrough:** two reports -- specific ("it says 'heading level one, main' after Check your denial") and general ("hard to use with VoiceOver on"). Investigated both.

The specific one, on its own, isn't a code defect: heading nesting is correct on every view (`<main>` → `<section class="view">` → `<header>` → a single real `<h1>`, verified again this pass), `.hidden{display:none}` correctly removes inactive views from the accessibility tree entirely (confirmed no hidden-view content leaks into VoiceOver's swipe order), and no icon-only control lacks an accessible name. "Heading level 1, main" for a heading that's the first content inside a landmark is standard, if verbose, VoiceOver phrasing -- not obviously wrong on inspection alone.

But the general complaint pointed at something real: **`showView()` never moved focus.** It toggled `.hidden` classes and scrolled the page to the top, but a VoiceOver user's cursor stayed wherever it was -- on the nav link they'd just double-tapped -- after every tab switch. Sighted users don't notice this (they just look at the new content); a VoiceOver user has to manually re-swipe from the nav bar every single time to reach it, discovering the view even changed only by continuing to swipe. That's a well-documented, common SPA accessibility failure, and it plausibly explains the specific report too: reaching the `<h1>` by manual swiping, mid-sequence through unrelated nav chrome, rather than landing on it immediately and predictably, is a much more confusing way to encounter a landmark-boundary heading announcement than getting focused there directly.

**Fixed:** each view's `<h1 class="view-h1">` (all 6) now carries `tabindex="-1"` -- focusable via script, not part of the normal tab order (doesn't trip the existing "no positive tabindex" check, which only forbids positive values). `showView()` focuses the new view's heading after every switch, via `{preventScroll: true}` since the function already handles scrolling itself. Covers every navigation path in the app (top nav, bottom nav, in-page links like "Go to Build my appeal") since they all funnel through the same `hashchange` → `showView()` path, plus the initial page load. Programmatic `.focus()` doesn't trigger the `:focus-visible` outline in the browsers that matter here, so this is invisible to mouse/keyboard users -- no visual change, per the standing "don't touch the UI right now" instruction. Verified live: switching tabs now moves `document.activeElement` to the new `<h1>` every time.

**Not yet resolved, needs Kiaan's planned second walkthrough:** the general "hard to use" complaint was one data point without a specific reproduction beyond the heading remark. This focus fix addresses the most likely concrete cause, but confirming it actually helps -- and surfacing anything else -- needs the real device, real VoiceOver, real use.

Test suite: 2 new checks (every `.view-h1` carries `tabindex="-1"`; `showView()`'s source contains the focus call). Full suite: 1066 passed, 0 failed.

---

## P3-7 — Camera auto-input, verified for real

**Assume this doesn't work until proven otherwise on a real phone.** It has never been tested on an actual device with an actual photograph.

- [ ] Take a real photo of a real letter with a phone camera, not an upload of a clean PDF
- [ ] Test in bad lighting, at an angle, slightly blurry, on crumpled paper
- [ ] Test a scanned image with no text layer
- [ ] Confirm it fails gracefully and hands off to manual entry when extraction is poor
- [ ] Airplane mode test: if OCR still works offline, the privacy claim is proven
- [ ] Confirm the image is never written to storage or cache

**2026-09-02, real-photo test completed and a real fix shipped.** Kiaan supplied an actual photographed denial letter (a UnitedHealthcare "Initial Notice of Adverse Determination -- Full DENIAL," held at an angle, visible page creases, uneven lighting, personal info covered with an orange marker) after reporting his own earlier photo test came back "1/2 right 1/2 wrong just gibberish."

Ran it through the real pipeline (`Tesseract.recognize`, not a mock): the *unprocessed* photo actually OCR'd the substantive body paragraphs correctly, close to word-for-word -- the denial reason, the guideline citation, the appeal-rights paragraph all came through readable. The garbling was concentrated in two places: the plan's logo graphic and QR code (not text at all, so Tesseract producing noise there is expected, not a bug) and the orange-marker-redacted lines (also expected -- that's the redaction working). There was real character-level noise scattered through the rest too, which is where an improvement was worth chasing.

**Fix: on-device grayscale + a min/max contrast stretch, via canvas, before the image reaches Tesseract at all** (`preprocessForOCR()`, called from `runOCR()`). Tested A/B against the exact same real photo: the whole nonsense line Tesseract had produced trying to read the logo as text disappeared entirely, and "Ify ou disagree" became "If you disagree." Stays fully on-device (`createImageBitmap` + canvas only, no `fetch`/`XHR`), so the existing "never leaves your device" privacy claim is untouched -- verified as part of the same test.

One real, separate finding from this same session, worth recording since it'll bite again otherwise: **the PWA service worker's cache-first strategy silently served a stale cached page during this exact test** -- a code change landed on the server but the already-loaded tab kept running the old JS until the service worker registration was manually cleared. Not a new bug (this is the intended, documented cache-first tradeoff from the PWA build), but a concrete reminder that verifying a fix against a real running instance means confirming the service worker picked up the new version, not just that the server file changed.

- [ ] Take a real photo of a real letter with a phone camera, not an upload of a clean PDF -- tested this session via the supplied real UnitedHealthcare denial letter photo; leaving unchecked for Kiaan to confirm
- [ ] Test in bad lighting, at an angle, slightly blurry, on crumpled paper -- this one test image covered angle + lighting + creases; not yet tried deliberately blurry or more crumpled
- [ ] Test a scanned image with no text layer
- [ ] Confirm it fails gracefully and hands off to manual entry when extraction is poor
- [ ] Airplane mode test: if OCR still works offline, the privacy claim is proven
- [ ] Confirm the image is never written to storage or cache

Test suite: 3 new checks (preprocessing does grayscale + contrast stretch with no network call, falls back to the original file if canvas processing fails, and `runOCR` actually calls it before `Tesseract.recognize`). Full suite: 1069 passed, 0 failed.

---

## P3-8 — Full phone pass, then refine

Kiaan walks every flow on his own phone, start to finish, and writes down everything wrong. Then fix that list. Then do it again.

Expect at least two rounds. The first pass on any app surfaces things no automated check can.

**2026-09-07, real bugs from his phone, all fixed:**
- **Find Help map covered the bottom nav on scroll.** `.bottomnav`'s z-index was 20; Leaflet's own panes/controls go up to 800 -- same bug class the Settings modal hit weeks earlier (see its own comment), just never applied to the bottom nav. Now 1500, clears every Leaflet layer, still below Settings' 2000+.
- **Untranslated strings on the Build page, for real this time.** `reasonConfirmationHTML()` -- Section 1's "confirm what your denial letter said" step, shown until reasons are actually confirmed -- was built after every earlier translation pass and slipped past all of them, since those only ever exercised Section 1 in its *post*-confirmation state. Found by actually rendering the Build tab live in Spanish with reasons unconfirmed, the same way the round-2 language-switch bug was found -- a live render catches what a call-site scan doesn't know to look for. Fixed: "No specific reasons found," "+ Add a reason," "Build my rebuttal," "Skip," and the manual-add textarea's placeholder/aria-label all now go through `tr()`. Test suite got 4 new checks so this class of gap (a whole branch, not a string) can't silently ship again.
- **"Unclear how caseload works."** Root cause: the only path that ever adds a case to it -- the "Add to caseload" button on a Check result -- is itself hidden unless Advocate mode is on in Settings, and the empty caseload view showed the same "click Add to caseload" instruction either way, telling people to click a button they couldn't see with no explanation why. Now shows a different message when Advocate mode is off, pointing at Settings directly. Also found and fixed while in there: the caseload stat labels ("total cases," "open," "overdue responses") were hardcoded English, never wired to `tr()` at all -- same bug class as the Build page gap above, just a different screen.

Full suite: 1075 passed, 0 failed after all three.

---

## Phase 3 order

P3-0 → P3-1 → P3-2 → P3-3 → P3-4 → P3-5 → P3-6 → P3-7 → P3-8 → repeat P3-8

Each one stops for verification. No exceptions.

---

## P3-10 — Hosting (Render, free tier)

**2026-09-09.** `render.yaml` had sat ready since mid-August, but the app was
never actually measured, just estimated at "500 MB-1 GB" in `docs/HANDOFF.md`.
Kiaan asked for real numbers before spending money on it.

**Measured (Windows, peak working set, after actually running a real
search, not just idle after startup):**
- Index + embeddings loaded (the local dev default): **710 MB**
- Embeddings off: **545.6 MB** -- still over Render free tier's 512 MB,
  so "just turn embeddings off" wasn't enough on its own.

**Root cause, found by measuring which columns actually cost the memory
(`df.memory_usage(deep=True)`), not guessing:** `meta.parquet` kept the
~700-character excerpt text for all 103,586 cases in a pandas `object`
column -- 88 MB of this one DataFrame's 120 MB -- even though any single
request only ever displays about 5 of those excerpts (`precedents()`,
`overturned_citations()`). The other five text columns (state,
treatment_cat, diagnosis_cat, denial_reason, coverage_type) were also
`object` dtype despite having 2 to 1,383 unique values across 103,586
rows -- exactly what pandas' `category` dtype exists for.

**Fix:** excerpt text moved to `index/snippets.db` (SQLite, row position ->
text, 83 MB on disk), looked up on demand for only the rows a request
actually returns (`RecourseEngine._snippets_for()`, a fresh connection per
call -- sqlite3 connections aren't safe to share across FastAPI's sync
request threads, and this is only ever k<=5 rows per call so open/close
overhead is negligible). The five categorical columns converted to
`category` dtype. Net effect on `meta.parquet` itself: 20 MB -> 0.3 MB.
`build_index.py` updated to produce this same structure on any future
from-scratch rebuild, not just this one-off migration.

**Result: peak working set with embeddings off, same live-search test,
dropped to 314-315 MB** -- comfortably under both Render's 512 MB limit and
Kiaan's own "~450 MB on Windows is comfortable for Linux" bar. Free tier is
viable.

Verified: full suite 1075 passed 0 failed (one existing privacy test
needed a real fix, not a weakening -- it banned `sqlite3` outright in
`recourse_engine.py` as a proxy for "never persists user data"; extended
with the same read-only exception already carved out for this file's
`open()` calls, since the new usage is SELECT-only against a pre-shipped
static file, same category as `matrix.npz`); a direct Python check that
`precedents()`/`overturned_citations()` still return real excerpt text
after the migration, not empty strings; live memory measurement before
and after with the server actually running and a real request fired
through it, not just imported and idle.

**Deployment status:** local git repo created, first commit made
(2026-09-09), the git basics explained to Kiaan as they happened since
this was his first time using it. Not yet pushed to GitHub or deployed --
that needs a GitHub account (Kiaan's to create, not something this session
can do on his behalf) and then Render's free-tier blueprint pointed at it.

---

## P3-11 — Usage counts, About page, CAC cover image

**2026-09-19.** The competition story Kiaan wants is "100+ real users and a named partner org," which needs a way to actually count users, a page saying who built this and where the data comes from, and a Congressional App Challenge cover image. No org replied to the outreach emails after a week, so this went ahead independently.

**Analytics: TelemetryDeck, off unless configured.**
- **Vendor choice, checked rather than assumed:** Plausible has no free tier (30-day trial, then $9/mo, and funnels need the $19/mo Business plan). TelemetryDeck's free plan was **cut from 100,000 to 50,000 signals a month for new accounts on July 1, 2026** (read from their own pricing post, because the search snippet said 100k and was stale). About 10 signals a visit means roughly 5,000 visits a month before the free plan runs out.
- **A ~40-line client instead of their SDK or script tag.** The app self-hosts everything else, so no third-party script. The wire format was read from the official SDK source (v2.0.4, MIT, 6.5 KB): `{clientUser, sessionID, appID, type, telemetryClientVersion, payload?, isTestMode?}` POSTed to `nom.telemetrydeck.com/v2/`. That's a second disclosed third-party contact after the OpenStreetMap map tiles.
- **What can leave the device:** 8 fixed signal names (`AppOpened`, `TabViewed`, `CheckStarted`, `CheckSubmitted`, `ResultsShown`, `BuildStarted`, `LetterCopied`, `LetterPrinted`), each at most once per visit. The only payload is the tab name on `TabViewed`, from a fixed list. Never a form value, letter text, category, state, URL, referrer, or IP. Anything not on the allow-list is dropped in code.
- **Counting users:** TelemetryDeck's script-tag mode only recognizes a person within a single day, so a returning user would count as new every day. Instead a random ID is made on the device (`recourse_analytics_id`, localStorage) and only its SHA-256 hash is sent, so "users" means distinct browsers, accurately across days. That ID needs disclosure and an off switch, so both exist: Settings → Privacy has a toggle (turning it off deletes the stored ID), and Do Not Track / Global Privacy Control are honored. Nothing is sent in an insecure context.
- **Off unless configured:** no `TELEMETRYDECK_APP_ID` env var means no requests at all, and the privacy copy about analytics is hidden too, so a fork or a dev run never claims something it isn't doing. `TELEMETRYDECK_TEST_MODE=1` marks signals as test signals.
- **Funnel:** `AppOpened` → `CheckStarted` → `CheckSubmitted` → `ResultsShown` → `BuildStarted` → `LetterCopied`/`LetterPrinted`. Completion rate is users with a letter action divided by users with `ResultsShown`.

**Verified two ways.** Static tests pin the allow-lists, the single hostname, the request shape, and that the analytics code never touches page or form content. Then live, with `fetch` stubbed so nothing real was sent: typed a fake name, SSN, drug, and address into both text areas, ran Check → Build → copy → print. 10 requests, all to TelemetryDeck only, every key and type on the allow-list, payloads only tab names, `clientUser` equal to the SHA-256 of the stored ID and not the ID itself, none of the typed text anywhere, no cookies. Opt-out: 0 sent while off and the ID deleted, re-enabling starts a fresh hash. **Not verified:** actual delivery to TelemetryDeck, which needs Kiaan's own account. Set `TELEMETRYDECK_TEST_MODE=1` first and confirm signals show in the dashboard's test mode before trusting the numbers.

**About page** (`#about`, reachable from the Check footer and Settings, in English and Spanish). Every factual claim on it was checked against the repo or the live data: "more than 103,000" and "California and New York only" are asserted by test against the loaded index (the `state` column has exactly two values); all four outside links returned 200 (the CA dataset's real slug ends `-trend`, the "corrected" `-trends` 404s; DMHC's own site and eCFR block bots so they're left out, and Cornell LII carries the two federal rules); the AI wording matches how the app works (a standard statistical model for odds, no language model writes anything). It states the Spanish version is an unreviewed first draft, and that the app is free and noncommercial.
- **License term worth Kiaan's own read:** the CA data page says noncommercial use is fine, commercial needs approval, and users "shall not have the right to alter, enhance, or otherwise modify the data." The page says treatments are grouped into categories and excerpts are shortened but not reworded, and it does not claim compliance or endorsement either way.
- **Personal details:** first name and state only, no last name, no invented backstory (add a real one if there is one). The contact address comes from `RECOURSE_CONTACT_EMAIL` (as of 2026-09-20 there is no default: unset means the Contact section is hidden) and is assembled in the browser, not written into the markup, to keep scrapers off it. It becomes public the moment this is deployed.

**A bug found while checking the About layout:** `#advocate-banner` had `class="hidden"` but computed `display:flex`, because its own ID-selector rule out-ranked `.hidden`. So a 62px "View caseload" strip has shown on every screen for every user, with Advocate mode off. That is very likely the real source of "it's unclear how Caseload works" (P3-8, 2026-09-07). Fixed with one rule, regression test added.

**CAC cover image:** three 600x800 JPEGs in `submission/` (script kept in the session scratchpad): A shield with the app's checkmark (recommended: biggest shapes and highest contrast, stays legible at 90x120), C denied-stamp-to-green-check (best story, but the red stamp draws the eye first), B odds ring (weakest: white background, and a specific "64%" on a cover can read as a promise). Aside found while doing this: `static/fonts/geist-*.woff2` are 40-character subsets with no letters, so the app's body text actually renders in the system font, not Geist as the design doc says. The covers use the full open-source Geist instead.

**Cover, follow-up 2026-09-20:** Kiaan picked the v2 inset shield (white, teal inset outline) and asked for the round-capped checkmark back, so the flat-cut check was reversed on purpose. Final: `submission/cover-v3-inset-round.jpg` (600x800 RGB JPEG, asserted), with `cover-v3-preview.png` comparing it to v2 at full size, 150x200, and 90x120. The v2 files stay for comparison.

**Still open:** create the TelemetryDeck account, set `TELEMETRYDECK_APP_ID` on Render (test mode first); decide whether to set a public contact address at all (none by default now); deploy. Nothing from this entry is committed or pushed yet.

Full suite: 1129 passed, 0 failed (54 new checks).

---

## P3-12 -- What you can do instead (built 2026-09-20, waiting on Kiaan to verify)

**The problem:** roughly half of triage outcomes are not appealable (a flat plan exclusion, a billing error, a surprise bill, a Medicaid patient who can't legally be billed), and each of those used to end at "your denial isn't appealable" and a closed tab. Every one of those routes now ends in real help, and Find Help has the same resources.

**What shows up, by route** (`recourse_resources.py`, `groups_for()`; the rule is "the relevant ones, never all of them"):

| Situation | Groups shown, in order |
|---|---|
| Plan exclusion, **drug** | patient assistance, then lower-price options, then health centers |
| Plan exclusion, **any other category** (procedure, stay, therapy, equipment...) | hospital charity care, then health centers |
| Plan exclusion, **category not given** | charity care, health centers, then patient assistance (in case it was a medicine) |
| Billing/coding error, surprise bill | hospital charity care (what's left if the bill stands) |
| **Medicaid, billed anyway** | "who to call" only |
| External review, internal appeal first | nothing extra, they already end in an appeal |

Find Help shows all five groups, and picking or detecting a state fills in the state-specific links.

**Every link was loaded and read on 2026-09-20 before it went in** (`verified_on` plus a `checked` note per resource in the data file). What changed from the brief because of that:
- **The Medicine Assistance Tool address is dead.** `medicineassistancetool.org` refused connections from three independent routes (this machine, the fetch service, the in-app browser). PhRMA moved it: `mat.org` redirects to **americasmedicines.com**, which loads and describes itself as the same kind of tool. That is what ships, described as "used to be called the Medicine Assistance Tool."
- **RxAssist is not run by Brown University.** RxVantage bought it in 2012, the footer says (c) 2026 RxVantage, and it's labeled "Company." It still works (database search and application forms load).
- **Not shipped, on purpose** (kept in `NOT_SHIPPED` so nobody re-adds them by accident): Cost Plus Drugs (real and live, but nothing on the site says which states it ships to), GoodRx (homepage loads, deeper pages return "Access denied," and it pushes paid plans), SingleCare (403).
- **HRSA's finder takes a ZIP code and nothing else.** No state or city link exists (read from the app's own code, and the site's own widget submits `?zip=`). So the state we know shapes the wording ("Search near a ZIP code in North Carolina") and the ZIP is the one thing a person types. It's used only to build the link to HRSA's site: not stored, not sent to Recourse's server, not part of any analytics signal (there's a test for each).
- **State drug programs are not a general benefit.** Medicare.gov's official list has 47 jurisdictions, and North Carolina's is HIV/AIDS only. So the copy never promises one; it says many are limited to certain groups. States Medicare.gov doesn't list (AK, HI, NE, OK, WV) are told so, with a pointer to SHIP.
- **Dollar For publishes a charity-care law sheet for each of the 50 states** (not DC or territories), and all 50 URLs were loaded. The link names the state.

**Wording that differs from the brief, deliberately:**
- Section 501(r) is part of the **tax code** (the IRS page is the source), added by the Affordable Care Act. The copy says both.
- It does **not** promise free care at some income level. The IRS page says a nonprofit hospital must have a written financial assistance policy, publicize it, and not charge people who qualify more than insured patients are generally billed. Each hospital sets its own cutoffs, and Dollar For's own FAQ says the same. The leverage is real ("the hospital is required to have this policy"), but so is "the hospital decides."
- The Medicaid path says **"generally not allowed,"** not "illegal." 42 CFR 447.15 (read on eCFR) requires participating providers to accept Medicaid's payment as payment in full, but it doesn't cover a provider that doesn't take Medicaid or a service Medicaid doesn't cover. The copy says so and points to the people who can confirm.
- The CFPB card says it takes complaints about **debt collection and credit reports**, because that's what its page lists. It never says "medical billing."

**Reframing:** the About page (subhead, why paragraph, what-it-does list, contact line), the page title, the app manifest description, and the Find Help subhead now say "underinsured" or "a denial or a bill you can't pay" instead of only "denial." The Check tab and its results stay "denial" because that is literally what they're about. The four existing About/Find Help strings I edited got matching Spanish edits so the two languages don't disagree.

**Strings and Spanish:** every new string is an `alt_` key in `I18N.en` and goes through `tr()`; there is no Spanish for any of them (per Kiaan). The en/es parity test now allows exactly the `alt_` prefix to be English-only and nothing else, and a second test pins the `alt_` set to exactly what the data needs (no missing, no orphans), so it can't grow silently. 64 keys are pending. When the Spanish is written, nothing in the test needs to change. Until then a Spanish-mode user sees these in English.

**Tests:** 162 new checks (suite total below). The routing is checked as a table and against **729 real triage() runs** (every plan type, denial wording, category, and appeal-filed state): no non-appeal outcome is left without groups, and no appeal outcome gets the section. Then eight deliberate breakages (a route left empty, an appeal route leaking, groups reordered, an http link, a host that failed verification, the Medicare list edited, a resource in two groups, a resource with no verification note) were each caught by a specific check. Live in the browser: all seven route/state combinations rendered as designed, the ZIP form rejected empty/short/letters and opened exactly `https://findahealthcenter.hrsa.gov/?zip=27601` for a valid one with nothing fetched or stored, every touch target measured at or above 44px, no horizontal overflow at 375px, no console errors, language switch redraws without breaking.

**Not verified:** anything on Kiaan's real phone; and the links themselves, which can change. The tests can't load other people's websites, so freshness is a human job: re-load each link before the Oct 26 submission and every few months after, then update `VERIFIED_ON` (the test suite prints a note once it's over 120 days old). LawHelp.org and NAAG block scripted requests, so only a real browser can check those two. The page shows visitors the date the links were last checked.

Full suite: 1311 passed, 0 failed (the triage self-tests still pass on their own).

**Follow-up, same day:** the About page no longer says who made the app (name, "Who made this," and the first-person wording are gone, in both languages), and the personal address is out of the code. The pasted Settings privacy, map, and Find Help text was rewritten: the map note used to claim OpenStreetMap was the only outside contact, which stopped being true when usage counts arrived, and the first privacy line said typed text is never "sent" when it is read in memory and not stored. Kiaan's rule is commas or periods, never `--` as a stand-in for an em dash, so all 247 double hyphens in visible text (page, both languages, triage and checklist text, the letter's RE line) were rewritten and a test now fails if one comes back. **Desktop tab colors, exactly what was done (2026-09-20).** The phone's bottom bar has a color per tab; the desktop top tabs were plain gray text. Changes, all in `recourse_app.py`:
- Each desktop tab got its identity class (`t-check`, `t-build`, `t-explore`, `t-community`, `t-findhelp`) and reuses the phone's tokens: `--accent`, `--good`, `--info`, `--warn`, `--pink`, with `--nav-*-dim` for the idle shade. Dark mode and colorblind mode follow automatically because they redefine those tokens.
- Idle tabs show a 3px bar in their dim color under the label. It is a background layer inside 5px of reserved bottom padding, not an overlay, so it can never sit on top of the words. First version used a positioned overlay; measuring at 700px wide (where labels wrap to two lines) showed it could touch the second line, so it was replaced. A `white-space:nowrap` attempt was tried and undone because it made the top bar overflow at about 700px; wrapping labels are the pre-existing behavior and the reserved padding handles them (text bottom 42px, bar top 46px, on every tab).
- The active tab is filled with its full identity color and its letters use `--accent-contrast`, which is white in light mode. In dark mode the identity colors are light pastels, so `--accent-contrast` there is near-black, since white on those would be about 2:1. Measured contrast of the active tab: light mode 10.1, 8.0, 10.1, 5.9, 9.2 (Check, Build, Explore, Community, Find help); dark mode 9.6 to 10.0. The idle bar is hidden on the active tab because the filled pill is the indicator.
- Not changed: the phone bottom bar, tab order, sizes, or any other page.
- Tests (section 34): each tab's class and color tokens, the bar is a background layer with reserved padding and no `::after` overlay, no `nowrap`, and the active tab uses the full color with `--accent-contrast`.

Nothing from this entry is committed or pushed. It adds one new file, `recourse_resources.py`, which has to go into the commit or the deploy will fail on import.

---

## P3-9 — Medicare Advantage corpus (TARGET: MID-SEPTEMBER)

**Kiaan's call, scheduled for mid-September.**

**Gate: this does not start until Phase 3 (P3-0 through P3-8) is VERIFIED complete on a real phone.** Adding a second regulatory domain while the first one has unreachable tabs repeats the exact failure this phase exists to fix. If Phase 3 slips, this slips with it.

### Why it's the right expansion

Medicare Advantage enrollees are **the same population as the project's strongest findings**. Home health at 79% overturned, managed long-term care at 81.6%, age 65+ at 80.5% — those are elderly patients, and most of them are in MA plans. This is not broadening away from the moat, it's deepening into it.

The scale is also real: MA plans issued about **53 million prior authorization determinations in 2024**. 7.7% were denied. Only 11.5% of those were appealed, and **over 80% of appeals were overturned.** Same story as the state data, larger numbers, more vulnerable population.

### The data

- **CMS Appeals Decision Search (Part C & Part D)** — cms.gov/medicare/appeals-grievances/appeals-decision-search-part-c-d
- **CMS level-2 QIC appeal outcomes dataset**
- Historical Maximus Federal IRE decision database, released under CMS guidance in 2020

**First task is verification, not building.** Confirm case-level records with outcomes exist, in bulk, downloadable. Do not assume it mirrors the CA/NY structure. If it turns out to be aggregate-only, say so immediately and stop — that changes the whole plan.

### What's genuinely different, and must not be copy-pasted

1. **Five appeal levels**, not two: plan reconsideration → independent review entity → ALJ hearing → Medicare Appeals Council → federal court. The existing triage engine assumes a two-step ladder.
2. **Different deadlines.** 60 days for reconsideration, not the 4-to-6-month external review window. Getting this wrong is the deadline bug all over again, and this time on a population that can least afford it.
3. **The IRE contractor changed on May 1, 2026**, from Maximus to C2C Innovative Solutions. Appeals filed before April 30 went to Maximus. The process is actively in flux, so verify current rules against CMS directly rather than trusting secondary sources.
4. **Different denial vocabulary.** MA uses coverage criteria and LCD/NCD language, not the state medical-necessity framing.

### Prior art

**Persius has already published on Medicare Advantage QIC appeal outcomes.** Unlike California, this is not virgin ground. Read their analysis before starting — it may save real time, and it's another reason the email is worth sending now rather than later.

### Scope for mid-September

**Build:** MA-aware triage routing, correct 60-day deadlines, the five-level pipeline, and MA-specific evidence guidance.

**Do not build yet:** a full MA prediction model. Get routing and deadlines right first. A wrong deadline actively harms someone; a missing probability just makes the tool less impressive.

**Done when:**
- [ ] Case-level MA data confirmed available in bulk, or the plan is formally abandoned
- [ ] Triage correctly identifies MA plans and routes to the MA pathway
- [ ] All five levels represented with correct deadlines, verified against current CMS guidance
- [ ] The 60-day window is never confused with the state external-review window anywhere in the codebase
- [ ] Tests covering MA routing and deadline math, including the contractor transition date
- [ ] Kiaan verified on a real phone

### Scheduling warning

Mid-September is already the window where users need to start filing appeals if there's going to be outcome data by October 26. Two significant efforts land in the same two weeks. If both can't happen, **users come first** — real outcomes are worth more in the video and the pitch than a second corpus.

---

# PHASE 2 — After features 0-5

**Hard deadline: Congressional App Challenge, October 26, 2026, 12:00pm ET.**

## Triage by time actually available

Working time is the real constraint, not calendar time. Do these in order and stop wherever you run out. Every tier is shippable on its own.

**TIER 1 — if you have 2 or 3 days of work left**
1. Value-before-effort homepage fix (P2-1)
2. Hardening pass (P2-4)
3. One real person uses it while you watch
4. The demo video (P2-6)

That's a complete, submittable, competitive entry. Nothing below this line is required to win.

**TIER 2 — if you have 1 to 2 weeks**
Add: accessibility including screen reader (P2-5), status pipeline (P2-2), export and share (P2-3).

**TIER 3 — if you have the full 10 weeks**
Add: Community 3a, Spanish, 20 real users with reported outcomes.

---

## P2-1 — Value before effort (HIGHEST PRIORITY IN PHASE 2)

**The research.** Health apps average **3% thirty-day retention**. **70-80% of users never return after the first session.** The dominant cause is requiring effort before delivering value: multi-screen questionnaires, feature-dense dashboards, long setup. 60% of health app users abandon before completing their first meaningful action. "Choice paralysis" — opening an app and seeing too many options — is a primary abandonment driver.

**How this app currently fails it.** A person lands and sees a form. They must answer several questions before anything useful appears. Value is entirely gated behind effort. This is textbook.

**The fix.**

1. **Show the outcome before asking for input.** The landing screen displays a real, worked example — a live deadline countdown and odds number from a sample case — so the value is legible in five seconds without typing.
2. **One question first, not a form.** Lead with the single highest-information question: what does your denial letter say? Answering just that should produce something useful immediately — even "based only on this, cases like yours are overturned 58% of the time." Then invite more detail to sharpen it.
3. **Deliver a win in the first session.** By the end of the first interaction, the person should have a real number, a real deadline, or a clear "you don't need to do anything." Never a dead end.
4. **Cut choice paralysis.** Four tabs on first open is a lot. Consider surfacing only Check until a case exists, then revealing the rest.

**Done when:**
- [x] Something useful appears within 15 seconds of landing, no typing required
- [x] The first question alone produces a real result
- [x] Additional questions are framed as refinement, not prerequisites
- [x] No screen is a dead end
- [x] Tested cold on someone who has never seen it

**Live as of 2026-08-17.** See docs/PROJECT-LOG.md's "P2-1 shipped" entry.

---

## P2-8 — Appeal Builder v2: rebut the denial, not the category (FLAGSHIP)

**This is the most important thing left to build.** It's the difference between a well-organized checklist and a tool that does what an advocate does.

### What's wrong with v1

The ten sections are **generic by category**. Everyone appealing a pharmacy denial sees the same list.

A real advocate doesn't work that way. They read *your* denial letter, identify the two or three specific reasons the plan gave, and build a rebuttal to each one. "Does not meet InterQual criteria for inpatient admission" and "the record does not document failure of conservative therapy" require completely different appeals. Right now both get the same checklist.

### The fix: extract, match, rebut

**Step 1 — Extract the stated reasons.** Denial letters enumerate their rationale, usually two to four items. Parse the letter text (already available from paste and OCR) and pull them out. Show them back for confirmation and let the user correct or add. Never guess silently.

**Step 2 — Match each reason against the corpus.** This is the part nobody else can do. 103,606 cases contain reviewers explaining their reasoning. Retrieve cases whose reviewer addressed *this same rationale*, not merely the same treatment. Split the results: cases where that reasoning was overturned, and cases where it was upheld.

**Step 3 — Build one rebuttal block per reason.** For each stated reason, show:
- What the plan said, in their words
- How often that specific rationale gets overturned, with the case count
- What reviewers accepted as a successful counter, drawn from real overturned cases
- The specific evidence that defeats *this* reason
- Draft rebuttal language for the letter

**Step 4 — The ten sections become scaffolding, not content.** Keep them as the document's structure, but populate them from the rebuttal blocks. Sections irrelevant to the stated reasons collapse or disappear.

### Why this wins

- It's the actual job an advocate does, and no competitor does it. Counterforce, Claimable and Fight Health Insurance all generate a letter from a category and a story. None rebuts the specific rationale using adjudicated outcomes.
- It uses the corpus in a way that can't be copied without the corpus.
- It makes the letter meaningfully better, because a point-by-point rebuttal of stated reasons is what reviewers respond to.

**Done when:**
- [x] Denial reasons extracted from pasted or photographed letters, shown for confirmation, always correctable
- [x] Manual entry path for anyone who won't paste their letter
- [x] Each reason retrieves real cases addressing that rationale, split by outcome
- [x] Per-reason overturn rate shown with case counts, small-sample guarded
- [x] One rebuttal block per stated reason
- [x] Section 6 (the actual rebuttal section) shows only when reasons exist and is driven entirely by them, replacing the old coarse denial_language-category gate — see the note below on what this doesn't yet do
- [x] Letter is organized as a point-by-point rebuttal
- [x] Degrades honestly when no matching rationale is found, never fabricates one

**Live as of 2026-08-18.** Rule-based extraction, not model-based — an LLM
here would mean sending the letter to a model, which conflicts with this
app's own "nothing from Check or Build is sent to or stored" claim and its
no-AI-generated-content policy. Matching reuses the existing TF-IDF
retrieval (`precedents()`) called once per reason instead of once for the
whole free-text description — the real payoff: two different stated
reasons in the same letter now get genuinely different overturn rates
(confirmed live: 5% vs. 50% on a real two-reason test letter), instead of
both showing the same corpus-wide category number. The photo/OCR path
needed its own client-side mirror of the extraction function (same
constraint as `detectDenialLanguageClientSide()` already has) — a
photographed letter's text can never reach the server at all.

**Scope note on "irrelevant sections hidden":** built at the section
level, not per-reason-per-section. Section 6 (renamed "Reason-by-reason
rebuttal" when reasons exist) is the one built to respond to the stated
reasons directly, and it now appears for every case with confirmed
reasons — including a flat "not covered benefit" exclusion that used to
hide it entirely. Sections 2–5, 7, and 10 stay category-filtered the way
they always were; they don't yet individually hide based on which of the
several stated reasons applies to them. A real, scoped v2 of this note,
not something skipped by accident.

**Two real things caught while building this, not assumed:** a `\r\n`
line ending (Word/Outlook/Windows-originated text) left a stray `\r`
sitting mid-sentence in extracted reason text, in both the Python
function and its JS mirror — fixed by normalizing all whitespace, not
just `\n`. And a genuine race: the letter-reading handlers are async (a
server round trip for paste/PDF, on-device OCR time for photos), so a
fast user could reach Build tab's confirm-reasons step before extraction
finished — fixed by refreshing that step in place once extraction
resolves, but only while it's still empty, so it never overwrites
someone who's already started editing by hand.

---

## P2-9 — Generate the requests, don't just recommend them

**Why.** The app currently says "ask your plan for the clinical rationale" and "get a letter of medical necessity." Telling someone to do something hard is not the same as helping them do it. This is where most real friction lives.

**Generate three ready-to-send documents:**

1. **The ERISA records request**, addressed to the plan, demanding the three things you're legally entitled to: the specific clinical rationale, the internal guideline or criteria applied, and a statement of what additional information would get the claim approved. Pre-filled with the case details. This is already the single most underused move in appeals.

2. **The medical records request** to the provider, naming the specific documents this category of appeal needs.

3. **The letter of medical necessity template for the prescriber**, with the plan's *stated reasons* already filled in so the doctor is writing directly against them rather than describing the condition generally. Printable, and shareable as its own page.

**Then track them.** "You requested the LMN from Dr. Patel on Sept 3. It's been 11 days. Follow up?" Requests that go unanswered are the second most common reason appeals stall, after missed deadlines.

**Done when:**
- [x] All three documents generate pre-filled and ready to send
- [x] The prescriber template names the plan's actual stated reasons
- [x] Each is printable and shareable on its own
- [x] Outstanding requests tracked with dates and follow-up prompts
- [x] Integrated into the status pipeline, not bolted alongside it

**Live as of 2026-08-18.** Two new standalone letters
(`draft_erisa_request()`, `draft_medical_records_request()`), both reusing
existing single sources of truth rather than hand-typing new content —
the ERISA request pulls the same `ERISA_RIGHTS` list already used in the
main letter and Section 7; the medical records request pulls Section 2's
own category-specific `evidence_items`, reframed from a self-check
("do you have this?") into a request ("please provide this"). The third
document — the prescriber-facing letter of medical necessity — already
existed as Section 3's printable checklist; P2-9's addition is that it
now shows the plan's exact confirmed reasons (P2-8) at the top when
they've been confirmed, so the prescriber's office writes against the
plan's actual words instead of a generic checklist.

Tracking is the literal opposite of bolted-on: `requestBlockHTML()` is
called from inside `stageBlockHTML()` (P2-2's own shared render function),
so "sent the ERISA request Aug 7, 11 days ago, consider following up"
shows up in the exact same card as the appeal's stage — Saved Cases and
the Advocate Caseload both get it automatically, since both already
render through that one shared function. The follow-up threshold (10
days) is explicitly NOT dressed up as a legal citation the way
`stageObligation()`'s deadlines are — it's a practical nudge, calibrated
to the roadmap's own "it's been 11 days" example, confirmed live: no
nudge at 9 days, nudges at 10 and 11.

---

## P2-10 — Photo and OCR privacy verification

The photo capture and on-device OCR already exist, and the architecture is right: Tesseract runs client-side, so the image never leaves the device. That's the correct answer to "isn't this private information," and it's worth saying out loud in the UI.

**Verify and lock down:**
- [x] Confirm OCR genuinely runs client-side, with nothing routed to a server
- [x] The image is never stored, not in localStorage, not in a cache, not in the service worker
- [x] Extracted text is treated the same way as typed text
- [x] The UI says plainly that the photo stays on the device
- [x] Test with airplane mode on — if OCR still works offline, the claim is proven

A denial letter photo carries name, member ID, claim number and diagnosis on a single page. Being able to demonstrate it never leaves the phone is a genuine differentiator, not just a safeguard.

**Live as of 2026-08-18. Verified before building anything, per the
instruction this section came with — and the verification found a real
bug, not just confirmed the claim.** Tesseract.js spins up its own Web
Worker internally and calls `importScripts()` with the self-hosted asset
paths *from inside that worker*, where a root-relative URL
(`/static/tesseract/...`) doesn't resolve against the page's origin the
way it does everywhere else in this app. That silently broke every real
photo-OCR attempt — a `SyntaxError` inside the worker, surfacing to the
user as a generic "couldn't read that photo" with no hint of the real
cause. Fixed by building the three paths from `location.origin`.

Verification, in order, each a real check rather than an assumption:
- A synthetic denial-letter image (rendered to a canvas, carrying a fake
  "secret" marker string to search for afterward) run through the real,
  fixed `handleImageOCR()` with `fetch`/`XMLHttpRequest` instrumented —
  **zero network requests fired**, and OCR correctly extracted the text,
  including the marker.
- IndexedDB, Cache Storage, and `localStorage` inspected before and after
  — no trace of the image or its text anywhere. The one IndexedDB entry
  that exists (`./eng.traineddata`) is the generic English language
  model, identical for every user, not anything derived from a photo.
- The service worker's own source read directly: `return cached ||
  network` — cache-first, and all four Tesseract assets
  (`tesseract.min.js`, `worker.min.js`, `tesseract-core.wasm.js`,
  `eng.traineddata.gz`) are in its pre-cached app shell, confirmed
  present in Cache Storage. This is what makes "works in airplane mode"
  actually true after the first visit, not just untested.

With the claim proven, not just asserted, the UI now says so in two
places (the Check form's upload hint and Settings' Privacy section):
photo reading works with the phone in airplane mode, and a skeptical
user can verify that themselves rather than take the app's word for it.

---

## P2-2 — Status pipeline (makes it a companion, not a tool)

**Why.** The product currently ends at "here's your letter." Real appeals take months and multiple stages. Without this, there's no reason to return, which is the retention problem again in a different place.

**What it does.** Each saved case moves through explicit stages:

`Denied → Internal appeal filed → Internal decision → External review filed → External decision → Resolved`

For each stage: the date it happened, what the plan is legally required to do next, by when, and what the user should do now. Advance manually. If a stage's deadline passes with no plan response, say so plainly — an unanswered appeal is itself grounds for escalation.

**Done when:**
- [x] Every case shows its current stage
- [x] Each stage states the plan's obligation and its deadline
- [x] Overdue plan responses are flagged as actionable
- [x] Feeds directly into outcome reporting when it reaches Resolved
- [x] Works with multiple cases and in advocate mode

**Live as of 2026-08-18.** One shared implementation
(`stageObligation()`/`advanceStage()`/`stageBlockHTML()`) powers both
Feature 2's Saved Cases and Feature 5's Advocate Caseload, so they can't
drift apart. Every deadline traces to a cited federal regulation, hedged
the same honest way the existing deadline map already handles unverified
states: internal-appeal filing floor from ERISA's claims-procedure
regulation (29 CFR 2560.503-1(h)(2)(i), 180 days), the plan's internal
decision window from the same regulation (72 hours urgent / 30 days
standard, noted up to 60 for already-received care), and the external
reviewer's decision window from the federal external-review regulation
(45 CFR 147.136(d), 45 days standard / 72 hours expedited). The
external-review *filing* deadline itself isn't re-derived — it reuses
Check's own already-verified `deadline_from()` calculation. Reaching
Resolved requires recording won/lost in the same click, which one-click
prefills Community's report form (category, state, plan, outcome) —
free text and the age gate are deliberately left for the person, not
guessed on their behalf. The advocate caseload's old 3-value status
(open/filed/resolved) is fully replaced, with a migration for whatever
was already saved under that shape. See docs/PROJECT-LOG.md's "P2-2 shipped"
entry for what was tested and how the date math itself was verified
live, not just asserted.

---

## P2-3 — Export and share

**Why.** Nothing currently leaves the app. Appeals are physical: they get printed, mailed, faxed, handed to a doctor.

- Print or download the whole appeal packet as one PDF
- Email it to yourself
- Send the prescriber checklist to a doctor as its own printable page
- Export a case as a file, and import it back (this is cross-device sync without accounts, at a fraction of the cost)

**Done when:**
- [ ] Single-click PDF of the complete packet
- [ ] Prescriber checklist prints cleanly on its own
- [ ] Export produces a file that imports correctly on another device
- [ ] Print stylesheet tested on real paper

---

## P2-4 — Hardening pass

**Why.** Every real bug in this project was found by testing, not by a failing metric: the 20-point subgroup error, the two-month-wrong deadline, the invisible caseload button, the 36px touch targets. That pattern means more exist.

Test and handle explicitly:
- [x] No internet — does it fail gracefully or hang?
- [x] API returns 500 or times out
- [x] A category and state combination with zero matching cases
- [x] A denial date in the future, or twenty years ago
- [x] Very long free text, emoji, pasted HTML
- [x] Browser back button mid-flow
- [x] localStorage full or disabled (private browsing)
- [x] Two tabs open at once
- [x] Refresh mid-flow at every step
- [x] Screen reader with JavaScript slow to load — covered here as "loading
      states get announced, results get focus"; a real screen-reader-voice
      pass is P2-5, not this

**Done when:**
- [x] Every case above produces a clear message, never a blank screen or a spinner forever
- [x] Errors say what to do next, not just what broke
- [x] Tested with network throttled and with network off

**Live as of 2026-08-18.** Two real bugs found that weren't on the original
list: a genuinely blank screen (`_support_for()` handling an unrecognized
category), and one severe enough to fail the whole app rather than degrade
it -- `ADVOCATE_MODE`/`HAS_ENGAGED` read `localStorage` directly at
top-level script scope with no try/catch, so a blocked/disabled
`localStorage` (private browsing, some corporate policies, a blocking
extension) threw before a single event listener was ever wired up. See
docs/PROJECT-LOG.md's "P2-4 shipped: hardening pass" entry for the full list.

---

## P2-5 — Accessibility, completed

Already done: 44px targets, 4.5:1 contrast, focus rings, 200% zoom, no mobile overflow.

Still missing:
- [ ] **Real screen reader testing.** VoiceOver on iPhone, NVDA on Windows. Complete a full appeal without looking at the screen. **Kiaan-only — see the checklist below.**
- [x] Keyboard-only navigation through every flow
- [x] `prefers-reduced-motion` respected
- [x] Form errors announced to assistive tech, not just shown visually
- [x] Landmarks and heading hierarchy correct
- [x] The map has a data-table alternative

**Live as of 2026-08-18.** Everything automatable is done and live-verified
in a real browser; the one item that genuinely can't be automated is real
screen reader testing, which needs a human on a real device. Two real bugs
found along the way:

1. **No `<h1>` existed anywhere in the app.** Each of the six views jumped
   straight from the persistent nav to its own `<h2>` with nothing above
   it -- exactly what screen reader heading-navigation flags first.
   Promoted each view's top header to a real `<h1>` and its direct-child
   section headings from `<h3>` to `<h2>` so nothing skips a level.
   Deliberately kept this a semantics-only change: this app's CSS styles
   headings by tag, so promoting the tag without also decoupling visual
   size would have been an unrequested redesign, not just an
   accessibility fix -- two new CSS classes (`.view-h1`, `.subhead`) keep
   every promoted heading rendering at its exact original size.
2. **The Settings modal's keyboard focus trap silently skipped the
   advocate-mode checkbox.** Its "list of focusable elements" only
   queried `button, a[href]` -- the checkbox comes after the last link in
   DOM order and isn't either, so tabbing forward from that link wrapped
   straight back to the close button. Confirmed live before the fix: the
   checkbox was completely unreachable by keyboard. Fixed by including
   `input, select, textarea, [tabindex]` in the trap's selector.

**Kiaan, here's what only you can test** (this is the one item nothing
here can substitute for):

- **iPhone → Settings → Accessibility → VoiceOver → try to complete a
  full appeal without looking at the screen.** Ten minutes, per the
  roadmap's own note. Whatever frustrates you will frustrate a real user.
- **NVDA on Windows**, if you have access to a Windows machine — same
  idea, different engine, catches different things.
- What to listen for specifically, given what's already been fixed here:
  does jumping by heading (VoiceOver rotor, or `H` in NVDA) actually take
  you somewhere useful at each stop now; does the loading state
  ("Comparing your situation...") get announced when you submit Check;
  does landing on the results afterward feel like your cursor followed
  you there, or like you're lost until you swipe around; does Settings
  read as a dialog you can escape from cleanly.
- If anything is confusing, annoying, or silent when it shouldn't be,
  that's the real finding — write it down with which screen reader and
  roughly where in the flow, and it's a fast, well-scoped fix from there.

---

## P2-6 — The demo video (a deliverable, not an afterthought)

**Three minutes maximum.** This is most of what judges actually see. Budget real time.

Structure:
- **0:00–0:20** The problem, with the number. Four out of five denials that get challenged are wrong. Nine out of ten people never challenge them.
- **0:20–2:00** One real case, start to finish. Not a feature tour. Pick the home health case — an 84-year-old whose hours were cut, appealed by her daughter — because it's the most human and it's where the data is strongest.
- **2:00–2:40** How it works underneath. 103,606 government decisions, a calibrated model, the documentation-gap finding.
- **2:40–3:00** What's next and who it's for.

The CAC also asks a short-answer question about **technical challenges and how you solved them**. You have three genuinely good answers: the data leakage scrub, the categorical-encoding failure where AUC looked healthy at 0.728 while a subgroup was 35 points wrong, and the deadline bug that was two months off in the dangerous direction. Most entrants have nothing to say here.

---

## P2-7 — Explicitly decided against

- **User accounts and profiles.** Storing health data server-side means auth, password resets, and losing the "nothing is stored" claim, which is currently a real differentiator. localStorage does the job. Export/import gives cross-device sync for a fraction of the cost.
- **Native iOS before October.** CAC accepts web apps. Two half-finished frontends is the worst outcome.
- **Batch letter generation.** Real open questions about format and per-case personal statements. After October.
- **Wearable or device integrations.** Nothing to integrate with.

---

## Explicitly not now

- **Native iOS.** After October 26. The web app plus PWA satisfies the Congressional App Challenge, which accepts any platform. Two half-finished frontends is the worst outcome.
- **LLM letter generation.** The template is deliberate. An LLM can invent a clinical citation that a sick person mails to their insurer under their own name.
- **General insurer-level public stats.** Fidelis Care's merge is verified and published (see P3-3 item 2) as a single named exception; every other insurer, including Healthfirst, is still unverified and stays unpublished.
- **Reviewer-organization claims.** Checked 2026-08-22 (P3-3 item 4) -- the original 38.9%-52.1% spread was itself a data-fragmentation error; the real, case-mix-adjusted spread between the 3 actual NY reviewer orgs is ~1.6 points. Not wrong to publish, just not interesting enough to build a feature around.

---

## Order and why

0. **Visual identity** — everything else is judged through it, and it gets more expensive every week
1. **Appeal Builder** — makes it a product instead of a report
2. **Deadline tracking** — makes it something you come back to
3. **Outcome reporting** — makes it a community and builds the moat
4. **Maps** — makes it visually compelling for the demo
5. **Advocate mode** — makes it distributable

1 through 3 are what make it worth using. 4 and 5 are what make it impressive. Build in that order; a beautiful map on a shallow product fools nobody who asks a second question.
