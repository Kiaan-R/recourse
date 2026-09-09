# Competitor Teardown

I went through each product's actual site and flow rather than reading about them. This changes a few things we've been saying, and it surfaces a clean strategic opening.

---

## The three of them, side by side

| | **Counterforce Health** | **Claimable** | **Fight Health Insurance** |
|---|---|---|---|
| Price | Free forever | Paid | Free, pay-what-you-want |
| Funding | NIH + Univ. of Pennsylvania grants | Commercial | Donations |
| Volume claimed | 10,000+ appeals | not stated | 10,000+ appeals |
| Success claimed | 70–75% | 80%, most in ≤10 days | not stated |
| Press | NBC News | Doctor Mike (YouTube) | Forbes, CBS |
| Submits for you | no | **yes, mails and faxes** | fax for a small fee |
| Scope | general | **85+ medications, 4 conditions** | general, 50 states |

### Counterforce Health

Flow: upload documents → AI builds case → get letter. Adds "Maxwell," a beta voice AI that walks you through your rights and can make follow-up calls to insurers.

They also run a B2B motion aimed at clinics, claiming 3–5x RCM staff productivity and 5% revenue recovery. And they do physical outreach: "Appeals on Wheels" is a literal truck with satellite internet doing appeals in rural areas, plus small clinic grants and free 1:1 case management for complex cases.

Cited stats: 850M claims denied annually, under 1% appealed, 75% of appeals approved.

### Claimable

The most strategically interesting of the three. They did **not** go broad. They picked 85+ specialty medications across four conditions: migraine, GLP-1s, asthma/eczema, rheumatology. Humira, Dupixent, Stelara, Wegovy, Zepbound, Ozempic, Botox, Rinvoq.

That's a deliberate wedge: the highest-dollar, most-denied drugs, with the most organized patient communities. And they close the loop by mailing and faxing the appeal themselves.

Their appeal has three pillars: personal impact (your health story), clinical evidence (studies), and policy compliance (where the plan broke its own rules).

### Fight Health Insurance

Scrappiest and, in one respect, the closest to us. Free, pay-what-you-want, on-device OCR for privacy, 9 AI models.

Critically, they ship three tools *before* the appeal generator:

- **"Explain My Denial"** — plain-English explanation of why you were denied and your options
- **"Find Your State Resources"** — the agencies in your state that help
- **"Understand Your Policy"** — upload your plan documents, get a plain-English breakdown

That first one is the nearest thing on the market to our triage step, and we should stop saying nobody is in that space.

---

## What I got wrong, and need to correct

**1. "Nobody uses data" is not a claim we can make.** All three say some version of "trained on real appeals." Counterforce: "built on a deep dataset of successful insurance appeals." Fight Health Insurance: "in-house AI trained on proven appeals & peer-reviewed research."

The distinction is real but narrower than I described it. They train language models on appeals **to write better letters**. We model **adjudicated outcomes** to predict results and extract what reviewers actually accepted. If you say "we're the only ones using data," a judge who has read their homepage will catch you. Say the precise thing instead:

> "They use appeals data to write. We use outcome data to predict. Nobody can tell you your odds, because that requires the decisions, not the letters."

**2. Fight Health Insurance does have a denial-explanation tool.** Not routing, not deadlines, and it doesn't send you away from the appeals path. But it exists, and pretending otherwise is a bad look.

---

## What's genuinely still open

**1. Nobody predicts a per-case probability.** All three quote aggregate success rates. None tells you *your* number. This is the hardest thing to copy, because it needs 103,606 adjudicated outcomes rather than a pile of appeal letters.

**2. Nobody computes your deadline.** Not one of the three surfaces a countdown, despite deadlines being the single most common way people lose this.

**3. Nobody routes you away from appealing.** This one is structural, not accidental. All three exist to generate appeals. A product whose purpose is producing appeal letters has no reason to tell a Medicaid patient "you owe nothing, do nothing," or tell someone with a coding error to call the provider's billing department instead. **Our triage step is something their business model actively disincentivizes.** That's a durable advantage, not a feature gap they'll close next quarter.

**4. The segment gap, and this is the big one.**

All three are built around **medications and specialty drugs**. Claimable is explicitly so. Counterforce leads with medication stories. Fight Health Insurance is general but drug-heavy.

**None of them targets home health, long-term care, or the elderly and disabled.**

That is exactly where our data is strongest:

| Segment | Overturn rate | Cases |
|---|---|---|
| NY managed long-term care | **81.6%** | 5,350 |
| NY home health (2019+) | **79%** | 7,887 |
| Home health, age 65+ | **80.5%** | 4,906 |
| Centers Plan for Healthy Living | **85.7%** | 1,632 |

The person fighting these denials is almost always an unpaid family caregiver. There are 53 million of them. Nobody is building for them, and it matches YC's Fall 2026 "AI for the Aging Population" request almost word for word.

---

## Honest assessment of where we're behind

- Counterforce has 10,000+ appeals, NIH and Penn grant funding, NBC coverage, a voice AI, and a truck. We have zero users.
- Claimable mails and faxes for you. That's real operational value and it's not something we can match cheaply.
- Fight Health Insurance has Forbes and CBS, 50-state coverage, and on-device OCR. We cover two states.
- Two of the three are free. We cannot compete on price, only on being better at something specific.

---

## What I'd change

**Narrow to the caregiver and long-term care wedge.** Claimable proved the vertical strategy works in this exact market. Our version of that isn't specialty drugs, it's home health and long-term care, where our data is strongest and nobody else is looking.

**Lead with triage and the deadline, not the letter.** The letter is the commodity. Three funded teams already do it and two do it free. Being the tool that tells you whether to appeal at all, and how long you have, is both more useful and structurally defensible.

**Restate the competitive line.** Not "nobody uses data." Instead: *"Three tools will write your appeal letter. None of them will tell you whether you should be appealing at all, how many days you have left, or what your actual odds are."*

Every clause in that sentence is verifiable, which is exactly what you want when a judge decides to check.

---

## Sources

- [Counterforce Health](https://www.counterforcehealth.org/)
- [Claimable](https://www.getclaimable.com/)
- [Fight Health Insurance](https://fighthealthinsurance.com/)
- [Persius Appeal Explorer](https://appeal-explorer.persius.org/about)
