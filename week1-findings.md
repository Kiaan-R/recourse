# Week 1 Findings: GO

I got into the data without needing the CSV. California's open data portal exposes a live SQL API over the dataset, so I queried it directly. Everything below is computed from the primary source, not quoted from an article. That matters: **these are now your numbers.**

Dataset: CA DMHC Independent Medical Review determinations. **42,749 records, 2001 through 2026.**

---

## Verdict: GO

The three things that had to be true are all true.

1. **The overturn rate moves enormously depending on the case.** Range across treatment categories is 24.6% to 69.5%, a 45 point spread. A personalized probability is meaningful, not decorative.
2. **The findings text is rich and structured.** Every record has a several-hundred-word reviewer explanation with a consistent format. Precedent retrieval will work.
3. **The volume is there.** 42,749 labeled decisions, and it's still being updated (last refresh June 1, 2026).

Proceed to week 2.

---

## Finding 1: Your headline statistic is much better than the one we were using

I was quoting "82% of prior auth denials are overturned" from secondary sources. Here is the real number from California's own adjudicated records:

| Year | Appeals decided | Overturn rate |
|---|---|---|
| 2001 | 28 | 25.0% |
| 2005 | 959 | 32.6% |
| 2010 | 1,453 | 45.5% |
| 2013 | 1,197 | 40.7% |
| 2015 | 2,079 | 51.5% |
| 2019 | 2,331 | 52.5% |
| 2020 | 2,197 | 62.1% |
| 2022 | 1,776 | 60.0% |
| 2023 | 2,246 | 64.2% |
| 2024 | 2,715 | 65.5% |
| **2025** | **2,730** | **72.3%** |
| 2026 (partial) | 546 | 69.6% |

**In 2025, 72.3% of California insurance denials that reached independent review were overturned.** The rate has nearly tripled since 2001 and has climbed almost every year since 2013.

Use this. It's stronger than anything in your current deck, it's from primary data, and when a judge asks "where did that number come from," the answer is "I computed it from 42,749 state records" rather than "I read it in an article."

**Methodological consequence, and this is important:** the drift is severe. A model trained on all 25 years would predict ~52% when today's reality is ~72%. **Train on recent years only, or include year explicitly.** This is exactly the kind of thing a sharp judge probes, and having caught it yourself is a good answer.

---

## Finding 2: The spread is huge, which is the whole product

Overall base rate across all years: **52.5%** (22,445 of 42,749 overturned).

By treatment category, categories with 100+ cases:

| Treatment category | Cases | Overturn rate |
|---|---|---|
| Autism Related Tx | 1,040 | **69.5%** |
| Pain Management | 1,827 | **67.7%** |
| Pharmacy | 11,948 | 60.3% |
| Mental Health | 4,835 | 59.0% |
| Dental/Orthodontic | 168 | 55.4% |
| Rehab, outpatient | 1,384 | 54.9% |
| Cardiovascular | 505 | 52.1% |
| Neurosurgery | 171 | 51.5% |
| Ear/Nose/Throat | 490 | 51.4% |
| Acute inpatient med | 341 | 49.0% |
| Diagnostic imaging | 5,994 | 48.5% |
| General surgery | 1,453 | 48.3% |
| Home health care | 153 | 47.1% |
| Reconstructive/plastic | 1,310 | 45.6% |
| DME | 2,679 | 44.6% |
| Emergency/urgent care | 620 | 44.5% |
| OB/GYN | 292 | 43.8% |
| Cancer care | 1,625 | 43.6% |
| Vision | 113 | 42.5% |
| Urology | 105 | 41.0% |
| Alternative treatment | 414 | 33.6% |
| Chiropractic | 158 | 31.6% |
| Orthopedic procedures | 1,676 | **29.4%** |
| Rehab, SNF inpatient | 521 | **24.6%** |

A parent appealing an autism therapy denial has roughly **2.8x** the odds of a patient appealing a skilled nursing rehab denial. That difference is invisible to everyone today. Making it visible is the product.

By review type:

| Type | Cases | Overturn rate |
|---|---|---|
| Medical Necessity | 31,504 | 55.1% |
| Experimental/Investigational | 10,476 | 45.3% |
| Urgent Care | 769 | 42.3% |

---

## Finding 3: The schema (and one thing that isn't in it)

Fields available: `ReferenceID`, `ReportYear`, `DiagnosisCategory`, `DiagnosisSubCategory`, `TreatmentCategory`, `TreatmentSubCategory`, `Determination`, `Type`, `AgeRange`, `PatientGender`, `IMRType` (Expedited/Standard), `DaysToReview`, `DaysToAdopt`, `Findings`.

**Correction to my earlier plan: there is no health plan or insurer name field.** I previously suggested modeling overturn rate by insurer. You can't, not with this dataset. Drop that from the pitch. New York's database does include health plan, which is another argument for adding it.

**Data cleaning needed in week 2:** there are duplicate and near-duplicate category labels ("Gen Surg Proc" vs "Gen Surg proc", "DME" vs "Durable Med Equip" vs "DME MACs", "Vision Services" vs "Vision Services/Ophthalmology"). Minor, but it has to be fixed before modeling.

---

## Finding 4: The findings text is excellent

Every record has a structured reviewer narrative in three parts: **Findings** (the clinical reasoning), **Final Result** (the decision), and **Credentials/Qualifications** (the reviewer's specialty and board certification).

A real example from an overturned case:

> "The patient has a history of growth hormone deficiency and idiopathic short stature, with persistently low growth velocity and failure to pass a growth stimulation test, confirming the diagnosis of GHD. The record shows that the patient has been receiving Omnitrope, and continued therapy is appropriate to support growth in this clinical setting."

And from an upheld case:

> "The patient's spinal cord injury and associated pressure wounds are chronic, and the record does not show an acute change in medical or functional status requiring the intensity of services provided in acute inpatient rehabilitation."

Notice what's happening. The upheld case turns on a specific missing element: **no documented acute change in status.** The overturned case cites specific objective evidence: **a failed stimulation test.** That contrast is the entire thesis of the product. Winning appeals supply particular kinds of evidence, and those patterns are extractable at scale.

This also unlocks something I didn't anticipate: the reviewer's specialty is in every record. You can tell a user which kind of specialist will read their case.

---

## What changes in the plan

1. **New headline stat:** 72.3% overturn rate in 2025, computed from 42,749 primary records.
2. **Handle temporal drift.** Weight or filter to recent years.
3. **Drop insurer-level analysis** from California. Add NY if you want it.
4. **Candidate v1 verticals**, based on volume and spread: **Pharmacy** (11,948 cases, biggest), **Mental Health** (4,835), or **Autism** (1,040 but the highest overturn rate and the most sympathetic story). Autism is the best pitch; Pharmacy is the best model.
5. **Add a "what evidence wins" feature.** Extract from findings text the specific documentation types that distinguish overturned from upheld cases within a category. This is more useful than a letter generator and nobody has it.

---

## On Reddit and the interviews

You asked me to do the online research. I can, and I will if you want, and I'll pull real patient language from public threads that will sharpen your product copy. That's genuine research.

But I want to be straight with you about the limit: **I can read public posts, I cannot conduct interviews.** I won't post, DM, or message anyone as you, and reading fifty Reddit threads is not the same thing as talking to five people. Diamond and Blue Ocean judges specifically ask whether you spoke to users, and "I analyzed online forum posts" scores very differently from "I spoke with a billing manager at a clinic who told me X."

The billing person and the advocacy org contact are the two that matter most, and they take about fifteen minutes each to set up. Those are yours.

Say the word and I'll do a Reddit and forum research pass now to pull real language and pain points.
