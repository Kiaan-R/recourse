"""
RECOURSE - Triage and deadline engine.

WHAT THIS FILE IS, IN PLAIN LANGUAGE
------------------------------------
This is screen one of the product, and it's the part the research said
matters most.

Before we tell anyone their odds, we have to answer a more basic question:
"is this denial even the kind of thing an independent reviewer can fix?"

We learned from real cases that most people get this wrong. Someone spent
weeks preparing an external review request with a chat transcript proving
their insurer misinformed them, and got rejected because it was an
"administrative denial." A woman diverted to an out-of-network hospital
while in labor got rejected because hers was "not a medical review." Both
did the work correctly and lost on a technicality nobody warned them about.

So this file decides, from a short set of questions, which of five
situations someone is actually in, and what they should do about each.

WHY THIS IS RULES AND NOT MACHINE LEARNING
------------------------------------------
On purpose. Eligibility is determined by law and plan documents, not by
statistical patterns. A rule engine is:
  - explainable (we can show the user exactly why we said what we said)
  - auditable (a lawyer or advocate can check our logic)
  - correct at the edges (ML would guess; the law doesn't guess)

If a judge asks "why didn't you use AI for this part," that's the answer,
and it's a better answer than using AI for everything.

WHAT WE DELIBERATELY DO NOT DO
------------------------------
We do not give legal advice. We give information and drafting help. Every
output says so.

RUN THE TESTS
  python3 recourse_triage.py
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import date
from enum import Enum
from typing import Optional

import state_data


# ---------------------------------------------------------------------------
# The five situations someone can be in
# ---------------------------------------------------------------------------


class Route(str, Enum):
    EXTERNAL_REVIEW = "external_review"
    NOT_BILLABLE = "not_billable"
    PROVIDER_BILLING = "provider_billing"
    SURPRISE_BILLING = "surprise_billing"
    PLAN_EXCLUSION = "plan_exclusion"
    NEEDS_INTERNAL_FIRST = "needs_internal_first"


# ---------------------------------------------------------------------------
# What the user tells us
# ---------------------------------------------------------------------------


@dataclass
class Case:
    """Everything we ask the user. All optional so the form can be gradual."""

    # Who pays
    plan_type: Optional[str] = None      # medicaid | medicare_advantage | marketplace
                                          # | employer_self_funded | employer_fully_insured
                                          # | chip | mltc | unknown
    state: Optional[str] = None          # "CA", "NY", other

    # What the letter says
    denial_language: Optional[str] = None  # medical_necessity | experimental | level_of_care
                                            # | not_covered_benefit | out_of_network
                                            # | coding_error | admin_error | unknown

    # Where they are in the process
    filed_internal_appeal: Optional[bool] = None
    internal_appeal_decided: Optional[bool] = None
    final_denial_date: Optional[date] = None
    is_urgent: bool = False               # waiting would cause serious harm

    # Context for the model
    treatment_category: Optional[str] = None
    # P3-3: only meaningful when treatment_category == "Other" -- refines
    # which checklist() shows without touching the model's own category
    # feature (treatment_category stays "Other" either way). See
    # OTHER_SUBTYPES in recourse_engine.py.
    treatment_subtype: Optional[str] = None
    diagnosis_category: Optional[str] = None
    age_range: Optional[str] = None
    sex: Optional[str] = None
    insurer: Optional[str] = None


@dataclass
class TriageResult:
    route: Route
    headline: str
    explanation: str
    next_steps: list[str] = field(default_factory=list)
    deadline: Optional[date] = None
    days_left: Optional[int] = None
    deadline_note: Optional[str] = None
    deadline_verified: bool = False      # True only when the state's deadline is
                                          # a confirmed value (currently CA, NY)
    warning: Optional[str] = None        # prominent alert, e.g. the FERP outage
    urgency: str = "normal"              # normal | soon | critical | expired
    eligible_for_prediction: bool = False
    caveats: list[str] = field(default_factory=list)

    def to_dict(self):
        d = asdict(self)
        d["route"] = self.route.value
        for k in ("deadline",):
            if d[k] is not None:
                d[k] = d[k].isoformat()
        return d


# ---------------------------------------------------------------------------
# Deadline rules
# ---------------------------------------------------------------------------
#
# Deadlines and routing for all 56 U.S. jurisdictions (50 states, DC, Puerto
# Rico, and 4 territories) come from state_data.py, sourced from CMS. Only
# California and New York have verified, state-specific deadlines; every other
# jurisdiction uses the federal four-month floor, which is deliberately the
# more conservative (earlier) number. See state_data.py's module docstring for
# the full reasoning, including the July 2026 federal-process outage warning.


def external_review_deadline(
    final_denial: date, state: Optional[str]
) -> tuple[date, str, bool, Optional[str]]:
    """Return (deadline, plain-language note, verified, FERP-outage warning-or-None)."""
    info = state_data.get_state(state)
    if info is None:
        # No state given yet: use the conservative federal floor.
        deadline = state_data.safe_deadline(
            final_denial, state_data.FEDERAL_FLOOR_MONTHS, state_data.FEDERAL_FLOOR_DAYS)
        note = ("Federal law sets a floor of about 4 months from your final internal "
                "denial. Your own denial letter is the authority. Check it.")
        return deadline, note, False, None
    return info.deadline_from(final_denial), info.deadline_note, info.verified, info.warning


def urgency_for(days_left: Optional[int]) -> str:
    if days_left is None:
        return "normal"
    if days_left < 0:
        return "expired"
    if days_left <= 14:
        return "critical"
    if days_left <= 45:
        return "soon"
    return "normal"


# ---------------------------------------------------------------------------
# The triage decision
# ---------------------------------------------------------------------------

APPEALABLE_LANGUAGE = {"medical_necessity", "experimental", "level_of_care"}

DISCLAIMER = ("Recourse provides information and drafting assistance. It is not legal "
              "or medical advice, and it cannot guarantee an outcome.")


def triage(case: Case, today: Optional[date] = None) -> TriageResult:
    today = today or date.today()
    caveats = [DISCLAIMER]

    # -- 1. Medicaid patients cannot be balance-billed -----------------------
    # Learned directly from real cases: people panic over a denial notice when
    # they are legally protected from ever being billed.
    if case.plan_type == "medicaid" and case.denial_language in {
        "coding_error", "admin_error", "level_of_care", None, "unknown"
    }:
        return TriageResult(
            route=Route.NOT_BILLABLE,
            headline="You most likely owe nothing, and may not need to do anything.",
            explanation=(
                "Federal law prohibits providers from billing a Medicaid beneficiary "
                "for covered services, even when the plan denies the claim. This is "
                "usually settled between the hospital and the plan without you."
            ),
            next_steps=[
                "Do not pay anything yet.",
                "If you receive an actual bill (not just a denial notice), call the "
                "provider's billing department and tell them you are a Medicaid "
                "beneficiary.",
                "If they continue billing you, contact your state Medicaid office. "
                "Balance-billing a Medicaid patient is a violation.",
                "Keep the letter. You do not need to appeal unless care was actually "
                "refused going forward.",
            ],
            caveats=caveats + [
                "If your care was denied going forward (not just billed), that is a "
                "different situation and you should re-answer the questions."
            ],
        )

    # -- 2. Billing and coding errors are not appeals ------------------------
    if case.denial_language == "coding_error":
        return TriageResult(
            route=Route.PROVIDER_BILLING,
            headline="This is a billing problem, not an appeal.",
            explanation=(
                "Denials caused by an incorrect procedure or diagnosis code are fixed by "
                "the provider resubmitting the claim correctly. Filing an appeal will "
                "usually just waste the clock, and appeal deadlines are short."
            ),
            next_steps=[
                "Call the provider's billing department, not your insurer.",
                "Ask them to review the codes on the claim and resubmit.",
                "Ask your insurer, in writing, which specific code caused the denial.",
                "Get a written timeline for the resubmission and follow up in 30 days.",
            ],
            caveats=caveats,
        )

    if case.denial_language == "admin_error":
        return TriageResult(
            route=Route.PROVIDER_BILLING,
            headline="External review probably will not accept this.",
            explanation=(
                "Independent reviewers only decide clinical questions -- whether care "
                "was medically necessary, appropriate, or experimental. Administrative "
                "disputes, like being given wrong information, are routinely rejected "
                "as outside their authority."
            ),
            next_steps=[
                "File a written grievance with your plan describing exactly what you "
                "were told, by whom, and when. Ask for call recordings and reference "
                "numbers.",
                "File a complaint with your state Department of Insurance or, for a "
                "self-funded employer plan, the Department of Labor. These carry more "
                "weight than an appeal here.",
                "If your employer sponsors the plan, contact the benefits team. For "
                "self-funded plans the employer can override the administrator.",
            ],
            caveats=caveats,
        )

    # -- 3. Surprise / network billing has its own federal process -----------
    if case.denial_language == "out_of_network":
        return TriageResult(
            route=Route.SURPRISE_BILLING,
            headline="This is a network dispute. Different process, and you may be protected.",
            explanation=(
                "Out-of-network cost disputes generally go through the federal No "
                "Surprises Act rather than medical external review. If you had an "
                "emergency, or were treated at an in-network facility by an "
                "out-of-network clinician, you are likely protected from balance "
                "billing entirely."
            ),
            next_steps=[
                "Check whether this was an emergency or an in-network facility. If "
                "either is true, No Surprises Act protections likely apply.",
                "Call the federal No Surprises Help Desk at 1-800-985-3059.",
                "Request an independent dispute resolution if the provider keeps "
                "billing you.",
                "Separately, ask your plan for a network gap exception if no in-network "
                "provider was available.",
            ],
            caveats=caveats,
        )

    # -- 4. A flat benefit exclusion cannot be won on medical necessity ------
    if case.denial_language == "not_covered_benefit":
        return TriageResult(
            route=Route.PLAN_EXCLUSION,
            headline="Hard truth: external review usually cannot fix an exclusion.",
            explanation=(
                "If your plan document flatly excludes this benefit, an independent "
                "reviewer has no authority to add coverage -- they decide medical "
                "necessity, not what your plan should cover. This is the most common "
                "reason a well-argued appeal fails."
            ),
            next_steps=[
                "Request the Summary Plan Description in writing and find the exact "
                "exclusion language. Insurers sometimes cite an exclusion that does not "
                "actually apply to your situation.",
                "If the exclusion is ambiguous or does not clearly cover your case, that "
                "is worth appealing, and we can help you argue it.",
                "Ask your prescriber about a documented medical exception or a covered "
                "alternative.",
                "If your plan is employer-sponsored, ask the benefits team directly. "
                "Employers can and do make exceptions.",
            ],
            caveats=caveats + [
                "If the denial letter uses the words 'not medically necessary' anywhere, "
                "re-answer the questions. That wording changes everything."
            ],
        )

    # -- 5. Clinical denial: the appealable path -----------------------------
    if case.denial_language in APPEALABLE_LANGUAGE:

        if case.filed_internal_appeal is False:
            return TriageResult(
                route=Route.NEEDS_INTERNAL_FIRST,
                headline="You have a real case. Do the internal appeal first.",
                explanation=(
                    "This is a clinical denial -- exactly what independent reviewers "
                    "decide. File your internal appeal first: deadlines are shorter "
                    "(often 60 days), and only the written process counts."
                ),
                next_steps=[
                    "File your internal appeal in writing today. Find the deadline on "
                    "your denial letter.",
                    "Request in writing: the clinical rationale, the guideline used, "
                    "and what additional information would get it approved. You're "
                    "entitled to all three -- failing to provide them is grounds for "
                    "overturning the denial.",
                    "Ask your doctor for a letter of medical necessity that speaks to "
                    "the specific criteria in the denial.",
                    "Come back here once you have the written decision.",
                ],
                eligible_for_prediction=True,
                caveats=caveats,
            )

        # Eligible for external review. Compute the clock.
        deadline = days_left = note = warning = None
        deadline_verified = False
        if case.final_denial_date:
            deadline, note, deadline_verified, warning = external_review_deadline(
                case.final_denial_date, case.state)
            days_left = (deadline - today).days

        urgency = urgency_for(days_left)
        if case.is_urgent:
            urgency = "critical"

        steps = [
            "Request external review in writing. Your denial letter is legally required "
            "to include instructions. If it does not, that is itself a compliance "
            "failure worth reporting.",
            "Include your doctor's letter of medical necessity addressing the plan's "
            "stated reason directly.",
            "Attach the objective evidence the reviewers in cases like yours responded "
            "to. We will show you what that is.",
        ]
        if case.is_urgent:
            steps.insert(0, "Ask for an EXPEDITED review. If waiting would seriously "
                            "harm you, the decision must come within 72 hours.")
        if case.plan_type == "employer_self_funded":
            steps.append("Your plan is self-funded, so your state does not regulate it. "
                         "You still have federal external review rights and the decision "
                         "is still binding. A lot of people wrongly believe they have no "
                         "options here.")

        expl = (
            "Your denial is based on a clinical judgment, which is exactly what an "
            "independent reviewer has the authority to overturn. If they rule in your "
            "favor, your plan is legally required to cover the service and cannot "
            "appeal it."
        )
        if urgency == "expired":
            expl += (" Our estimated deadline has passed, but estimates are not "
                     "authoritative. Check your letter and call your regulator today, "
                     "because exceptions exist.")

        result_caveats = caveats + [
            "Deadlines here are estimates based on state and federal rules. The "
            "date on your denial letter is the authority."
        ]
        if not deadline_verified and deadline is not None:
            result_caveats.append(
                "We haven't individually verified your state's deadline, so we're "
                "showing the conservative federal floor. Your state may allow longer."
            )

        return TriageResult(
            route=Route.EXTERNAL_REVIEW,
            headline="You are eligible for independent external review.",
            explanation=expl,
            next_steps=steps,
            deadline=deadline,
            days_left=days_left,
            deadline_note=note,
            deadline_verified=deadline_verified,
            warning=warning,
            urgency=urgency,
            eligible_for_prediction=True,
            caveats=result_caveats,
        )

    # -- Fallback ------------------------------------------------------------
    return TriageResult(
        route=Route.NEEDS_INTERNAL_FIRST,
        headline="We need one more detail from your denial letter.",
        explanation=(
            "The route depends on the exact wording your plan used. Look for a phrase "
            "like 'not medically necessary', 'does not meet clinical criteria', "
            "'experimental or investigational', 'lower level of care', or 'not a "
            "covered benefit'."
        ),
        next_steps=["Find the stated reason on your denial letter and answer again."],
        caveats=caveats,
    )


# ---------------------------------------------------------------------------
# Tests. These encode the real cases we researched.
# ---------------------------------------------------------------------------


def _run_tests():
    T = date(2026, 8, 11)
    passed = failed = 0

    def check(name, got, want):
        nonlocal passed, failed
        if got == want:
            passed += 1
            print(f"  PASS  {name}")
        else:
            failed += 1
            print(f"  FAIL  {name}\n          got  {got}\n          want {want}")

    print("\nTRIAGE TESTS (each one encodes a real case we found)\n")

    # r/MedicalBill: Medicaid patient, inpatient-vs-observation denial.
    # Correct answer was "do nothing".
    r = triage(Case(plan_type="medicaid", denial_language="level_of_care"), T)
    check("Medicaid inpatient/observation -> not billable", r.route, Route.NOT_BILLABLE)

    # r/HealthInsurance: breast pump, told wrong info by two reps.
    # Was rejected from external review as an administrative denial.
    r = triage(Case(plan_type="marketplace", denial_language="admin_error"), T)
    check("Misinformation by rep -> provider/regulator, not appeal",
          r.route, Route.PROVIDER_BILLING)

    # r/HealthInsurance: labor diverted to out-of-network hospital.
    # IRO said "not a medical review".
    r = triage(Case(plan_type="employer_fully_insured", denial_language="out_of_network"), T)
    check("Out-of-network delivery -> No Surprises Act", r.route, Route.SURPRISE_BILLING)

    # r/HealthInsurance: telehealth CPT code not recognized.
    r = triage(Case(denial_language="coding_error"), T)
    check("Coding error -> provider billing", r.route, Route.PROVIDER_BILLING)

    # Fertility bloodwork: "Your benefits don't cover this kind of care."
    r = triage(Case(denial_language="not_covered_benefit"), T)
    check("Flat exclusion -> exclusion route", r.route, Route.PLAN_EXCLUSION)

    # r/Autism_Parenting: ABA denied as not medically necessary, no appeal yet.
    r = triage(Case(plan_type="employer_fully_insured", state="CA",
                    denial_language="medical_necessity", filed_internal_appeal=False), T)
    check("ABA denial, no internal appeal -> internal first",
          r.route, Route.NEEDS_INTERNAL_FIRST)
    check("  ...but still worth predicting", r.eligible_for_prediction, True)

    # Same case, internal appeal exhausted, denied 30 days ago in California.
    r = triage(Case(plan_type="employer_fully_insured", state="CA",
                    denial_language="medical_necessity", filed_internal_appeal=True,
                    internal_appeal_decided=True,
                    final_denial_date=date(2026, 7, 12)), T)
    check("ABA, internal done, CA -> external review", r.route, Route.EXTERNAL_REVIEW)
    # Calendar-month math: July 12 + 6 months = January 12, the same
    # day-of-month, not a raw 183-day count (which lands a day early).
    check("  ...CA deadline is 6 calendar months out", r.deadline, date(2027, 1, 12))
    check("  ...days left", r.days_left, 154)
    check("  ...urgency normal", r.urgency, "normal")

    # New York, denied 100 days ago. 4-month window, so it's getting tight.
    r = triage(Case(plan_type="hmo", state="NY", denial_language="medical_necessity",
                    filed_internal_appeal=True, final_denial_date=date(2026, 5, 3)), T)
    # May 3 + 4 calendar months = September 3, not the raw 122-day count.
    check("NY deadline is 4 calendar months out", r.deadline, date(2026, 9, 3))
    check("  ...23 days left, flagged as soon (not yet critical)", r.days_left, 23)
    check("  ...urgency 'soon'", r.urgency, "soon")

    # Expired.
    r = triage(Case(state="CA", denial_language="medical_necessity",
                    filed_internal_appeal=True, final_denial_date=date(2025, 1, 1)), T)
    check("Long-past denial -> expired", r.urgency, "expired")

    # Self-funded ERISA: still eligible, and we say so.
    r = triage(Case(plan_type="employer_self_funded", denial_language="experimental",
                    filed_internal_appeal=True, final_denial_date=date(2026, 6, 1)), T)
    check("Self-funded ERISA -> still external review", r.route, Route.EXTERNAL_REVIEW)
    check("  ...and we tell them their rights survive",
          any("self-funded" in s for s in r.next_steps), True)
    check("  ...federal 4-calendar-month floor when no state given",
          r.deadline, date(2026, 10, 1))
    check("  ...unverified, no state given", r.deadline_verified, False)

    # -- 50-state wiring: state_data.py drives routing for every jurisdiction --

    # Ohio runs its own external review process but we haven't verified its
    # deadline, so it gets the conservative federal floor, no FERP warning.
    r = triage(Case(state="OH", denial_language="medical_necessity",
                    filed_internal_appeal=True, final_denial_date=date(2026, 6, 1)), T)
    check("Ohio -> federal 4-month floor (unverified)", r.deadline, date(2026, 10, 1))
    check("  ...unverified", r.deadline_verified, False)
    check("  ...no FERP warning (Ohio runs its own process)", r.warning, None)

    # Texas has no compliant state process, so it uses the federal process --
    # which CMS says is temporarily unavailable as of July 2026. Must warn.
    r = triage(Case(state="TX", denial_language="medical_necessity",
                    filed_internal_appeal=True, final_denial_date=date(2026, 6, 1)), T)
    check("Texas -> federal 4-month floor", r.deadline, date(2026, 10, 1))
    check("  ...FERP outage warning shown", r.warning is not None, True)

    # A territory on the federal process gets the same warning.
    r = triage(Case(state="GU", denial_language="medical_necessity",
                    filed_internal_appeal=True, final_denial_date=date(2026, 6, 1)), T)
    check("Guam -> FERP outage warning shown", r.warning is not None, True)

    # CA and NY are the only verified deadlines and never get the FERP warning
    # (both run their own state process).
    r = triage(Case(state="CA", denial_language="medical_necessity",
                    filed_internal_appeal=True, final_denial_date=date(2026, 7, 12)), T)
    check("CA deadline is verified", r.deadline_verified, True)
    check("  ...and carries no FERP warning", r.warning, None)

    r = triage(Case(state="NY", denial_language="medical_necessity",
                    filed_internal_appeal=True, final_denial_date=date(2026, 5, 3)), T)
    check("NY deadline is verified", r.deadline_verified, True)
    check("  ...and carries no FERP warning", r.warning, None)

    # -- Month-length edge case: "N months later" isn't a fixed day count --
    # October has 31 days; February doesn't. A denial on Oct 31 plus 4
    # calendar months must land on Feb 28 (2026 is not a leap year), not
    # "March 3" (what a naive 122-day count would produce) and not error out.
    r = triage(Case(state="TX", denial_language="medical_necessity",
                    filed_internal_appeal=True, final_denial_date=date(2025, 10, 31)), T)
    check("Oct 31 + 4 months clamps to Feb 28 (non-leap year)",
          r.deadline, date(2026, 2, 28))

    # Same edge case against a verified state's deadline (CA, 6 months):
    # Oct 31 + 6 months = April 30, since April has no 31st.
    r = triage(Case(state="CA", denial_language="medical_necessity",
                    filed_internal_appeal=True, final_denial_date=date(2025, 10, 31)), T)
    check("Oct 31 + 6 months clamps to Apr 30 (CA)", r.deadline, date(2026, 4, 30))

    # And in a leap year, Feb 29 is a valid clamp target.
    r = triage(Case(state="TX", denial_language="medical_necessity",
                    filed_internal_appeal=True, final_denial_date=date(2027, 10, 31)), T)
    check("Oct 31 + 4 months clamps to Feb 29 in a leap year",
          r.deadline, date(2028, 2, 29))

    # Urgent case gets expedited language.
    r = triage(Case(state="CA", denial_language="medical_necessity",
                    filed_internal_appeal=True, final_denial_date=date(2026, 8, 1),
                    is_urgent=True), T)
    check("Urgent -> critical + expedited step", r.urgency, "critical")
    check("  ...expedited mentioned first",
          "EXPEDITED" in r.next_steps[0], True)

    # Every result carries the disclaimer.
    check("Disclaimer always present", all(DISCLAIMER in triage(c, T).caveats for c in [
        Case(plan_type="medicaid", denial_language="level_of_care"),
        Case(denial_language="coding_error"),
        Case(denial_language="not_covered_benefit"),
        Case(state="CA", denial_language="medical_necessity", filed_internal_appeal=True),
        Case(),
    ]), True)

    print(f"\n  {passed} passed, {failed} failed\n")
    return failed == 0


if __name__ == "__main__":
    import sys
    sys.exit(0 if _run_tests() else 1)
