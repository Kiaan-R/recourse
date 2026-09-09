# Handoff to Claude Code

**Read this first, then read `PROJECT-LOG.md`.** Between them you have the full
history: what was built, what broke, what was decided and why.

---

## What this is

**Recourse** — a free tool that tells someone whether their health insurance
denial is actually appealable, how many days they have left, what their real
odds are, what evidence has won similar cases, and drafts an appeal letter.

Built on 103,606 independent medical review decisions published by California
(DMHC) and New York (DFS), 2001–2026.

It is for a high school competition circuit (Congressional App Challenge,
Samsung Solve for Tomorrow, Diamond Challenge, Blue Ocean, Conrad, Prudential,
NFTE, Paradigm) and, if it works, as a real nonprofit.

**The user, Kiaan, does not write code.** Explain what you're doing in plain
language as you go. Define jargon the first time it appears. Do not assume
familiarity with syntax or tooling. He does need to understand the system well
enough to defend it in a live Q&A against judges, so teaching is part of the
job, not overhead.

---

## Run it

```bash
pip install -r requirements.txt
python3 recourse_app.py        # http://localhost:8000
python3 test_recourse.py       # 68 tests, all should pass
```

The app takes about 60–90 seconds to start because it loads the search index.

---

## File map

**The app (this is what runs):**

| File | Role |
|---|---|
| `recourse_app.py` | FastAPI server + the entire frontend, one file, no build step |
| `recourse_engine.py` | Odds, precedent retrieval, evidence checklists, letter generator |
| `recourse_triage.py` | Eligibility + deadline rules. 20 self-tests. |
| `test_recourse.py` | 68 tests including a frontend-contract group |

**Artifacts the app loads:**

| File | Size | Role |
|---|---|---|
| `index/matrix.npz` | 46 MB | document-term matrix |
| `index/meta.parquet` | 20 MB | one row per case |
| `index/vocabulary.json` | 1.3 MB | TF-IDF vocabulary + IDF |
| `appeal_model.joblib` | 4 MB | calibrated classifier |
| `evidence_checklists.json` | 57 KB | per-category guidance |
| `support_table.json` | 12 KB | how much evidence backs each estimate |
| `model_vocab.json` | 9 KB | fixed category lists for the encoder |

**Pipeline (run in this order only if rebuilding from raw data):**

```
week1_analysis.py         profile the raw California file
week2_build.py            merge both states, first model
week2_retrieval.py        scrub verdict language, first retrieval build
harmonize_and_retrain.py  align the two states' vocabularies  -> unified_harmonised.parquet
retrain_categorical.py    the real model                      -> appeal_model.joblib
recourse_evidence.py      evidence checklists                 -> evidence_checklists.json
build_index.py            portable search index               -> index/
build_support.py          evidence-strength table             -> support_table.json
```

**Source data** (large; downloadable again from the state portals):
`independent-medical-review-imr-determinations-trends.csv` (85 MB),
`peasadata.xlsx` (66 MB), `unified_harmonised.parquet` (230 MB).

**Dead files, safe to delete:** `recourse_index.joblib` (62 MB, truncated and
corrupt), `retrieval_index.joblib` (143 MB, superseded by `index/`),
`unified_appeals.parquet` (230 MB, superseded by the harmonised version),
`unified_appeals_scrubbed.parquet` if present.

**Not part of this project** (they live in the same folder by accident):
`sec_tax_extractor.py`, `*_roads.json`, `region_*.geojson`, `cary_*`,
`morrisville_*`, `hollysprings_*`, `apex_ped_model/`, `urban_planning/`.

---

## Current state

**Working and tested:** triage + deadlines, harmonised 103,606-case corpus,
calibrated model (AUC 0.735), precedent retrieval, evidence checklists,
confidence signal, template letter generator, FastAPI app with frontend.
68/68 tests pass.

**Not done:**

1. **Nobody has ever looked at the frontend.** It was written and the API
   contract is tested, but no human has seen it render. Expect layout bugs.
2. **Not deployed.** `render.yaml` exists but has never been run.
3. **No git history.** Initialize a repo early.
4. **No mobile testing.** CSS has breakpoints; untested on a real phone.

---

## Rules — do not break these

**1. Never use the reviewer text as a model feature.** Those write-ups were
produced *after* the decision and literally state the outcome ("The health
plan's determination is upheld"). Using them gives ~99% accuracy and a useless
product, because real users arrive before any reviewer has written anything.
Prediction uses only pre-decision facts. This already caused one incident: an
evidence script silently loaded unscrubbed text and "discovered" that appeals
which won contain the word "overturned." There is now a hard-abort assertion in
`recourse_evidence.py` and `build_index.py`. Leave it in.

**2. The appeal letter is a template, not an LLM.** Deliberate. A language
model writing a medical-legal document for a sick person can invent a citation
or a clinical claim, which the user then sends to their insurer under their own
name. Every number in the current output traces to a query over real decisions.
If you add LLM polish later, the factual claims must stay pinned to retrieved
data.

**3. Eligibility stays rules-based.** It's determined by law and plan
documents, not statistical patterns. Explainable and auditable beats clever.

**4. Store nothing about the user or their case -- with two deliberate,
narrow, disclosed exceptions.** No database, no logging of user input.
There is a test asserting this for every module NOT listed below.

- **Feature 2 (2026-08-16):** if someone turns on deadline reminders,
  `push_store.py` persists a push subscription address and a send time so
  the server can wake their browser later -- never anything about the
  case (no denial reason, category, plan type, or state).
- **Feature 3 (2026-08-16):** if someone submits a Community outcome
  report, `community_store.py` persists exactly what they chose to
  disclose (category, plan type, state, outcome, days to resolution,
  which Appeal Builder sections they used, and an optional ~500-char free
  text) -- this one is different in kind, not just degree: it's the
  product intentionally publishing self-disclosed case outcomes, gated
  behind published community guidelines (`community_guidelines.md`,
  enforced server-side, not just hidden in the UI) and, for the one
  free-text field, human moderation before anything appears
  (`admin_approve_free_text()`, reachable at `/admin/community` with the
  key in `admin_key.txt`/`ADMIN_KEY`).

Both modules enforce their own field allowlist behaviorally, not just by
convention -- see `test_recourse.py`'s push and community sections. If you
touch either store, keep its allowlist the actual boundary, not just a
comment.

**5. Keep all 68 tests passing.** Especially the subgroup checks — see
`PROJECT-LOG.md` for why. Overall AUC looked fine at 0.728 while one important
subgroup was 35 points wrong.

---

## Known gotchas

- **Don't work inside a OneDrive-synced folder.** Two large file writes failed
  silently there and produced corrupt artifacts that only errored at load time.
  Move the project somewhere local.
- **Memory:** the app needs roughly 500 MB–1 GB with the index loaded. Render's
  512 MB free tier will be killed.
- **Sentence embeddings (P3-3 item 1) are built, integrated, and the
  corpus is actually embedded -- done and verified 2026-08-22.** Still
  OPT-IN, not deployed by default: `pip install -r
  requirements-embeddings.txt` (onnxruntime + tokenizers, deliberately
  NOT in requirements.txt) then `python build_embeddings.py` (one-time,
  reads the already-self-hosted model under `index/embed_model/`, never a
  live network call) is what turns it on; without either, the app runs
  exactly as before, pure TF-IDF, no error. `index/embeddings.npz` is
  already built and committed (73.3 MB, all 103,586 rows, took 41 minutes
  real time on this machine -- CPU-bound ONNX inference on real ~700-char
  case text, far slower than a small synthetic benchmark suggested).
  Measured, not estimated: the live-serving addition is roughly 170 MB
  steady-state (onnxruntime+tokenizers import ~34 MB, model+tokenizer
  loaded ~65 MB, the embedding matrix at float16 ~73 MB) -- on top of the
  500 MB-1 GB above. That will not fit the free tier even before
  accounting for existing usage; deploying this live is a hosting-tier
  decision, not just a pip install. Real semantic check confirmed live:
  "The plan denied chemotherapy as not medically necessary" and "Coverage
  for cancer treatment was refused for lack of medical necessity" --
  almost no shared vocabulary -- score 0.74 similar; an unrelated sentence
  scores -0.04. A paraphrased query now retrieves real Cancer care
  precedents TF-IDF alone would likely have missed.
  A real, reproducible bug found building this: onnxruntime fails to
  import on Windows if numpy/pandas load first (a native-DLL clash,
  confirmed by testing both import orders) -- fixed by import order in
  `recourse_engine.py`, documented there so it isn't silently reintroduced.
- **GitHub:** `index/matrix.npz` is 46 MB, under the 100 MB hard limit but over
  the 50 MB warning. Either use Git LFS or regenerate at deploy time.
- **Insurer names are merged; checked 2026-08-22, one confirmed, one not.**
  Fidelis Care (11,601) is verified safe to publish -- "Fidelis Care" and
  "Fidelis Care New York" are the same single DBA entity (New York Quality
  Healthcare Corporation, d/b/a Fidelis Care). Healthfirst (11,288) is still
  unverified: Healthfirst, Inc. genuinely operates multiple separately
  NAIC-licensed subsidiaries, and no source confirms "Healthfirst New York"
  is one of their real legal names rather than an inconsistent DFS filing
  label. **Do not publish Healthfirst's number until this is actually
  resolved.** See ROADMAP.md's P3-3 item 2 for sources and what publishing
  just Fidelis Care's number would take.
- **The reviewer-organization "38.9% to 52.1%" spread was wrong, checked
  2026-08-22.** It came from splitting NY's `reviewer_org` field into 6
  raw labels, three of which ("Imedecs", "Kepro Dba Imedecs", "Acentra
  Health/Kepro") are one company across a real 2021 acquisition and 2023
  rebrand, not three separate reviewers. Merged correctly and case-mix
  adjusted (treatment x coverage type), the real spread is ~1.6 points
  among the 3 actual organizations (IPRO, MCMC, Kepro/Acentra Health),
  with a small but real residual (~1pt) surviving adjustment for two of
  them. Not worth a public feature -- see ROADMAP.md's P3-3 item 4 for the
  full analysis and sources.

---

## Suggested task order

1. **Run it and look at it.** Start the app, open localhost:8000, walk the full
   flow. Fix whatever is visually broken. Nobody has done this yet.
2. **Initialize git**, add `.gitignore` (already written), first commit.
3. **Test on a phone.** Most users will be on one, probably at a stressful
   moment.
4. **Deploy** so there's a live URL. Congressional App Challenge needs one.
5. **Accessibility pass** — labels, focus states, contrast, screen reader. The
   audience skews older and disabled. This is not optional for this product.
6. **Copy review with Kiaan.** He should write the user-facing text himself.
   The user is frightened and tone is the product.
7. Then, and only then, new features.

---

## Positioning note

An open decision, informed by a full competitor teardown (see
`competitor-teardown.md`). Three funded tools already generate appeal letters
and two are free. What none of them does: tell you whether to appeal at all,
compute your deadline, or give you a per-case probability.

And none of them serves home health or long-term care, which is where this
project's data is strongest (79–81% overturn) and where the person fighting is
usually an unpaid family caregiver.

The likely strategic direction is to narrow toward that caregiver wedge. Not
settled. Don't rewrite copy around it without asking Kiaan.

---

## Community moderation — internal operating policy (2026-08-17, Kiaan)

Not user-facing -- `community_guidelines.md` is what users see. This is
what governs how *we* run it. Section 230 protects US platforms from
liability for user content only when they moderate in good faith under
clear, published policies -- the public guidelines only protect Kiaan if
this process is actually followed, not just published.

**Before a single post goes live** (all confirmed done 2026-08-17 unless
marked otherwise):
- [x] Guidelines published at a permanent URL, linked from every posting screen
- [x] Report button on every post, working, tested
- [ ] **A place reports actually arrive that Kiaan checks daily** — this
      is a human process gap, not a code gap. `/admin/community` surfaces
      pending free text and auto-hidden (3+ flagged) reports, but nothing
      pushes a notification to Kiaan when something new arrives — there's
      no email/SMS hookup for this. He needs to actually check that page
      on a routine, or this whole moderation system does nothing.
- [x] Removal process working, tested (`admin_delete`, `admin_reject_free_text`)
- [x] Privacy copy updated across the app (Settings' Privacy section)
- [x] `test_recourse.py`'s privacy test updated to match the new reality, not deleted
- [x] Age gate: no posting under 13 (COPPA) — reading stays open to anyone

**Phased rollout** (matches what's actually built):
- **3a — structured reports only, no free text.** Shipped. Nothing to
  moderate because there's nothing to write.
- **3b — one free-text field, ~500 chars, held for review before
  publishing.** Shipped, gated behind `admin_approve_free_text()`.
- **3c — threaded replies.** Not built. Do not build before November —
  needs daily moderation capacity that doesn't exist during competition
  season.

**Review standard for 3b** (also shown directly on `/admin/community`,
not just here, so it's in front of Kiaan while he's actually moderating):
- Remove if it: identifies anyone, gives medical or legal advice, attacks
  a person, advertises, or reads as AI-generated.
- Keep if it: describes a real experience, names a specific document or
  argument that worked, or is honest about something that failed.
- When unsure, hold it and ask. There's no cost to a post going up a day late.

**Data minimization.** Store only: category, state, plan type, outcome,
timeline, evidence checkboxes, the optional free text, and enough
bookkeeping to run the feature (an id, a creation timestamp, flag tokens
for the report-abuse dedup). Never store: name, email, device
fingerprint, exact dates of the medical/denial events themselves (only a
duration like "45 days," never a calendar date), provider name, insurer
member ID. If a field can't be defended, it doesn't get collected —
enforced in `community_store.py`'s `add_report()` intake allowlist, not
just promised here; see `test_recourse.py`'s community section for the
behavioral check that tries to smuggle identifying fields through and
confirms they never reach storage.

**Updated 2026-08-23 (security pass):** flagging a report now also
records a salted one-way SHA-256 hash of the reporter's IP — real IP
addresses are still never stored anywhere, but a hash of one now is,
specifically to make the flag/auto-hide mechanism resistant to a script
fabricating fake tokens (the pre-existing dedup token is entirely
client-generated and was never actually verified — three fabricated
tokens could silently auto-hide any legitimate post). The hash can't be
reversed back to the real address by anyone, including Kiaan reading the
reports file directly — see `community_store.py`'s `_hash_ip()`. This is
a real, deliberate exception to the "never store IP address" line above
it, made and documented rather than quietly shipped; flagged to Kiaan for
his own read on whether the trade-off is right.

**Small-sample rule.** Never display a percentage from fewer than 20
reports — show the raw count instead. Already enforced:
`community_store.SMALL_SAMPLE_MIN = 20`.

**Honesty about the privacy change.** The app's core claim used to be
"nothing is stored," enforced by a test. Community breaks that claim for
anyone who chooses to post — the copy has to say so plainly, the same day
the feature ships, not eventually. Current framing (Settings' Privacy
section): "We don't store anything from the Check or Build tools. If you
post to the Community, we store what you post."
