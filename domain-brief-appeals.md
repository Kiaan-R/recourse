# Domain Brief: How Insurance Appeals Actually Work

Read this once, fully. You cannot build a product in this space, or survive a judge's Q&A, without knowing the pathway. It's also short.

---

## The three-step ladder

Every denial follows the same escalation path. Most people quit at step zero.

**Step 0. The denial.** Your plan denies, delays, or modifies a requested service. Common stated reasons: not medically necessary, experimental or investigational, out of network, or not urgent.

**Step 1. Internal grievance (with the insurer).** You file a complaint with your own health plan. In California this step is mandatory and you must participate for **30 days** before escalating. The plan must acknowledge a standard grievance within **5 calendar days** and respond in writing within **30 days**. If the case is urgent, they must respond within **3 days**.

**Step 2. External review (independent, binding).** If the plan says no again, an outside reviewer decides. In California this is the **Independent Medical Review (IMR)**, run by the Department of Managed Health Care. **If the IMR goes your way, the plan is legally required to authorize the service.** This is the step your product is built around.

---

## California specifics (your primary dataset)

- Run by the **Department of Managed Health Care (DMHC)**. File at dmhc.ca.gov or call the Help Center at 1-888-466-2219.
- **Deadline: you must apply for IMR within 6 months** of the plan's written response to your appeal. This is the single most important number in your product. Missing it ends the case.
- **Exceptions to the 30-day internal grievance requirement:** you can go straight to IMR in "extraordinary and compelling" cases as determined by DMHC, and automatically when the denial was for **experimental or investigational treatment**.
- Covers Californians in DMHC-regulated plans, including Medi-Cal managed care.
- Three review types show up in the data: **medical necessity**, **experimental/investigational**, and **urgent care**.

**Product implication:** your deadline tracker is not a nice-to-have. It's arguably the highest-value feature in the app, because a missed six-month window is unrecoverable and nobody tells patients the clock is running.

---

## New York (your generalization source, and possibly better data)

- Run by the **Department of Financial Services (DFS)**, called **External Appeal**.
- Public searchable database at **dfs.ny.gov/public-appeal/search**
- **Exports to Excel by year.**
- Critically: each case summary **includes references to the medical literature the appeal agent relied on**. California's findings text does not do this systematically.

That last point matters a lot. If you can extract "which studies and guidelines actually persuaded reviewers," you have something meaningfully better than any appeal-letter generator on the market. Consider making NY a first-class source rather than a footnote.

**Known prior work on the NY data:** a project called Persius published an "Appeal Explorer" dashboard. Look at it before you build. It appears to be a visualization tool rather than a prediction model, which would leave your angle open, but verify that yourself.

---

## Who's covered by what (know this cold, judges ask)

Different plans fall under different regulators, and this determines which appeal path applies:

- **Fully-insured commercial plans** and **Medicaid managed care**: state regulator (DMHC in CA, DFS in NY).
- **Self-funded employer plans (ERISA)**: federal, Department of Labor. Roughly 65% of covered workers are in these. **State IMR does not apply, but federal external review does.** Under federal rules these members still get an independent external review by an Independent Review Organization, and that decision is binding. Many people wrongly believe they have no appeal rights at all because their state doesn't regulate their employer's plan. That belief is a major reason people never appeal, and correcting it is a product feature.
- **Medicare Advantage**: federal, CMS, with its own multi-level appeal process (reconsideration, then an independent review entity, then an ALJ hearing).
- **Traditional Medicare** and **VA**: separate systems again.

**This is the biggest honest limitation in your product and you should say it before a judge finds it.** Your model is trained on state-regulated plan decisions. Whether the patterns transfer to ERISA and Medicare Advantage appeals is an open question. Handle it by asking the user what kind of plan they have and being explicit about confidence when you're outside your training distribution. Judges will respect that far more than a tool that pretends to know.

---

## Language rules for the product

- Say **"information and drafting assistance."** Never "legal advice," never "medical advice."
- Patients have the statutory right to file their own appeals, which is why tools like Counterforce Health can operate. You are helping someone exercise an existing right, not practicing law.
- Never state or imply a guarantee of outcome. A probability with an honest confidence range is fine. "You will win" is not.
- Don't store protected health information unless you have a real reason and a real plan for it. For v1, process and discard.

---

## The numbers to memorize

| Fact | Number |
|---|---|
| Prior auth denials overturned on appeal | 82% |
| Patients who appeal | under 11% |
| MA prior auth determinations, 2024 | ~53 million |
| Of those, denied in full or part | 7.7% |
| Of denials, appealed | 11.5% |
| Of appeals, overturned | 80%+ |
| Commercial inpatient claims initially denied | 21% |
| Commercial inpatient claims finally denied | 3% |
| NY overturn rate, 2019 vs 2025 | 38% to ~53% |
| CA IMR filing deadline | 6 months |
| CA internal grievance response window | 30 days (3 if urgent) |

The 21%-to-3% gap is your best single statistic. It means most denials evaporate under pressure, and the only variable is whether the patient pushes.

---

## Sources

- [DMHC: How to File a Complaint](https://www.dmhc.ca.gov/FileaComplaint.aspx)
- [DMHC IMR Application Form](https://www.dmhc.ca.gov/Portals/0/Docs/HC/AccessibleIMRFormEnglish.pdf)
- [Medi-Cal Managed Care: An IMR Can Change a Plan's No to Yes, Disability Rights California](https://www.disabilityrightsca.org/publications/medi-cal-managed-care-an-independent-medical-review-imr-can-change-a-plans-no-to-yes)
- [NY DFS Public Appeal Search](https://www.dfs.ny.gov/public-appeal/search)
- [NY DOH External Appeals](https://www.health.ny.gov/health_care/managed_care/appealext.htm)
- [Persius Appeal Explorer announcement](https://blog.persius.org/blog/appeal-explorer-announcement)
- [KFF: Claims Denials and Appeals in ACA Marketplace Plans in 2024](https://www.kff.org/patient-consumer-protections/claims-denials-and-appeals-in-aca-marketplace-plans-in-2024/)
