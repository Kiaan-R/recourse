# Research Findings: Real Users and the Competitive Field

Source: r/HealthInsurance, r/Autism_Parenting, and competitor sites, read directly. Everything below is from real posts, not summaries of articles.

There are six findings. Two of them change the product, one corrects something I told you earlier, and one narrows a claim I made too confidently.

---

## Finding 1: The eligibility trap. This should be your first screen, not your probability.

This is the biggest thing I found and I did not expect it.

Most people posting about a "denial" do **not** have a denial that's eligible for independent review. They spend weeks or months preparing appeals for things that can never be won through that pathway, and then get bounced on eligibility.

Real cases I read:

- A couple was told by two of their own insurer's representatives that a breast pump would be covered. They got a $700 bill. They filed for external review with a chat transcript proving they'd been given wrong information. **Rejected**, because it was "an administrative denial of service" and "not based on necessity, appropriateness, health care setting, level of care, effectiveness."
- A woman in labor was diverted by her hospital to a different, out-of-network hospital. $12,000 in bills. Internal appeal denied. She escalated to an IRO. **Rejected** as "not a medical review."

Both of those people did the work correctly and lost on a technicality nobody warned them about. The distinction that matters:

| Appealable through external review | Not appealable through external review |
|---|---|
| "Not medically necessary" | Plan flatly excludes the benefit |
| "Doesn't meet clinical criteria" | Administrative or coverage-rules denial |
| "Experimental/investigational" | Billing or coding errors |
| Level of care / setting disputes | Network status and balance billing (different process, No Surprises Act) |

**Product implication, and I think this is the real product:** the first thing your app should do is read the denial letter and tell the user (a) whether this is even eligible for external review, (b) if not, which process they should be using instead, and (c) exactly how many days they have left.

That is more valuable than a probability, it's the thing nobody offers, and it's a much easier engineering problem than outcome prediction. Prediction becomes the second screen, not the first.

---

## Finding 2: Deadlines are the number one way people lose

From an experienced poster in r/HealthInsurance, and it matches everything else I read:

> "The single biggest reason people lose this option is letting a deadline pass."

The numbers: the federal floor is **180 days** from your final internal denial to request external review. California IMR is **6 months**. But **internal** appeal windows are much shorter, sometimes **60 days**, and they're the ones people blow through while they're on the phone trying to sort it out informally.

That last point matters. People spend the clock making phone calls, and phone calls do not count. One guide put it plainly: for non-urgent appeals, phone calls, email, and informal conversation have no effect. Only the written process counts.

Your deadline tracker is not a feature. It's arguably the core of the product.

---

## Finding 3: I got the ERISA situation partly wrong, and the correction is good news

In the domain brief I wrote that state IMR doesn't cover self-funded ERISA plans, and that roughly 65% of covered workers are in those plans. That part is right.

What I underplayed: **federal external review protections still apply to self-funded plans.** From the r/HealthInsurance guide:

> "A lot of people assume they have no rights because their state doesn't regulate their employer's plan. That assumption is wrong."

I found a user with a self-funded Anthem Blue Cross of California plan who assumed his only option was litigation, and was surprised to discover his case went to an external Independent Review Organization anyway (Network Medical Review Co., in Rockford, Illinois).

**Two consequences:**

1. Your addressable market is far larger than state-regulated plans. It's essentially everyone with a medical necessity denial.
2. The confusion itself is a product feature. A meaningful number of people never appeal because they wrongly believe they have no right to. Telling them otherwise is high-value and costs you nothing.

I'll update the domain brief.

---

## Finding 4: The competitors exist but nobody has heard of them

I searched all of r/HealthInsurance for Counterforce Health, Claimable, and "AI appeal." Across the entire subreddit I found **essentially one organic mention**, and it was a user *asking* whether she should try one, not recommending it:

> "Based on anyone's experience here, should I try fighthealthinsurance.com or another similar website to craft my appeal?"

That surfaced a fourth competitor I hadn't found: **fighthealthinsurance.com**. Add it to the list.

But the headline is that in the largest community of people actively dealing with denials, these tools have close to zero organic awareness. **This is not a saturated market, it's an unaware one.** That reframes your competitive answer: the problem isn't that someone else got there first, it's that nobody has solved distribution. That's a much better thing to say to a Diamond judge than a defensive comparison.

---

## Finding 5: Persius. Serious prior work, and I need to walk back a claim.

I told you "nobody has modeled this data." That was too strong and you should know it before a judge finds out.

**Persius** (Mike Gartner, PhD) released a New York External Appeal Dashboard in August 2025 and says they've been analyzing this data "for years." Their dashboard does:

- Overturn rates stratified by any metadata field
- Filtering by specific diagnoses and services, which they note is technically hard because review summaries mention past history alongside the service actually in question
- **Semantic clustering of cases** to study how similar denials get routed through appeal levels
- Published findings on inequitable denial patterns, e.g. that appeals involving diabetic ketoacidosis are overturned at "staggering rates"

That's sophisticated and it overlaps with things I described as open.

**What's still genuinely yours:**

- Persius is **New York only**. California's 42,749 records remain unmodeled as far as I can find.
- Persius built an **exploration tool for analysts, advocates, and policymakers**. Their stated purpose is accountability and policy reform. It is not a patient-facing tool and doesn't try to be.
- Persius does **not predict** an individual case outcome, and does **not generate** an appeal.
- Nobody connects the three pieces: eligibility triage, outcome prediction, precedent-grounded drafting.

**My actual recommendation: email them.** info@persius.org, they explicitly invite it. They are volunteers working unfunded in the public interest, they have been in this data for years, and you are a student building a free tool for patients rather than a competing dashboard. That's a natural ally, a potential mentor, and a credibility signal in your deck. Worst case they don't reply. This is a fifteen-minute email with a very good expected value.

---

## Finding 6: The autism vertical is validated, and the quotes are devastating

Your data said autism-related treatment has the highest overturn rate of any category, 69.5%. The parents don't know that.

A parent of a 4-year-old with level 3 autism, receiving 40 hours a week of ABA, got a continuation denial. The insurer's stated reason was that the child "has no problem behaviors and can receive the support she needs" elsewhere. Two weeks with zero therapy, and the parent was already documenting regression and increased problem behaviors. They submitted over 100 pages of session notes, progress reports, and goal data.

Another parent, appealing a denial based on the therapy happening in a preschool setting, asked the question that sits at the center of your entire product:

> "Is it best to just get a lawyer to make sure you don't miss anything, or is it reasonable to do the paperwork yourself?"

That is the moment your app exists for. Right now the honest answer is "nobody can tell you." With your model, the answer becomes "cases like yours are overturned about 70% of the time, here's what won them, and you have 94 days left."

---

## Quotes for your deck

Use these verbatim. They will do more work than any statistic.

> "$148,257.46. This is obviously a life destroying amount for a working-class couple, and we are clueless as to where to go next."

> "I don't think anyone at United even read my appeals before denying them. I heard reviewers decide in a minute or even less per appeal."

> "Save everything and advocate for yourself. These people are not nice."

> "Is it best to just get a lawyer to make sure you don't miss anything, or is it reasonable to do the paperwork yourself?"

---

## What this changes in the build

1. **Reorder the product.** Eligibility triage and deadline calculation come first. Probability second. Letter drafting third. I had this backwards.
2. **Expand the scope claim.** Federal external review means this isn't a California-only or state-plan-only tool.
3. **Rewrite the competitive slide.** Not "we're better than Counterforce," but "four tools exist, none has distribution, and none does triage or prediction."
4. **Add a procedural-grounds angle.** Under ERISA you can demand the specific clinical rationale, the internal guideline used, and a statement of what additional information would get the claim approved. If the plan doesn't provide those, that's independent grounds for overturn. Almost nobody uses this and it's a strong feature.
5. **Autism/ABA is your v1 vertical.** Highest overturn rate, most sympathetic story, most organized advocacy community, parents already doing enormous documentation work.

---

## What I need you to download

The SQL API covers aggregate queries, but for week 2 I need the full text corpus locally to build the precedent retrieval. Four things:

1. **CA IMR full CSV** and **data dictionary PDF**, both from [the CHHS dataset page](https://data.chhs.ca.gov/dataset/independent-medical-review-imr-determinations-trend). Two clicks.
2. **New York external appeal exports**, from [dfs.ny.gov/public-appeal/search](https://www.dfs.ny.gov/public-appeal/search). There's an export-by-year option. Grab the last five years. NY includes the insurer name and cited medical literature, which California lacks.
3. **Two or three real denial letters**, anonymized. From family, from your advocacy org contact, or from posters who share images. I need to see the actual formats to build the parser, and this is the single hardest engineering piece.
4. Optional but useful: a screenshot or two of the **Persius Appeal Explorer** at appeal-explorer.persius.org, so I can see exactly what exists before we duplicate it.

Drop them in this folder and I'll start week 2.

---

## Sources

- [r/HealthInsurance](https://old.reddit.com/r/HealthInsurance/) search results on independent medical review, external appeals, and AI appeal tools
- [r/Autism_Parenting](https://old.reddit.com/r/Autism_Parenting/) search results on ABA insurance denials
- [Persius: Release of New York External Appeal Dashboard](https://blog.persius.org/blog/appeal-explorer-announcement)
- [NY DFS Public Appeal Search](https://www.dfs.ny.gov/public-appeal/search)
- [CA DMHC IMR Determinations dataset](https://data.chhs.ca.gov/dataset/independent-medical-review-imr-determinations-trend)
