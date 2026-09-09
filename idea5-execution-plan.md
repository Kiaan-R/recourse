# Idea 5: Execution Plan

**Working name:** Precedent (placeholder, we'll fix it)

**What it is:** An app that tells you the real probability your insurance denial gets overturned, and drafts your appeal using the arguments that actually won in similar adjudicated cases.

Today is August 7, 2026. Target: working product and first real users by roughly September 10.

---

## Part 1: Is this viable? (I checked, not guessed)

### The dataset is real and I confirmed it

I pulled the California Health and Human Services Open Data Portal page directly. The dataset is live:

- **Independent Medical Review (IMR) Determinations, Trend**, Department of Managed Health Care
- Coverage: **January 1, 2001 to current**
- **Last updated June 1, 2026**, so it's actively maintained
- Single CSV, one-click download, plus a published **data dictionary PDF**
- Direct link: [data.chhs.ca.gov IMR dataset](https://data.chhs.ca.gov/dataset/independent-medical-review-imr-determinations-trend)

I could not download the CSV inside my sandbox (the network proxy blocked it), so **your first task is to download it and drop it in this folder.** Takes ten seconds. Then I can actually look at it.

### One licensing thing you need to know now

The portal carries an Office of the Patient Advocate term: *"Anyone desiring to use or reproduce the data without modification for a noncommercial purpose may do so without obtaining approval. All commercial uses must be approved and may be subject to a license."*

This is not a blocker, but it shapes your structure. **Run this as a nonprofit or free public tool.** That is the frictionless path, it matches what the data is for, and it's a *better* competition story anyway (Diamond has a Social Innovation track, Blue Ocean has social impact prizes, Prudential Emerging Visionaries is explicitly about societal challenges). If you later want a paid B2B tier for clinics, you write to OPA. Don't let that tail wag the dog now.

### The problem is real and the numbers do the persuading

- 82% of prior authorization denials are overturned on appeal
- Fewer than 11% of patients ever appeal
- Medicare Advantage plans issued ~53 million prior auth determinations in 2024; 7.7% denied; 11.5% of those appealed; 80%+ of appeals won
- 21% of commercial inpatient claims are initially denied, but only 3% stay denied
- In New York, the overturn rate on appeal rose from 38% in 2019 to ~53% in 2025

The system works because people quit. Four out of five denials are wrong and nine out of ten people never find out. You can say that in one breath and every judge in the room understands the problem instantly. That matters more than you think.

### The technical work is genuinely doable in a month

Nothing here is research-grade hard:

1. Tabular classifier on structured fields (diagnosis category, treatment type, denial reason, plan, year) predicting overturn. This is a weekend.
2. Semantic search over the reviewer findings text so a new case retrieves similar adjudicated ones. Embeddings plus a vector index. Also a weekend.
3. An LLM that drafts an appeal **conditioned on retrieved precedent** rather than inventing arguments. This is the differentiator and it's straightforward engineering.
4. A web app front end. I write this.

The hardest real problem is **parsing denial letters**, which arrive as photos and PDFs in a hundred different formats. Budget more time for that than you think.

### The honest risks

**Counterforce Health exists.** Nonprofit, founded early 2025 in Durham NC, free, AI appeal letters, NBC News coverage. Claimable is also in the space. You need a crisp answer and you have one: **they generate letters, you predict outcomes.** Nobody gives a calibrated probability grounded in 25 years of adjudicated decisions, because nobody has modeled the outcome data. Lead with the probability, not the letter.

Judges will read an existing competitor as market validation, not as a reason to score you down, as long as you name it first and explain your delta. Never let a judge discover a competitor you didn't mention.

**California may not generalize.** Add New York's public external appeal database as a second source in week 2 or 3 if time allows. Reviewers will ask.

**Do not claim to give legal or medical advice.** Appeals are administrative, not legal proceedings, and patients have the statutory right to self-file, which is why Counterforce operates freely. But your copy should say "information and drafting assistance," never "legal advice." One sentence of care here prevents a real problem.

**You don't code.** I'll build it, but understand this clearly: **at Diamond, Conrad, and Blue Ocean you will face live Q&A, and a judge who asks "how is your model calibrated" will expose you in ten seconds if you can't answer.** As I build, I will explain each piece in plain language, and you need to be able to re-explain it without notes. This is non-negotiable and it's the single biggest way this plan fails.

---

## Part 2: Why it's worth your time

**It works even if you lose every competition.** This is the main argument. A tool that helps a real person overturn a real denial has value on the day it ships. Compare that to a science fair board, which has value only on judging day. You said you want work that compounds and organizations that outlast you. This is a nonprofit you could run for years and hand off.

**The dataset edge is a structural advantage nobody else in these competitions has.** Every other entrant will have an idea and a deck. You'll have a model trained on 25 years of adjudicated decisions that nobody has touched. That gap is not closeable by a competitor in a weekend.

**The bar is lower than you think.** Recent Blue Ocean healthcare winners: Med Alert (a task delegation app for nursing facility staff) and AVY (autism awareness). Recent Diamond winners: KEEPsulin (an insulin cooling wrap), Dristhi (AI mobility aid for the blind), NurtureGlow (postnatal depression device). These are decent concept-stage ideas with good pitches. **Almost none of them had real users.** A working product with documented outcomes is not incrementally better than that field, it's a different category.

**Press and institutional attention are unusually available here.** Insurance denials are a white-hot topic. Local news covers this. And note the specific opening: Congressional App Challenge winners meet their representative, and **denied claims are one of the highest-volume constituent services problems every congressional office handles.** You would be walking into that meeting with a tool that solves their staff's problem. That is a real relationship, not a photo op.

**Honest counterargument you should weigh.** This builds a product-and-organization profile, not a research profile. You told me you want to publish meaningful research. This project has a paper in it (the first outcome model on the IMR corpus), but only if you deliberately write it, and that's extra work on top of everything below. If a research profile is the higher priority, say so and we'll structure week 2 differently.

---

## Part 3: Competition landscape and deadlines

You have far more runway than you thought. The first business deadline is five months out.

| Competition | Deadline | Fit | Notes |
|---|---|---|---|
| **Samsung Solve for Tomorrow** | ~Oct/Nov 2026 | Medium-strong | Needs a *local* community hook. Frame it around your town or a local clinic. |
| **Congressional App Challenge** | ~early Nov 2026 | **Very strong** | District-level competition, low bar, and this is literally your rep's constituent problem. |
| **Prudential Emerging Visionaries** | **Nov 4, 2026** | **Very strong** | Explicitly for youth-led projects addressing financial or societal challenges. Financial harm from denials is exactly the brief. Was not on your original list. |
| **NFTE World Series of Innovation** | Round 1 opens Sept, closes ~Dec 15 | Strong | Tied to UN Sustainable Development Goals. SDG 3 (health) and SDG 10 (inequality) both fit. Low effort to enter. Was not on your list. |
| **Diamond Challenge** | **Jan 14, 2027** | **Very strong** | Enter the **Social Innovation** track: judged on feasibility, sustainability, social impact, and "wow factor," equally weighted. 5-minute pitch, max 15 slides. $100k prize pool. |
| **Blue Ocean** | **Feb 21, 2027** | **Very strong** | 5-minute pitch video. Has a dedicated **Best Health Care Pitch** prize. |
| **Conrad Challenge** | Final May 1, 2027 | Medium | Health and Nutrition category. Conrad leans toward hardware and awards patent support, so you're swimming slightly upstream. Enter, don't optimize for it. |
| **Paradigm Challenge** | May 1, 2027 | Medium | Broad social-impact brief, ages 4-18. Easy add-on entry. |

Two you weren't tracking, **Prudential Emerging Visionaries** and **NFTE World Series of Innovation**, are among your best fits and both have fall deadlines. Add them.

### What actually wins these

Diamond's Social Innovation rubric is feasibility, sustainability, social impact, and wow factor, equally weighted. Note that **three of those four are about traction and evidence, not cleverness.** Blue Ocean is a 5-minute video, so production quality and narrative discipline matter enormously.

The single highest-leverage thing you can do between September and January is not more features. It is **users and outcomes.** If your January Diamond pitch opens with "we've helped 47 people file appeals, 29 have been overturned so far, recovering $180,000 in denied care," you have already won before slide two. Nobody else in that room will have a number like that.

That is why the build sprint is one month and not four. Build fast, then spend four months getting real outcomes.

---

## Part 4: The one-month build plan

### Week 1 (Aug 7 to 14): Validate before building

**Your job:**

1. Download the IMR CSV and the data dictionary PDF from the CHHS portal. Put both in this folder.
2. Read the DMHC consumer appeal process end to end so you understand what you're automating. Two hours. Start at dmhc.ca.gov.
3. Line up 5 conversations: a patient advocacy org, a medical billing advocate, a small clinic's billing person, and two people who have personally been denied. Reddit's r/HealthInsurance is full of the last group and they will talk to you.

**My job:**

1. Exploratory analysis on the CSV. Row count, field structure, class balance, overturn rate by treatment category, by denial reason, by year, by plan. Text quality and length of the findings field.
2. Answer the go/no-go question: **is there enough signal in the structured fields to predict overturn better than base rate, and is the findings text rich enough to retrieve useful precedent?** If the answer is no, we find out on day 3 and pivot, not in October.
3. Recommend the v1 vertical. Narrowing to one high-volume denial category (likely mental health/autism services, or a specific treatment class) makes both the model and the pitch far sharper than "insurance, broadly."

**Gate: by Aug 14 we either commit or we don't.** I will tell you honestly if the data doesn't support it.

### Week 2 (Aug 15 to 21): The engine

**My job:**

1. Outcome prediction model on structured fields. Baseline first (logistic regression), then gradient boosting. Report AUC and, more importantly, **calibration**, because a probability you show a scared patient has to actually mean what it says.
2. Semantic retrieval over the findings text. New case in, similar adjudicated cases out.
3. Argument extraction: what reasoning did reviewers actually accept in overturned cases, clustered by category. This is the intellectual core of the product.
4. Wrap it as an API.

**Your job:**

1. Sit with me for each piece and make me explain it until you can explain it back. Write your own plain-language version of each. You will reuse these sentences in every pitch and every Q&A.
2. Finish your five user conversations. Write down actual quotes. Judges respond to quotes.
3. Draft the one-sentence problem statement and test it on ten people who know nothing about insurance. If they don't get it in one pass, rewrite it.

### Week 3 (Aug 22 to 28): The app

**My job:** build it. Progressive web app, which works on phone and desktop, installs like a native app, and satisfies Congressional App Challenge without App Store review delays.

Core flow:

1. Upload a denial letter (photo or PDF) or fill a short form
2. Extract diagnosis, treatment, denial reason, plan
3. Show the overturn probability with a plain-language explanation of what drove it
4. Show 3 similar real cases and what the reviewer said
5. Draft an appeal letter grounded in those specific precedents
6. Deadline tracker (appeal windows are short and missing one is fatal)
7. Clear disclaimers, no stored PHI

**Your job:**

1. Write every word of user-facing copy. This is a scared, confused user at possibly the worst moment of their year, and tone is the product. Do not let me write this.
2. Decide the name. Short, not cute, not "MedAI."
3. Build the landing page copy.

### Week 4 (Aug 29 to Sept 7): Users and assets

**Your job, and this week is mostly yours:**

1. **Get 5 to 10 real people through the tool.** Advocacy orgs, Reddit, your own network. This is the week that decides whether you win anything. Track every case.
2. Record the demo video. Blue Ocean is a 5-minute pitch video, so treat this as a real deliverable, not a screen recording.
3. Build the pitch deck. Max 15 slides for Diamond.
4. Write the concept narrative for Diamond and the Prudential application.
5. Decide the entity structure. Fiscal sponsorship is faster than incorporating and is perfectly legitimate.

**My job:** fix everything the real users break, build the tracking dashboard so you always have current outcome numbers, and draft the deck for you to rewrite.

---

## Part 5: After the sprint (Sept to Jan)

One line, because this is where the wins actually come from: **stop building features and go get outcomes.** Every week from September, the number of people helped and denials overturned should go up. That number is your pitch.

Add New York's appeal database if you want the "we generalize beyond California" answer. Write the paper if you decide the research profile matters. Otherwise, users.

---

## Immediate next step

Download the IMR CSV and the data dictionary into this folder. Then tell me and I'll run the week 1 analysis and give you a straight go/no-go.

[IMR dataset page](https://data.chhs.ca.gov/dataset/independent-medical-review-imr-determinations-trend)

---

## Sources

- [Independent Medical Review (IMR) Determinations, CHHS Open Data Portal](https://data.chhs.ca.gov/dataset/independent-medical-review-imr-determinations-trend)
- [Insurance Denial Statistics: Why 80% of Appeals Succeed But Only 1% Try](https://www.counterforcehealth.org/post/insurance-denial-statistics-why-80-of-appeals-succeed-but-only-1-try/)
- [More insurance claims denials are being overturned upon appeal](https://www.healthcaredive.com/news/insurance-denials-overturned-appeal-new-york-study-JAMA/817490/)
- [Claims Denials and Appeals in ACA Marketplace Plans in 2024, KFF](https://www.kff.org/patient-consumer-protections/claims-denials-and-appeals-in-aca-marketplace-plans-in-2024/)
- [Counterforce Health](https://en.wikipedia.org/wiki/Counterforce_Health)
- [Diamond Challenge competition timeline and rules](https://diamondchallenge.org/competition/)
- [Blue Ocean Student Entrepreneur Competition](https://blueoceancompetition.org/compete/)
- [Blue Ocean past winners](https://blueoceancompetition.org/past-winners/)
- [NFTE World Series of Innovation](https://innovation.nfte.com/)
- [Prudential Emerging Visionaries](https://www.changemakers.com/en/challenge/emergingvisionaries)
- [Project Paradigm, The Paradigm Challenge](https://www.projectparadigm.org/)
- [Conrad Challenge](https://www.conradchallenge.org/)
