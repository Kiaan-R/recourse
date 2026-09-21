# Recourse

**Most denied health insurance claims are overturned on appeal. Almost nobody appeals.**

Recourse takes a person through four questions and tells them: whether their
denial is actually appealable, how many days they have left, what their real
odds are, what evidence has historically won cases like theirs, and hands them
a draft appeal letter. When the answer is that an appeal won't help, it points
them to real help instead: drug-company assistance programs, hospital charity
care, low-cost health centers, and, for Medicaid patients being billed, who to
call.

Built on **103,606 independent medical review decisions** published by the
California Department of Managed Health Care and the New York Department of
Financial Services, 2001 through 2026.

---

## Why this exists

| | |
|---|---|
| Insurance denials overturned on external review, 2025 (California) | **72.3%** |
| Long-term care plan denials overturned (New York) | **81.6%** |
| Home health denials overturned (New York, 2019+) | **79%** |
| Patients who ever appeal | **under 11%** |

The system works because people give up. Roughly four out of five denials that
get challenged turn out to be wrong, and nine out of ten people never find out.

The other finding, which shaped the whole product: across all six treatment
categories analyzed independently, appeals lost on the same thing. Not clinical
merit. Reviewers who upheld denials overwhelmingly wrote that the record *"does
not show"* or *"fails to demonstrate"* something. **Appeals lose on
documentation gaps.**

---

## What makes it different

Three tools already generate AI appeal letters. Recourse does three things
none of them do.

**1. Eligibility triage, before anything else.** Most people who think they
have an appealable denial do not. A Medicaid patient panicking over an
inpatient-versus-observation notice legally cannot be billed at all. A billing
code error goes to the provider, not through appeals. A flat benefit exclusion
cannot be won on medical necessity. Sending those people down the appeals path
costs them months and the deadline they actually needed.

**2. A calibrated probability, grounded in adjudicated outcomes.** Not a
guess and not a vibe. When the model says 70%, roughly 70% of those cases were
overturned.

**3. A next step for every outcome, not just the appealable ones.** About half
of triage results are not appeals, and each used to end there. Now a drug
exclusion leads to patient assistance programs, a hospital or procedure
exclusion to charity care and community health centers, and a Medicaid patient
being billed to the agencies that can stop it. It only shows what's relevant to
the situation, and it says plainly when something is a maybe, not a promise.

---

## Architecture

```
recourse_triage.py     Eligibility + deadline rules. No ML: eligibility is
                       determined by law, not by statistical patterns, so the
                       logic is explicit, explainable and auditable. 20 tests,
                       each encoding a real documented case.

recourse_engine.py     Odds, precedent retrieval, evidence checklists, and the
                       appeal letter generator.

recourse_app.py        FastAPI server + the entire frontend in one file.
                       No build step, no node_modules.

state_data.py          Per-jurisdiction deadline rules and regulator contacts
                       for all 56 states/territories.

recourse_resources.py  "What you can do instead": which help each non-appeal
                       outcome gets, and every link behind it. Each one was
                       loaded and read before it went in, with the date and
                       what was confirmed recorded next to it, and the ones
                       checked and rejected are listed too.

community_store.py     Community outcome reports: structured intake, the
                       moderated free-text field, flag/auto-hide abuse
                       resistance, admin moderation.

push_store.py          Web Push delivery -- deadline reminders and admin
                       moderation alerts, via VAPID.

rate_limit.py          A minimal in-memory rate limiter (no accounts, one
                       process -- see the file's own docstring for why not
                       a library) guarding the compute-heavy and
                       Community-write endpoints.

build_embeddings.py    Optional: builds the sentence-embedding retrieval
                       upgrade -- see "Running it" below.

test_recourse.py       1,000+ tests, including a frontend-contract group
                       that asserts every field the JavaScript reads exists.
```

Data pipeline, in order:

```
week1_analysis.py         profile the raw California data
week2_build.py            merge both states, first model
week2_retrieval.py        scrub verdict language, build retrieval
harmonize_and_retrain.py  align the two states' vocabularies
retrain_categorical.py    the real model (see "bugs worth knowing" below)
build_index.py            portable 3-file search index
build_support.py          how much evidence backs each estimate
recourse_evidence.py      per-category evidence checklists
```

---

## Running it

```bash
pip install -r requirements.txt
python recourse_app.py
# http://localhost:8000
```

Use `python`, not `python3` -- on Windows specifically, `python3` can
silently resolve to a non-functional Store app alias that does nothing
and exits with no output (a real gotcha hit developing this project on
Windows, not a hypothetical one; the install-test verification below used
`python` for exactly this reason). `python3` is fine on Mac/Linux.

Tests:

```bash
python test_recourse.py     # 1,000+ tests
python recourse_triage.py   # 20 triage tests on their own
```

**Verified 2026-08-23**: a genuinely fresh clone (isolated virtualenv, no
packages pre-installed), following exactly these steps, actually starts
and serves real results -- not assumed, tested. Everything above is
required. Two things are optional:

- **Sentence-embedding retrieval** (a real quality upgrade over plain
  TF-IDF -- see `ROADMAP.md`'s P3-3). `pip install -r
  requirements-embeddings.txt` (kept separate from `requirements.txt` on
  purpose -- it costs real memory, see below) then `python
  build_embeddings.py` once. Without either, the app runs identically,
  just on TF-IDF alone -- confirmed live, not assumed: this exact set of
  steps run with `requirements-embeddings.txt` skipped served correct
  results with no error.
- **Admin push alerts and deadline reminders** need real VAPID keys and
  (for admin alerts) an admin key. All three generate themselves on first
  run if not already set via environment variables -- see `push_store.py`
  and `community_store.py`'s own `admin_key()`/`vapid()` for exactly how
  and where they're persisted locally.

---

## Deployment note (read before you try)

**Sizes, measured directly, not estimated:**

| | Size |
|---|---|
| `index/` (matrix.npz + meta.parquet + vocabulary.json) | ~67 MB |
| `unified_harmonised.parquet` | ~220 MB |
| `index/embeddings.npz` + `index/embed_model/` (optional) | ~93 MB |

`unified_harmonised.parquet` is no longer just a build-pipeline input --
`recourse_engine.py` now reads it directly at startup (for the Explore
tab's verified-insurer stat), so it's a real runtime dependency, not
something a deploy can skip. At ~220 MB it's **over GitHub's 100 MB hard
limit on its own** -- Git LFS isn't optional for this file the way it is
for `index/matrix.npz` (46 MB, under the limit but over the 50 MB warning
threshold).

Two options:

1. **Git LFS** — `git lfs track "index/*.npz" "index/*.parquet" "*.parquet"`. Simplest.
2. **Build at deploy time** — ship `unified_harmonised.parquet` (still
   needed either way, see above) and run `python build_index.py` as a
   build step for the rest. Slower start, smaller repo for the `index/`
   files specifically.

The app needs roughly 1 GB of RAM with the index loaded (more, ~1.2 GB,
with the optional embeddings enabled -- see `requirements-embeddings.txt`'s
own comment for the measured breakdown). Free tiers on Render
and Fly handle this; some smaller free tiers will not.

---

## Model

| | |
|---|---|
| Training data | 77,531 decisions, 2019 onward |
| AUC | 0.735 |
| Brier | 0.208 (vs 0.250 for guessing the base rate) |
| Output range | 3.0% to 97.9% |
| Retrieval | 83.6% neighbour agreement vs 50.3% chance |

Calibration, held-out:

| Model says | Reality | n |
|---|---|---|
| 0–20% | 13.3% | 1,009 |
| 20–30% | 25.6% | 2,469 |
| 30–40% | 34.7% | 2,807 |
| 40–50% | 45.1% | 2,818 |
| 50–60% | 55.4% | 4,254 |
| 60–70% | 63.9% | 2,257 |
| 70–80% | 76.6% | 1,636 |
| 80–100% | 85.9% | 2,133 |

**Trained only on data from 2019 onward.** The overturn rate drifted from about
33% in 2005 to 72% in 2025. A model fit on all 25 years predicts a world that
no longer exists.

**Where the estimate is thin, the app says so.** 156 of 233 subgroup cells have
fewer than 150 cases behind them and are labelled "limited evidence" rather
than presented as a confident number.

---

## Three bugs worth knowing about

Documented because each one is a lesson, and because none of them made a metric
go red.

**1. Two numbers from two different time windows.** The model trains on 2019+,
but the category base rate shown beside it was computed over all years. An
autism case read "53%, below the typical 69%." Both numbers were correct and
the sentence was false; the real 2019+ figure is 54.9%.

**2. The two states didn't speak the same language.** California writes ages as
"0 to 10", New York as "0-9". California says "Pharmacy", New York says
"[Pharmacy/ Prescription Drugs]". The model learned identical effects twice
from half the data each. Harmonized: 160 treatment labels to 18, 17 age buckets
to 8.

**3. Categorical features encoded as numbers.** `OrdinalEncoder` turns
categories into arbitrary integers and the gradient booster then treats them as
points on a line. For a New York long-term-care home health denial, where the
truth is **80.5% overturned across 4,906 cases**, the app said **46%**.

Overall AUC was 0.728 the whole time. That is what made it dangerous: the
aggregate looked healthy while an important subgroup was 35 points wrong, in
the direction that talks someone out of a case they would win. Fixed with
native categorical splits; AUC also improved, to 0.735.

*Aggregate metrics hide subgroup failures. Test the specific cases you care
about.*

---

## Design decisions

**The appeal letter is a template, not a language model.** An LLM writing a
medical-legal document for a sick person can invent a citation or a clinical
claim, which that person then sends to their insurer under their own name.
A template can only say what we put in it, and every number in the output
traces to a query over 103,606 real decisions. Less impressive-sounding, far
more defensible.

**Eligibility is rules, not ML.** It's determined by law and plan documents.
A rule engine is explainable to the user, auditable by an advocate, and correct
at the edges where a model would guess.

**Checking a denial or building an appeal stores nothing.** No database, no
logging of what you type or upload. There's a test asserting that path has
no persistence. Two features are deliberate, disclosed exceptions, each
crossing that line only after Kiaan explicitly chose to: opt-in deadline
push reminders (a subscription address and a send time, nothing about the
case itself), and Community outcome reports (self-disclosed and opt-in,
never your name). Both documented in full, including exactly what's
stored and why, in `HANDOFF.md`.

**Anonymous usage counts** (which screens get reached, funnel steps, nothing
typed, no health data) go to [TelemetryDeck](https://telemetrydeck.com) only
when `TELEMETRYDECK_APP_ID` is set, and are off entirely otherwise. Cookieless,
no IP addresses stored, a random on-device ID sent only as a hash, an off
switch in Settings, Do Not Track honored. A test pins exactly which signal
names and fields can ever be sent. Details in `ROADMAP.md` (P3-11).

---

## Data sources and license

- [California DMHC Independent Medical Review Determinations](https://data.chhs.ca.gov/dataset/independent-medical-review-imr-determinations-trend)
- [New York DFS External Appeal Database](https://www.dfs.ny.gov/public-appeal/search)

The California data carries an Office of the Patient Advocate term: free for
noncommercial use, commercial use requires approval. **Recourse is free and
noncommercial.**

## Disclaimer

Recourse provides information and drafting assistance. It is not legal or
medical advice and cannot guarantee an outcome. Deadlines shown are estimates
based on state and federal rules; the date on your denial letter is
authoritative.
