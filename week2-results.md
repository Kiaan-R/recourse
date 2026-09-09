# Week 2 Results: The Engine Works

Both datasets cleaned and merged into 103,606 cases. Model trained. Retrieval engine built. And the "what actually wins" extraction produced something better than I expected.

---

## The thing you should read first

I ran an analysis that compares the language in appeals that **won** against appeals that **lost**, separately within each treatment category. I expected category-specific quirks. I got those. But the same pattern also showed up independently in **all six categories**:

The losing side is dominated by: **"does not"**, **"did not"**, **"lack"**, **"documentation"**, **"fails to demonstrate"**, **"clearly demonstrated"**.

Not "the treatment was inappropriate." Not "the patient didn't need it." The reviewers are saying *the record does not document it.*

**Appeals lose on documentation gaps, not on clinical merit.** That emerged six separate times from six separate corpora without me looking for it. It is the thesis of your entire product, and now you have evidence for it rather than an assertion.

---

## What wins, by category

These are real, specific, and nobody has published them.

### Inpatient hospital admission (23,295 cases, 31% overturned)

| Wins | Loses |
|---|---|
| detoxification, withdrawal | **hemodynamically stable** |
| close monitoring | normal |
| high risk | lower level of care |
| required, continued | observation |

Inpatient stays are upheld as denials when the chart says the patient was stable. They're overturned when the record documents active withdrawal or a need for close monitoring.

Look back at the r/MedicalBill thread you sent me. The denial letter said, in effect, *your stay was short, your health was stable.* That is not a coincidence. It's the single most predictive phrase in the largest category in the dataset.

### Pharmacy, California (11,946 cases, 60% overturned)

| Wins | Loses |
|---|---|
| weight, obesity, weight loss | **pain** |
| **Wegovy, Zepbound** | **opioid** |
| hepatitis | lack, fails |

GLP-1 weight-loss drugs are among the most reliably overturned denials in the entire corpus. Opioid and pain-medication denials are among the least. That contrast is a story on its own.

### Pharmacy, New York (11,391 cases, 52% overturned)

| Wins | Loses |
|---|---|
| **Stelara**, Crohn's disease | **formulary** |
| 90 mg, dose, response | preferred |
| weeks (documented duration) | contraindication |

Formulary-exception denials lose. Specific biologics with a documented dose and a documented response over a stated number of weeks win. The pattern is: **specificity wins.**

### Home health care (7,883 cases, 79% overturned)

| Wins | Loses |
|---|---|
| **unscheduled, unpredictable care needs** | "the plan acted reasonably" |
| informal caregiver | "clearly demonstrated" |
| assistance with tasks | |

**79% overturned.** This sits alongside your Managed Long Term Care finding of 81.6%. Two independent categories serving frail elderly and disabled people, both overturned around four times out of five.

And the winning language is unusually actionable: families win when the record documents that care needs are *unscheduled and unpredictable* and that an *informal caregiver* is covering gaps. That is a concrete instruction you could give a family tomorrow.

### Diagnostic imaging (5,992 cases, 48% overturned)

| Wins | Loses |
|---|---|
| **breast tomosynthesis** (3D mammography) | **DecisionDx-Melanoma** |
| dense breast tissue | advanced lipoprotein testing |
| digital, detection | coronary |

Almost surgically specific. 3D mammography for dense breast tissue wins. Genomic melanoma testing and advanced lipid panels lose.

### Dental and orthodontic (5,855 cases, 54% overturned)

| Wins | Loses |
|---|---|
| **handicapping index** (the HLD scoring tool) | gingival, soft tissue |
| untreated, needed | recession |
| orthodontic benefits | "auto qualifiers" |

Citing the standard Medicaid orthodontic scoring index is associated with winning.

---

## The model

Trained on 2019+ only (77,531 cases) because of the base-rate drift I found in week 1.

| Model | AUC | Brier |
|---|---|---|
| Guess the base rate | 0.500 | 0.2499 |
| Logistic regression | 0.713 | 0.2156 |
| **Gradient boosting, calibrated** | **0.732** | **0.2088** |

Calibration across eight bins:

| Model says | Reality | n |
|---|---|---|
| 0-20% | 13.8% | 970 |
| 20-30% | 26.1% | 2,624 |
| 30-40% | 34.0% | 2,413 |
| 40-50% | 45.1% | 2,792 |
| 50-60% | 54.1% | 4,478 |
| 60-70% | 65.2% | 2,471 |
| 70-80% | 74.0% | 1,387 |
| 80-100% | 86.2% | 2,248 |

Every bin lands within a few points of truth. **Probability range: 2.8% to 98.4%.** When this tool tells someone they have a 74% chance, that number means what it says. That's the property that makes it ethical to show to a frightened person.

---

## Leakage: the thing that would have sunk you

The reviewer write-ups are tempting to use as model features. They're also poison, because they were written after the decision and literally contain the answer. New York's end with sentences like *"The health plan's determination is upheld."*

Had I fed that in, you'd have seen 99% accuracy, felt great, and been destroyed in the first Q&A of your first competition, because a real user arrives **before** any reviewer has written anything.

What I did:

- **Prediction uses only pre-decision facts:** diagnosis, treatment, denial reason, plan type, insurer, age, sex, year. Nothing else.
- **Reviewer text is used only for retrieval and language analysis**, and I scrub it at the sentence level first. Verdict language went from **69.8% of texts to 0.00%**.
- I also **excluded the reviewer organization** from the model. It's assigned after filing, and I don't want the product implying a patient can shop for a reviewer.

Learn this section. "How did you handle leakage" is the question a technical judge asks, and having a real answer separates you from every other entrant.

---

## Retrieval works

TF-IDF index over 103,586 scrubbed write-ups.

**Validity check:** for a random case, do its nearest neighbours share its outcome? Agreement was **76.0%** against a 50.3% chance baseline. The text genuinely encodes what wins.

**Live demo, using the actual r/Autism_Parenting case we read.** I fed in the parent's situation: 4-year-old, level 3 autism, 40 hours a week of ABA, denied on the grounds of "no problem behaviors."

It returned five real adjudicated precedents, **four won and one lost**, all genuinely ABA cases:

- NY 2021, additional ABA hours, **won**
- CA 2015, 15 hrs/week ABA plus OT and speech, **won**
- CA 2011, 30 hrs/week ABA for a 7-year-old, **won**
- CA 2018, **40 hrs/week ABA plus case management, won**
- CA 2018, **40 hrs/week ABA, lost**

Those last two are the product in miniature. Two nearly identical requests, opposite outcomes, and the reviewer's full reasoning available for both. That parent could read exactly what separated them.

---

## Known problems

1. **Category labels aren't harmonized across states.** California says "Pharmacy," New York says "[Pharmacy/ Prescription Drugs]." They're currently modeled as different categories. Needs a crosswalk.
2. **"does" and "did" are polluting the results** as stopword artifacts of "the record does not show." Meaningful, but needs better tokenization to read cleanly.
3. **Insurer names are cleaned but not verified.** I merged Fidelis Care (11,601) and Healthfirst (11,288). Some of those may be genuinely separate corporate entities. Don't put an insurer number in a deck until we confirm.
4. **TF-IDF is a floor, not a ceiling.** Sentence embeddings would retrieve better. Worth doing in week 3 if time allows.

---

## On the YC Fall 2026 list

I read it. One entry is a direct hit, and I don't think it's a stretch.

**"AI for the Aging Population"** by Max Kolysh. His pitch: by 2030 one in five Americans will be over 65, millions of caregiving jobs will go unfilled, **53 million family members already do this work unpaid**, and he explicitly asks for "software that helps family caregivers coordinate care, appointments, and emergencies."

Now look at your two strongest findings. Managed Long Term Care: **81.6% overturned**. Home health care: **79% overturned**. Both serve frail elderly and disabled people. Both are overturned about four times out of five when someone pushes back. The people being denied are exactly the population YC just said is the most underserved market in the world, and the person fighting the denial is usually the unpaid family caregiver.

Two other entries are adjacent but weaker fits: **AI-Native Compliance Infrastructure** (state-by-state regulatory patchwork, which is literally your appeal-pathway problem) and **AI-Powered Consumer Products for 1 Billion People**.

**What to actually do with this:** nothing operationally, yet. You're not applying to YC. But it's worth three things:

1. It's independent confirmation that the space is considered investable by people who are good at judging that. Useful in a Diamond or Blue Ocean pitch.
2. It suggests a positioning choice. Right now we're framing this as "insurance denials." Framing it as **"the tool family caregivers use when the plan says no"** is narrower, more human, more fundable, and sits on top of your two best numbers.
3. It's a real long-term direction if you keep going after the competition season.

I'd hold the caregiver framing as an option and decide in week 4 once you've talked to actual users.

---

## Where we are

Week 2's engine is done and ahead of schedule. Working: cleaned merged corpus, calibrated prediction model, precedent retrieval, and the evidence-pattern extraction.

Not built yet: the eligibility triage classifier (which the research said should be the first screen), the denial-letter parser, and the app.

**Next up, week 3:** triage first, then the app around it.

Your two jobs are unchanged and still only yours: email Persius, and start the interviews.
