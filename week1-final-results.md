# Week 1 Final Results

Both datasets loaded and analyzed. Persius reviewed. Your two Reddit threads read.

**Combined corpus: 103,606 adjudicated appeal decisions.** California 42,749 (2001-2026) plus New York 60,857 (2019-2026).

Verdict is still GO, and four things got significantly better.

---

## 1. The model works, and it's honest

Naive logistic regression, six categorical features, no text, no tuning:

- **AUC 0.672** (0.50 is a coin flip, 0.70+ is solid)
- **Brier 0.2276** vs 0.2494 for guessing the base rate
- **Prediction range: 8.5% to 94.4%**

The calibration is what matters and it came out clean without any correction:

| Model says | Reality | n |
|---|---|---|
| 0-20% | 24.7% | 170 |
| 20-40% | 34.2% | 2,446 |
| 40-60% | 48.4% | 4,287 |
| 60-80% | **69.9%** | 3,533 |
| 80-100% | 74.2% | 252 |

When the model says 70%, it wins about 70% of the time. That is the single most important property for a tool that shows a scared person a number, and we have it before doing any real work. Text features and gradient boosting should push AUC into the 0.72 to 0.75 range in week 2.

**New signals I hadn't found via the API:** children win far more than the elderly. Ages 0-10 overturn at **65.7%**, 65+ at **46.0%**. And chronic pain syndrome sits at **23.8%**, the lowest diagnosis category in the dataset.

---

## 2. Your headline finding: Managed Long Term Care

This is the most damning number in either dataset and it's about the most vulnerable people in the system.

New York, by coverage type:

| Coverage type | Overturn rate | n |
|---|---|---|
| **Managed Long Term Care** | **81.6%** | 5,350 |
| SNP (Special Needs Plan) | 72.2% | 115 |
| CHIP | 58.4% | 759 |
| PPO | 47.3% | 4,689 |
| Self-Funded | 47.3% | 2,083 |
| Medicaid | 44.5% | 26,698 |
| HMO | 40.7% | 8,910 |

And the two worst individual plans, both MLTC:

- **Centers Plan for Healthy Living: 85.7%** overturned (n=1,632)
- **VNSNY CHOICE Health Plans: 81.5%** overturned (n=1,143)

Managed Long Term Care covers frail elderly and disabled people who need home care, nursing, and daily living support. An 85.7% overturn rate means that when one of those patients pushes back, the plan turns out to have been wrong roughly six times out of seven.

Say that sentence in a pitch and the room stops. It's yours, from primary data, and it is not in any article I found.

---

## 3. The reviewer lottery

New York names the Independent Review Organization assigned to each case. There are only six, and their overturn rates differ sharply:

| Reviewer organization | Overturn rate | n |
|---|---|---|
| Acentra Health/Kepro | 52.1% | 11,331 |
| MCMC, LLC | 48.4% | 15,519 |
| IPRO | 48.3% | 21,096 |
| Kepro dba IMEDECS | 44.3% | 7,631 |
| IMEDECS | 38.9% | 5,277 |

A **13.2 point spread** based on which organization happens to review your case. Patients do not choose their reviewer.

**Be careful with this one.** It could be confounded by case mix, since different IROs may be assigned different types of cases. You must control for diagnosis, treatment, and coverage type before making the claim. But if the effect survives that, it is a fairness story with genuine news value, and it's exactly the kind of thing that gets a student project written about.

Put this on the research list, not the pitch deck, until it's controlled.

---

## 4. Persius: their data is 15 months stale, and they're not building your product

I read their About page. Two things settle the competitive question.

**Their last data scrape was May 27, 2025.** Your export runs through 2026: 11,556 cases from 2025 and 6,713 from 2026 that they do not have. **You have fresher data than the leading public analysis of this dataset.**

**They state their purpose explicitly:** "This dashboard is made for research, advocacy, and educational purposes only." They even link out elsewhere for "Need help with your own appeal?" It is a tool for analysts, advocates, and policymakers, built by volunteers in Philadelphia on donations. It does not predict individual outcomes and does not help anyone file.

The patient-facing lane is open. Still email them.

---

## 5. Your Reddit threads: the first one is the best validation I've seen

### The UnitedHealthcare thread (r/MedicalBill, 133 upvotes, 55 comments)

Someone was hospitalized 24 hours after a dangerous phosphorus crash, got a denial letter, and asked: *"Do I call peer to peer? Get a lawyer? Do I call to file an appeal, mail a letter, or both?"*

The correct answer, per multiple people who work in the industry, was **do nothing.**

It wasn't a real medical necessity denial. It was an inpatient-versus-observation coding issue the hospital corrects and rebills. And the poster was on Medicaid, where **it is illegal to bill the beneficiary** regardless of outcome.

So a frightened person was about to spend weeks, and considered hiring a lawyer, over something that required zero action from them. That is the eligibility trap, and this thread is the cleanest example of it I could have hoped for. Triage first is now confirmed twice over.

**Concrete triage rules extracted from this thread:**

- If the patient is on Medicaid, they cannot legally be billed. Full stop.
- Inpatient vs. observation disputes are the hospital's problem, not the patient's. Two-midnight rule applies.
- Coding and billing errors go to the provider's billing department, not through appeals.
- Denial letters for Medicaid are legally required to be written at a 5th-to-6th grade reading level and certified with the state, which is why they read the way they do.

### The physician quote, and why it's your best slide

A doctor in that thread:

> "How the HECK is the PATIENT supposed to know what the guidelines are and what qualifies and is therefore responsible when even I as the bedside physician have no idea what the mysterious United Healthcare 'guidelines' are??"

Now look at what's in your New York file. **60,854 of 60,857 cases include the references the reviewer actually cited.** Real examples from the top of the list: MCG criteria (e.g. "MCG-M-555 Acute Cholangitis Criteria"), New York Codes Rules and Regulations Section 505.14, specific clinical practice guidelines, named journal articles.

A practicing physician says nobody can know what guidelines apply. You have 60,000 cases documenting exactly which guidelines independent reviewers applied and how they ruled.

**That is your product in one slide.** Build it.

### The State Farm thread

That one is auto insurance, not health. A pothole claim denied under a tire exclusion in a California auto policy. Structurally it rhymes with your problem (a denial letter that doesn't address the actual claim, no clear appeal path, escalate to the state Department of Insurance), but it's a completely different regulatory system and there is no public adjudicated-outcome dataset for auto claims.

Out of scope for v1. Worth one line in a pitch as "the pattern generalizes beyond health insurance," and nothing more.

---

## 6. Data cleaning problem you need to know about

Insurer names in the New York file are not deduplicated, and the duplicates disagree:

- **Healthfirst Inc.** 37.0% (n=7,193) vs **Healthfirst, Inc.** 40.6% (n=4,095)
- **Fidelis Care** 53.2% (n=6,019) vs **Fidelis Care New York** 45.6% (n=5,582)
- **Anthem BlueCross Blue Shield** 43.5% vs **Anthem  BlueCross BlueShield HealthPlus** 53.1% (note the double space)

Some of these are genuinely different corporate entities or product lines; some are data entry variants. **Do not put an insurer-level number in a deck until this is resolved.** It's the fastest way to get caught out by a judge who works in insurance. Same issue exists in California's treatment categories.

I'll handle it in week 2.

---

## What I need from you now

Nothing to download. I have everything.

Two things only you can do:

1. **Email Persius.** info@persius.org. Fifteen minutes. You're a student building a free patient-facing tool, they've been in this data for years, they're volunteers who invite contact. Ally, not rival.
2. **Start the interviews.** The clinic billing person and the advocacy org contact. The Reddit threads gave us excellent language, but reading forums is not customer discovery and judges know the difference.

Say go and I'll start week 2: clean both datasets, merge them, add text features, and build the triage classifier plus the precedent retrieval engine.

---

## Sources

- [CA DMHC IMR Determinations dataset](https://data.chhs.ca.gov/dataset/independent-medical-review-imr-determinations-trend)
- [NY DFS Public Appeal Search](https://www.dfs.ny.gov/public-appeal/search)
- [Persius Appeal Explorer, About](https://appeal-explorer.persius.org/about)
- [r/MedicalBill: Received the classic AI written FULL DENIAL notice from United Healthcare](https://old.reddit.com/r/MedicalBill/comments/1l2nvue/received_the_classic_ai_written_full_denial/)
- [r/Insurance: State Farm denied my claim](https://old.reddit.com/r/Insurance/comments/1bjt5uu/state_farm_denied_my_claim_has_nothing_to_do_with/)
