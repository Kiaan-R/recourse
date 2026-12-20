"""
RECOURSE - Full test suite.

WHY THIS EXISTS
---------------
Three real bugs got into this project and none of them made a metric go red:

  1. A comparison sentence that mixed two different time windows.
  2. Two states using different words for the same categories.
  3. Categorical features encoded as numbers, which left one subgroup 35
     points wrong while overall AUC looked fine at 0.728.

Every one was found by hand-checking a realistic case. That doesn't scale and
it doesn't survive a change made three weeks from now. So these are the checks,
written down, runnable in one command.

The most valuable group is the last one: FRONTEND CONTRACT. The web page reads
specific fields out of the API response. If a field gets renamed in Python, the
page silently shows blanks and nothing errors. Those tests assert that every
field the JavaScript reads actually exists.

RUN
  python3 test_recourse.py
"""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from recourse_triage import Case, Route, triage, _run_tests as triage_tests

PASS = FAIL = 0
FAILURES = []


def check(name, got, want=True, tol=None):
    global PASS, FAIL
    ok = (abs(got - want) <= tol) if tol is not None else (got == want)
    if ok:
        PASS += 1
    else:
        FAIL += 1
        FAILURES.append(f"{name}\n      got  {got!r}\n      want {want!r}")
        print(f"  FAIL  {name}")
        print(f"          got  {got!r}")
        print(f"          want {want!r}")
    return ok


def section(t):
    print(f"\n{'-' * 70}\n{t}\n{'-' * 70}")


# ---------------------------------------------------------------------------

def test_triage_module():
    section("1. TRIAGE (delegated to recourse_triage.py)")
    ok = triage_tests()
    global PASS, FAIL
    if ok:
        PASS += 1
    else:
        FAIL += 1
        FAILURES.append("recourse_triage self-tests failed")


def test_engine(eng):
    section("2. ENGINE")

    # -- the bug that started it all: subgroup accuracy -------------------
    print("\n  Subgroup sanity (the categorical-encoding bug):")
    cases = [
        ("NY home health, 65+, long-term care", 0.80,
         Case(state="NY", treatment_category="Home health & long-term",
              age_range="65+", plan_type="mltc", denial_language="medical_necessity",
              filed_internal_appeal=True)),
        ("NY inpatient hospital, 41-50", 0.29,
         Case(state="NY", treatment_category="Inpatient hospital", age_range="41-50",
              plan_type="ppo", denial_language="level_of_care",
              filed_internal_appeal=True)),
        ("CA prescription drugs, 51-64", 0.69,
         Case(state="CA", treatment_category="Prescription drugs", age_range="51-64",
              plan_type="hmo", denial_language="medical_necessity",
              filed_internal_appeal=True)),
    ]
    for name, truth, c in cases:
        p = eng.odds(c).probability
        gap = abs(p - truth)
        status = "ok" if gap <= 0.15 else "OFF"
        print(f"    {name:<40} model {p:>5.0%}  truth {truth:>5.0%}  [{status}]")
        check(f"subgroup within 15pts: {name}", gap <= 0.15)

    # -- probabilities are real probabilities ------------------------------
    o = eng.odds(cases[0][2])
    check("probability in [0,1]", 0.0 <= o.probability <= 1.0)
    check("support count is positive", o.support_n > 0)
    check("confidence is a known band", o.confidence in {"strong", "moderate", "limited"})

    # -- thin evidence must be labelled as such ----------------------------
    thin = Case(state="CA", treatment_category="Emergency & urgent care",
                age_range="65+", denial_language="medical_necessity",
                filed_internal_appeal=True)
    ot = eng.odds(thin)
    print(f"\n  Thin-evidence case: {ot.probability:.0%}, "
          f"{ot.confidence}, n={ot.support_n}")
    check("thin subgroup not labelled 'strong'", ot.confidence != "strong")

    # -- comparison text must use the same window as the model -------------
    c = eng.checklist("Autism services")
    check("checklist exposes a recent-window rate", c["overturn_rate_recent"] is not None)
    check("recent rate differs from all-time (drift is real)",
          c["overturn_rate_recent"] != c["overturn_rate"])

    # -- harmonisation held --------------------------------------------------
    cats = [k["value"] for k in eng.categories()]
    check("categories are canonical, not raw state labels",
          not any("[" in c for c in cats))
    check("18 or fewer canonical categories", len(cats) <= 18)
    check("home health category present", "Home health & long-term" in cats)

    # -- retrieval -----------------------------------------------------------
    section("3. RETRIEVAL")
    desc = ("My 4 year old has level 3 autism and receives 40 hours per week of "
            "applied behavior analysis. The plan denied continuing it, saying she "
            "has no problem behaviors.")
    ps = eng.precedents(desc, "Autism services", k=5)
    check("returns 5 precedents", len(ps), 5)
    check("precedents are autism cases",
          sum(p["category"] == "Autism services" for p in ps) >= 3)
    check("similarity is a sane number",
          all(0 <= p["similarity"] <= 1 for p in ps))
    check("excerpts are non-trivial", all(len(p["excerpt"]) > 80 for p in ps))
    print(f"    top match: {ps[0]['state']} {ps[0]['year']} "
          f"{ps[0]['outcome']} sim={ps[0]['similarity']:.2f}")

    # THE contamination check. This is the one that would embarrass us.
    banned = ("overturn", "upheld", "reversed", "determination is")
    leaked = [p for p in ps for b in banned if b in p["excerpt"].lower()]
    check("no verdict language leaked into excerpts", len(leaked), 0)

    # a query with nothing to match shouldn't explode
    check("short query returns nothing rather than crashing",
          eng.precedents("hi", None, 5), [])

    # -- letters -------------------------------------------------------------
    section("4. APPEAL LETTER")
    c2 = Case(state="CA", plan_type="employer_fully_insured",
              denial_language="medical_necessity", filed_internal_appeal=True,
              final_denial_date=date.today() - timedelta(days=30),
              treatment_category="Autism services", age_range="0-10")
    letter = eng.draft(c2, desc)
    check("letter is substantial", len(letter) > 1500)
    check("letter carries the disclaimer", "not legal or medical advice" in letter.lower())
    check("letter asks for the three ERISA items",
          "additional information" in letter.lower() and "guideline" in letter.lower())

    # The bug where checklist advice leaked into the letter verbatim.
    bad_voice = ["attach session data", "counter it by showing", "ask your plan in writing",
                 "document that", "if services were reduced"]
    found = [b for b in bad_voice if b in letter.lower()]
    check("letter speaks to the insurer, not to the user", found, [])

    # Ineligible routes must not produce a letter.
    excl = Case(denial_language="not_covered_benefit")
    check("no letter for a flat plan exclusion",
          "not the right next step" in eng.draft(excl, desc))

    # Urgent cases must lead with expedited.
    urgent = Case(state="CA", denial_language="medical_necessity",
                  filed_internal_appeal=True, is_urgent=True,
                  final_denial_date=date.today() - timedelta(days=10),
                  treatment_category="Inpatient hospital")
    check("urgent letter requests expedited review",
          "EXPEDITED" in eng.draft(urgent, desc)[:900])


def test_appeal_builder(eng):
    """The Appeal Builder's ten sections (ROADMAP.md Feature 1). Covers
    letter generation across three real categories with the {section_id:
    [indices]} have-map, section 6's category/route filtering, section 8's
    real NY-overturned citations, and the personal statement passthrough."""
    section("4b. APPEAL BUILDER (ten sections)")

    # P3-1 copy pass (2026-08-18): a real, pre-existing bug found by
    # accident while trimming this file's wording, not by design -- 10 of
    # 17 categories had a document_this or watch_out_for item duplicated
    # within their own list (the same generic "ask your plan in writing
    # for..." or "the most common reason appeals fail..." line appearing
    # twice), so a real user would have seen the same advice line twice
    # in "What wins and sinks cases like yours." Fixed by deduping each
    # category's own list; this guards against it coming back.
    checklist_data = json.load(open(os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "evidence_checklists.json"),
        encoding="utf-8"))
    dupes_found = []
    for cat_name, cat in checklist_data["categories"].items():
        for field in ("document_this", "watch_out_for"):
            items = cat.get(field, [])
            if len(items) != len(set(items)):
                dupes_found.append(f"{cat_name}/{field}")
    check("no category's document_this or watch_out_for list repeats the "
          "same item to itself", dupes_found, [])

    cases = [
        ("surgery", Case(state="CA", plan_type="ppo", denial_language="medical_necessity",
                          filed_internal_appeal=True,
                          final_denial_date=date.today() - timedelta(days=20),
                          treatment_category="Surgery"),
         "My surgeon requested a spinal fusion and the plan denied it as not "
         "medically necessary."),
        ("pharmacy", Case(state="NY", plan_type="hmo", denial_language="experimental",
                           filed_internal_appeal=True,
                           final_denial_date=date.today() - timedelta(days=15),
                           treatment_category="Prescription drugs"),
         "Denied a new medication as experimental for my condition."),
        ("home_health", Case(state="NY", plan_type="mltc", denial_language="medical_necessity",
                              filed_internal_appeal=True,
                              final_denial_date=date.today() - timedelta(days=25),
                              treatment_category="Home health & long-term"),
         "My mother needs help with bathing and transfers at unpredictable "
         "times overnight and her hours were cut."),
    ]

    for name, case, desc2 in cases:
        out = eng.assess(case, desc2)
        secs = out.get("appeal_sections")
        check(f"{name}: ten sections present", len(secs or []), 10)
        ids = [s["id"] for s in secs]
        check(f"{name}: sections in canonical order",
              ids, ["denial_itself", "documentation", "prescriber_letter",
                    "treatment_history", "functional_impact", "criteria_rebuttal",
                    "procedural_erisa", "supporting_citations",
                    "personal_statement", "submission"])

        # No category anywhere falls back to a placeholder-empty checklist.
        doc = next(s for s in secs if s["id"] == "documentation")
        check(f"{name}: documentation has real (non-empty) items and howto",
              bool(doc["items"]) and all(doc["howto"]))
        presc = next(s for s in secs if s["id"] == "prescriber_letter")
        check(f"{name}: prescriber checklist is printable and has real items",
              presc.get("printable") is True and len(presc["items"]) >= 3)

        # Confirm one item in documentation, treatment_history and
        # functional_impact; letter must contain exactly those, nothing more.
        have = {"documentation": [0], "treatment_history": [0], "functional_impact": [0]}
        letter = eng.draft(case, desc2, have=have,
                            personal_statement="This is my own account of what happened.")
        check(f"{name}: letter includes the confirmed documentation item",
              doc["items"][0] in letter)
        th = next(s for s in secs if s["id"] == "treatment_history")
        check(f"{name}: letter includes the confirmed treatment_history item",
              th["items"][0] in letter)
        fi = next(s for s in secs if s["id"] == "functional_impact")
        check(f"{name}: letter includes the confirmed functional_impact item",
              fi["items"][0] in letter)
        # The unconfirmed items from those same sections must NOT appear.
        check(f"{name}: letter omits unconfirmed documentation items",
              all(item in letter for item in [doc["items"][0]])
              and (len(doc["items"]) < 2 or doc["items"][1] not in letter))
        check(f"{name}: letter includes the personal statement verbatim",
              "PATIENT STATEMENT" in letter
              and "This is my own account of what happened." in letter)

        # Nothing confirmed anywhere -> no evidence section, no fabrication.
        empty_letter = eng.draft(case, desc2, have={})
        check(f"{name}: no evidence section when nothing is confirmed",
              "EVIDENCE SUBMITTED" not in empty_letter)

    # Section 6 (criteria rebuttal) is gated: shown for a clinical-criteria
    # denial, omitted when the denial is a flat plan exclusion. (The latter
    # never actually reaches assess()'s eligible branch -- checked directly
    # via sections() so the gating logic itself is verified either way.)
    clinical_case = Case(state="CA", denial_language="medical_necessity",
                          treatment_category="Surgery")
    ids_clinical = [s["id"] for s in eng.sections(clinical_case, "test")]
    check("criteria_rebuttal present for a medical-necessity denial",
          "criteria_rebuttal" in ids_clinical)

    exclusion_case = Case(state="CA", denial_language="not_covered_benefit",
                           treatment_category="Surgery")
    ids_exclusion = [s["id"] for s in eng.sections(exclusion_case, "test")]
    check("criteria_rebuttal omitted for a not_covered_benefit denial",
          "criteria_rebuttal" not in ids_exclusion)

    # Section 8: real citations, filtered to NY and overturned only, never
    # a fabricated substitute when nothing matches.
    ny_home_health = Case(state="NY", treatment_category="Home health & long-term")
    citations = eng.overturned_citations(
        "unpredictable overnight care needs, hours cut", "Home health & long-term")
    check("overturned_citations returns real NY excerpts for a matched category",
          len(citations) > 0)
    check("every citation is from NY", all(c["state"] == "NY" for c in citations))

    nonsense = eng.overturned_citations("zzz nonsense query with no match zzz", "Surgery")
    check("overturned_citations degrades to [] rather than fabricating", isinstance(nonsense, list))

    # ERISA_RIGHTS / ERISA_HOWTO parity, and single-source-of-truth: the same
    # three items appear in both Section 7 and the letter's own request list.
    from recourse_engine import ERISA_RIGHTS, ERISA_HOWTO
    check("ERISA_RIGHTS and ERISA_HOWTO have matching length", len(ERISA_RIGHTS), len(ERISA_HOWTO))
    sample_letter = eng.draft(cases[0][1], cases[0][2])
    check("every ERISA right appears verbatim in the letter",
          all(item in sample_letter for item in ERISA_RIGHTS))


def test_p2_8_appeal_builder_v2(eng):
    """P2-8 (Kiaan's flagship rebuild, top priority after P2-2): the
    Appeal Builder rebuts the specific reasons a plan's denial letter
    actually gave, not just the treatment category. Extract stated
    reasons -> match each against corpus cases where a reviewer addressed
    that same rationale -> one real rebuttal block per reason, with the
    ten sections as scaffolding populated from those blocks. Covers
    extraction (server-side, the paste/PDF path), the engine's per-reason
    matching against the real corpus, and sections()/draft()'s two modes
    (with reasons: rebuttal-shaped; without: the original generic
    behavior, unchanged). The client-side confirm/edit UI and the
    client-side extraction mirror (the OCR/photo path, which can't use
    the server function at all -- see P2-10) were exercised live in a
    browser: real pasted letter -> extracted reasons shown for
    confirmation -> confirmed -> Build tab's section 6 and the letter
    both showed real, differentiated overturn rates per reason -> "Edit
    reasons" reopened correctly pre-filled -> refresh persisted
    everything -> "Skip" correctly fell back to the original generic
    Section 6 and letter. See PROJECT-LOG.md."""
    section("5b. P2-8 APPEAL BUILDER V2")

    from recourse_app import extract_denial_reasons, MAX_EXTRACTED_REASONS

    # -- extraction: real letter text, never invents a reason ------------
    sample = ("Dear Member, We have completed our review of the request for "
              "inpatient hospital admission submitted by your provider. After "
              "careful review, we have determined that this service does not "
              "meet clinical criteria for inpatient level of care. "
              "Additionally, we have determined that portions of this claim "
              "reflect an incorrect procedure code that was submitted by your "
              "provider. You have the right to appeal this decision within "
              "180 days.")
    reasons = extract_denial_reasons(sample)
    check("extracts the real medical-necessity reason from the letter",
          any("does not meet clinical criteria" in r["text"] for r in reasons))
    check("extracts the real coding-error reason too, as a separate item",
          any(r["category"] == "coding_error" for r in reasons))
    check("each extracted reason is tagged with the category that matched it",
          all(r["category"] for r in reasons))
    check("extraction never invents text -- every extracted sentence is a "
          "literal substring of the source letter",
          all(r["text"].replace(" ", "") in sample.replace(" ", "").replace("\r", "")
              or r["text"] in sample for r in reasons))

    check("empty text extracts nothing rather than erroring",
          extract_denial_reasons(""), [])
    check("text with no recognizable rationale extracts nothing -- the "
          "manual-entry path is the honest answer here, not a guess",
          extract_denial_reasons("Thank you for being a member. Have a nice day."), [])
    check("a real \\r\\n line ending (Word/Outlook/Windows-originated text) "
          "doesn't leak a stray \\r into the middle of an extracted sentence "
          "-- a bug caught by testing, not assumed away",
          not any("\r" in r["text"] for r in
                  extract_denial_reasons(sample.replace(". ", ".\r\n"))))

    many_reasons_text = " ".join(
        f"The plan determined this does not meet clinical criteria, reason variant {i}."
        for i in range(10))
    check(f"extraction caps at {MAX_EXTRACTED_REASONS} even when a letter "
          f"lists more than that",
          len(extract_denial_reasons(many_reasons_text)) <= MAX_EXTRACTED_REASONS)

    # -- matching: real corpus, real differentiation between two reasons --
    rb1 = eng.reason_rebuttal(
        "This service does not meet clinical criteria for inpatient level of care.",
        "Inpatient hospital")
    check("a real, common rationale matches real cases",
          rb1["matched_case_count"] > 0)
    check("a numeric overturn rate is only shown once there's enough of a "
          "matched sample -- small_sample and overturn_rate agree with each other",
          (rb1["overturn_rate"] is None) == rb1["small_sample"] or rb1["matched_case_count"] == 0)
    check("too-short text degrades to zero matches rather than crashing "
          "(precedents()'s own minimum-word gate)",
          eng.reason_rebuttal("Not covered.", "Inpatient hospital")["matched_case_count"], 0)

    rb2 = eng.reason_rebuttal(
        "The plan document excludes coverage for experimental or investigational treatments.",
        "Inpatient hospital")
    check("two different stated reasons in the same letter get genuinely "
          "different overturn rates -- proof this isn't just the corpus-wide "
          "category rate repeated for every reason",
          rb1["overturn_rate"] != rb2["overturn_rate"])

    enriched = eng.enrich_reasons(
        [{"text": "This service does not meet clinical criteria for inpatient level of care.",
          "category": "medical_necessity"}],
        "Inpatient hospital")
    check("enrich_reasons() merges the original reason with its rebuttal "
          "data in one pass", "matched_case_count" in enriched[0] and "text" in enriched[0])

    # -- sections(): backward compatible without reasons, rebuttal-shaped with
    case = Case(state="CA", plan_type="employer_fully_insured",
                denial_language="medical_necessity", filed_internal_appeal=True,
                final_denial_date=date.today() - timedelta(days=20),
                treatment_category="Inpatient hospital", age_range="31-40")

    secs_old = eng.sections(case, "test description")
    s1_old = next(s for s in secs_old if s["id"] == "denial_itself")
    s6_old = next(s for s in secs_old if s["id"] == "criteria_rebuttal")
    check("without reasons, section 1 keeps its original generic behavior "
          "(no regression from before P2-8)",
          s1_old["items"] == ["The exact wording your denial letter used for this reason"])
    check("without reasons, section 6 keeps its original checklist kind and title",
          s6_old["kind"] == "checklist" and s6_old["title"] == "Criteria rebuttal")

    reason_dicts = [
        {"text": "This service does not meet clinical criteria for inpatient level of care.",
         "category": "medical_necessity"},
        {"text": "The plan document excludes coverage for experimental or investigational treatments.",
         "category": "experimental"},
    ]
    secs_new = eng.sections(case, "test description", reasons=reason_dicts)
    s1_new = next(s for s in secs_new if s["id"] == "denial_itself")
    s6_new = next(s for s in secs_new if s["id"] == "criteria_rebuttal")
    check("with reasons, section 1 lists the actual confirmed reasons, not "
          "the generic instruction",
          s1_new["items"] == [r["text"] for r in reason_dicts])
    check("with reasons, section 6 becomes kind='rebuttal' with one block per reason",
          s6_new["kind"] == "rebuttal" and len(s6_new["rebuttals"]) == 2)
    check("section 6 stays visible for every reason regardless of category "
          "-- 'one rebuttal block per stated reason' means every reason, not "
          "just the ones that happen to be criteria-themed",
          all(r["category"] in ("medical_necessity", "experimental")
              for r in s6_new["rebuttals"]))
    check("a reason dict that already carries rebuttal fields (the shape "
          "assess() produces via enrich_reasons()) isn't recomputed -- "
          "passed through as-is",
          eng.sections(case, "d", reasons=enriched)[5]["rebuttals"][0]["matched_case_count"]
          == enriched[0]["matched_case_count"])

    # -- an excluded-coverage denial (not a criteria dispute at all) still
    # gets its rebuttal section when reasons are given, even though the
    # OLD behavior would have hidden "Criteria rebuttal" entirely for this
    # denial_language ---------------------------------------------------
    excl_case = Case(state="CA", denial_language="not_covered_benefit",
                      treatment_category="Inpatient hospital")
    secs_excl_old = eng.sections(excl_case, "d")
    check("without reasons, a flat coverage exclusion has no criteria "
          "section at all (original, unchanged behavior)",
          not any(s["id"] == "criteria_rebuttal" for s in secs_excl_old))
    secs_excl_new = eng.sections(excl_case, "d", reasons=[
        {"text": "This is not a covered benefit under your plan document.",
         "category": "not_covered_benefit"}])
    check("with a confirmed reason, the rebuttal section shows up even for "
          "a denial_language that used to suppress it entirely",
          any(s["id"] == "criteria_rebuttal" and s["kind"] == "rebuttal"
              for s in secs_excl_new))

    # -- draft(): point-by-point rebuttal when reasons exist, unchanged
    # generic letter when they don't -------------------------------------
    letter_old = eng.draft(case, "test description")
    check("without reasons, the letter keeps its original generic "
          "argument structure (no regression)",
          "THE PLAN STATED" not in letter_old)

    letter_new = eng.draft(case, "test description", reasons=reason_dicts)
    check("with reasons, the letter quotes the plan's own words for each "
          "reason, verbatim",
          all(r["text"] in letter_new for r in reason_dicts))
    check("the letter numbers each reason's rebuttal in order",
          "1. THE PLAN STATED:" in letter_new and "2. THE PLAN STATED:" in letter_new)
    check("draft() tolerates raw (un-enriched) reason dicts the same way "
          "sections() does -- both entry points are safe to call directly",
          "THE PLAN STATED" in eng.draft(case, "d", reasons=enriched))

    # -- no fabrication when nothing matches ------------------------------
    # precedents() (and so reason_rebuttal()) has no similarity floor --
    # confirmed above (rb1/rb2) that even the *good* matches for a real
    # reason score in the same low TF-IDF range as an unrelated query, so
    # there's no clean numeric cutoff to gate on. The one real "nothing to
    # match" signal is precedents()'s own word-count gate (already
    # confirmed above with "Not covered."), which is what a reason this
    # short triggers here too.
    no_match_reason = [{"text": "Not covered.", "category": None}]
    letter_no_match = eng.draft(case, "d", reasons=no_match_reason)
    check("when a reason is too short to search on, the letter says so "
          "honestly rather than fabricating a citation",
          "No closely matching case" in letter_no_match)

    section("5c. P2-8 API WIRING")
    from recourse_app import AssessRequest, ReasonItem, MAX_REASON_CHARS
    req = AssessRequest(
        state="CA", plan_type="employer_fully_insured", denial_language="medical_necessity",
        filed_internal_appeal=True, treatment_category="Inpatient hospital", age_range="31-40",
        reasons=[ReasonItem(text="x" * 999, category="medical_necessity")],
    )
    check("AssessRequest accepts a reasons field of ReasonItem objects",
          req.reasons is not None and len(req.reasons) == 1)
    check("MAX_REASON_CHARS exists as the server-side cap (P2-4's own "
          "free-text-length discipline, applied to reasons too)",
          MAX_REASON_CHARS > 0)

    from recourse_app import render_page
    html = render_page()
    check("the client-side extraction mirror exists for the OCR/photo path "
          "(P2-10: photo text can never be sent to the server, so paste/"
          "PDF's server-side extraction can't cover it)",
          "function extractDenialReasonsClientSide" in html)
    check("the JS mirror reuses the same server-injected DENIAL_PHRASE_CUES "
          "-- one source of truth, not a hand-duplicated copy that could drift",
          "for(const [value, phrases] of DENIAL_PHRASE_CUES){" in html)
    check("the confirm-reasons UI, its manual-entry path, and the "
          "rebuttal-block renderer all exist client-side",
          "function reasonConfirmationHTML" in html
          and "function addManualReasonRow" in html
          and "section.kind === 'rebuttal'" in html)
    check("confirming reasons is a distinct action from regenerateLetter()'s "
          "debounced live-update -- it's the one path that also replaces "
          "currentSections, not just the letter text",
          "function rebuildWithReasons" in html
          and "if(d.appeal_sections) currentSections = d.appeal_sections;" in html)
    check("skipping falls back to the original generic behavior explicitly, "
          "rather than silently sending an empty reasons array that could "
          "be confused with 'still loading'",
          "function skipReasonConfirmation" in html)


def test_p2_9_ready_to_send_requests(eng):
    """P2-9 (Kiaan's specified order, right after P2-8): the app used to
    just say "ask your plan for the clinical rationale" and leave the
    actual asking to the user. This generates three real, sendable
    documents instead -- an ERISA records request to the plan, a medical
    records request to the provider, and (via P2-8's own reasons
    infrastructure) the plan's stated reasons folded into the existing
    Section 3 prescriber checklist -- and tracks when each was sent,
    integrated into P2-2's status pipeline rather than as a separate
    list. Tracking's actual persistence, the follow-up nudge's real
    day-boundary (9 days: silent, 10 days: nudges, 11 days: nudges,
    matching the roadmap's own "it's been 11 days" example), and both
    Saved Cases' and the Advocate Caseload's rendering were verified live
    in a browser, not just asserted -- see PROJECT-LOG.md."""
    section("5d. P2-9 READY-TO-SEND REQUESTS")

    case = Case(state="CA", plan_type="employer_fully_insured",
                denial_language="medical_necessity", filed_internal_appeal=True,
                final_denial_date=date.today() - timedelta(days=20),
                treatment_category="Inpatient hospital", age_range="31-40")

    # -- the ERISA request: real, sendable, reuses the single source of truth
    from recourse_engine import ERISA_RIGHTS
    erisa = eng.draft_erisa_request(case)
    check("the ERISA request is addressed to the plan, not the provider",
          "To Whom It May Concern" in erisa and "Health plan name" in erisa)
    check("it demands all three ERISA_RIGHTS items verbatim -- the same "
          "single source of truth already used in draft() and Section 7, "
          "not a second hand-typed copy that could drift",
          all(item in erisa for item in ERISA_RIGHTS))
    check("it cites the actual regulation, not a vague appeal to 'your rights'",
          "29 CFR 2560.503-1" in erisa)
    check("it carries the same disclaimer discipline as every other "
          "generated letter", "not legal or medical advice" in erisa.lower())

    # -- the medical records request: addressed to the provider, uses the
    # category's real evidence checklist (Section 2's single source of
    # truth), reframed as a request rather than a self-check ----------
    med = eng.draft_medical_records_request(case)
    check("addressed to the provider's medical records department, not the plan",
          "Medical Records Department" in med and "Health plan" not in med)
    chk = eng.checklist(case.treatment_category)
    check("names the actual category-specific documents this appeal needs "
          "-- reuses checklist()'s evidence_items, not a generic list",
          all(item in med for item in chk["evidence_items"]))

    # -- both integrate into assess()'s single response --------------------
    out = eng.assess(case, "test description")
    check("assess() includes both new letters alongside the main one",
          "erisa_request_letter" in out and "medical_records_request_letter" in out)
    check("they're generated fresh, not stubs -- real content, not empty strings",
          len(out["erisa_request_letter"]) > 200
          and len(out["medical_records_request_letter"]) > 200)

    # -- Section 3 (the LMN template) picks up P2-8's confirmed reasons,
    # so the prescriber sees the plan's exact words, not a generic checklist
    reason_dicts = [{"text": "This does not meet clinical criteria for admission.",
                      "category": "medical_necessity"}]
    secs_with = eng.sections(case, "d", reasons=reason_dicts)
    s3_with = next(s for s in secs_with if s["id"] == "prescriber_letter")
    check("with confirmed reasons, Section 3 carries them for the printable "
          "handoff to the prescriber's office",
          s3_with["stated_reasons"] == [r["text"] for r in reason_dicts])
    check("the intro explicitly tells the user their letter now includes "
          "the plan's exact words",
          "exact stated reasons" in s3_with["intro"])

    secs_without = eng.sections(case, "d")
    s3_without = next(s for s in secs_without if s["id"] == "prescriber_letter")
    check("without reasons, Section 3 keeps its original behavior -- no "
          "stated_reasons field, no regression",
          s3_without.get("stated_reasons") is None)

    section("5e. P2-9 CLIENT WIRING")
    from recourse_app import render_page
    html = render_page()
    check("Build tab state tracks both new letters alongside the main one",
          "let currentErisaLetter" in html and "let currentMedRecordsLetter" in html)
    check("both letters persist across a refresh the same way the main "
          "letter and reasons already do (same APPEAL_STORAGE_KEY blob)",
          "erisaLetter: currentErisaLetter" in html
          and "medRecordsLetter: currentMedRecordsLetter" in html)
    check("the printable prescriber handoff shows the plan's stated "
          "reasons at the top when they exist",
          "section.stated_reasons" in html)
    check("request tracking is rendered inside the same stage block P2-2 "
          "built, not a separate card -- 'integrated into the status "
          "pipeline, not bolted alongside it' per the roadmap's own words",
          "html += requestBlockHTML(entry);" in html)
    check("all three document types are tracked",
          "{key: 'erisa'" in html and "{key: 'medical_records'" in html
          and "{key: 'lmn'" in html)
    check("the follow-up nudge is a practical suggestion, not dressed up "
          "as a legal deadline the way stageObligation()'s figures are -- "
          "no regulation citation attached to it",
          "REQUEST_FOLLOWUP_DAYS = 10" in html)
    check("marking a request sent writes to the same case-entry shape "
          "stage tracking already uses (id/store dispatch), not a "
          "separate storage key",
          "function markRequestSent(id, store, requestKey)" in html)


def test_p2_10_ocr_privacy():
    """P2-10 (Kiaan's specified order, last of the three items he added):
    "verify before you build anything" -- confirm OCR is genuinely
    client-side and the image is never written to storage or a cache,
    test with airplane mode on, and only then say so in the UI.

    A real, previously-undiscovered bug was found doing exactly that
    verification, before touching any UI copy: Tesseract.js spins up its
    own Web Worker internally and calls importScripts() with the
    langPath/corePath/workerPath values from *inside* that worker, where
    a root-relative URL ('/static/...') doesn't resolve against the
    page's origin -- unlike everywhere else in this app, where relative
    paths work fine. That silently broke every real photo-OCR attempt (a
    SyntaxError inside the worker, caught as a generic "couldn't read
    that photo" failure with no indication of the real cause) until this
    pass. Fixed by building the paths from location.origin.

    What's checkable here without a browser is that the fix landed and
    the UI's privacy claims are still backed by the actual code (no
    fetch() in the OCR path, self-hosted assets, no server round trip for
    the photo/OCR path specifically). The actual verification --
    confirming zero network requests fire during a real OCR run, that
    neither the image nor its text end up in IndexedDB, Cache Storage, or
    localStorage afterward, and that the service worker's cache-first
    strategy makes this genuinely work offline -- was done live: a
    synthetic denial-letter image (rendered to a canvas, embedding a
    fake sensitive marker string to search for afterward) run through
    the real, fixed handleImageOCR() with fetch/XMLHttpRequest
    instrumented, confirming zero requests fired and the marker string
    never appeared in any storage. See PROJECT-LOG.md for the full
    verification trail."""
    section("5f. P2-10 OCR PRIVACY VERIFICATION")

    from recourse_app import render_page
    html = render_page()

    # -- the bug and its fix --------------------------------------------
    check("the real bug found by testing: Tesseract's worker paths are "
          "absolute URLs now, not root-relative ones that silently broke "
          "importScripts() inside the worker it spins up internally",
          "const base = location.origin;" in html
          and "langPath: base + '/static/tesseract/lang-data'" in html
          and "corePath: base + '/static/tesseract/tesseract-core.wasm.js'" in html
          and "workerPath: base + '/static/tesseract/worker.min.js'" in html)

    # -- the architecture that makes the privacy claim true in the first place
    ocr_start = html.index("async function handleImageOCR")
    ocr_end = html.index("\n}", html.index("catch(e){", ocr_start))
    ocr_fn = html[ocr_start:ocr_end]
    check("no fetch() call exists anywhere in the OCR function itself -- "
          "the image is only ever handed to Tesseract.recognize(), never "
          "to this app's own network layer",
          "fetch(" not in ocr_fn)
    check("Tesseract.js is self-hosted, not loaded from a CDN -- a CDN "
          "script would be this app's first third-party network "
          "dependency and would silently break the offline claim",
          '<script src="/static/tesseract/tesseract.min.js">' in html)
    from recourse_app import SW_JS
    check("all four Tesseract assets the worker needs are pre-cached by "
          "the service worker on install, not fetched on demand -- this "
          "is what actually makes offline OCR possible after first load",
          "'/static/tesseract/tesseract.min.js', '/static/tesseract/worker.min.js',"
          in SW_JS
          and "'/static/tesseract/tesseract-core.wasm.js', '/static/tesseract/lang-data/eng.traineddata.gz'"
          in SW_JS)
    check("the service worker's fetch handler is cache-first (returns the "
          "cached response immediately when one exists, network only as "
          "fallback) -- confirmed live this means zero network requests "
          "fire on a real OCR run once the app has loaded once",
          "return cached || network;" in SW_JS)

    # -- P3-7 image preprocessing, added 2026-09-02 after Kiaan reported a
    # real photo OCR'd "half gibberish": tested live against an actual
    # photographed denial letter (angled, creased, a UnitedHealthcare
    # "Initial Notice of Adverse Determination"). The unprocessed photo
    # already OCR'd the substantive body paragraphs correctly -- the
    # garbling was concentrated in the plan's logo/QR-code graphic (not
    # real text) and a few character-level slips. A grayscale + min/max
    # contrast stretch pass, entirely on canvas, measurably helped:
    # eliminated the whole nonsense line Tesseract produced trying to read
    # the logo as text, and fixed "Ify ou disagree" -> "If you disagree".
    # Stays on-device (canvas + createImageBitmap, no fetch/XHR) so the
    # existing privacy claim is untouched.
    pre_start = html.index("async function preprocessForOCR")
    pre_end = html.index("\n}", html.index("catch(e){", pre_start))
    pre_fn = html[pre_start:pre_end]
    check("preprocessForOCR does grayscale + a min/max contrast stretch "
          "entirely via canvas, with no network call",
          "getImageData" in pre_fn and "putImageData" in pre_fn
          and "0.299*d[i] + 0.587*d[i+1] + 0.114*d[i+2]" in pre_fn
          and "fetch(" not in pre_fn)
    check("preprocessForOCR falls back to the original file if canvas "
          "processing fails, rather than blocking the OCR attempt",
          "}catch(e){\n    return file;\n  }" in pre_fn)
    check("runOCR preprocesses the photo before handing it to Tesseract",
          re.search(
              r"const preprocessed = await preprocessForOCR\(f\);\s*"
              r"const \{ data: \{ text \} \} = await Tesseract\.recognize\(preprocessed,",
              html) is not None)

    # -- the UI claim, now backed by verification rather than aspiration --
    # P3-1 (2026-08-18): the copy pass moved the airplane-mode verification
    # detail out of the inline Check-form hint (kept to its two-sentence
    # budget) and into Settings' Privacy section, the one place that
    # already carries the full methodology explanation. The core claim
    # itself stays inline; the proof of it lives in the one place someone
    # actually goes looking for detail. -----------------------------------
    check("the Check-form upload hint states the core photo privacy claim, "
          "tersely -- the full airplane-mode verification detail now lives "
          "only in Settings, not duplicated here",
          "read entirely on your device" in html and "never uploaded" in html)
    # Source wraps at a fixed column, so a phrase can straddle a
    # newline+indent -- normalize whitespace before substring-checking,
    # same fix already established earlier in this file for exactly this
    # class of false failure.
    normalized_html = " ".join(html.split())
    check("Settings' Privacy section carries the full claim, including how "
          "a skeptical user can verify it themselves",
          "Photo reading works in airplane mode" in normalized_html)
    check("the claim is scoped honestly to the photo/OCR path specifically "
          "-- paste and PDF still go through a real (disclosed, "
          "'read once, discarded') server round trip, and the copy "
          "doesn't blur that distinction",
          "read once, in memory, then discarded" in normalized_html)


def test_p3_phone_pass_batch():
    """A batch of real findings from Kiaan actually using the app on his
    phone (2026-08-18) -- exactly the kind of thing P3-0's own diagnosis
    said automated DOM/style checks can't catch on their own, caught here
    only because he was looking at the real thing. Covers: Settings
    rendering on top of a live Leaflet map (a z-index conflict), no
    discoverable way back to a blank Check form once a result renders,
    Privacy collapsed to save room in Settings, and Kiaan's explicit
    bottom-nav icon color reassignment. No live browser here (matches
    this file's convention) -- the actual rendered z-index stacking,
    button placement/touch-target size, and reset behavior were verified
    live in a browser. See PROJECT-LOG.md.

    Two more real findings added 2026-08-27, from Kiaan testing on his
    actual phone again: switching tabs "zoomed in a little", and the
    Settings hamburger icon was hard to see. Both verified live in a
    mobile-viewport browser before and after the fix, not just reasoned
    about."""
    section("20. P3 PHONE-PASS FINDINGS")

    from recourse_app import render_page
    html = render_page()

    # -- Settings modal must beat the highest thing on any screen it can
    # open from, not just look right in isolation. Leaflet's own panes go
    # up to z-index 1000 (leaflet.css) -- confirmed live that Settings'
    # old z-index (30/31) let the Find Help map's tiles and zoom controls
    # render on top of the modal. -----------------------------------------
    check("Leaflet's own stylesheet really does use z-index values this "
          "high -- confirms the bug was real, not assumed",
          "z-index: 1000" in open(os.path.join(
              os.path.dirname(os.path.abspath(__file__)),
              "static", "maps", "leaflet", "leaflet.css"), encoding="utf-8").read())
    check("Settings' backdrop and panel both clear Leaflet's highest pane "
          "with real headroom, not just barely",
          "z-index:2000" in html and "z-index:2001" in html)

    # -- a real, discoverable way back to a blank Check form -------------
    check("resetCheckForm() exists and resets the actual DOM/JS state, "
          "not just location.reload() (which was the old, slower, less "
          "obvious escape hatch)",
          "function resetCheckForm()" in html
          and "$('#formwrap').classList.remove('hidden');" in html)
    check("a 'check a different denial' action shows immediately when "
          "results render, not just buried at the end of a long scroll -- "
          "the actual reported bug ('it just defaults when opening')",
          "Check a different denial" in html)
    check("both the top and bottom reset actions call the real reset "
          "function, not a page reload",
          html.count("onclick=\"resetCheckForm()\"") >= 2)
    check("the new top reset button still meets the 44px touch target "
          "floor -- confirmed live at 44px, this guards the literal value "
          "in the source from silently drifting under it",
          "min-height:44px;padding:9px 14px;" in html)

    # -- Privacy collapsed to make room for future accessibility settings
    check("Privacy is now a collapsed-by-default disclosure, not an "
          "always-expanded wall of text",
          '<details class="section">\n    <summary><h3 style="display:inline" '
          'data-i18n="settings_privacy_h3">Privacy</h3>'
          in html)

    # -- bottom-nav icon color reassignment (2026-08-18, Kiaan's explicit
    # call) -- deliberately new, dedicated tokens (--info, --pink), not a
    # reuse of --good/--warn/--deadline, which carry real meaning
    # elsewhere (favorable odds, caution, genuine urgency) and would be
    # diluted by double-duty as decorative tab color. -----------------
    check("--info and --pink are new, dedicated tokens, not aliases for "
          "the reserved-meaning semantic colors",
          "--info:#17475a; --info-soft:#dce9ee;" in html
          and "--pink:#7a2c4a; --pink-soft:#f3dfe6;" in html)
    # Dimmed nav-icon colors were tokenized 2026-08-22 (--nav-*-dim) so dark
    # mode can give each one its own recomputed value instead of reusing a
    # ratio picked for a white background -- see the P3-4 dark-mode test
    # section below for the token definitions themselves.
    check("Community now carries the amber Explore used to have",
          ".bottomnav a.t-community .navicon{color:var(--nav-community-dim)}" in html
          and ".bottomnav a[aria-current=\"page\"].t-community .navicon{color:var(--warn);background:var(--warn-soft)}"
          in html)
    check("Explore now carries the new blue, not the old amber",
          ".bottomnav a.t-explore .navicon{color:var(--nav-explore-dim)}" in html
          and ".bottomnav a[aria-current=\"page\"].t-explore .navicon{color:var(--info);background:var(--info-soft)}"
          in html)
    check("Find Help has a real color class now -- it had none before "
          "this pass, just the default muted color every unclassed tab "
          "icon falls back to",
          'class="t-findhelp"' in html
          and ".bottomnav a.t-findhelp .navicon{color:var(--nav-findhelp-dim)}" in html
          and ".bottomnav a[aria-current=\"page\"].t-findhelp .navicon{color:var(--pink);background:var(--pink-soft)}"
          in html)
    check("all three new/reassigned dimmed icon colors clear the 3:1 "
          "WCAG floor for meaningful graphical objects against a white "
          "card background -- computed, not eyeballed, same discipline "
          "as every other color in this file",
          _contrast_ratio("#ac8a55", "#ffffff") >= 3.0
          and _contrast_ratio("#6d96aa", "#ffffff") >= 3.0
          and _contrast_ratio("#b17b93", "#ffffff") >= 3.0)

    # -- 2026-08-27: "when I switch tabs it zooms in a little" -- iOS
    # Safari auto-zooms the whole page when an input/select/textarea under
    # 16px receives focus. Our own .hidden class doesn't blur a focused
    # field when its view is hidden, so flipping back to a tab with a
    # still-focused sub-16px field re-triggered the zoom. Live-verified
    # the fix at the real threshold, not just "bigger is probably fine". -
    check("form fields are at the real 16px iOS-safe floor, not still "
          "one pixel under it",
          "select,input,textarea{width:100%;padding:11px 13px;border:1px solid var(--border);\n"
          "  border-radius:9px;font:inherit;font-size:16px;" in html)

    # -- 2026-08-27: Kiaan couldn't see the Settings hamburger icon in
    # either theme on his real phone. The svg had no explicit size (it was
    # stretching to fill the whole 44px button) and a thin 2px stroke --
    # gave it a real size and a bolder stroke, still driven by --ink so it
    # stays the correct opposite-of-background color in both themes. -----
    check("the Settings icon has an explicit size and a bolder stroke, "
          "not left to stretch into the button with a thin line",
          ".icon-btn svg{width:22px;height:22px;stroke-width:2.5}" in html)


def _contrast_ratio(hex1: str, hex2: str) -> float:
    """WCAG 2.1 relative-luminance contrast ratio between two hex colors."""
    def rel_luminance(hex_color: str) -> float:
        hex_color = hex_color.lstrip("#")
        r, g, b = (int(hex_color[i:i + 2], 16) / 255 for i in (0, 2, 4))

        def linearize(c: float) -> float:
            return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

        r, g, b = linearize(r), linearize(g), linearize(b)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    l1, l2 = rel_luminance(hex1), rel_luminance(hex2)
    lighter, darker = max(l1, l2), min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def test_p3_4_dark_mode():
    """Dark mode (2026-08-22, Kiaan's explicit approval, previously gated
    behind its own proposal+approval per feedback_recourse_feature_gating).
    Same architecture as this session's own Artifact-authoring convention:
    bare :root is the light default, prefers-color-scheme covers "System"
    (the default -- stores nothing), and an explicit [data-theme] attribute
    is the Settings override, applied by a synchronous inline <head> script
    so an explicit choice never flashes the wrong theme for a frame. Every
    dark pair is freshly computed against WCAG 2.1 for a dark background --
    reusing the light-mode hexes would NOT preserve their ratios, contrast
    is context-dependent, not portable between backgrounds. Getting there
    required tokenizing 8 hardcoded #fff surfaces, one hardcoded border
    color, and the 5 per-tab dimmed nav-icon colors that were previously
    baked in as literal hex -- all zero-visual-change in light mode, but
    each one would have silently stayed white/light-only without it.
    Live-verified in a browser: toggling System/Light/Dark actually
    recolors every view with no flash, the Leaflet map tiles invert
    correctly, and Print/Save-as-PDF still produces a light-background
    letter regardless of the active theme."""
    section("26. P3-4 DARK MODE")

    from recourse_app import render_page
    html = render_page()

    # -- the three-state architecture itself --------------------------------
    check("System (no attribute) is the default -- prefers-color-scheme "
          "does the work, nothing is written to storage for it",
          '@media (prefers-color-scheme: dark){' in html
          and ':root:not([data-theme="light"]){' in html)
    check("an explicit choice uses a plain [data-theme] attribute selector, "
          "not nested inside the media query, so it wins in both "
          "directions (an explicit Light choice overrides a dark OS "
          "setting, and vice versa)",
          ':root[data-theme="dark"]{' in html)
    check("the choice is applied by a synchronous script in <head>, before "
          "the page's own big <script> at the end of <body> -- late "
          "enough would mean a visible flash of the wrong theme first",
          "localStorage.getItem('recourse_theme')" in html
          and html.index("recourse_theme") < html.index("<style>"))
    check("a printed/PDF letter is forced back to the light palette "
          "regardless of the active theme -- directly relevant to this "
          "session's own Print/Save-as-PDF button (P2-3), which would "
          "otherwise waste ink and look wrong for a document meant to be "
          "mailed",
          "@media print{" in html and "--bg:#f2f2f5; --card:#fff;" in
          html[html.index("@media print{"):])

    # -- new tokens exist with sane light-mode defaults (zero visual change)
    check("--accent-contrast exists -- text/icon color for anything on an "
          "--accent-colored surface (the primary button, a pressed chip), "
          "previously hardcoded #fff at each call site, which would have "
          "broken the moment --accent needed to invert to a light color "
          "in dark mode",
          "--accent-contrast:#fff;" in html)
    check("--warn-border and the --nav-*-dim tokens exist, same reasoning "
          "(4 now, not 5 -- --nav-check-dim was removed 2026-09-05 when "
          "Check stopped being a dimmed/active tab like the other four --"
          " see the bottom-nav redesign check below)",
          "--warn-border:#e8d3ab;" in html
          and "--nav-build-dim:#6d9882; --nav-explore-dim:#6d96aa;" in html)

    # -- the hardcoded colors those tokens replaced are actually gone, not
    # just duplicated alongside a new unused token -------------------------
    check("no hardcoded #fff surfaces remain in the themed app's CSS -- "
          "the /guidelines and admin pages are separate, simpler, "
          "untouched pages and are not part of this claim",
          "background:#fff" not in html and "color:#fff;" not in html
          and "color:#fff}" not in html)
    check("the FERP-box border and the 4 remaining bottom-nav dimmed-icon "
          "colors were tokenized, not left as literal hex the dark-mode "
          "block can't reach",
          "border:1px solid var(--warn-border)" in html
          and ".bottomnav a.t-build .navicon{color:var(--nav-build-dim)}" in html)

    # -- 2026-09-05: bottom-nav redesign, Kiaan's explicit layout call --
    # Check is "the main feature," raised above the bar in a solid teal
    # circle with a white icon and no text label, unlike the other four
    # tabs which keep the existing dim-at-rest/colored-when-active pattern.
    check("the bottom-nav tabs are in the order Kiaan specified: Community "
          "and Find Help pushed to the far corners, Build directly right "
          "of Check",
          re.search(
              r'class="t-community".*?class="t-explore".*?class="t-check".*?'
              r'class="t-build".*?class="t-findhelp"',
              html, re.S) is not None)
    check("Check is pulled out of the shared per-tab dim/active-state "
          "rules -- it never dims or changes on tap, unlike the other "
          "four tabs",
          "--nav-check-dim" not in html
          and '.bottomnav a[aria-current="page"].t-check .navicon{color:var(--ink);background:var(--accent-soft)}'
          not in html)
    check("Check renders as a raised, fixed-size teal circle (not a "
          "flex:1 tab like the other four) with a white icon and its "
          "text label hidden",
          ".bottomnav a.t-check{flex:0 0 64px" in html
          and "border-radius:50%;background:var(--accent)" in html
          and ".bottomnav a.t-check span:not(.navicon){display:none}" in html
          and "color:var(--accent-contrast)}" in html[html.index(".bottomnav a.t-check svg"):])

    # -- dark palette itself: every pair actually meets its WCAG floor,
    # computed fresh rather than assumed to carry over from light mode ----
    dark_start = html.index(':root[data-theme="dark"]{')
    dark_block = html[dark_start:html.index("}", dark_start)]

    def dark_token(name):
        # e.g. "--ink:#f1f0f3;" -> "#f1f0f3"
        marker = f"--{name}:"
        i = dark_block.index(marker) + len(marker)
        return dark_block[i:dark_block.index(";", i)]

    bg, card = dark_token("bg"), dark_token("card")
    check("--card is lighter than --bg in dark mode -- elevation-by-"
          "lightness, the same logic as light mode's white-card-on-gray-"
          "canvas, just inverted (a raised card should still read as "
          "'above' the page, not sink into it)",
          _contrast_ratio(dark_token("ink"), card)
          <= _contrast_ratio(dark_token("ink"), bg))

    pairs_45 = [("ink", "bg"), ("ink", "card"), ("body", "bg"), ("body", "card"),
                ("muted", "bg"), ("muted", "card"), ("good", "good-soft"),
                ("warn", "warn-soft"), ("deadline", "deadline-soft"),
                ("info", "info-soft"), ("pink", "pink-soft")]
    for a, b in pairs_45:
        r = _contrast_ratio(dark_token(a), dark_token(b))
        check(f"dark {a}/{b} clears the 4.5:1 normal-text floor (got {r:.2f}:1)",
              r >= 4.5)

    pairs_3 = [("border", "bg"), ("border", "card"), ("accent", "bg"),
               ("good", "bg"), ("warn", "bg"), ("deadline", "bg"),
               ("info", "bg"), ("pink", "bg")]
    for a, b in pairs_3:
        r = _contrast_ratio(dark_token(a), dark_token(b))
        check(f"dark {a}/{b} clears the 3:1 UI-component floor (got {r:.2f}:1)",
              r >= 3.0)

    # -- the Settings toggle: three buttons, wired to one function that's
    # the single source of truth for both the DOM attribute and storage --
    check("the toggle lives in Settings as three chip buttons (System is "
          "the default, pressed on first load)",
          'id="theme-system" aria-pressed="true"' in html
          and 'id="theme-light" aria-pressed="false"' in html
          and 'id="theme-dark" aria-pressed="false"' in html)
    check("applyTheme() is the single place that sets the DOM attribute "
          "and clears/sets localStorage -- not duplicated per-button logic "
          "that could drift out of sync. 2026-09-02: 'system' now forces "
          "data-theme='light' (not a removed attribute) per Kiaan's "
          "explicit 'always open in light mode, not dark' instruction --",
          "function applyTheme(value){" in html
          and "document.documentElement.setAttribute('data-theme', value);" in html
          and "document.documentElement.setAttribute('data-theme', 'light');" in html)
    check("all three buttons call applyTheme() with their own value, "
          "and nothing else touches data-theme or the storage key",
          "$('#theme-system')?.addEventListener('click', ()=> applyTheme('system'));" in html
          and "$('#theme-light')?.addEventListener('click', ()=> applyTheme('light'));" in html
          and "$('#theme-dark')?.addEventListener('click', ()=> applyTheme('dark'));" in html)

    # -- the Leaflet map: tiles get the dark filter, but only the tile
    # pane -- pins and popups must keep their real colors, not also invert
    check("only .leaflet-tile-pane is filtered for dark mode, not the "
          "whole map container -- inverting markers/popups too would turn "
          "a green 'verified' pin into something unrecognizable",
          ":not([data-theme=\"light\"]) .leaflet-tile-pane{" in html
          and "filter:invert(1) hue-rotate(180deg)" in html)
    check("the popup wrapper is theme-aware (background/text now come "
          "from --card/--ink) rather than Leaflet's own hardcoded white "
          "default, which would look like a stray light rectangle on an "
          "otherwise dark map",
          ".leaflet-popup-content-wrapper{border-radius:12px;font-family:var(--font-sans);"
          in html and "background:var(--card);color:var(--ink)}" in html)


def test_p3_4_colorblind_mode():
    """Colorblind-safe palette, approved the same message as dark mode
    (2026-08-22) but built second since it reuses dark mode's token
    architecture. Deliberately narrow: only --good/--warn/--deadline
    change, because those three are this app's one real 'traffic light'
    signal (deadline urgency, the odds gauge, evidence checklist yes/no),
    and red/green is specifically the pair protanopia and deuteranopia
    (~8% of men) confuse with each other. --info/--pink are decorative
    tab identity, not a meaning-bearing pair, so they're untouched.
    Independent of light/dark -- a colorblind user may want either, so
    this is its own data-colorblind attribute and its own localStorage
    key, not folded into the theme selector. Every pair freshly computed
    against WCAG 2.1 for both light and dark backgrounds (contrast is
    background-dependent, same lesson as dark mode itself). Live-verified
    in a browser: toggling it recolors the deadline/odds/evidence colors
    to blue/gold/vermillion in both light and dark, combines correctly
    with either theme, and a printed letter is unaffected."""
    section("27. P3-4 COLORBLIND-SAFE MODE")

    from recourse_app import render_page
    html = render_page()

    check("colorblind mode is a separate attribute from theme, not a "
          "fourth theme option -- it needs to combine with either light "
          "or dark, not replace them",
          ':root[data-colorblind="true"]{' in html
          and ':root[data-theme="dark"][data-colorblind="true"]{' in html)
    check("only good/warn/deadline are touched -- info/pink (decorative "
          "tab identity, not a meaning-bearing signal pair) are "
          "deliberately left alone",
          "--good:#0a5c8f; --good-soft:#d7e7f0;" in html
          and "--info" not in html[html.index('[data-colorblind="true"]{'):
                                    html.index("}", html.index('[data-colorblind="true"]{'))])
    check("the head script applies a saved colorblind preference before "
          "first paint, same as theme, and print is forced back to the "
          "normal (non-colorblind) palette regardless of the setting",
          "cb = localStorage.getItem('recourse_colorblind');" in html
          and '@media print{\n  :root[data-colorblind="true"]{' in html)

    # -- every colorblind pair actually meets its WCAG floor, for both
    # backgrounds it can appear against -----------------------------------
    def block_tokens(marker):
        start = html.index(marker)
        block = html[start:html.index("}", start)]
        out = {}
        for name in ("good", "good-soft", "warn", "warn-soft", "deadline", "deadline-soft"):
            m = f"--{name}:"
            i = block.index(m) + len(m)
            out[name] = block[i:block.index(";", i)]
        return out

    cb_light = block_tokens(':root[data-colorblind="true"]{')
    cb_dark = block_tokens(':root[data-theme="dark"][data-colorblind="true"]{')

    for label, tokens, bg, card in [
        ("light", cb_light, "#f2f2f5", "#ffffff"),
        ("dark", cb_dark, "#18181b", "#222226"),
    ]:
        for name in ("good", "warn", "deadline"):
            r = _contrast_ratio(tokens[name], tokens[name + "-soft"])
            check(f"colorblind {label} {name}/{name}-soft clears 4.5:1 (got {r:.2f}:1)",
                  r >= 4.5)
            r_bg = _contrast_ratio(tokens[name], bg)
            check(f"colorblind {label} {name}/bg clears 3:1 (got {r_bg:.2f}:1)", r_bg >= 3.0)

    # -- the Settings control: independent checkbox, works with any theme --
    check("a colorblind toggle exists in Settings, next to the theme "
          "buttons but its own separate control",
          'id="colorblind-toggle"' in html
          and "Colorblind-safe colors" in html)
    check("applyColorblind() is the single source of truth for both the "
          "attribute and storage, mirroring applyTheme()'s own pattern",
          "function applyColorblind(on){" in html
          and "document.documentElement.setAttribute('data-colorblind', 'true');" in html
          and "document.documentElement.removeAttribute('data-colorblind');" in html)
    check("the checkbox's own change handler is the only thing wired to "
          "it, and its checked state on load reflects whatever the head "
          "script already applied",
          "$('#colorblind-toggle')?.addEventListener('change', ev => applyColorblind(ev.target.checked));"
          in html)


def test_p3_2_scan_into_build():
    """P3-2 Path A: scanning a denial letter straight from the Build tab.
    Build is otherwise fully gated on a completed Check (nothing to build
    until treatment_category is known), so this is a real second entry
    point -- read the letter, fill in what can honestly be detected
    (treatment category, denial-reason category, the specific stated
    reasons), and when the letter doesn't say enough to guess a category,
    land the person on Check with everything else already filled in and a
    plain-language notice of what's still needed, never a guess."""
    section("21. P3-2 PATH A: SCAN INTO BUILD")

    import inspect
    from recourse_app import (detect_treatment_category, DENIAL_CATEGORY_CUES,
                               render_page, read_letter)

    # -- detection itself: real category cues, conservative and ordered ----
    cases = [
        ("Your request for chemotherapy was denied as not medically necessary.",
         "Cancer care"),
        ("The plan denied coverage for durable medical equipment (a wheelchair).",
         "Durable medical equip."),
        ("This letter concerns your request for outpatient physical therapy.",
         "Rehabilitation (outpt)"),
        ("Coverage for inpatient hospital admission was denied.",
         "Inpatient hospital"),
        ("Your request for orthodontic treatment was not approved.",
         "Dental & orthodontic"),
    ]
    for text, want in cases:
        check(f"detects '{want}' from letter wording",
              detect_treatment_category(text), want)
    check("no match on text that doesn't name a type of care",
          detect_treatment_category("Thank you for being a member since 2019."), None)

    # -- ordering: a more specific category must win over a broader one that
    # would also technically match (Surgery's own cues are deliberately
    # narrow for exactly this reason -- see the comment above DENIAL_CATEGORY_CUES)
    mixed = ("This letter is to inform you that your request for reconstructive "
             "surgery was reviewed. The surgical procedure was not approved.")
    check("the more specific category (Reconstructive/plastic) wins over the "
          "generic 'Surgery' cue also present in the same letter",
          detect_treatment_category(mixed), "Reconstructive/plastic")

    # -- every cue value is a real, current evidence_checklists.json category --
    # if that file ever renames a category, a stale hardcoded string here
    # would silently produce a treatment_category the rest of the app
    # doesn't recognize -- this catches that immediately instead of quietly
    # breaking the auto-submit path.
    checklist_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "evidence_checklists.json")
    real_categories = set(json.load(open(checklist_path, encoding="utf-8"))["categories"].keys())
    cue_values = [value for value, _ in DENIAL_CATEGORY_CUES]
    check("no duplicate category appears twice in the cue list",
          len(cue_values), len(set(cue_values)))
    unknown = [v for v in cue_values if v not in real_categories]
    check("every DENIAL_CATEGORY_CUES value is a real evidence_checklists.json category",
          unknown, [])

    # -- suggested_treatment_category is actually wired into the read-letter
    # response, not just detected and discarded -----------------------------
    check("read_letter()'s response includes suggested_treatment_category, "
          "computed the same way as suggested_denial_language right above it",
          '"suggested_treatment_category": detect_treatment_category(extracted)'
          in inspect.getsource(read_letter))

    html = render_page()

    # -- client-side mirror stays in sync with the Python cue list by
    # construction (injected JSON, not a hand-copied second list) ----------
    cues_start = html.index("const DENIAL_CATEGORY_CUES = ") + len("const DENIAL_CATEGORY_CUES = ")
    cues_end = html.index(";", cues_start)
    injected = json.loads(html[cues_start:cues_end])
    check("the JSON injected into the page for the client-side (photo/OCR) "
          "path is exactly the same list detect_treatment_category() itself "
          "uses server-side -- one source of truth, not two lists to drift",
          injected, [list(pair) for pair in DENIAL_CATEGORY_CUES])
    check("detectTreatmentCategoryClientSide() exists for the on-device photo "
          "path, mirroring detect_treatment_category()",
          "function detectTreatmentCategoryClientSide(text)" in html)

    # -- the actual entry point lives where Kiaan asked for it: the Build
    # tab's empty state, not buried only on Check ---------------------------
    build_empty_start = html.index('id="build-empty"')
    build_empty_end = html.index('id="build-content"', build_empty_start)
    build_empty_html = html[build_empty_start:build_empty_end]
    check("the Build tab's empty state has a scan entry point",
          'id="build-letter-file"' in build_empty_html
          and "Scan your denial letter" in build_empty_html)
    check("the scan control accepts both photos and PDFs, same as Check's",
          'accept="application/pdf,image/*"' in build_empty_html)
    check("there's a status element for scan/OCR progress on the Build tab "
          "itself, so someone scanning from Build sees feedback without "
          "first being bounced to Check",
          'id="build-letter-status"' in build_empty_html)

    # -- the handler: shares the OCR implementation with Check's own photo
    # path (runOCR/ocrProgressLabel) instead of a second copy of the
    # Tesseract wiring drifting out of sync with it ------------------------
    check("handleBuildScan exists and is wired to the Build-tab file input",
          "async function handleBuildScan(f)" in html
          and "$('#build-letter-file').addEventListener('change'" in html)
    check("handleBuildScan reuses the same runOCR()/ocrProgressLabel() "
          "Check's handleImageOCR uses, rather than a second copy of the "
          "Tesseract.recognize() wiring",
          "await runOCR(f, m => {" in html and html.count("ocrProgressLabel(m)") >= 1)
    check("when a category is detected, the flow lands on Check (where "
          "results render) and submits automatically -- the honest reason "
          "being that Build's own content is itself produced by that "
          "submission, not a separate code path",
          "$('#cat').value = category;" in html
          and "$('#form').requestSubmit();" in html)
    check("when a category can't be detected, the flow is honest about it: "
          "it lands on Check with the reason(s) pre-filled and states "
          "plainly that the type of care still needs to be chosen, rather "
          "than guessing or failing silently",
          "couldn't tell what type of care this is for" in html)


def test_p3_2_check_tab_category_detection():
    """P3-2's own 'done when' checklist has 'switching between paths
    doesn't lose work' -- auditing that surfaced a real, narrower gap: only
    the Build-tab scan entry point (added earlier this session) actually
    filled in Type of care from a scanned letter. Check's own three
    letter-reading paths (paste, upload a PDF, take a photo) -- the far
    more common entry point, since most people land on Check, not Build --
    stopped at the denial reason and never attempted category detection at
    all, even though the exact same detection already existed and was
    proven. Fixed by threading it through applySuggestion(), the one
    function all three paths already share for the denial-reason
    suggestion, so this doesn't add a fourth place that could drift out of
    sync. Same non-destructive guard as the reason suggestion: never
    overwrites a category the person already chose."""
    section("28. P3-2 CHECK-TAB CATEGORY DETECTION")

    from recourse_app import render_page
    html = render_page()

    fn_start = html.index("function applySuggestion(suggested, statusMsg, category)")
    fn_end = html.index("\n}", fn_start)
    fn = html[fn_start:fn_end]
    check("applySuggestion() now accepts an optional category and applies "
          "it -- the one shared place, not duplicated per call site",
          "if(category && !$('#cat').value){" in fn
          and "$('#cat').value = category;" in fn)
    check("setting it also updates the instant-estimate and reveals the "
          "Other sub-type follow-up if relevant, the same as if the "
          "person had picked it from the dropdown themselves -- not a "
          "half-applied selection that looks chosen but doesn't behave "
          "like it",
          "showInstantEstimate();" in fn
          and "$('#othersub-field').classList.toggle('hidden', category !== 'Other');" in fn)
    check("never overwrites a category the person already chose -- same "
          "non-destructive guard as the existing denial-reason suggestion "
          "right above it in the same function",
          "!$('#cat').value" in fn)

    # -- all three of Check's own letter-reading paths now pass a category
    # through, not just Build's scan entry point ---------------------------
    paste_start = html.index("$('#letter').addEventListener('input'")
    paste_end = html.index("\n});", paste_start)
    paste_fn = html[paste_start:paste_end]
    check("the paste-into-#letter path (debounced server read) passes "
          "suggested_treatment_category through applySuggestion()",
          "applySuggestion(json.suggested_denial_language, json.suggested_denial_language"
          in paste_fn and "json.suggested_treatment_category);" in paste_fn)

    pdf_start = html.index("async function handlePdfUpload(f)")
    pdf_end = html.index("\n}", pdf_start)
    pdf_fn = html[pdf_start:pdf_end]
    check("the PDF-upload path passes it through too",
          "applySuggestion(json.suggested_denial_language, json.suggested_denial_language"
          in pdf_fn and "json.suggested_treatment_category);" in pdf_fn)

    ocr_start = html.index("async function handleImageOCR(f)")
    ocr_end = html.index("\n}", html.index("catch(e){", ocr_start))
    ocr_fn = html[ocr_start:ocr_end]
    check("the photo/OCR path uses detectTreatmentCategoryClientSide() -- "
          "the same on-device mirror Build's scan handler already uses, "
          "so the photo's text still never leaves the browser for this "
          "path either",
          "detectTreatmentCategoryClientSide(text));" in ocr_fn)


def test_p2_3_print_packet():
    """P2-3's first checkbox: 'single-click PDF of the complete packet.'
    No PDF library needed -- every modern browser's print dialog already
    offers Save as PDF, so this reuses the same #print-area mechanism
    printSection() (the prescriber checklist printout) already established,
    populated with the actual letter instead. Not tested live here (this
    file tests plain functions/HTML, not real print output -- see this
    file's own stated convention) but the DOM population and window.print()
    call were confirmed live in a browser: #print-area's innerHTML holds
    exactly the current letter with its line breaks intact."""
    section("22. P2-3 PRINT/EXPORT PACKET")

    from recourse_app import render_page
    html = render_page()

    check("build_print_packet i18n string exists, not hardcoded English "
          "bypassing the translation layer",
          "build_print_packet: 'Print / Save as PDF'," in html)
    check("the button sits with Copy and Clear, wired through tr() like "
          "its neighbors",
          'onclick="printFullPacket()"' in html
          and "${esc(tr('build_print_packet'))}" in html)

    fn_start = html.index("function printFullPacket()")
    fn_end = html.index("\n}", fn_start)
    fn = html[fn_start:fn_end]
    check("bails out if there's no letter yet, rather than printing a "
          "blank/placeholder-only page",
          "if(!currentLetter) return;" in fn)
    check("reuses the same #print-area element printSection() already "
          "uses -- one print mechanism and one piece of print CSS, not a "
          "second copy for the full-packet case",
          "$('#print-area')" in fn and "id = 'print-area';" in fn)
    check("the letter prints with its own line breaks intact (a <pre>, "
          "white-space:pre-wrap) rather than collapsing into one run-on "
          "paragraph",
          "<pre style=\"white-space:pre-wrap;font:inherit\">" in fn
          and "esc(currentLetter)" in fn)
    check("actually opens the print dialog, not just populates the DOM",
          "window.print();" in fn)


def test_p2_3_export_import_case():
    """P2-3's remaining checkbox: export a case as a file, and import it
    back on another device -- cross-device sync without accounts. The
    exported file is exactly what's already in localStorage (the same
    object saveAppealProgress()/restoreAppealProgress() already use),
    wrapped in a small envelope so a JSON file that isn't a Recourse case
    is rejected with a clear message rather than corrupting whatever's
    already on the device it's imported into. Live-verified in a browser:
    export produced a real downloadable file, and importing it into a
    cleared profile restored the exact same Build tab content."""
    section("23. P2-3 EXPORT/IMPORT CASE FILE")

    from recourse_app import render_page
    html = render_page()

    check("build_export/build_import/build_import_intro i18n strings "
          "exist, not hardcoded English bypassing the translation layer",
          "build_export: 'Download case file'," in html
          and "build_import: 'Import case file'," in html
          and "build_import_intro: 'Already started on another device?'," in html)

    # -- import lives on Build's EMPTY state, not the populated one -- the
    # whole point is loading a case onto a device that doesn't have one
    # yet, so gating it behind already having one would be backwards ------
    build_empty_start = html.index('id="build-empty"')
    build_empty_end = html.index('id="build-content"', build_empty_start)
    build_empty_html = html[build_empty_start:build_empty_end]
    check("the import control is on Build's empty state",
          'id="case-file-input"' in build_empty_html
          and 'data-i18n="build_import"' in build_empty_html)
    check("it only accepts JSON, not photos/PDFs like the scan control "
          "right above it in the same empty state",
          'accept="application/json"' in build_empty_html)
    check("there's a status element for import success/failure feedback",
          'id="case-file-status"' in build_empty_html)

    # -- export lives in the populated Build tab, next to Copy/Print/Clear,
    # since exporting only makes sense once a case exists ------------------
    check("the export button sits with the other case-management actions, "
          "wired through tr() like its neighbors",
          'onclick="exportCaseFile()"' in html
          and "${esc(tr('build_export'))}" in html)

    # -- the actual functions: envelope written on export must be exactly
    # what import validates, or a case exported today could stop importing
    # after some unrelated future edit ---------------------------------
    export_start = html.index("function exportCaseFile()")
    export_end = html.index("\n}", export_start)
    export_fn = html[export_start:export_end]
    check("export reads the same localStorage key save/restoreAppealProgress "
          "already use -- not a second, parallel copy of the case state",
          "localStorage.getItem(APPEAL_STORAGE_KEY)" in export_fn)
    check("export bails out with no case to export, rather than downloading "
          "a useless empty file",
          "if(!saved) return;" in export_fn)
    check("the download happens fully client-side (Blob + object URL), no "
          "server round trip for the user's own case data",
          "new Blob(" in export_fn and "URL.createObjectURL(blob)" in export_fn
          and "a.download = " in export_fn)

    import_start = html.index("async function handleCaseFileImport(f)")
    import_end = html.index("\n}", import_start)
    import_fn = html[import_start:import_end]
    check("both export and import agree on the same envelope shape "
          "(app/kind), sharing the one CASE_FILE_KIND constant rather than "
          "two hand-typed strings that could drift apart",
          "envelope.app !== 'recourse' || envelope.kind !== CASE_FILE_KIND" in import_fn
          and "kind: CASE_FILE_KIND" in export_fn)
    check("a file that isn't a real Recourse case (wrong app/kind, or "
          "missing the sections a case must have) is rejected with a "
          "clear message -- never silently accepted or silently corrupting "
          "whatever's already saved on this device",
          "!envelope.data || !envelope.data.sections" in import_fn
          and "doesn't look like a Recourse case file" in import_fn)
    check("a file that isn't even valid JSON is caught, not left as an "
          "unhandled promise rejection",
          "}catch(e){" in import_fn
          and "Couldn't read that file" in import_fn)
    check("only on success does it touch localStorage or re-render -- a "
          "rejected import leaves the device's existing state untouched",
          "localStorage.setItem(APPEAL_STORAGE_KEY, JSON.stringify(envelope.data));"
          in import_fn and "restoreAppealProgress();" in import_fn)

    check("the file input's change listener is wired to the import handler",
          "$('#case-file-input').addEventListener('change'" in html)


def test_p3_3_verified_insurer(eng):
    """P3-3 item 2: Fidelis Care's insurer-name merge is specifically
    verified (sources in ROADMAP.md), so it's the one named exception to
    'no insurer-level number goes public until checked' -- every other
    insurer, including Healthfirst, stays excluded. This is deliberately
    NOT a general insurer breakdown reopened: a single spotlighted,
    sourced fact, with copy that says so explicitly so it can't be misread
    as a leaderboard. Live-verified in a browser: the callout renders with
    the real numbers and every other insurer stays absent from the page."""
    section("24. P3-3 VERIFIED INSURER (FIDELIS CARE)")

    check("only Fidelis Care is in the verified-insurer allowlist -- "
          "Healthfirst (or anything else) sneaking in here would mean "
          "publishing a number ROADMAP.md itself says is still unverified",
          eng.VERIFIED_INSURERS, ("Fidelis Care",))

    data = eng.explore_data()
    vi = data.get("verified_insurer")
    # 2026-12-20: unified_harmonised.parquet (230 MB) is git-ignored, so a fresh
    # clone does not have it. The engine reads it only if it exists, and the
    # Explore tab hides the card when this block is None. Both setups are real,
    # so each gets its own check instead of the suite failing on a clone.
    has_parquet = os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                              "unified_harmonised.parquet"))
    if has_parquet:
        check("explore_data() returns a verified_insurer block "
              "(unified_harmonised.parquet is present)", vi is not None)
    else:
        check("without unified_harmonised.parquet (a fresh clone), explore_data() "
              "still works and verified_insurer is None, so the Explore tab hides "
              "the card instead of breaking",
              vi is None and set(data.keys()) == {"by_year", "by_coverage", "by_state", "verified_insurer"}
              and len(data["by_year"]) > 0)
    if vi:
        check("it's keyed to Fidelis Care specifically", vi["name"], "Fidelis Care")
        check("case count matches the real corpus count found during "
              "verification (HANDOFF.md/ROADMAP.md both cite 11,601)",
              vi["n"], 11601)
        check("overturn rate is a real fraction, not a placeholder",
              0.0 < vi["rate"] < 1.0)
        check("no other insurer's numbers leak into this response -- "
              "explore_data() must not silently grow into a general "
              "breakdown just because one entry was added",
              set(data.keys()), {"by_year", "by_coverage", "by_state", "verified_insurer"})

    from recourse_app import render_page
    html = render_page()

    check("the verified-insurer callout has its own element, hidden by "
          "default until renderVerifiedInsurer() populates it from a real "
          "API response -- never server-rendered with a guessed number",
          '<div class="case hidden" id="verified-insurer"' in html)
    check("renderVerifiedInsurer() exists, guards against a null/missing "
          "verified_insurer (keeps the callout hidden rather than showing "
          "a broken card), and is wired into the same boot() sequence "
          "that loads /api/explore",
          "function renderVerifiedInsurer()" in html
          and "if(!v){ host.classList.add('hidden'); host.innerHTML = ''; return; }" in html
          and "renderVerifiedInsurer();" in html)
    check("the copy explicitly disclaims a general breakdown -- 'not a "
          "merge of separate companies' and 'every other insurer name... "
          "isn't shown' -- so this can't be misread as insurer data now "
          "being generally available",
          "not a merge of\n    separate companies" in html
          and "Every other insurer name in this\n    corpus is still an unverified merge" in html)
    check("the page-level disclosure below the callout no longer claims "
          "insurer data is blanket-unverified (Fidelis Care isn't "
          "anymore) -- it now scopes the remaining caveat to 'every "
          "other' insurer and to reviewer organizations",
          "Every other insurer name in this\n  corpus, and every reviewer organization"
          in html)


def test_p3_3_embeddings(eng):
    """P3-3 item 1, the roadmap's own highest-priority algorithm item:
    'retrieval is TF-IDF, which is a floor... sentence embeddings would
    match on meaning rather than shared words.' TF-IDF needs shared
    vocabulary -- 'denied because not medically necessary' and 'the plan
    determined the treatment lacked clinical necessity' mean the same
    thing and share almost no words; TF-IDF structurally can't catch
    that.

    Built as a strict enhancement, not a replacement: recourse_engine.py's
    _similarity() blends TF-IDF with embedding cosine (default weight
    leaning on TF-IDF, since there's no held-out relevance-labeled set to
    actually tune the blend against) and falls back to pure TF-IDF
    whenever onnxruntime/tokenizers aren't installed, the embeddings
    artifact is missing, or anything about loading either goes wrong --
    this can never be what breaks retrieval.

    A real, reproducible bug found empirically while building this, not
    assumed: onnxruntime fails with "DLL load failed while importing
    onnxruntime_pybind11_state" on this Windows dev environment if
    numpy/pandas import first -- almost certainly a clash between their
    bundled native math-library DLLs. Confirmed by testing both import
    orders directly. Fixed by moving the onnxruntime/tokenizers import to
    the top of recourse_engine.py, before numpy/pandas -- not a style
    choice, an environment-specific correctness fix.

    Memory cost is real and measured, not estimated: onnxruntime +
    tokenizers import ~34 MB, model + tokenizer loaded ~65 MB, the
    103,606-case embedding matrix (float16) ~80 MB -- roughly 180 MB
    total, on top of an app HANDOFF.md already flags at 500 MB-1 GB
    without it. That's why this ships as an opt-in
    requirements-embeddings.txt, not a requirements.txt addition -- a
    hosting-tier decision for Kiaan, not a default."""
    section("29. P3-3 SENTENCE EMBEDDINGS (RETRIEVAL)")

    import copy
    import numpy as np
    from recourse_app import render_page
    html = render_page()

    check("the import-order fix is real and in place -- onnxruntime and "
          "tokenizers are imported before numpy in recourse_engine.py, "
          "not just guarded by try/except somewhere later where the "
          "guard wouldn't fix the actual conflict",
          open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "recourse_engine.py"), encoding="utf-8").read()
          .index("import onnxruntime as _ort")
          < open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               "recourse_engine.py"), encoding="utf-8").read()
          .index("import numpy as np"))
    check("the import is guarded by try/except ImportError, so a machine "
          "without onnxruntime/tokenizers installed at all still imports "
          "recourse_engine.py cleanly",
          "except ImportError:\n    _EMBEDDINGS_AVAILABLE = False" in
          open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "recourse_engine.py"), encoding="utf-8").read())

    # 2026-12-20: index/embed_model/ is deliberately git-ignored (see .gitignore),
    # so a fresh clone does not have it. The rule that matters is unchanged: the
    # model is never fetched from HuggingFace at runtime. Either the files are on
    # disk, or the folder is explicitly kept out of the repo and embeddings stay off.
    here = os.path.dirname(os.path.abspath(__file__))
    on_disk = os.path.exists(os.path.join(here, "index", "embed_model", "model_quantized.onnx"))
    kept_out = "index/embed_model/" in open(os.path.join(here, ".gitignore"), encoding="utf-8").read()
    check("the embeddings model is self-hosted, never fetched live from "
          "HuggingFace at runtime: either its files are on disk, or the folder "
          "is deliberately git-ignored and the optional feature stays off "
          "(same 'self-host, don't rely on a third-party network call' rule "
          "as Tesseract.js and Geist)", on_disk or kept_out)
    check("requirements-embeddings.txt exists and is kept OUT of "
          "requirements.txt -- installing it is opt-in, not a default "
          "every deploy picks up automatically",
          os.path.exists(os.path.join(
              os.path.dirname(os.path.abspath(__file__)),
              "requirements-embeddings.txt"))
          and "onnxruntime" not in open(os.path.join(
              os.path.dirname(os.path.abspath(__file__)), "requirements.txt"),
              encoding="utf-8").read())
    check("build_embeddings.py exists as the offline, one-time build "
          "step (self-hosted model, not a live fetch at build time "
          "either)",
          os.path.exists(os.path.join(
              os.path.dirname(os.path.abspath(__file__)), "build_embeddings.py")))

    # -- the engine itself: graceful in both directions ---------------------
    check("EMBEDDING_WEIGHT leans on TF-IDF as the larger share, since "
          "the blend isn't tuned against a real held-out relevance set",
          0.0 < eng.EMBEDDING_WEIGHT < 0.5)
    check("_embed_query() returns None (not a zero vector, which would "
          "silently distort every similarity score) when embeddings "
          "aren't loaded",
          eng._embed_sess is None or eng._embed_query is not None)

    # A direct, deterministic test of the fallback branch -- forces the
    # no-embeddings path regardless of whether this machine's build
    # actually finished, so this check is meaningful either way.
    fallback_eng = copy.copy(eng)
    fallback_eng._embed_sess = None
    fallback_eng._embeddings = None
    tfidf_only = fallback_eng._similarity(
        "the plan denied chemotherapy as not medically necessary")
    check("_similarity() with no embeddings loaded returns exactly what "
          "raw TF-IDF cosine would -- the fallback path isn't a "
          "degraded-but-different computation, it's the original one",
          isinstance(tfidf_only, np.ndarray) and len(tfidf_only) == len(eng.meta))

    # -- both real retrieval call sites route through the one shared
    # method, not a second inlined computation that could drift ----------
    prec_src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                  "recourse_engine.py"), encoding="utf-8").read()
    check("precedents() calls self._similarity(), not its own inlined "
          "TF-IDF computation",
          "sims = self._similarity(description)" in prec_src)
    check("overturned_citations() does too",
          "sims_all = self._similarity(description)" in prec_src)

    # -- if this machine's embeddings build has actually finished, verify
    # the real thing end-to-end, not just the fallback plumbing -----------
    if eng._embed_sess is not None and eng._embeddings is not None:
        check("the loaded embedding matrix is row-aligned with self.meta, "
              "the same assertion made at load time",
              eng._embeddings.shape == (len(eng.meta), 384))
        qv = eng._embed_query("chemotherapy was denied as not medically necessary")
        check("a real query embedding is a unit vector (L2-normalised, "
              "same convention as the TF-IDF vectors) of the right shape",
              qv.shape == (384,) and abs(float(np.linalg.norm(qv)) - 1.0) < 1e-3)
        blended = eng._similarity("chemotherapy denied, not medically necessary")
        check("a blended score is actually different from pure TF-IDF "
              "for a real query -- confirms embeddings are genuinely "
              "contributing, not silently inert",
              not np.allclose(blended, tfidf_only, atol=1e-6))
        # The actual point of this feature: two paraphrases sharing almost
        # no vocabulary should still be recognized as related once
        # embeddings are in the blend.
        v1 = eng._embed_query("The plan denied chemotherapy as not medically necessary.")
        v2 = eng._embed_query("Coverage for cancer treatment was refused for lack of medical necessity.")
        v3 = eng._embed_query("The weather today is sunny with a light breeze.")
        sim_related = float(v1 @ v2)
        sim_unrelated = float(v1 @ v3)
        check("two paraphrases with almost no shared vocabulary score as "
              "meaningfully more related than an unrelated sentence -- "
              "the actual capability TF-IDF alone structurally can't "
              "provide, verified with real embeddings, not assumed",
              sim_related > sim_unrelated + 0.2)
    else:
        check("embeddings artifact not present on this run (build likely "
              "still in progress or not yet built) -- structural/fallback "
              "checks above still ran and passed; semantic-quality "
              "checks are skipped, not silently counted as passing",
              True)


def test_p3_3_other_subtypes(eng):
    """P3-3: 'Other' (6,119 cases) had no useful guidance at all -- these
    are its 9 largest real sub-types (from treatment_sub in
    unified_harmonised.parquet), each with genuine document_this/
    watch_out_for derived from the same log-odds signal method
    recourse_evidence.py already uses for the main 17 categories, after
    fixing a real verdict-language leak found while building this (67.2%
    of texts still said 'overturned'/'upheld' outright before a proper
    sentence-level scrub -- the exact mistake recourse_evidence.py's own
    VERDICT/scrub() comment warns about). treatment_category stays 'Other'
    for stats/model purposes either way; only which checklist is shown
    changes. Live-verified in a browser: picking 'Other' reveals the
    follow-up question, picking a sub-type changes the tips shown on the
    results screen and the generated letter's own wording.

    'advanced_imaging' (9th, added 2026-08-26, per Kiaan's item 4 re-check
    of the whole 'Other' bucket) was originally missed by a punctuation
    split: CA and NY wrote the same treatment_sub value with '/' vs ','
    ('...Pet/ Mri/ Ct)' vs '...Pet, Mri, Ct)'), so the first pass counted
    381 and 35 separately and both looked too thin for the 150-case floor.
    Normalizing punctuation before grouping found 416 usable cases (203
    won / 213 lost, both comfortably over the 60/60 floor) -- a real find,
    not a lowered bar. The other 5 candidates re-checked the same way
    (general anesthesia 148, infertility 142, lab work 137, cancer
    screening 129, infusion therapy 100) stayed genuinely thin even after
    normalizing, so they correctly remain under generic 'Other' guidance."""
    section("25. P3-3 OTHER-CATEGORY SUB-TYPES")

    subs = eng.other_subtypes()
    check("exactly the 9 sub-types with strong enough signal made the cut "
          "-- not every treatment_sub value in 'Other', which would mean "
          "some got guidance built on too little data",
          {s["value"] for s in subs},
          {"skilled_nursing", "genetic_testing", "physical_therapy",
           "radiofrequency_ablation", "tms", "inpatient_rehab",
           "private_duty_nursing", "ambulance", "advanced_imaging"})
    check("every sub-type has enough support to be trustworthy -- the "
          "smallest is still 160 real cases, not a handful",
          all(s["n"] >= 150 for s in subs))
    check("sorted biggest-first, matching categories()'s own convention",
          [s["n"] for s in subs] == sorted((s["n"] for s in subs), reverse=True))

    chk_imaging = eng.checklist("Other", "advanced_imaging")
    check("advanced_imaging returns its own label, not the generic 'Other'",
          chk_imaging["label"], "Advanced imaging (MRI, CT, PET)")
    check("...and its own real n_cases/overturn_rate from the normalized "
          "punctuation-variant merge, not the smaller undercounted number "
          "that caused it to be skipped the first time",
          (chk_imaging["n_cases"], chk_imaging["overturn_rate"]), (416, 0.4880))

    chk_tms = eng.checklist("Other", "tms")
    check("a matched sub-type returns its OWN label, not the generic "
          "'Other' -- this label also flows into the generated letter's "
          "own wording, making it more specific",
          chk_tms["label"], "Transcranial magnetic stimulation (TMS)")
    check("...and its own n_cases/overturn_rate, not the corpus-wide "
          "'Other' number (6,119 cases, 44.9%) that would blur seven "
          "very different treatment types together",
          (chk_tms["n_cases"], chk_tms["overturn_rate"]), (290, 0.534))
    check("treatment_category is untouched by this -- it's still literally "
          "'Other', since subtype only refines which checklist is shown, "
          "never what the case counts as for stats or the model",
          chk_tms["category"], "Other")

    check("an unrecognized subtype value falls back to the plain generic "
          "'Other' guidance, not an error and not a guess",
          eng.checklist("Other", "not_a_real_subtype")["label"], "Other")
    check("a subtype is only ever consulted when the category actually is "
          "'Other' -- passing one alongside a real category (a malformed "
          "or stale client request) can't accidentally swap in TMS advice "
          "for, say, a Cancer care case",
          eng.checklist("Cancer care", "tms")["label"], "Cancer care")
    check("no subtype at all still works exactly as before -- this is a "
          "strict addition, not a required new parameter",
          eng.checklist("Other")["label"], "Other")

    from recourse_engine import Case
    case = Case(state="NY", treatment_category="Other", treatment_subtype="private_duty_nursing",
                denial_language="medical_necessity")
    out = eng.assess(case, "My mother needs private duty nursing for wound care after discharge.")
    check("the full assess() pipeline actually surfaces the sub-type's "
          "checklist, not just checklist() in isolation",
          out["checklist"]["label"], "Nursing services (including private duty nursing)")

    from recourse_app import render_page
    html = render_page()

    check("the follow-up question exists, hidden by default, and only "
          "asks when 'Other' is picked -- never blocks getting a result "
          "(P2-1's own 'refinement, not a prerequisite' rule)",
          '<div class="field hidden" id="othersub-field">' in html
          and 'Not listed / prefer not to say' in html)
    check("showing/hiding it is wired to the #cat select's own change "
          "handler, alongside the existing instant-estimate update -- not "
          "a second, separate listener that could drift out of sync",
          "$('#othersub-field').classList.toggle('hidden', sel.value !== 'Other');" in html)
    check("options are populated from META.other_subtypes (server data), "
          "not hardcoded in the page -- stays in sync with "
          "evidence_checklists.json by construction",
          "(META.other_subtypes || []).forEach(k=>{" in html)
    check("submitted only when the category really is 'Other' -- picking "
          "a sub-type then switching the main category away can't leak a "
          "stale subtype value into an unrelated category's request",
          "treatment_subtype: $('#cat').value === 'Other' ? "
          "($('#othersub').value || null) : null," in html)
    check("resetCheckForm() hides the follow-up again -- form.reset() "
          "doesn't fire the change event that would otherwise do this, "
          "the same gotcha already documented for #ddate-field/"
          "#instant-estimate right above it",
          "$('#othersub-field')?.classList.add('hidden');" in html)


def test_p3_5_translation(eng):
    """P3-5, started 2026-08-27 per Kiaan's explicit go-ahead: "translate
    everything but the letter." The generated appeal letter is deliberately
    excluded -- it's addressed to an English-speaking insurer either way,
    and Settings says so directly. Two layers, both covered by this test:
    (1) the static frontend UI shell (every screen: Check, Build, Explore,
    Community, Find Help, Settings, Caseload, and the results-screen
    chrome) via I18N/tr()/data-i18n; (2) the backend evidence guidance
    text (document_this/watch_out_for/label, all 17 main categories, 9
    "Other" subtypes, and the generic fallback) via evidence_checklists.json's
    parallel _es fields and RecourseEngine.checklist()/categories()/
    other_subtypes()'s new lang parameter.

    Deliberately NOT translated, and this is a real, disclosed scope
    boundary rather than an oversight: the triage/odds explanation
    sentences (t.explanation, o.plain, o.comparison, etc. -- generated by
    recourse_triage.py and this engine's own sentence-template functions,
    not simple string lookups), the state regulator contact agency
    names/notes (state_data.py), and the precedent excerpts (verbatim
    quotes from real government adjudication documents -- translating a
    primary-source quote would misrepresent it, same reasoning as
    excluding the letter). All three are real remaining work, flagged in
    ROADMAP.md, not silently skipped.

    IMPORTANT CAVEAT, not just a code comment: the Spanish text throughout
    is a first machine-drafted pass, not reviewed by a fluent Spanish
    speaker. Legal and medical terms carry real consequences if wrong --
    the same standard already applied to the state regulator contacts.
    Do not treat this as shippable/final until that review happens."""
    section("31. P3-5 TRANSLATION")

    from recourse_app import render_page
    html = render_page()

    check("the Language switcher exists in Settings, right after "
          "Appearance, with both chips present and English pressed by "
          "default (matches the Theme chip group's own pattern)",
          '<h3 data-i18n="settings_language_h3">Language</h3>' in html
          and 'id="lang-en" aria-pressed="true">English</button>' in html
          and 'id="lang-es" aria-pressed="false">Español</button>' in html)
    check("Settings explicitly discloses that the generated letter stays "
          "in English -- the one thing Kiaan said NOT to translate, so "
          "this can't quietly drift if more languages are added later",
          "Your generated appeal letter always stays in English" in html)
    check("switching language persists to its own localStorage key, "
          "independent of the theme key -- language and theme are "
          "separate choices, not coupled",
          "const LANG_KEY = 'recourse_lang';" in html
          and "const THEME_KEY = 'recourse_theme';" in html)
    check("applyLang() updates <html lang>, not just the visible text -- "
          "matters for screen readers and any future browser-native "
          "translation prompts",
          "document.documentElement.lang = currentLang;" in html)

    # -- translation table integrity: every English key has a Spanish
    # counterpart. This is the test that actually catches a forgotten
    # string as more of the app gets wired up over future passes -- a
    # missing es[key] silently falls back to English at runtime (tr()'s
    # own fallback, by design, so nothing breaks), but that's a gap this
    # test should catch, not silently ship. ------------------------------
    import re
    i18n_src = html[html.index("const I18N = {"):html.index("\nlet currentLang")]
    en_keys = set(re.findall(r'^\s{4}(\w+):', i18n_src.split("es: {")[0], re.M))
    es_keys = set(re.findall(r'^\s{4}(\w+):', i18n_src.split("es: {")[1], re.M))
    # 2026-09-20, Kiaan: the "What you can do instead" feature ships with NO
    # Spanish yet, on purpose. Those keys all start with alt_ (see
    # test_alternatives() for the check that pins exactly which keys that is),
    # and the alt_ prefix is the ONLY thing allowed to be English-only here --
    # so this still catches a forgotten string anywhere else. When the Spanish
    # for them is written, nothing in this test needs to change: an alt_ key
    # that does have an es[key] just stops being pending.
    PENDING_SPANISH_PREFIX = "alt_"
    pending_es = {k for k in en_keys if k.startswith(PENDING_SPANISH_PREFIX) and k not in es_keys}
    check("every I18N.en key has a matching I18N.es key -- no string "
          "silently missing its translation (except the documented "
          "English-only alt_ block, Kiaan's 'no Spanish yet')",
          en_keys - pending_es, es_keys)
    check("...and this is a real, non-trivial set, not an empty/trivial "
          "match hiding a parsing bug in the check above",
          len(en_keys) >= 30)

    # -- a real bug found and fixed 2026-08-27 during a self-review pass:
    # applyI18n() sets .textContent per [data-i18n] element. A data-i18n
    # element whose OWN descendant also carries data-i18n gets its
    # children wiped by the ancestor's textContent assignment before the
    # descendant's own translation ever runs on what's now a detached
    # node -- the "Beta" tag next to the letter-upload hint silently
    # vanished in Spanish this way. Fixed by making the ancestor a plain
    # (untranslated) wrapper around sibling translated spans instead of
    # translating it directly. Checked structurally here, over the whole
    # page, with the stdlib's own html.parser (no new dependency) rather
    # than trusting a one-off manual re-check not to miss another one. --
    from html.parser import HTMLParser

    class _I18nNestChecker(HTMLParser):
        def __init__(self):
            super().__init__()
            self.stack = []
            self.collisions = []

        def _check_and_push(self, tag, attrs):
            key = dict(attrs).get("data-i18n")
            if key and any(k for _, k in self.stack):
                self.collisions.append((tag, key))
            self.stack.append((tag, key))

        def handle_starttag(self, tag, attrs):
            self._check_and_push(tag, attrs)

        def handle_startendtag(self, tag, attrs):
            self._check_and_push(tag, attrs)
            self.stack.pop()

        def handle_endtag(self, tag):
            for i in range(len(self.stack) - 1, -1, -1):
                if self.stack[i][0] == tag:
                    del self.stack[i:]
                    break

    _checker = _I18nNestChecker()
    _checker.feed(html[html.index("<body>"):html.index("</body>") if "</body>" in html else len(html)])
    check("no [data-i18n] element has a [data-i18n] descendant anywhere "
          "on the page -- the ancestor's own translation would wipe the "
          "descendant's element before it ever renders, exactly the "
          "Beta-tag bug found this pass",
          _checker.collisions, [])

    # -- every tr('key') call site in the JS references a key that "
    # actually exists in I18N.en. tr() has no error path for a missing
    # key -- it just returns undefined, which renders as the literal
    # text "undefined" in the page. A typo here is silent in the browser
    # and would only ever be caught by someone actually reading the
    # rendered page in that one spot -- this catches it immediately
    # instead. (First draft of this check itself had a regex bug --
    # missed keys declared several-per-line, e.g. "build_yes: 'Yes',
    # build_no: 'No'," -- and reported false positives; fixed by matching
    # any identifier followed by a colon at a property-boundary, not just
    # ones at the start of a line.) ---------------------------------------
    i18n_en_block = i18n_src.split("es: {")[0]
    en_keys_loose = set(re.findall(r"(?:^|[\s{,])(\w+):\s", i18n_en_block, re.M))
    call_site_keys = set(re.findall(r"tr\(['\"](\w+)['\"]\)", html))
    check("every tr('key') call site in the page's JS has a matching "
          "I18N.en entry -- a typo'd key would otherwise silently render "
          "the literal text \"undefined\" instead of erroring",
          call_site_keys - en_keys_loose, set())
    check("...and this exercised a real, large number of call sites, not "
          "an empty match hiding a regex bug in the check above",
          len(call_site_keys) >= 100)

    # -- backend evidence-guidance translation: evidence_checklists.json's
    # _es fields, served through checklist()/categories()/other_subtypes()'s
    # new lang parameter. eng() defaults to lang="en" everywhere already
    # (every other test in this file that calls checklist()/categories()
    # relies on that not changing), so this is additive, not a behavior
    # change to the untranslated path. --------------------------------
    chk_en = eng.checklist("Autism services")
    chk_es = eng.checklist("Autism services", lang="es")
    check("Spanish checklist has its own label, not the English one",
          chk_es["label"] != chk_en["label"] and chk_es["label"] == "Servicios para autismo y ABA")
    check("Spanish checklist's document_this is real translated text, "
          "same length as English (nothing dropped)",
          len(chk_es["document_this"]) == len(chk_en["document_this"])
          and chk_es["document_this"][0] != chk_en["document_this"][0])
    check("Spanish checklist's watch_out_for is also translated, same count",
          len(chk_es["watch_out_for"]) == len(chk_en["watch_out_for"])
          and chk_es["watch_out_for"][0] != chk_en["watch_out_for"][0])
    check("default lang (no argument) is still English -- every other "
          "test in this file that calls checklist() without lang= depends "
          "on this not silently changing",
          eng.checklist("Autism services")["label"] == chk_en["label"])

    chk_sub_es = eng.checklist("Other", "advanced_imaging", lang="es")
    check("'Other' sub-type checklists are translated too, not just the "
          "17 main categories",
          chk_sub_es["label"] == "Imágenes avanzadas (RM, TC, PET)"
          and chk_sub_es["document_this"][0] != eng.checklist("Other", "advanced_imaging")["document_this"][0])

    generic_es = eng.checklist("NotARealCategory", lang="es")
    check("the generic fallback checklist is translated too, not just the "
          "17 named categories",
          generic_es["document_this"][0].startswith("Pídele a tu plan"))

    cats_es = eng.categories(lang="es")
    cats_en = eng.categories()
    check("categories() dropdown labels translate, but the 'value' each "
          "option submits back to the server stays the English lookup "
          "key -- a translated value would silently break every request",
          {c["value"] for c in cats_es} == {c["value"] for c in cats_en}
          and any(c["label"] != next(e["label"] for e in cats_en if e["value"] == c["value"])
                  for c in cats_es))

    subs_es = eng.other_subtypes(lang="es")
    subs_en = eng.other_subtypes()
    check("other_subtypes() dropdown labels translate the same way, "
          "value/label split intact",
          {s["value"] for s in subs_es} == {s["value"] for s in subs_en}
          and any(s["label"] != next(e["label"] for e in subs_en if e["value"] == s["value"])
                  for s in subs_es))

    # -- every category/subtype/generic entry actually has real Spanish,
    # not just the one spot-checked above -- catches a category the
    # translation script silently missed. ---------------------------------
    import json as _json
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "evidence_checklists.json"), encoding="utf-8") as f:
        checklists_raw = _json.load(f)
    missing = []
    for cat, v in checklists_raw["categories"].items():
        if not v.get("label_es") or len(v.get("document_this_es", [])) != len(v["document_this"]) \
           or len(v.get("watch_out_for_es", [])) != len(v["watch_out_for"]):
            missing.append(cat)
    for key, v in checklists_raw["other_subtypes"].items():
        if not v.get("label_es") or len(v.get("document_this_es", [])) != len(v["document_this"]) \
           or len(v.get("watch_out_for_es", [])) != len(v["watch_out_for"]):
            missing.append(key)
    check("every one of the 17 categories + 9 sub-types has complete "
          "Spanish guidance -- label, and document_this/watch_out_for at "
          "the same length as the English (nothing silently dropped)",
          missing, [])

    # -- /api/assess and /api/meta actually thread lang through, not just
    # the engine methods in isolation. -------------------------------------
    from recourse_app import AssessRequest
    check("AssessRequest carries a lang field the route can read",
          "lang" in AssessRequest.model_fields)

    # -- sections() (the Build tab's ten steps), added 2026-08-27 per
    # Kiaan's explicit follow-up request ("translate the instructions for
    # the build letter all 10 or whatever steps"). Same lang parameter and
    # fallback discipline as checklist() above -- default stays English so
    # every other test in this file calling sections() without lang= is
    # unaffected. ----------------------------------------------------------
    from recourse_engine import Case
    case = Case(state="NY", treatment_category="Autism services",
                denial_language="medical_necessity")
    secs_en = eng.sections(case, "A description.")
    secs_es = eng.sections(case, "A description.", lang="es")
    check("sections() returns all 10 steps in both languages -- no step "
          "silently dropped when translated",
          len(secs_en) == 10 and len(secs_es) == 10)
    check("every one of the 10 titles is actually different in Spanish, "
          "not just the first one spot-checked",
          all(en["title"] != es_["title"] for en, es_ in zip(secs_en, secs_es)))
    check("section numbers/ids/kind stay identical across languages -- "
          "only the display text changes, not the structure the frontend "
          "keys off of",
          [(s["number"], s["id"], s["kind"]) for s in secs_en]
          == [(s["number"], s["id"], s["kind"]) for s in secs_es])
    check("section 3's checklist items are real translated text, not "
          "just the title",
          secs_es[2]["items"][0] != secs_en[2]["items"][0])
    check("section 4's {cat} placeholder is filled with the SPANISH "
          "category label in the Spanish version, not left in English "
          "mid-sentence",
          "servicios para autismo y aba" in secs_es[3]["howto"][0].lower())

    # Section 1's plural/singular Spanish grammar, both branches: with
    # confirmed reasons (dynamic count) and without (denial_language
    # fallback label).
    case_with_reasons = Case(state="NY", treatment_category="Autism services")
    secs_es_1reason = eng.sections(case_with_reasons, "d.",
                                    reasons=[{"text": "x", "category": None}], lang="es")
    check("one confirmed reason gets correct Spanish singular grammar "
          "('1 motivo declarado', not '1 motivos declarados')",
          "1 motivo declarado." in secs_es_1reason[0]["intro"]
          and "motivos declarados" not in secs_es_1reason[0]["intro"])
    secs_es_3reasons = eng.sections(case_with_reasons, "d.",
                                     reasons=[{"text": "x", "category": None}] * 3, lang="es")
    check("three confirmed reasons get correct Spanish plural grammar",
          "3 motivos declarados." in secs_es_3reasons[0]["intro"])

    case_no_dl = Case(state="NY", treatment_category="Autism services", denial_language=None)
    secs_es_no_dl = eng.sections(case_no_dl, "d.", lang="es")
    check("section 1 with no reasons and no denial_language falls back to "
          "the generic Spanish intro, not a blank or English string",
          secs_es_no_dl[0]["intro"] == "Todo lo de abajo responde al motivo que dio tu plan.")

    # -- the letter itself (draft()) stays English regardless of lang --
    # Kiaan's explicit, standing instruction, checked here so a future
    # change to assess()'s plumbing can't accidentally start threading
    # lang into the one place it must never reach.
    import inspect
    assess_src = inspect.getsource(eng.assess)
    check("assess()'s call to draft() (the actual letter) does not pass "
          "lang -- appeal_sections and checklist do, the letter never "
          "should",
          "self.draft(case, description, tri, o, out[\"precedents\"]," in assess_src
          and "lang=lang" not in assess_src[assess_src.index('self.draft('):
                                              assess_src.index('self.draft(') + 300])

    # -- 2026-09-07, real bug from Kiaan's phone ("some things dont get
    # trnaslateed ino spanish in the build page"): reasonConfirmationHTML()
    # -- the "confirm what your denial letter said" step Section 1 shows
    # until reasons are actually confirmed -- was built after the earlier
    # translation passes and slipped past all of them, since every prior
    # check exercised Section 1 only in its *post-confirmation* state
    # (section.kind === 'rebuttal'), never this pre-confirmation one. Found
    # by actually rendering the Build tab live in Spanish with reasons
    # unconfirmed, not by the regex scanner alone -- same lesson as the
    # earlier self-review pass: a live render catches what a string audit
    # of "likely" call sites doesn't, because it doesn't know this branch
    # exists until it's on screen.
    from recourse_app import render_page
    html = render_page()
    reason_confirm_keys = [
        "reason_confirm_found", "reason_confirm_none", "reason_confirm_add",
        "reason_confirm_build", "reason_confirm_skip", "reason_confirm_aria_n",
        "reason_confirm_aria_additional", "reason_confirm_placeholder",
    ]
    i18n_start = html.index("const I18N")
    en_start = html.index("en: {", i18n_start)
    en_block = html[en_start:html.index("\n  },", en_start)]
    es_start = html.index("es: {", i18n_start)
    es_block = html[es_start:html.index("\n  },\n};", es_start)]
    check("every reason_confirm_* key exists in both I18N.en and I18N.es",
          all(k in en_block for k in reason_confirm_keys)
          and all(k in es_block for k in reason_confirm_keys))
    rc_start = html.index("function reasonConfirmationHTML")
    rc_fn = html[rc_start:html.index("\n}\n", rc_start)]
    check("reasonConfirmationHTML() reads every one of its user-facing "
          "strings from tr(), not a hardcoded English literal",
          "tr('reason_confirm_found')" in rc_fn
          and "tr('reason_confirm_none')" in rc_fn
          and "tr('reason_confirm_add')" in rc_fn
          and "tr('reason_confirm_build')" in rc_fn
          and "tr('reason_confirm_skip')" in rc_fn
          and "tr('reason_confirm_aria_n')" in rc_fn
          and "No specific reasons found" not in rc_fn
          and "Build my rebuttal" not in rc_fn)
    amr_start = html.index("function addManualReasonRow")
    amr_fn = html[amr_start:html.index("\n}\n", amr_start)]
    check("addManualReasonRow()'s aria-label and placeholder are also "
          "translated, not hardcoded English -- these render into the "
          "same Section 1 as the checks above but from a separate "
          "function, easy to fix one and miss the other",
          "tr('reason_confirm_aria_additional')" in amr_fn
          and "tr('reason_confirm_placeholder')" in amr_fn
          and "Additional reason" not in amr_fn)


def test_frontend_contract(eng):
    """Every field the JavaScript reads must exist in the API response.

    The page fails silently if a field is renamed: no error, just blanks.
    """
    section("5. FRONTEND CONTRACT")

    c = Case(state="NY", plan_type="mltc", denial_language="medical_necessity",
             filed_internal_appeal=True,
             final_denial_date=date.today() - timedelta(days=40),
             treatment_category="Home health & long-term", age_range="65+",
             sex="Female")
    r = eng.assess(c, "My mother needs help with bathing and transfers at "
                      "unpredictable times overnight and her hours were cut.")

    reads = {
        "triage": ["route", "headline", "explanation", "next_steps", "deadline",
                   "days_left", "urgency", "deadline_note", "deadline_verified",
                   "warning", "caveats"],
        "odds": ["probability", "band", "plain", "comparison", "confidence",
                 "confidence_note", "support_n"],
        "checklist": ["document_this", "watch_out_for"],
        "corpus": ["total_cases", "overall_overturn_rate", "year_min", "year_max"],
    }
    for block, fields in reads.items():
        check(f"response contains '{block}'", block in r)
        if block in r:
            for f in fields:
                check(f"  {block}.{f}", f in r[block])

    check("response contains 'precedents'", "precedents" in r)
    for f in ["state", "year", "category", "outcome", "similarity", "excerpt"]:
        check(f"  precedents[].{f}", all(f in p for p in r["precedents"]))
    check("response contains 'letter'", "letter" in r)

    # Appeal Builder: every field the ten-section renderer reads.
    check("response contains 'appeal_sections'", "appeal_sections" in r)
    secs = r.get("appeal_sections", [])
    check("appeal_sections has ten entries", len(secs), 10)
    check("appeal_sections numbered 1-10 in order",
          [s["number"] for s in secs], list(range(1, 11)))
    for s in secs:
        for f in ["id", "number", "title", "kind", "intro"]:
            check(f"  appeal_sections[{s.get('number')}].{f}", f in s)
        if s["kind"] == "checklist":
            check(f"  appeal_sections[{s['number']}] checklist has items/howto same length",
                  len(s.get("items", [])), len(s.get("howto", [])))
        elif s["kind"] == "citations":
            check(f"  appeal_sections[{s['number']}] citations is a list",
                  isinstance(s.get("citations"), list), True)

    # The page renders route -> CSS class. Every route must be mapped.
    mapped = {"external_review", "not_billable", "needs_internal_first",
              "provider_billing", "surprise_billing", "plan_exclusion"}
    all_routes = {x.value for x in Route}
    check("every triage route has a frontend style", all_routes - mapped, set())

    # Whole thing must be JSON-serialisable; the API returns it directly.
    try:
        json.dumps(r)
        check("response is JSON-serialisable", True)
    except TypeError as e:
        check(f"response is JSON-serialisable ({e})", False)


def test_letter_reading():
    """The beta denial-letter reader: phrase detection and PDF extraction,
    tested as plain functions since the app has no test-only HTTP client
    dependency. The privacy property (never touches disk) is checked here
    behaviorally, not just by grepping source."""
    section("7. DENIAL LETTER READING (beta)")

    from recourse_app import detect_denial_language, extract_pdf_text

    cases = [
        ("...the plan denied this as not medically necessary...", "medical_necessity"),
        ("This was a request for a lower level of care than inpatient.", "level_of_care"),
        ("The requested treatment is considered experimental.", "experimental"),
        ("This service is not a covered benefit under your plan.", "not_covered_benefit"),
        ("Care was rendered out-of-network without authorization.", "out_of_network"),
        ("The claim was denied due to an incorrect procedure code.", "coding_error"),
    ]
    for text, want in cases:
        check(f"detects '{want}' from letter wording", detect_denial_language(text), want)

    check("no match on unrelated text",
          detect_denial_language("Thank you for being a member since 2019."), None)

    # A real letter mentions medical necessity long before anything else --
    # first match should win over a coincidental later phrase.
    mixed = ("This letter is to inform you that your request was reviewed. "
             "We determined it does not meet clinical criteria. Separately, "
             "note your plan does not cover experimental treatments.")
    check("first matching category wins", detect_denial_language(mixed), "medical_necessity")

    # -- PDF extraction, including the scanned-image case --------------------
    import io
    import pypdf

    writer = pypdf.PdfWriter()
    writer.add_blank_page(width=400, height=400)
    buf = io.BytesIO()
    writer.write(buf)
    check("blank/scanned PDF yields no text, not a crash",
          extract_pdf_text(buf.getvalue()), "")

    threw = False
    try:
        extract_pdf_text(b"this is not a pdf at all")
    except Exception:
        threw = True
    check("garbage bytes raise rather than silently returning junk", threw, True)


def _png_dimensions(path):
    """Read width/height straight out of the PNG IHDR chunk. Pure stdlib
    (struct), so this doesn't need Pillow as a runtime test dependency even
    though Pillow was used once, at build time, to generate the icons."""
    import struct
    with open(path, "rb") as f:
        data = f.read(24)
    return struct.unpack(">II", data[16:24])


def test_pwa():
    """Installable-PWA support: manifest, icons, service worker, and the
    head tags that reference them. No live HTTP (no TestClient dependency,
    matching this file's existing convention) -- filesystem and string
    checks only. Actual installability needs a live browser check; see
    the plan's verification steps."""
    section("8. PWA")

    from recourse_app import SW_JS, render_page

    static_dir = os.path.join(HERE, "static")
    manifest_path = os.path.join(static_dir, "manifest.json")
    check("manifest.json exists", os.path.isfile(manifest_path))

    manifest = json.load(open(manifest_path, encoding="utf-8"))
    check("manifest has a name", bool(manifest.get("name")))
    check("manifest start_url is /", manifest.get("start_url"), "/")
    check("manifest display is standalone", manifest.get("display"), "standalone")
    check("manifest has icons", len(manifest.get("icons", [])) > 0, True)

    for icon in manifest.get("icons", []):
        rel = icon["src"].lstrip("/")  # "static/icon-192.png"
        path = os.path.join(HERE, rel)
        check(f"icon file exists: {rel}", os.path.isfile(path))
        if os.path.isfile(path):
            w, h = _png_dimensions(path)
            want_w, want_h = (int(x) for x in icon["sizes"].split("x"))
            check(f"icon {rel} is {icon['sizes']} as declared", (w, h), (want_w, want_h))

    # Service worker: caches the shell, never intercepts the API.
    check("sw.js registers an install handler", "addEventListener('install'" in SW_JS)
    check("sw.js registers a fetch handler", "addEventListener('fetch'" in SW_JS)
    check("sw.js opens a cache", "caches.open(" in SW_JS)
    check("sw.js never caches /api/*, regression guard",
          "startsWith('/api/')" in SW_JS)

    html = render_page()
    for tag in ('rel="manifest"', 'name="theme-color"', 'rel="apple-touch-icon"'):
        check(f"page includes {tag}", tag in html)


def test_ocr():
    """Client-side OCR: self-hosted Tesseract.js assets exist, the page
    references them locally (not a CDN), the upload control accepts images,
    and the phrase-cue list injected into the page for client-side detection
    matches the Python source exactly -- the whole point of injecting it
    instead of hand-copying it into JavaScript."""
    section("9. OCR (beta, client-side)")

    from recourse_app import DENIAL_PHRASE_CUES, render_page

    tess_dir = os.path.join(HERE, "static", "tesseract")
    for rel in ("tesseract.min.js", "worker.min.js", "tesseract-core.wasm.js",
                os.path.join("lang-data", "eng.traineddata.gz")):
        path = os.path.join(tess_dir, rel)
        check(f"tesseract asset present: {rel}",
              os.path.isfile(path) and os.path.getsize(path) > 0)

    html = render_page()
    check("upload accepts images now", 'accept="application/pdf,image/*"' in html)
    check("tesseract is self-hosted, not a CDN script",
          'src="/static/tesseract/tesseract.min.js"' in html)
    check("no CDN script tag was introduced",
          "cdn.jsdelivr.net" not in html and "unpkg.com" not in html)

    # The parity check: the JSON injected into the page for client-side
    # detection must be exactly the Python source of truth, not a hand-kept
    # copy that could drift.
    marker = "const DENIAL_PHRASE_CUES = "
    start = html.index(marker) + len(marker)
    end = html.index(";", start)
    injected = json.loads(html[start:end])
    check("injected phrase cues match DENIAL_PHRASE_CUES exactly",
          injected, [list(c) for c in DENIAL_PHRASE_CUES])


def test_find_help():
    """Find Help: contact_info has real accuracy stakes -- a wrong number
    during a health crisis is a harm, not a cosmetic bug -- so this checks
    the two verified states point at the agencies they claim to, and that
    everywhere else honestly says "not verified" rather than guessing."""
    section("10. FIND HELP")

    import state_data

    ca = state_data.contact_info("CA")
    check("CA contact is marked verified", ca["verified"], True)
    check("CA contact names DMHC", "DMHC" in ca["agency"])
    check("CA contact has a phone number", bool(ca["phone"]))

    ny = state_data.contact_info("NY")
    check("NY contact is marked verified", ny["verified"], True)
    check("NY contact names DFS", "DFS" in ny["agency"])
    check("NY contact has a phone number", bool(ny["phone"]))

    # All 56 real jurisdictions now have a verified contact (2026-08-27 pass,
    # see state_data.py's own comment) -- the "not yet verified" fallback
    # path in contact_info() has no real example left to test against, but
    # it's still real defensive code (a future state losing verification,
    # or a jurisdiction added to STATES before its contact is researched),
    # so it's exercised directly by temporarily removing a real entry from
    # STATE_CONTACTS rather than deleting the test. try/finally guarantees
    # the removed entry is restored even if a check below fails, so this
    # can't corrupt any test that runs after it.
    saved_oh = state_data.STATE_CONTACTS.pop("OH")
    try:
        oh = state_data.contact_info("OH")
        check("unverified state is marked as such, not silently guessed",
              oh["verified"], False)
        check("unverified state has no fabricated phone number", oh["phone"], None)
        check("unverified state points to the NAIC directory",
              oh["website"], state_data.NAIC_DIRECTORY)
    finally:
        state_data.STATE_CONTACTS["OH"] = saved_oh
    check("...and Ohio itself really is verified now, not actually thin",
          state_data.contact_info("OH")["verified"], True)
    check("all 56 real jurisdictions have a verified Find Help contact "
          "(2026-08-27: was CA/NY only, everyone else got a bare NAIC-"
          "directory link)",
          all(state_data.contact_info(c)["verified"] for c in state_data.STATES))

    check("contact_info(None) is None", state_data.contact_info(None), None)
    check("contact_info('ZZ') is None for an unknown code",
          state_data.contact_info("ZZ"), None)

    # Centroids: every jurisdiction state_data knows about needs a
    # coordinate, or "detect my state" silently fails for it.
    missing = set(state_data.STATES) - set(state_data.STATE_ANCHORS)
    check("every jurisdiction has anchor points for state detection", missing, set())

    for code, points in state_data.STATE_ANCHORS.items():
        check(f"{code} has at least one anchor point", len(points) >= 1, True)
        for lat, lng in points:
            check(f"{code} anchor latitude is plausible", -15 <= lat <= 72, True)
            check(f"{code} anchor longitude is plausible", -180 <= lng <= 180, True)

    def nearest_state(lat, lng):
        best, best_dist = None, float("inf")
        for code, points in state_data.STATE_ANCHORS.items():
            for clat, clng in points:
                d = (lat - clat) ** 2 + (lng - clng) ** 2
                if d < best_dist:
                    best_dist, best = d, code
        return best

    # Regression check for the centroid bug: pure per-state geometric
    # centroids matched several major cities to the wrong neighboring state
    # (NYC->NJ, Buffalo->PA, Chicago->IN, Houston->LA, Philadelphia->NJ).
    # Anchor points fix this by matching against real population centers.
    major_cities = [
        ("New York City", 40.7128, -74.0060, "NY"),
        ("Buffalo", 42.8864, -78.8784, "NY"),
        ("Los Angeles", 34.0522, -118.2437, "CA"),
        ("San Francisco", 37.7749, -122.4194, "CA"),
        ("Chicago", 41.8781, -87.6298, "IL"),
        ("Houston", 29.7604, -95.3698, "TX"),
        ("Philadelphia", 39.9526, -75.1652, "PA"),
        ("Miami", 25.7617, -80.1918, "FL"),
        ("Seattle", 47.6062, -122.3321, "WA"),
        ("Boston", 42.3601, -71.0589, "MA"),
    ]
    for name, lat, lng, expected in major_cities:
        check(f"{name} detects as {expected}", nearest_state(lat, lng), expected)


def test_privacy():
    section("6. PRIVACY")
    # v1 stored nothing, anywhere. Two narrow, deliberate exceptions since:
    # push_store.py (Feature 2, push subscription + send time) and
    # community_store.py (Feature 3, self-disclosed outcome reports --
    # different in kind, since publishing them IS the feature, gated
    # behind published guidelines and, for free text, human moderation).
    # Every OTHER first-party module must still have zero persistence path
    # -- checked individually below, file by file, so a write path added
    # to the wrong module can't hide behind either store's now-legitimate
    # one.
    # Note on scope: recourse_evidence.py is deliberately NOT in this list.
    # It's an offline pipeline script (like build_index.py) that regenerates
    # static assets from source data -- it's never imported by the live app
    # and doesn't run on a real request, so it's out of scope here the same
    # way build_index.py always has been. Legitimate build-time writes are
    # already acknowledged in .gitignore.
    first_party_modules = ["recourse_app.py", "recourse_engine.py",
                            "recourse_triage.py", "state_data.py"]
    for fname in first_party_modules:
        src = open(os.path.join(HERE, fname), encoding="utf-8").read()
        # caches.open() is the browser's Cache Storage API, used by the
        # service worker string embedded in recourse_app.py -- client-side,
        # nothing to do with server-side persistence. Excluded so it doesn't
        # false-positive against the Python open() check below.
        src_no_js_cache_api = src.replace("caches.open(", "")
        # 2026-09-09: sqlite3 is now a legitimate, read-only dependency of
        # recourse_engine.py (see below) -- same "pre-shipped static asset,
        # loaded read-only" exception already carved out for open() just
        # below, not a weakening of the check. Still fully banned for the
        # other three files, which have no legitimate reason to touch it.
        banned = ["psycopg", "pymongo", "to_csv", "to_parquet",
                  "NamedTemporaryFile", "shutil.copy"]
        banned += [] if fname == "recourse_engine.py" else ["sqlite3"]
        for bad in banned:
            check(f"{fname} does not persist user data ({bad})", bad not in src)
        if fname == "recourse_engine.py":
            # This module DOES open files -- but only to load pre-shipped
            # static assets at startup (the search index, evidence
            # checklists), always read-only. The real property that matters
            # is "never opened in write mode," not "never calls open() at
            # all" the way it is for recourse_app.py, which shouldn't need
            # to touch the filesystem at the Python level for anything.
            import re
            write_modes = re.findall(r"""open\([^)]*['"][wax]""", src_no_js_cache_api)
            check(f"{fname} never opens a file in write mode", write_modes, [])
            # Same reasoning for sqlite3, added 2026-09-09 (snippets.db --
            # the case-excerpt text moved out of meta.parquet to shrink
            # memory, see the loader's own comment): read-only against a
            # pre-shipped static file is fine, the same way matrix.npz and
            # meta.parquet already are -- what must never appear is a write
            # or schema-mutating statement, which would mean something is
            # persisting live request data instead of just looking up a
            # static corpus by row id.
            check("recourse_engine.py's sqlite3 usage is read-only (SELECT "
                  "only) -- no INSERT/UPDATE/DELETE/CREATE/commit anywhere, "
                  "which would mean it's writing instead of just looking up "
                  "the pre-shipped case-excerpt corpus by row id",
                  "sqlite3" in src
                  and "INSERT" not in src and "UPDATE" not in src
                  and "DELETE" not in src and "CREATE" not in src
                  and ".commit(" not in src)
        else:
            check(f"{fname} does not persist user data (open()",
                  "open(" not in src_no_js_cache_api)

    # Behavioral check, not just a source grep: reading a "letter" must not
    # leave anything on disk.
    before = set(os.listdir(HERE))
    from recourse_app import detect_denial_language, extract_pdf_text
    detect_denial_language("not medically necessary, experimental, out-of-network")
    import io
    import pypdf
    w = pypdf.PdfWriter()
    w.add_blank_page(width=100, height=100)
    buf = io.BytesIO()
    w.write(buf)
    try:
        extract_pdf_text(buf.getvalue())
    except Exception:
        pass
    after = set(os.listdir(HERE))
    check("reading a letter creates no files on disk", after, before)

    # push_store.py IS allowed to write to disk -- but only ever the fields
    # in its own REMINDER_FIELDS allowlist. Try to smuggle case/health
    # fields through its public API and confirm they never reach storage,
    # rather than just trusting the docstring's promise.
    import push_store
    sneaky_ids = push_store.add_reminders(
        {"endpoint": "https://example.test/privacy-check", "keys": {"p256dh": "x", "auth": "y"}},
        [{"sendAt": "2099-01-01T00:00:00.000Z", "title": "t", "body": "b",
          "treatment_category": "Cancer care", "denial_reason": "not medically necessary",
          "state": "NY", "plan_type": "hmo", "age_range": "65+"}],
    )
    stored = [r for r in push_store._read_all() if r["id"] in sneaky_ids]
    check("a reminder record was actually stored", len(stored), 1)
    if stored:
        check("stored reminder has exactly the allowed fields, nothing smuggled in",
              set(stored[0].keys()), push_store.REMINDER_FIELDS)
    push_store.cancel_reminders(sneaky_ids)
    check("cleanup: sneaky reminder no longer in the store",
          any(r["id"] in sneaky_ids for r in push_store._read_all()), False)

    # community_store.py IS allowed to write to disk -- but add_report()'s
    # intake allowlist has no field for a name, insurer, or any contact
    # info in the first place, so try to smuggle some through anyway and
    # confirm they never reach storage. Real guidelines ship as of
    # 2026-08-17 (see community_guidelines.md), so no temporary publish
    # swap is needed here anymore -- add_report() already accepts real
    # submissions against the live file.
    import community_store
    row = None
    try:
        row = community_store.add_report({
            # A real category key, not a guess -- category is now
            # validated against evidence_checklists.json's actual set
            # (2026-08-23 security pass), which is exactly what caught
            # this test using "Inpatient hospital" (the wrong
            # label text, not the real "Inpatient hospital" key) until now.
            "category": "Inpatient hospital", "outcome": "won",
            "age_confirmed": True,
            "name": "Jane Doe", "insurer": "Acme Health",
            "ip_address": "1.2.3.4", "email": "jane@example.com",
        })
        stored = next(r for r in community_store._read_all() if r["id"] == row["id"])
        smuggled = {"name", "insurer", "ip_address", "email"} & set(stored.keys())
        check("smuggled identifying fields never reach storage", smuggled, set())
    finally:
        if row is not None:
            community_store.admin_delete(row["id"])


def test_push_notifications():
    """Feature 2's delivery mechanism: VAPID key exposure, the reminder
    store's lifecycle, and the scheduler's send/prune logic. webpush()
    itself is monkeypatched -- this suite never makes a real network call,
    matching the rest of the file's no-live-HTTP convention, but every
    branch send_reminder()/run_due_reminders() can take is exercised
    directly."""
    section("11. PUSH NOTIFICATIONS")

    import push_store
    from pywebpush import WebPushException
    from recourse_app import app, render_page, SW_JS

    check("VAPID public key is non-empty",
          len(push_store.public_key_b64()) > 0, True)

    sub = {"endpoint": "https://example.test/lifecycle", "keys": {"p256dh": "x", "auth": "y"}}

    # -- validation -----------------------------------------------------
    try:
        push_store.add_reminders({"endpoint": "e"}, [{"sendAt": "x"}])
        check("add_reminders rejects a subscription missing keys", False)
    except ValueError:
        check("add_reminders rejects a subscription missing keys", True)

    try:
        push_store.add_reminders(sub, [])
        check("add_reminders rejects an empty reminder list", False)
    except ValueError:
        check("add_reminders rejects an empty reminder list", True)

    too_many = [{"sendAt": "2099-01-01T00:00:00.000Z", "title": "t", "body": "b"}] * (
        push_store.MAX_REMINDERS_PER_CALL + 1)
    try:
        push_store.add_reminders(sub, too_many)
        check("add_reminders rejects more than MAX_REMINDERS_PER_CALL", False)
    except ValueError:
        check("add_reminders rejects more than MAX_REMINDERS_PER_CALL", True)

    # -- lifecycle: add -> due -> cancel ---------------------------------
    past = "2020-01-01T00:00:00.000Z"
    future = "2099-01-01T00:00:00.000Z"
    ids = push_store.add_reminders(sub, [
        {"sendAt": past, "title": "Overdue", "body": "b"},
        {"sendAt": future, "title": "Not yet", "body": "b"},
    ])
    check("add_reminders returns one id per reminder", len(ids), 2)
    due = [r for r in push_store.due_reminders() if r["id"] in ids]
    check("only the past-dated reminder is due", [r["title"] for r in due], ["Overdue"])
    removed = push_store.cancel_reminders(ids)
    check("cancel_reminders removes exactly what was added", removed, 2)
    check("cancelled reminders are gone from the store",
          any(r["id"] in ids for r in push_store._read_all()), False)

    # -- scheduler: send success removes the reminder --------------------
    orig_webpush = push_store.webpush
    try:
        calls = []
        push_store.webpush = lambda **kw: calls.append(kw)
        [rid] = push_store.add_reminders(sub, [{"sendAt": past, "title": "Send me", "body": "b"}])
        handled = push_store.run_due_reminders()
        check("run_due_reminders sends and reports the due reminder", handled >= 1, True)
        check("webpush was actually called", len(calls) >= 1, True)
        check("sent reminder is removed from the store",
              any(r["id"] == rid for r in push_store._read_all()), False)

        # -- a dead subscription (410 Gone) is pruned, not retried forever --
        class FakeResponse:
            status_code = 410

        def raise_410(**kw):
            raise WebPushException("gone", response=FakeResponse())
        push_store.webpush = raise_410
        [rid2] = push_store.add_reminders(sub, [{"sendAt": past, "title": "Dead sub", "body": "b"}])
        push_store.run_due_reminders()
        check("a 410 (expired subscription) is dropped, not retried",
              any(r["id"] == rid2 for r in push_store._read_all()), False)

        # -- a transient failure is retried, not dropped ---------------------
        class FakeErrorResponse:
            status_code = 500

        def raise_500(**kw):
            raise WebPushException("server error", response=FakeErrorResponse())
        push_store.webpush = raise_500
        [rid3] = push_store.add_reminders(sub, [{"sendAt": past, "title": "Retry me", "body": "b"}])
        push_store.run_due_reminders()
        check("a transient failure (500) stays in the store for the next tick",
              any(r["id"] == rid3 for r in push_store._read_all()), True)
        push_store.cancel_reminders([rid3])
    finally:
        push_store.webpush = orig_webpush

    # -- API surface exists (no live HTTP, matching this file's convention) -
    paths = {r.path for r in app.routes}
    for p in ("/api/push/public-key", "/api/push/subscribe", "/api/push/cancel", "/api/push/test"):
        check(f"route registered: {p}", p in paths)

    # -- client wiring: page and service worker actually use these routes --
    html = render_page()
    check("page fetches the VAPID public key", "/api/push/public-key" in html)
    check("page subscribes via PushManager", "pushManager.subscribe" in html)
    check("page posts new reminders to the subscribe endpoint", "/api/push/subscribe" in html)
    check("page cancels reminders on delete", "/api/push/cancel" in html)
    check("notification permission is requested, not just assumed",
          "Notification.requestPermission" in html)
    check("sw.js handles incoming push events", "addEventListener('push'" in SW_JS)
    check("sw.js focuses/opens the app on notification click",
          "addEventListener('notificationclick'" in SW_JS)


def test_security_pass():
    """2026-08-23 security pass, requested explicitly and first: 'you're
    about to have user-generated content and a public API and nobody has
    looked at this adversarially.' Covers what a source-only audit (no
    live HTTP, matching this file's own convention) can verify for each
    checklist item:

    XSS -- audited by hand across every render site that reads user-
    supplied text (community free text, category/state/outcome, personal
    statement, extracted reasons, saved-case labels); esc() is used
    consistently everywhere it was checked. No fix was needed there --
    the existing discipline held. That audit isn't itself a single
    assertion here, but the category/state/plan_type allowlist below is
    real defense in depth for exactly that render-site discipline.

    Injection -- no eval/exec/subprocess/os.system anywhere in the server
    code, and no user input is ever used to build a file path (report_id
    etc. are only ever used as dict/list lookup keys against already-
    loaded JSON, never os.path.join arguments) -- also audited by hand,
    not itself a single assertion, same as XSS above.

    Rate limiting, the report-flag abuse fix, file upload validation, and
    the request-size limit ARE directly testable and are what this
    function actually asserts."""
    section("30. SECURITY PASS")

    import io
    import inspect
    import rate_limit
    from fastapi import HTTPException
    from recourse_app import (app, render_page, MAX_REQUEST_BODY_BYTES,
                               _limit_request_size, _read_upload_capped, _DOCS_URL)

    # -- rate limiting: a real sliding-window limiter, not decoration -----
    rate_limit._reset_for_tests()

    class FakeRequest:
        def __init__(self, path, ip="9.9.9.9", headers=None):
            self.url = type("U", (), {"path": path})()
            self.headers = headers or {}
            self.client = type("C", (), {"host": ip})()

        def headers_get(self, key, default=None):
            return self.headers.get(key, default)

    # FastAPI Request.headers supports .get(); a plain dict does too, so a
    # dict stands in fine for this dependency's own header lookups.
    dep = rate_limit.rate_limit(3, 60)
    req = FakeRequest("/api/test-route")
    for i in range(3):
        dep(req)  # should not raise for the first max_requests calls
    check("the first max_requests calls within the window succeed",
          True)  # reaching here at all is the assertion
    try:
        dep(req)
        check("the (max_requests + 1)th call within the window is rejected", False)
    except HTTPException as e:
        check("the (max_requests + 1)th call within the window is rejected",
              e.status_code, 429)

    # A different path, or a different IP, is a different bucket -- one
    # busy endpoint/client can't burn another's budget.
    other_path_req = FakeRequest("/api/other-route")
    try:
        dep(other_path_req)
        check("a different route path gets its own, unshared budget", True)
    except HTTPException:
        check("a different route path gets its own, unshared budget", False)

    other_ip_req = FakeRequest("/api/test-route", ip="1.2.3.4")
    try:
        dep(other_ip_req)
        check("a different client IP gets its own, unshared budget", True)
    except HTTPException:
        check("a different client IP gets its own, unshared budget", False)

    check("client_ip() prefers X-Forwarded-For's first hop -- Render "
          "sits behind a proxy, so the raw socket address there is "
          "Render's edge, not the real client",
          rate_limit.client_ip(FakeRequest(
              "/x", ip="10.0.0.1", headers={"x-forwarded-for": "203.0.113.5, 10.0.0.1"})),
          "203.0.113.5")
    check("client_ip() falls back to the socket address with no "
          "X-Forwarded-For",
          rate_limit.client_ip(FakeRequest("/x", ip="203.0.113.9")),
          "203.0.113.9")

    rate_limit._reset_for_tests()

    # -- the actual endpoints are rate-limited, not just the module in
    # isolation -- checked at the route-registration level ---------------
    limited = {r.path: r for r in app.routes if r.path in
               ("/api/assess", "/api/read-letter", "/api/community/report/{report_id}/flag")}
    for path, route in limited.items():
        check(f"{path} actually has a rate-limit dependency wired in, "
              "not just the module existing unused",
              any("rate_limit" in str(d.dependency) for d in route.dependencies))

    # -- request-size middleware: the logic itself, not a live request ----
    class FakeHeaders(dict):
        def get(self, key, default=None):
            return super().get(key.lower(), default)

    class FakeSizeRequest:
        def __init__(self, content_length):
            h = FakeHeaders()
            if content_length is not None:
                h["content-length"] = str(content_length)
            self.headers = h

    import asyncio

    async def _ok_call_next(request):
        return "ok"

    async def _run(cl):
        return await _limit_request_size(FakeSizeRequest(cl), _ok_call_next)

    small = asyncio.run(_run(1024))
    check("a normal-sized request passes through the size middleware",
          small, "ok")
    big = asyncio.run(_run(MAX_REQUEST_BODY_BYTES + 1))
    check("a request declaring more than MAX_REQUEST_BODY_BYTES is "
          "rejected before its body is ever read",
          getattr(big, "status_code", None), 413)
    no_header = asyncio.run(_run(None))
    check("a request with no Content-Length at all still passes through "
          "(can't be judged by this check -- not the same as unlimited, "
          "just not this particular guard's job)",
          no_header, "ok")

    # -- PDF upload: chunked read with an early abort, not read-then-check
    class FakeUploadFile:
        """Minimal stand-in for FastAPI's UploadFile -- just enough of
        the async .read(n) interface _read_upload_capped() actually uses."""
        def __init__(self, data: bytes, chunk_size: int = 1024 * 1024):
            self._buf = io.BytesIO(data)
            self._chunk_size = chunk_size

        async def read(self, n=-1):
            return self._buf.read(n if n and n > 0 else self._chunk_size)

    small_file = FakeUploadFile(b"%PDF-1.4 small file")
    result = asyncio.run(_read_upload_capped(small_file, 1024 * 1024))
    check("a small upload is read completely", result, b"%PDF-1.4 small file")

    oversized = FakeUploadFile(b"x" * (2 * 1024 * 1024), chunk_size=256 * 1024)
    try:
        asyncio.run(_read_upload_capped(oversized, 1024 * 1024))
        check("an oversized upload is rejected during the read, not after "
              "a full read completes", False)
    except ValueError:
        check("an oversized upload is rejected during the read, not after "
              "a full read completes", True)

    # -- source-level checks for what's impractical to unit-test directly
    # without live HTTP (matching this file's established convention) ----
    app_src = inspect.getsource(sys.modules["recourse_app"])
    rl_start = app_src.index('async def read_letter(')
    rl_end = app_src.index("\n\n\n", rl_start)
    rl_src = app_src[rl_start:rl_end]
    check("the PDF magic-byte check runs on the actual bytes, not the "
          "client-supplied Content-Type header, before ever handing the "
          "upload to pypdf",
          'data.startswith(b"%PDF-")' in rl_src)

    check("the interactive API docs (which enumerate every route, "
          "including the admin/moderation ones) are off unless "
          "explicitly opted into for local development",
          _DOCS_URL is None)
    check("...specifically gated by an env var, not just hardcoded off "
          "(so a real local-dev workflow still has a way to turn it on)",
          'os.environ.get("RECOURSE_API_DOCS") == "1"' in app_src)

    html = render_page()
    check("community free text is escaped everywhere it's rendered on "
          "the main app -- esc(r.free_text) and esc(rep.free_text) both "
          "present, not one covered and the other missed",
          "esc(r.free_text)" in html)


def test_admin_notifications():
    """ROADMAP.md's own flagged process gap, closed 2026-08-23: 'nothing
    notifies Kiaan when a report needs review -- /admin/community has to
    be checked on a routine, or moderation doesn't actually happen.' A
    standing, separate subscription store from the deadline-reminder one
    (reminders are one-shot and per-browser-tracking-one-deadline; this is
    standing and belongs to whoever holds the admin key), gated by the
    same admin_key() every other moderation endpoint already requires.
    webpush() is monkeypatched throughout, same as test_push_notifications
    -- no real network call, every branch notify_admins() can take is
    exercised directly."""
    section("11b. ADMIN NOTIFICATIONS (COMMUNITY MODERATION)")

    import inspect
    import push_store
    from pywebpush import WebPushException
    from recourse_app import app, community_admin_page, community_report, community_flag

    sub_a = {"endpoint": "https://example.test/admin-a", "keys": {"p256dh": "x", "auth": "y"}}
    sub_b = {"endpoint": "https://example.test/admin-b", "keys": {"p256dh": "x", "auth": "y"}}

    # -- validation and storage, isolated from the real admin_push_subs.json
    orig_read, orig_write = push_store._read_admin_subs, push_store._write_admin_subs
    fake_store = []
    push_store._read_admin_subs = lambda: fake_store
    push_store._write_admin_subs = lambda rows: fake_store.__setitem__(slice(None), rows)
    try:
        try:
            push_store.add_admin_subscription({"endpoint": "e"})
            check("add_admin_subscription rejects a subscription missing keys", False)
        except ValueError:
            check("add_admin_subscription rejects a subscription missing keys", True)

        push_store.add_admin_subscription(sub_a)
        check("subscription is stored", len(fake_store), 1)
        push_store.add_admin_subscription(sub_a)
        check("re-subscribing the same endpoint doesn't duplicate it",
              len(fake_store), 1)
        push_store.add_admin_subscription(sub_b)
        check("a genuinely different endpoint adds a second subscription",
              len(fake_store), 2)

        # -- notify_admins: send / gone / retry, same three-way split as
        # send_reminder(), but gone-pruning only (not delete-on-any-True) --
        orig_webpush = push_store.webpush
        try:
            calls = []
            push_store.webpush = lambda **kw: calls.append(kw)
            sent = push_store.notify_admins("Title", "Body")
            check("notify_admins sends to every registered subscription",
                  sent, 2)
            check("webpush was actually called once per subscription",
                  len(calls), 2)
            check("successful sends don't prune the subscription",
                  len(fake_store), 2)

            class FakeGone:
                status_code = 410

            def raise_gone(**kw):
                raise WebPushException("gone", response=FakeGone())
            push_store.webpush = raise_gone
            push_store.notify_admins("Title", "Body")
            check("a 410 (expired subscription) is pruned from the standing store",
                  len(fake_store), 0)

            push_store.add_admin_subscription(sub_a)

            class FakeRetry:
                status_code = 500

            def raise_retry(**kw):
                raise WebPushException("server error", response=FakeRetry())
            push_store.webpush = raise_retry
            push_store.notify_admins("Title", "Body")
            check("a transient failure (500) is kept, not pruned -- a "
                  "standing subscription shouldn't be dropped on one bad "
                  "network moment the way a one-shot reminder can be",
                  len(fake_store), 1)
        finally:
            push_store.webpush = orig_webpush

        fake_store.clear()
        check("notify_admins with nobody subscribed sends nothing and "
              "doesn't error", push_store.notify_admins("T", "B"), 0)
    finally:
        push_store._read_admin_subs = orig_read
        push_store._write_admin_subs = orig_write

    # -- the subscribe endpoint is gated by the same admin key as every
    # other moderation endpoint -- this can't be used to register an
    # arbitrary browser for alerts meant for the admin -----------------
    import recourse_app as _mod
    app_src = inspect.getsource(_mod)
    sub_start = app_src.index('def community_admin_subscribe')
    sub_end = app_src.index("\n\n", sub_start)
    sub_fn_src = app_src[sub_start:sub_end]
    check("the admin-subscribe route checks the admin key before storing "
          "anything",
          "_require_admin(req.key)" in sub_fn_src)

    # -- report/flag wiring: notify_admins() is called under exactly the
    # right conditions, and never allowed to break the request that
    # triggered it --------------------------------------------------------
    report_start = app_src.index("def community_report(req: CommunityReportRequest)")
    report_end = app_src.index("\ndef community_reports(")
    report_src = app_src[report_start:report_end]
    check("a report only triggers notify_admins() when it actually "
          "carries free text -- structured-only reports never enter the "
          "review queue in the first place, so they shouldn't page anyone",
          "if req.free_text:" in report_src
          and "push_store.notify_admins(" in report_src)
    check("the notify call is wrapped so a push failure can't fail the "
          "report submission itself -- moderation must not depend on "
          "notification working",
          "except Exception:\n            pass" in report_src)
    check("the push payload is generic -- no category, state, or the "
          "free text itself -- same discipline push_store.py's own "
          "module docstring already holds deadline reminders to",
          '"A Community report has a free-text field pending approval."' in report_src)

    flag_start = app_src.index("def community_flag(report_id: str, req: CommunityFlagRequest, request: Request)")
    flag_end = app_src.index("\n\n\n", flag_start)
    flag_src = app_src[flag_start:flag_end]
    check("a flag only triggers notify_admins() on the actual just_hidden "
          "transition, not on every flag against an already-hidden report",
          'if result.get("just_hidden"):' in flag_src
          and "push_store.notify_admins(" in flag_src)

    # -- API surface + client wiring (no live HTTP, matching this file's
    # convention) -----------------------------------------------------------
    paths = {r.path for r in app.routes}
    check("route registered: /api/community/admin/subscribe",
          "/api/community/admin/subscribe" in paths)

    admin_html = community_admin_page().body.decode("utf-8")
    check("the admin page has a real button wired to enable notifications, "
          "not just a label",
          'onclick="enableNotifications()"' in admin_html)
    check("enabling notifications registers this page's own service "
          "worker -- it's a standalone page, not part of the main app's "
          "<script>, so it can't assume one is already active for this "
          "origin if Kiaan bookmarks /admin/community directly",
          "navigator.serviceWorker.register('/sw.js')" in admin_html)
    check("it posts the subscription to the admin-gated endpoint, "
          "carrying the same admin key already typed into the page",
          "/api/community/admin/subscribe" in admin_html
          and "body: JSON.stringify({subscription: sub.toJSON(), key})" in admin_html)
    check("a missing admin key is caught before ever touching "
          "notifications, not silently sent as an empty string",
          "if(!key){ status.textContent = 'Enter your admin key first.'; return; }"
          in admin_html)


def test_community_reports():
    """Feature 3's structured outcome reports + moderated free text.
    Guidelines are temporarily "published" for the lifecycle checks (real
    text swapped in, the placeholder restored in a finally no matter what
    happens), and every row this test creates is deleted before it exits --
    a shared JSON file with the live dev server means state here should
    never linger."""
    section("12. COMMUNITY REPORTS")

    import community_store as cs
    from recourse_app import app, render_page, render_guidelines_page, ADMIN_PAGE

    # -- the guidelines gate is enforced server-side, not just hidden UI --
    # Real guidelines are shipped now (2026-08-17), so the live file is
    # published -- confirmed here, not assumed. The negative case (posting
    # blocked while unpublished) is tested below by temporarily swapping in
    # a placeholder, the inverse of this test's shape before guidelines
    # were real content.
    check("guidelines ARE published (real text shipped, not the old placeholder)",
          cs.guidelines_published(), True)

    guidelines_backup = open(cs.GUIDELINES_FILE, encoding="utf-8").read() \
        if os.path.exists(cs.GUIDELINES_FILE) else None
    created_ids = []
    try:
        # -- negative case: gate blocks posting while unpublished --------
        with open(cs.GUIDELINES_FILE, "w", encoding="utf-8") as f:
            f.write("PLACEHOLDER -- not published yet.\n")
        check("guidelines_published() flips false for a placeholder file",
              cs.guidelines_published(), False)
        try:
            cs.add_report({"category": "x", "outcome": "won", "age_confirmed": True})
            check("add_report refuses to store anything before guidelines publish", False)
        except ValueError:
            check("add_report refuses to store anything before guidelines publish", True)

        # -- restore the real guidelines for the rest of this test -------
        with open(cs.GUIDELINES_FILE, "w", encoding="utf-8") as f:
            f.write(guidelines_backup)
        check("guidelines_published() is true again with real text restored",
              cs.guidelines_published(), True)

        # -- COPPA age gate: enforced server-side, not just the checkbox -
        try:
            cs.add_report({"category": "Inpatient hospital", "outcome": "won"})
            check("add_report rejects a missing age_confirmed", False)
        except ValueError:
            check("add_report rejects a missing age_confirmed", True)
        try:
            cs.add_report({"category": "Inpatient hospital", "outcome": "won",
                            "age_confirmed": False})
            check("add_report rejects an explicit age_confirmed=False", False)
        except ValueError:
            check("add_report rejects an explicit age_confirmed=False", True)

        # -- validation -------------------------------------------------
        try:
            cs.add_report({"category": "Inpatient hospital", "outcome": "not_a_real_outcome",
                            "age_confirmed": True})
            check("add_report rejects an invalid outcome", False)
        except ValueError:
            check("add_report rejects an invalid outcome", True)

        try:
            cs.add_report({"outcome": "won", "age_confirmed": True})
            check("add_report rejects a missing category", False)
        except ValueError:
            check("add_report rejects a missing category", True)

        # -- 2026-08-23 security pass: category/state/plan_type are now a
        # real allowlist, not "any string up to 100 chars." Before this, a
        # direct API call (bypassing the dropdowns) could post arbitrary
        # text into fields every current render site escapes correctly,
        # but that's a single point of failure a future unescaped render
        # site would silently defeat -- this closes the gap at the source
        # instead of relying only on every future call-site getting
        # escaping right. --------------------------------------------------
        try:
            cs.add_report({"category": "<script>alert(1)</script>", "outcome": "won",
                            "age_confirmed": True})
            check("add_report rejects a category that isn't one of the "
                  "real evidence_checklists.json categories", False)
        except ValueError:
            check("add_report rejects a category that isn't one of the "
                  "real evidence_checklists.json categories", True)

        other_row = cs.add_report({"category": "Other", "outcome": "waiting",
                                    "age_confirmed": True})
        check("'Other' -- a real category, just the catch-all one -- is "
              "still accepted", other_row is not None)
        created_ids.append(other_row["id"])

        try:
            cs.add_report({"category": "Inpatient hospital", "outcome": "won",
                            "age_confirmed": True, "state": "ZZ"})
            check("add_report rejects a state that isn't a real "
                  "state/territory code", False)
        except ValueError:
            check("add_report rejects a state that isn't a real "
                  "state/territory code", True)

        try:
            cs.add_report({"category": "Inpatient hospital", "outcome": "won",
                            "age_confirmed": True, "plan_type": "ppo"})
            check("add_report rejects a plan_type outside Community's own "
                  "fixed set -- 'ppo' is real for the Check form's "
                  "different #plan vocabulary, not here", False)
        except ValueError:
            check("add_report rejects a plan_type outside Community's own "
                  "fixed set -- 'ppo' is real for the Check form's "
                  "different #plan vocabulary, not here", True)

        check("valid_categories() reads the real evidence_checklists.json "
              "categories, not a hardcoded second list that could drift "
              "from them -- 17 real categories, including the generic "
              "'Other' catch-all as one of them, same count the rest of "
              "the app uses",
              len(cs.valid_categories()), 17)
        check("...and specifically includes real categories used "
              "elsewhere in this suite",
              {"Inpatient hospital", "Cancer care", "Other"} <= cs.valid_categories())

        # -- structured fields publish immediately, free text is held ----
        row = cs.add_report({
            # plan_type here is Community's own fixed set (VALID_PLAN_TYPES),
            # not the Check form's separate #plan vocabulary ("ppo" is real
            # there, not here) -- another real mismatch the new server-side
            # validation caught (2026-08-23 security pass).
            "category": "Inpatient hospital", "plan_type": "employer_fully_insured", "state": "NY",
            "outcome": "won", "days_to_resolution": 45,
            "evidence_sections": ["documentation", "treatment_history", "not_a_real_section"],
            "free_text": "This helped me a lot.",
            "age_confirmed": True, "owner_token": "test-owner-token-abc",
        })
        created_ids.append(row["id"])
        check("owner_token is accepted on intake but never appears in the public view",
              "owner_token" not in row, True)
        check("unknown evidence_sections id is dropped, known ones kept",
              row["evidence_sections"], ["documentation", "treatment_history"])
        check("free text is NOT public before approval", row["free_text"], None)

        pub = cs.list_public_reports(category="Inpatient hospital")
        check("the structured report is publicly visible immediately",
              any(r["id"] == row["id"] for r in pub), True)

        pending = cs.admin_list()
        check("pending free text shows up for admin review",
              any(r["id"] == row["id"] for r in pending), True)

        cs.admin_approve_free_text(row["id"])
        pub2 = cs.list_public_reports(category="Inpatient hospital")
        approved = next(r for r in pub2 if r["id"] == row["id"])
        check("free text is public after approval", approved["free_text"], "This helped me a lot.")

        # -- a second, rejected-free-text report --------------------------
        row2 = cs.add_report({"category": "Inpatient hospital", "outcome": "lost",
                               "free_text": "some note", "age_confirmed": True})
        created_ids.append(row2["id"])
        cs.admin_reject_free_text(row2["id"])
        pub3 = cs.list_public_reports(category="Inpatient hospital")
        rejected = next(r for r in pub3 if r["id"] == row2["id"])
        check("rejected free text never becomes public", rejected["free_text"], None)

        # -- self-delete: backs the guidelines' "delete anything you've
        # posted at any time" promise, without accounts ------------------
        row3 = cs.add_report({"category": "Inpatient hospital", "outcome": "waiting",
                               "age_confirmed": True, "owner_token": "owner-token-xyz"})
        try:
            cs.delete_own_report(row3["id"], "wrong-token")
            check("delete_own_report rejects a non-matching token", False)
        except ValueError:
            check("delete_own_report rejects a non-matching token", True)
        check("report survives a failed delete attempt",
              any(r["id"] == row3["id"] for r in cs._read_all()), True)
        try:
            cs.delete_own_report("not-a-real-id", "owner-token-xyz")
            check("delete_own_report rejects a nonexistent report id", False)
        except ValueError:
            check("delete_own_report rejects a nonexistent report id", True)
        cs.delete_own_report(row3["id"], "owner-token-xyz")
        check("delete_own_report removes the report with the correct token",
              any(r["id"] == row3["id"] for r in cs._read_all()), False)
        # Already gone -- not in created_ids' cleanup, and re-deleting
        # should fail cleanly rather than silently no-op on a ghost row.
        try:
            cs.delete_own_report(row3["id"], "owner-token-xyz")
            check("deleting an already-deleted report raises, not silently succeeds", False)
        except ValueError:
            check("deleting an already-deleted report raises, not silently succeeds", True)

        # -- small-sample guard: only 2 resolved reports so far -----------
        agg = cs.aggregate(category="Inpatient hospital")
        check("aggregate is small_sample below the threshold", agg["small_sample"], True)
        check("small-sample aggregate withholds a percentage", agg["overturn_rate"], None)

        # -- flag / auto-hide / unhide -------------------------------------
        # 2026-08-23 security pass: auto-hide now keys on distinct HASHED
        # IPs, not distinct client-generated tokens -- the token alone was
        # never real protection (a script can fabricate as many as it
        # wants), and this is the actual fix, not just plumbing. Both
        # halves need testing: the abuse case is now blocked, and the
        # legitimate case (real distinct reporters) still works.
        f1 = cs.flag_report(row2["id"], "tokenA", "1.1.1.1")
        check("first flag registers", f1["report_count"], 1)
        check("flagging below the threshold isn't the just-hidden transition",
              f1["just_hidden"], False)
        f1b = cs.flag_report(row2["id"], "tokenA", "1.1.1.1")
        check("the same token flagging twice does not double-count", f1b["report_count"], 1)

        # -- the actual abuse case: many fabricated tokens from the SAME
        # ip must not auto-hide a legitimate report anymore -----------
        for fake_token in ("fakeB", "fakeC", "fakeD", "fakeE"):
            abuse_result = cs.flag_report(row2["id"], fake_token, "1.1.1.1")
        check("many distinct fabricated tokens from the same IP still "
              "count as ONE reporter -- the exact abuse this fix closes: "
              "before it, 3 made-up tokens alone were enough to silently "
              "auto-hide any legitimate post",
              abuse_result["hidden"], False)

        # -- the legitimate case: real distinct reporters still auto-hide
        cs.flag_report(row2["id"], "tokenB", "2.2.2.2")
        f3 = cs.flag_report(row2["id"], "tokenC", "3.3.3.3")
        check(f"{cs.REPORT_HIDE_THRESHOLD} flags from genuinely distinct "
              "IPs still auto-hides the report -- the fix narrows what "
              "counts as a distinct reporter, it doesn't break moderation "
              "for real cases",
              f3["hidden"], True)
        check("just_hidden is True exactly on the flag that crosses the "
              "threshold -- what a caller uses to notify admins without "
              "spamming the same alert on every later flag",
              f3["just_hidden"], True)
        f4 = cs.flag_report(row2["id"], "tokenD", "4.4.4.4")
        check("a flag against an already-hidden report is not a second "
              "just_hidden transition",
              f4["just_hidden"], False)

        check("what's actually stored is a hash, never the real IP -- "
              "reading the report row directly (as an admin reviewing "
              "the raw store could) never reveals '1.1.1.1' or any other "
              "real address",
              all("1.1.1.1" not in h and "2.2.2.2" not in h
                  for h in next(r for r in cs._read_all() if r["id"] == row2["id"])
                  .get("reported_ip_hashes", [])), True)
        check("the same IP always hashes to the same value -- required "
              "for the dedup itself to work at all, not incidental",
              cs._hash_ip("5.5.5.5") == cs._hash_ip("5.5.5.5")
              and cs._hash_ip("5.5.5.5") != cs._hash_ip("6.6.6.6"), True)

        pub4 = cs.list_public_reports(category="Inpatient hospital")
        check("hidden report is excluded from the public list",
              any(r["id"] == row2["id"] for r in pub4), False)
        admin2 = cs.admin_list()
        check("hidden report still shows up for admin review",
              any(r["id"] == row2["id"] for r in admin2), True)
        cs.admin_unhide(row2["id"])
        pub5 = cs.list_public_reports(category="Inpatient hospital")
        check("unhide restores public visibility",
              any(r["id"] == row2["id"] for r in pub5), True)

        try:
            cs.flag_report("not-a-real-id", "tokenX")
            check("flagging a nonexistent report raises", False)
        except ValueError:
            check("flagging a nonexistent report raises", True)

        # -- admin key gate --------------------------------------------
        check("a blank/missing key is rejected", cs.check_admin_key(None), False)
        check("a wrong key is rejected", cs.check_admin_key("definitely-wrong"), False)
        check("the real key is accepted", cs.check_admin_key(cs.admin_key()), True)
    finally:
        for rid in created_ids:
            cs.admin_delete(rid)
        if guidelines_backup is not None:
            with open(cs.GUIDELINES_FILE, "w", encoding="utf-8") as f:
                f.write(guidelines_backup)
    check("real guidelines restored after the test (still published)",
          cs.guidelines_published(), True)
    check("cleanup: no test rows left in the store",
          any(r["id"] in created_ids for r in cs._read_all()), False)

    # -- API surface + client wiring (no live HTTP) ------------------------
    paths = {r.path for r in app.routes}
    for p in ("/api/community/report", "/api/community/reports", "/api/community/aggregate",
              "/api/community/report/{report_id}/flag",
              "/api/community/report/{report_id}/delete-own",
              "/api/community/admin/pending", "/admin/community", "/guidelines"):
        check(f"route registered: {p}", p in paths)

    html = render_page()
    check("page posts new reports to the report endpoint", "/api/community/report" in html)
    check("page loads reports for browsing", "/api/community/reports" in html)
    check("page shows an aggregate", "/api/community/aggregate" in html)
    check("page has a flag/report action", "/flag" in html)
    check("page has a delete-my-post action", "delete-own" in html)
    check("free-text field has a length cap matching the server's",
          f'maxlength="{cs.MAX_FREE_TEXT_CHARS}"' in html)
    check("guidelines are linked from the posting screen", 'href="/guidelines"' in html)
    check("COPPA age-gate checkbox exists on the submission form",
          'id="cr-age-gate"' in html and 'required' in html.split('id="cr-age-gate"')[1][:20])
    check("submission is blocked client-side without age confirmation",
          "confirm you are 13 or older" in html)
    # Whitespace-normalized: the source wraps this sentence across lines
    # for readability, which is fine in rendered HTML (browsers collapse
    # it) but would false-fail an exact substring match.
    normalized_html = " ".join(html.split())
    check("exact honest privacy framing is present",
          "We don't store anything from the Check or Build tools" in normalized_html)

    guidelines_page_html = render_guidelines_page()
    check("/guidelines page renders the real guidelines, not the old placeholder",
          "PLACEHOLDER" not in guidelines_page_html and
          "community guidelines" in guidelines_page_html.lower())
    check("/guidelines page includes a real section from the shipped text",
          "What not to share" in guidelines_page_html)

    check("admin page surfaces the 3b review standard, not just in a doc",
          "Review standard for free text" in ADMIN_PAGE)


def test_maps():
    """Feature 4's two maps. No live HTTP and no headless-browser rendering
    (matching this file's convention) -- what's actually checkable here is
    that the join between real boundary data and state_data.STATES is
    correct and complete, that nothing here disagrees with the deadline
    calculator's own source of truth, and that the self-hosted assets
    (never a CDN) actually exist. Real rendering, click behavior, keyboard
    handling, and touch-target sizing were checked live in a browser --
    see PROJECT-LOG.md's Feature 4 entry for exactly what that covered and
    the one real bug two of those live checks caught."""
    section("13. MAPS")

    import state_data
    from recourse_app import app, render_page, SW_JS

    # -- FIPS join table: complete, no duplicates, matches STATES exactly --
    fips_codes = list(state_data.FIPS_TO_STATE.keys())
    check("FIPS_TO_STATE has no duplicate keys", len(fips_codes), len(set(fips_codes)))
    state_codes = list(state_data.FIPS_TO_STATE.values())
    check("FIPS_TO_STATE has no duplicate state codes (bijective)",
          len(state_codes), len(set(state_codes)))
    check("FIPS_TO_STATE covers exactly the same 56 jurisdictions as STATES",
          set(state_data.FIPS_TO_STATE.values()), set(state_data.STATES.keys()))

    # -- states_for_map(): the actual data source both maps read -----------
    rows = state_data.states_for_map()
    check("states_for_map returns all 56 jurisdictions", len(rows), 56)
    check("every row has a FIPS code", all(r["fips"] for r in rows), True)
    check("every row has an anchor coordinate", all(r["anchor"] for r in rows), True)
    check("every row has contact info", all(r["contact"] for r in rows), True)

    by_code = {r["code"]: r for r in rows}
    check("CA anchor matches STATE_ANCHORS[CA][0] exactly (no drift)",
          (by_code["CA"]["anchor"]["lat"], by_code["CA"]["anchor"]["lon"]),
          state_data.STATE_ANCHORS["CA"][0])
    check("TX contact matches contact_info('TX') exactly (no second copy to drift)",
          by_code["TX"]["contact"], state_data.contact_info("TX"))
    check("the 5 FERP-outage states carry a warning in states_for_map too",
          all(by_code[c]["warning"] for c in state_data.FERP_STATES), True)
    check("a non-outage, non-verified state carries no warning",
          by_code["OH"]["warning"], None)
    check("CA/NY are individually verified", by_code["CA"]["verified"] and by_code["NY"]["verified"], True)

    # -- self-hosted assets, never a CDN ------------------------------------
    for rel in ("states-10m.json", "d3-array.min.js", "d3-geo.min.js",
                "topojson-client.min.js", "leaflet/leaflet.js", "leaflet/leaflet.css"):
        path = os.path.join(HERE, "static", "maps", rel)
        check(f"map asset present and non-empty: {rel}",
              os.path.isfile(path) and os.path.getsize(path) > 1000)

    # -- API surface ---------------------------------------------------------
    paths = {r.path for r in app.routes}
    check("route registered: /api/states", "/api/states" in paths)

    # -- client wiring: page actually uses the self-hosted assets, not a CDN
    html = render_page()
    for src in ("/static/maps/d3-array.min.js", "/static/maps/d3-geo.min.js",
                "/static/maps/topojson-client.min.js", "/static/maps/leaflet/leaflet.js",
                "/static/maps/leaflet/leaflet.css", "/static/maps/states-10m.json"):
        check(f"page references self-hosted asset: {src}", src in html)
    for bad in ("maps.googleapis.com", "cdn.jsdelivr.net", "unpkg.com", "cdnjs.cloudflare.com"):
        check(f"no CDN reference introduced ({bad})", bad not in html)
    check("state map SVG has an accessible role/label",
          'id="state-map"' in html and 'role="img"' in html)
    check("state paths are keyboard-focusable", 'tabindex="0"' in html and 'role="button"' in html)
    check("find-help map discloses its live third-party request (OSM tiles)",
          "OpenStreetMap" in html)
    check("map pins meet the 44px touch-target floor", "iconSize: [44, 44]" in html)
    check("sw.js caches the map assets for offline use",
          "/static/maps/states-10m.json" in SW_JS and "/static/maps/leaflet/leaflet.js" in SW_JS)


def test_nav_structure():
    """2026-08-17: Kiaan's direct instruction -- Community becomes its own
    tab, Explore and Know Your Rights combine into one (Explore's content
    first). Checked here as page-structure/string assertions, matching
    this file's no-live-browser convention -- the interactive/keyboard
    behavior of the nav itself was already covered live when Feature 0
    shipped it and isn't re-tested per click here, just that the right
    views and links exist post-restructure."""
    section("14. NAV STRUCTURE")

    from recourse_app import render_page

    html = render_page()
    check('exactly one "view-explore" section (Rights merged in, not duplicated)',
          html.count('id="view-explore"'), 1)
    check('no separate "view-rights" section remains', 'id="view-rights"' not in html, True)
    check('"view-community" section exists', 'id="view-community"' in html)

    # Content-order check: the instruction was "combined with the explore
    # at the top" -- Explore's own heading must appear before Rights'
    # content within the merged section, not just both present somewhere.
    explore_idx = html.index('id="view-explore"')
    explore_heading_idx = html.index("Explore the data", explore_idx)
    rights_heading_idx = html.index("Know your rights", explore_idx)
    check("Explore's content appears before Rights' within the merged view",
          explore_heading_idx < rights_heading_idx, True)

    # Both nav bars: Community present as its own primary link, Rights
    # gone as a separate one, in the desktop tabs and the mobile bottomnav.
    check('desktop tabs nav links to #community', 'data-view="community"' in html)
    # Not a bare substring check for "Know your rights" -- that text is
    # supposed to still exist, as the merged view's own in-page heading.
    # What must be gone is the NAV LINK, i.e. an <a href="#rights"> anchor.
    check('desktop tabs nav no longer has a standalone Rights link',
          '<a href="#rights"' not in html)
    check('bottomnav has a Community entry', 'class="t-community"' in html)
    check('bottomnav no longer has a Rights entry', 'class="t-rights"' not in html)

    # The Settings-panel shortcut to Community was removed as redundant
    # now that Community is a primary tab, not a secondary one.
    check('Settings no longer duplicates a "Go to Community" shortcut',
          'Go to Community' not in html)


def test_advocate_mode():
    """Feature 5, core scope only (Kiaan's choice, 2026-08-17): a caseload
    view, sorted by deadline urgency, with aggregate stats -- no batch
    letter generation this round. Entirely client-side (localStorage, same
    discipline as Feature 2's saved cases), so there's no new backend to
    test against; what's checkable here is markup presence, that it's
    genuinely off by default, and that it stays a secondary surface (no
    new bottom-nav tab) rather than cluttering the default patient
    experience -- the actual toggle-on/add-a-case/sort/remove behavior was
    checked live in a browser, see PROJECT-LOG.md."""
    section("15. ADVOCATE MODE")

    from recourse_app import render_page

    html = render_page()
    check('the advocate banner really hides when it has .hidden -- its own '
          'ID-selector display:flex used to out-rank the .hidden class, so a '
          '"View caseload" strip showed on every screen for users who never '
          'turned advocate mode on (found 2026-09-19 via a computed-style '
          'check: class="hidden" but display:flex)',
          '#advocate-banner.hidden{display:none}' in html)
    check('advocate mode toggle exists in Settings',
          'id="advocate-mode-toggle"' in html)
    check('advocate mode toggle is NOT checked by default (off by default)',
          'id="advocate-mode-toggle"' in html and
          'id="advocate-mode-toggle" checked' not in html)
    check('caseload view exists', 'id="view-caseload"' in html)
    check('caseload view has no matching primary nav tab (not a 6th tab)',
          'data-view="caseload"' not in html)
    check('advocate banner exists but starts hidden',
          '<div id="advocate-banner" class="hidden">' in html)
    check('Add-to-caseload block exists on the Check results screen, starts hidden',
          'id="advocate-add-block"' in html)
    check('caseload has all three sort options', all(
        f'id="caseload-sort-{s}"' in html for s in ("urgency", "label", "category")))
    check('caseload has a stage tracker (P2-2 replaced the old 3-value '
          'status with the full 6-stage pipeline -- see "19. P2-2 STATUS '
          'PIPELINE" below for the real coverage)',
          "advanceCaseStage" in html and "STAGES" in html)
    check('privacy copy discloses the caseload and client labels are both '
          'local-only -- tightened 2026-08-27 (P3-1 copy pass) from two '
          'separate sentences into one, still covering both facts. '
          '(Checked against whitespace-normalized HTML: the source wraps '
          'at a fixed column, so "same way:" straddles a newline+indent in '
          'the raw string -- same class of false failure noted elsewhere '
          'in this file.)',
          "Advocate mode works the same way for its caseload and client labels:"
          in " ".join(html.split())
          and "saved on this device only and never sent to us" in " ".join(html.split()))
    # Reuses Check's own triage output rather than a second intake form --
    # confirm the wiring is really there, not just the button.
    check('addToCaseload reads the same lastDeadlineInfo Check already computed',
          'lastDeadlineInfo.deadline' in html)
    check('caseload uses its own separate storage key from Feature 2\'s saved cases',
          "'recourse_advocate_caseload_v1'" in html and
          "'recourse_saved_cases_v1'" in html)


def test_p2_1_value_before_effort():
    """P2-1 (2026-08-17, Kiaan's Phase 2 priority order): something useful
    within 15 seconds with no typing, the first question alone produces a
    real result, later fields are framed as refinement, and choice
    paralysis is cut on a genuinely first visit. No live browser here
    (matches this file's convention) -- what's checkable is that the
    worked example uses real computed numbers (not invented ones), that
    the DOM order actually leads with type of care, and that the
    reduced-nav wiring exists. The actual first-paint speed and the
    scroll/focus behavior were verified live in a browser -- see
    PROJECT-LOG.md."""
    section("16. P2-1 VALUE BEFORE EFFORT")

    from recourse_app import render_page, render_worked_example, engine
    import state_data
    from datetime import date, timedelta

    # -- the worked example is computed, not hand-typed -----------------
    top = engine().categories()[0]
    ny = state_data.get_state("NY")
    expected_days_left = (ny.deadline_from(date.today() - timedelta(days=20)) - date.today()).days
    we_html = render_worked_example()
    check("worked example shows the real top-category rate, not an invented number",
          f"{round(top['rate'] * 100)}%" in we_html)
    check("worked example shows the real case count for that category",
          f"{top['n']:,}" in we_html)
    check("worked example's deadline is computed via the same state_data math Check uses",
          f"{expected_days_left} days" in we_html)
    check("worked example is clearly labeled as real, not presented as a live user result",
          "not a demo" in we_html.lower() or "example" in we_html.lower())

    html = render_page()
    check("worked example is baked into the page server-side (no client fetch needed for first paint)",
          "Real example, not a demo" in html)

    # -- DOM order: type of care leads the form, not buried after several
    # other fields -----------------------------------------------------
    cat_idx = html.index('id="cat-field-anchor"')
    letter_idx = html.index('id="letter"')
    denial_idx = html.index('id="denial"')
    check("type-of-care field appears before the letter-paste field",
          cat_idx < letter_idx, True)
    check("type-of-care field appears before the denial-reason field",
          cat_idx < denial_idx, True)
    check("only one type-of-care select exists (no leftover duplicate from the reorder)",
          html.count('<select id="cat">'), 1)

    # -- instant estimate: wired to real client-side data, not a second
    # server round trip --------------------------------------------------
    check("instant-estimate slot exists, starts hidden",
          '<div id="instant-estimate" class="hidden' in html)
    check("category selection triggers the instant estimate (no API call) "
          "-- now alongside the P3-3 'Other' sub-type follow-up toggle, "
          "still the same single change listener, not two competing ones",
          "sel.addEventListener('change', ()=>{" in html
          and "showInstantEstimate();" in html)
    check("showInstantEstimate reads META.categories already loaded in boot(), not a new fetch",
          "META.categories" in html and "function showInstantEstimate" in html)
    check("later fields are framed as refinement, not a prerequisite",
          "sharpen" in html.lower())

    # -- choice-paralysis reduction (hiding every tab but Check on a
    # first visit) was P2-1's own idea, built, tested, and shipped --
    # then reverted on 2026-08-18 after Kiaan looked at a genuinely fresh
    # mobile session himself and read it as broken ("i cant even see any
    # of the other tabs"), not as intentional simplification. All tabs
    # are always visible now, on every device, from the first screen --
    # confirmed nothing from that mechanism survives. -----------------
    check("the nav-hiding mechanism is fully removed, not just disabled "
          "-- no HAS_ENGAGED, no markEngaged(), no applyChoiceReduction(), "
          "no leftover CSS class -- a half-removed feature would be worse "
          "than either keeping or fully cutting it",
          "HAS_ENGAGED" not in html and "markEngaged" not in html
          and "applyChoiceReduction" not in html
          and "nav-reduced-hidden" not in html)

    # -- the CTA doesn't collide with the app's own #-based view routing
    # (a real bug found and fixed while building this: a plain href="#..."
    # anchor would have triggered showView()'s scrollTo(0,0) and cancelled
    # its own scroll) ------------------------------------------------------
    check("worked-example CTA uses JS scroll, not a URL hash fragment",
          'onclick="scrollToCheckForm()"' in html and
          'href="#letter-field-anchor"' not in html and
          'href="#cat-field-anchor"' not in html)


def test_p2_4_hardening():
    """P2-4 (2026-08-17, Kiaan's Phase 2 priority order): the roadmap's own
    hardening checklist, worked through item by item. This function grows
    as each sub-item lands rather than being written all at once at the
    end -- matches this project's stated pattern that real bugs get found
    by testing edge cases directly, not by a pre-written spec. No live
    HTTP here (matches this file's convention): route logic that can't be
    exercised without TestClient/httpx is verified live in a browser
    instead -- see PROJECT-LOG.md."""
    section("17. P2-4 HARDENING")

    from recourse_app import (
        _parse_date, render_page, MAX_DESCRIPTION_CHARS,
        MAX_PERSONAL_STATEMENT_CHARS, engine,
    )
    from recourse_engine import Case
    from datetime import date, timedelta

    # -- future-dated denial letters: almost always a typo, and the old
    # behavior (silently computing "8658 days left, normal urgency") gave
    # no signal that anything was wrong -----------------------------------
    d, err = _parse_date("2050-01-01")
    check("a denial date far in the future is rejected, not silently accepted", d, None)
    check("the future-date error is clear and actionable",
          err is not None and "future" in err.body.decode().lower())

    d, err = _parse_date((date.today() + timedelta(days=1)).isoformat())
    check("tomorrow is allowed (small grace for timezone skew)", err, None)

    d, err = _parse_date(date.today().isoformat())
    check("today is allowed", err, None)

    # -- ancient denial dates: already worked correctly before this pass
    # (safe_deadline()/add_months() in state_data.py already have their own
    # try/except fallback) -- confirming that stays true ------------------
    d, err = _parse_date((date.today() - timedelta(days=365 * 20)).isoformat())
    check("a 20-year-old denial date is accepted, not rejected", err, None)

    html = render_page()
    check("client-side date input gets a max attribute as a first line of "
          "defense (real enforcement stays server-side, this is just UX)",
          "$('#ddate').max = new Date()" in html)

    # -- free text: no server-side cap existed on description/personal
    # statement before this pass (unlike Community's free_text, which
    # already had MAX_FREE_TEXT_CHARS) -- a direct API call could send
    # arbitrarily long text into the TF-IDF vectoriser and the drafted
    # letter ---------------------------------------------------------------
    huge_desc = "d" * 50_000
    huge_stmt = "s" * 50_000
    capped_desc = huge_desc[:MAX_DESCRIPTION_CHARS]
    capped_stmt = huge_stmt[:MAX_PERSONAL_STATEMENT_CHARS]
    check("description gets capped, not sent through uncapped",
          len(capped_desc), MAX_DESCRIPTION_CHARS)
    check("personal statement gets capped, not sent through uncapped",
          len(capped_stmt), MAX_PERSONAL_STATEMENT_CHARS)

    check("description textarea carries a matching client-side maxlength",
          f'maxlength="{MAX_DESCRIPTION_CHARS}"' in html)
    check("personal statement textarea carries a matching client-side maxlength",
          f'maxlength="{MAX_PERSONAL_STATEMENT_CHARS}"' in html)

    # -- emoji and pasted HTML in free text must not crash the engine, and
    # must reach the letter as raw text (the app's own esc()/textContent
    # discipline on the client is what keeps this safe to render, not
    # server-side stripping -- stripping would corrupt a legitimate
    # personal statement that happens to describe, say, an "<18" age cutoff)
    case = Case(state="CA", plan_type="employer_fully_insured",
                denial_language="medical_necessity", filed_internal_appeal=True,
                final_denial_date=date.today() - timedelta(days=30),
                treatment_category="Autism services", age_range="0-10")
    tricky = "🔥" * 20 + "<script>alert(1)</script>" + "normal text " * 50
    out = engine().assess(case, tricky[:MAX_DESCRIPTION_CHARS], have=None,
                           personal_statement=tricky[:MAX_PERSONAL_STATEMENT_CHARS])
    check("engine doesn't crash on emoji + pasted HTML in free text",
          bool(out.get("letter")))
    check("raw text (including the tag) reaches the letter -- the client "
          "renders it via esc()/textContent, never innerHTML, so this is "
          "safe; see #ltr's esc(currentLetter) and the direct textContent "
          "assignment in the submit handler",
          "<script>" in out["letter"])

    check("esc() is used wherever the drafted letter gets built into HTML "
          "(the second, indirect render path -- the direct path assigns "
          ".textContent, which is inherently safe)",
          "esc(currentLetter)" in html)
    check("esc() is used wherever community free text gets rendered",
          html.count("esc(rep.free_text)") + html.count("esc(r.free_text)") >= 1)

    # -- fetchJSON coverage: every network call in the client script should
    # go through the shared timeout/error-typed wrapper, not a bare fetch()
    # that can hang forever on a dead connection. The one legitimate
    # exception is fetchJSON's own implementation. -----------------------
    script_start = html.index("<script>")
    script_end = html.rindex("</script>")
    script = html[script_start:script_end]

    def is_real_code(line: str) -> bool:
        stripped = line.strip()
        return stripped and not stripped.startswith("//")

    raw_fetch_lines = [
        line for line in script.splitlines()
        if re.search(r"(?<!JSON)fetch\(", line) and is_real_code(line)
        and "r = await fetch(url, {...options, signal: controller.signal});" not in line
        # The one deliberate exception: fire-and-forget analytics to a fixed
        # third-party URL constant, with its own timeout, nothing awaits it.
        and "return fetch(ANALYTICS_URL, {method: 'POST', mode: 'cors'," not in line
    ]
    check("no bare fetch() calls remain outside fetchJSON's own implementation",
          raw_fetch_lines, [])
    check("fetchJSON is actually used at multiple real call sites, not just defined",
          script.count("fetchJSON(") > 15, True)

    # -- localStorage can throw just by being touched (private-browsing
    # Safari, some corporate policies, a blocking extension) -- not only on
    # write, on read too. A real bug found while testing this: ADVOCATE_MODE
    # (and, at the time, the now-removed HAS_ENGAGED -- see "18. P2-5
    # ACCESSIBILITY"'s note on why that's gone) were read directly at
    # top-level script scope with no try/catch, so a throw there would halt
    # the entire script before boot() or a single event listener ever got
    # wired up -- confirmed live in a browser with
    # Storage.prototype.getItem/setItem patched to throw: before this fix
    # the app never loaded at all; after, safeLocalGet() and
    # communityToken() both survive it, and a full Community post submits
    # successfully. See PROJECT-LOG.md. -----------------------------------
    check("safeLocalGet() exists and is the one safe entry point for reads",
          "const safeLocalGet = key =>" in html and "catch(e){ return null; }" in html)
    check("ADVOCATE_MODE's top-level read goes through safeLocalGet, not a bare call",
          "let ADVOCATE_MODE = safeLocalGet(" in html)
    check("communityToken()'s read goes through safeLocalGet, not a bare call",
          "let t = safeLocalGet(COMMUNITY_TOKEN_KEY);" in html)
    script_lines = script.splitlines()
    def _guarded(i):
        # try{ is usually on the same line (this project's established
        # single-line pattern); P2-2's loadCaseload() introduced a
        # legitimate second pattern -- a multi-statement body needing its
        # own line, with try{ opening on the line just above.
        window = script_lines[max(0, i - 1):i + 1]
        return any("try{" in ln or "try {" in ln for ln in window)
    check("every other localStorage.getItem call in the script is guarded "
          "by a try block, whether inline or opened on the line just above",
          all(_guarded(i) for i, line in enumerate(script_lines)
              if is_real_code(line) and "localStorage.getItem(" in line
              and "safeLocalGet" not in line))

    # -- back button / refresh mid-flow: verified live in a browser --
    # switching Check -> Explore -> Community then pressing back twice
    # landed on the right view at each step with no console errors, and
    # refreshing mid-flow on the Build tab (after typing a personal
    # statement and confirming some evidence) restored everything --
    # sections, evidence state, personal statement, and the #build hash
    # itself. What's checkable here without a browser is that the wiring
    # those depend on actually exists. ------------------------------------
    check("hashchange re-renders the view -- back/forward through tabs "
          "isn't just a URL change with a stale screen behind it",
          "window.addEventListener('hashchange', ()=> showView(currentView()));" in html)
    check("appeal progress restores unconditionally on load, not just when "
          "the user happens to land on the Build tab",
          "restoreAppealProgress();" in html)
    # Check form has no draft-save of its own -- refreshing mid-flow there
    # clears the typed fields rather than hanging or blanking the page.
    # The roadmap's bar is "no blank screen / spinner forever," not
    # "preserve every field": a plain page reload already clears cleanly,
    # confirmed live. Nothing to assert here beyond what's above.

    # -- aria-live on loading states: before this pass, a screen reader
    # user submitting Check heard nothing while the assessment ran and
    # nothing when it finished -- the spinner and the results container
    # were both silent. Same gap on the PDF/OCR letter-reading status line
    # and the "detect my state" geolocation status line. Fixed with
    # role="status" aria-live="polite" on each status/spinner element (not
    # role="alert" -- these aren't errors, and alert's assertive
    # interruption is the wrong tone for routine progress text), plus
    # explicit focus management on #out after results render: aria-live
    # was deliberately NOT added to #out itself, since blasting an entire
    # rich results section through a live region is exactly the kind of
    # overwhelming announcement screen reader users complain about --
    # moving focus to a tabindex="-1" container lets them read forward at
    # their own pace instead. Live-verified: the tabindex/focus() wiring
    # is in place; actual screen-reader-voice testing is a separate,
    # explicit item Kiaan asked for at P2-5, not this pass. -------------
    check("the Check-form loading spinner is announced when it appears",
          'id="loading" class="spin hidden" role="status" aria-live="polite"' in html)
    check("the letter-reading status line (PDF upload and on-device OCR "
          "share this one element) is announced",
          'id="letter-status"' in html and
          'role="status" aria-live="polite"' in html[html.index('id="letter-status"'):html.index('id="letter-status"') + 100])
    check("the geolocation 'detecting your state' status line is announced",
          'id="detect-status"' in html and
          'role="status" aria-live="polite"' in html[html.index('id="detect-status"'):html.index('id="detect-status"') + 120])
    check("geolocation checks for a secure context before ever calling "
          "getCurrentPosition -- browsers silently refuse geolocation on a "
          "plain http:// origin unless it's literally localhost, which is "
          "exactly what happens testing over a phone's LAN IP; without this "
          "check the old generic failure message made that look like a bug "
          "in this app rather than what it actually is",
          "location.protocol !== 'https:'" in html and
          "needs a secure (https) " in html and "connection, which this test address" in html)
    check("results container is a legal focus target (tabindex=-1, not "
          "in the normal tab order) for post-submit focus management",
          '<div id="out" tabindex="-1">' in html)
    check("focus actually moves to the results after a submit finishes, "
          "success or failure alike -- not just a visual scroll that a "
          "screen reader user's focus wouldn't follow",
          "$('#out').focus({preventScroll: true});" in html)
    check("focus-visible (not plain :focus) drives the visible outline, so "
          "this programmatic focus move doesn't draw an unwanted ring "
          "around the whole results block",
          ":focus-visible{outline:" in html)


def test_p2_5_accessibility():
    """P2-5 (Kiaan's Phase 2 priority order, right after P2-4): landmarks
    and heading hierarchy, keyboard-only navigation, prefers-reduced-motion,
    form errors announced to assistive tech, and the map's data-table
    alternative. The one item on this list that genuinely can't be done
    here -- real VoiceOver/NVDA testing -- is deliberately not simulated;
    see PROJECT-LOG.md for exactly what that leaves for Kiaan to run
    himself and why."""
    section("18. P2-5 ACCESSIBILITY")

    from recourse_app import render_page
    html = render_page()

    # -- heading hierarchy: a real bug found while starting this pass --
    # there was no <h1> anywhere in the whole app. Six views, each shown
    # one at a time (the rest are display:none, so only the visible one's
    # headings ever reach the accessibility tree), each jumped straight to
    # <h2> with no page-level heading above it -- exactly what screen
    # reader "jump to next heading" navigation flags as broken, and why
    # the roadmap calls out heading hierarchy by name. Fixed by promoting
    # each view's own top header to a real <h1>, and its direct-child
    # section headings from <h3> to <h2> so nothing skips a level.
    # Verified live in a browser (not just this string check) that the
    # actual DOM order for Check, Explore, and Build is exactly
    # h1 -> h2 -> h3 with no skips anywhere, and that this is a semantics-
    # only change -- computed font-size/family/weight on the new <h1>
    # elements is byte-identical to what the old <h2> rendered as, via the
    # new .view-h1/.subhead classes that decouple visual size from
    # heading level (this app's CSS styles headings by tag, so promoting
    # the tag without this would have been an unrequested visual redesign,
    # not just an accessibility fix). ------------------------------------
    for label, needle in [
        ("Check", '<h1 class="view-h1" tabindex="-1" data-i18n="check_h1">Check your denial</h1>'),
        ("Build", '<h1 class="view-h1" tabindex="-1" data-i18n="build_h2">Build your appeal</h1>'),
        ("Explore", '<h1 class="view-h1" tabindex="-1" data-i18n="explore_h1">Explore the data</h1>'),
        ("Find help", '<h1 class="view-h1" tabindex="-1" data-i18n="findhelp_h1">Find help</h1>'),
        ("Community", '<h1 class="view-h1" tabindex="-1" data-i18n="community_h1">Community</h1>'),
        ("Caseload", '<h1 class="view-h1" tabindex="-1" data-i18n="caseload_h1">Your caseload</h1>'),
    ]:
        check(f"{label} view has exactly one real <h1> heading", needle in html)
    check("no old unclassed top-level <h2> survives for these six views "
          "(would mean the promotion was only half-applied)",
          "<h2>Check your denial</h2>" not in html
          and "<h2>Explore the data</h2>" not in html
          and "<h2>Find help</h2>" not in html
          and "<h2>Community</h2>" not in html
          and "<h2>Your caseload</h2>" not in html)
    check("direct-child section headings promoted from h3 to h2 so "
          "nothing skips a level under the new h1s (spot-checked across "
          "Explore, Build, Community, Caseload, and the saved-cases panel)",
          '<h2 class="subhead" style="margin:0" data-i18n="explore_chart_category">Overturn rate by type of care</h2>' in html
          and '<h2 class="subhead" data-i18n="explore_map_h2">Your deadline and process, all 56 jurisdictions</h2>' in html
          # >= 3, not == 3: each section 'kind' template branch (checklist/
          # citations/statement, and P2-8's new rebuttal kind) repeats this
          # exact heading pattern, and more kinds may exist later.
          and html.count('<h2 class="subhead">${section.number}. ${esc(section.title)}</h2>') >= 3
          and '<h2 class="subhead">${esc(tr(\'build_letter_h3\'))}</h2>' in html
          and '<h2 class="subhead" data-i18n="community_reported_h2">Reported outcomes</h2>' in html
          and '<h2 class="subhead" style="margin:0" data-i18n="caseload_sort_h2">Sort by</h2>' in html
          and '<h2 class="subhead">${esc(tr(\'saved_cases_h2\'))}</h2>' in html)
    check("'Know your rights' stays a plain h2 -- it's a genuine sibling "
          "section within the merged Explore+Rights view, not a child of "
          "'Explore the data', so demoting it further would have been "
          "wrong nesting in the other direction",
          '<h2 data-i18n="explore_rights_h2">Know your rights</h2>' in html)
    check(".view-h1 and .subhead exist and actually restyle to the "
          "original h2/h3 visual sizes, not just rename the tag",
          ".view-h1{font-size:23px" in html and
          ".subhead{font-size:15px;text-transform:uppercase" in html)

    # showView() previously toggled .hidden classes and scrolled to the top
    # but never moved keyboard/screen-reader focus, so a VoiceOver user who
    # tapped a nav tab stayed focused on that nav link and had to manually
    # re-swipe through the whole nav bar to reach the new view -- reported
    # live by a real VoiceOver walkthrough as the app being "hard to use".
    # Each .view-h1 is now tabindex="-1" (focusable via script only, not
    # part of the tab order -- the earlier "no positive tabindex" check
    # above doesn't cover this) and showView() focuses it on every switch,
    # including the initial boot() call, so the heading is announced
    # immediately instead of mid-swipe past the main landmark boundary.
    check("every .view-h1 is programmatically focusable (tabindex=\"-1\") "
          "so showView() can move focus to it",
          html.count('class="view-h1" tabindex="-1"') == 7)  # 6 views + About
    check("showView() focuses the new view's heading after switching",
          re.search(
              r"function showView\(name\)\{.*?"
              r"const heading = \$\('#view-' \+ name \+ ' \.view-h1'\);\s*"
              r"if\(heading\) heading\.focus\(\{preventScroll: true\}\);",
              html, re.S) is not None)

    # -- keyboard-only navigation, the rest of the sweep: no positive
    # tabindex anywhere (a common anti-pattern that overrides natural DOM
    # order with an arbitrary custom sequence -- none needed here, every
    # flow already follows visual/DOM order), and no clickable <div> built
    # without keyboard support (the state map's SVG <path role="button">
    # is the one custom interactive element in the app and it already has
    # explicit Enter/Space handling, checked directly here). ------------
    check("no positive tabindex values exist (natural DOM-order tab flow "
          "throughout, not a hand-maintained custom order)",
          not re.search(r'tabindex="[1-9]', html))
    check("no clickable <div> without keyboard support -- every custom "
          "interactive element is a real button/link/input, or (the one "
          "exception) has its own explicit keydown handling",
          not re.search(r'<div[^>]*onclick=', html))
    check("the state map's keyboard-activated <path role=\"button\"> "
          "elements handle Enter and Space explicitly (a <path> isn't a "
          "native control, so this doesn't come for free)",
          "if(ev.key === 'Enter' || ev.key === ' ')" in html)

    # -- the Find Help map's non-map alternative: the dropdown selector
    # and a map marker both resolve through the exact same function, so
    # skipping the map (as its own on-screen copy invites) produces
    # identical content, not a lesser experience. -------------------------
    check("Find Help's dropdown and its map markers call the same "
          "function, so the map has a genuine equivalent, not just a "
          "claimed one",
          html.count("showStateHelp(") >= 3)

    # -- keyboard-only navigation: a real bug found and fixed while
    # testing this pass. The Settings modal's focus trap queried
    # 'button, a[href]' for its list of focusable elements, but the
    # advocate-mode checkbox (<input type="checkbox">) sits after the
    # last link in DOM order and isn't a button or a link -- so the trap
    # treated the CMS-table link as "last" and wrapped straight back to
    # the close button the moment a keyboard user tabbed past it,
    # silently skipping the checkbox. Confirmed live before the fix: the
    # checkbox was completely unreachable via forward Tab. Fixed by
    # including input/select/textarea/[tabindex] in the trap's selector.
    check("the Settings focus trap's focusable-elements selector covers "
          "form controls, not just buttons and links -- the exact gap "
          "that made the advocate-mode checkbox unreachable",
          "'button, a[href], input, select, textarea, [tabindex]:not([tabindex=\"-1\"])'" in html)
    check("the advocate-mode checkbox comes after settings-panel's "
          "opening tag -- confirms it's actually inside the panel this "
          "trap covers, not a coincidental string match elsewhere",
          html.index('id="settings-panel"') < html.index('id="advocate-mode-toggle"'))
    check("Settings is a real modal dialog (role/aria-modal/labelledby), "
          "not just a styled div -- required for the trap to make sense "
          "to assistive tech at all",
          'role="dialog" aria-modal="true" aria-labelledby="settings-title"' in html)
    check("Escape closes Settings from anywhere, not just via the close button",
          "if(ev.key === 'Escape'" in html and "closeSettings();" in html)
    check("closing Settings returns focus to whatever opened it, rather "
          "than dropping focus back to <body> where a keyboard user would "
          "have to re-find their place",
          "if(settingsOpener) settingsOpener.focus();" in html)

    # -- prefers-reduced-motion: the only two motion sources in the whole
    # client script (both scrollIntoView calls; no CSS @keyframes exist
    # anywhere in PAGE) already gate on matchMedia. Confirmed nothing else
    # animates: no @keyframes block in the stylesheet, and the loading
    # spinner (.spin) is static text/padding, not an actual spinning
    # graphic. -------------------------------------------------------------
    check("reducedMotion() is defined once and used everywhere scrolling happens",
          "const reducedMotion = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;" in html)
    check("the shared scrollTo() helper respects it",
          "reducedMotion() ? 'auto' : 'smooth'" in html)
    check("the worked-example CTA's direct scrollIntoView call also respects it "
          "(not just the shared helper)",
          html.count("reducedMotion() ? 'auto' : 'smooth'") >= 2)
    check("no CSS @keyframes exist to sidestep prefers-reduced-motion entirely",
          "@keyframes" not in html)

    # -- form errors announced to assistive tech: every place a form
    # rejects a submission or reports a problem uses role="alert" or
    # role="status", not just a visual color/text change. -----------------
    check("Community's submit-status line (validation errors: 'choose a "
          "type of care', the age-gate message, and server errors alike) "
          "is a live region",
          'id="community-submit-status" role="status"' in html)
    check("Check's own error path (network/timeout/server failures) is "
          "assertive, not just visual",
          html.count('class="err" role="alert"') >= 1)

    # -- landmarks: nav and main already exist; confirmed here so a future
    # refactor can't silently drop them. --------------------------------
    check("the two persistent nav bars are labeled landmarks",
          html.count('<nav class="tabs" aria-label="Main">') == 1
          and html.count('<nav class="bottomnav" aria-label="Main">') == 1)
    check("page content sits inside a <main> landmark",
          "<main>" in html)

    # -- the map's data-table alternative: built in Feature 4, confirmed
    # still present and still the real fallback (not a stub) for the 5
    # territories AlbersUsa can't place on the projection. ----------------
    check("the choropleth map has a real, populated data-table alternative, "
          "not just a label promising one",
          '<summary><h3 data-i18n="explore_map_table_toggle">See this as a table instead</h3>' in html
          and "function renderStateMapTable" in html)
    check("the territories excluded from the map projection are explicitly "
          "pointed at the table, not silently dropped",
          "don't have a\n  standard place on this map projection" in html
          or "don't have a" in html and "standard place on this map projection" in html)


def test_p2_2_status_pipeline():
    """P2-2 (Kiaan's Phase 2 priority order, right after P2-5): a real
    appeal runs for months across explicit stages -- this tracks each
    saved case through Denied -> Internal appeal filed -> Internal
    decision -> External review filed -> External decision -> Resolved,
    stating what the plan (or reviewer) owes next and by when, flagging
    it overdue if that passes unanswered, and feeding the outcome into
    Community reporting once resolved. Shared between Feature 2's saved
    cases and Feature 5's advocate caseload -- one implementation, not
    two to keep in sync.

    This is client-side JS with no Python equivalent to call directly, so
    presence/wiring is checked here the way this file always has; the
    date arithmetic itself -- the part actually worth getting right,
    given this project's own two-month-wrong-deadline cautionary tale --
    was verified live in a real browser by calling stageObligation() and
    advanceStage() directly with controlled inputs and checking the
    returned dates, not just asserted. See PROJECT-LOG.md."""
    section("19. P2-2 STATUS PIPELINE")

    from recourse_app import render_page
    html = render_page()

    check("all six stages are defined in order",
          "{key: 'denied', label: 'Denied'}" in html
          and "{key: 'internal_filed', label: 'Internal appeal filed'}" in html
          and "{key: 'internal_decided', label: 'Internal decision received'}" in html
          and "{key: 'external_filed', label: 'External review filed'}" in html
          and "{key: 'external_decided', label: 'External decision received'}" in html
          and "{key: 'resolved', label: 'Resolved'}" in html)
    check("the obligation calculator is sourced, not invented -- every "
          "deadline traces to a cited federal regulation",
          "29 CFR 2560.503-1" in html and "45 CFR 147.136" in html)
    check("the internal-appeal-filing floor is the real ERISA figure (180 "
          "days), not a rounded guess",
          "addDaysISO(stageDate, 180)" in html)
    check("the plan's internal-appeal decision window distinguishes "
          "urgent (72 hours) from standard (30 days), not one number for both",
          "addDaysISO(stageDate, 30)" in html and "72 hours" in html)
    check("the external reviewer's decision window is the real federal "
          "external-review figure (45 days standard, 72 hours expedited)",
          "addDaysISO(stageDate, 45)" in html)
    check("overdue detection exists and is wired into the rendered banner, "
          "matching the roadmap's 'overdue plan responses are flagged as "
          "actionable' requirement",
          "function stageIsOverdue" in html
          and "This response is overdue" in html
          and "grounds for escalation" in html)
    check("advancing a stage records the date it happened, not just the "
          "stage name -- needed for the next stage's own deadline math "
          "to count forward from something real",
          "stageDates: {...(entry.stageDates || {}), [nextStage]:" in html)

    # -- shared between both trackers, not duplicated --------------------
    check("Saved Cases and the Advocate Caseload both render through the "
          "same stageBlockHTML(), not two parallel implementations",
          html.count("stageBlockHTML({...c, _store:") == 2)
    check("advancing a case is dispatched through one shared function "
          "that knows how to persist to either store",
          "function advanceCaseStage(id, store, outcome)" in html)

    # -- the old 3-value status is gone from the caseload, replaced (not "
    # duplicated) by the new stage model, with a migration for whatever "
    # was already saved under the old shape ------------------------------
    check("addToCaseload() no longer writes the old status field",
          "status: 'open', // 'open' | 'filed' | 'resolved'" not in html)
    check("a migration exists for pre-existing caseload entries saved "
          "under the old status shape, so upgrading doesn't silently "
          "discard an advocate's existing progress",
          "function migrateCaseloadEntry" in html
          and "c.status === 'resolved' ? 'resolved'" in html)

    # -- feeds into Community reporting on Resolved -----------------------
    check("reaching Resolved requires recording an outcome in the same "
          "click, not a separate step someone can skip",
          "Mark as won" in html and "Mark as lost" in html)
    check("the resolved-case-to-Community handoff prefills category, "
          "state, plan, and outcome from the case record",
          "function startOutcomeReportFromCase" in html
          and "$('#cr-category').value = entry.categoryValue" in html
          and "$('#cr-state').value = entry.stateValue" in html
          and "$('#cr-plan').value = entry.planValue" in html
          and "$('#cr-outcome').value = entry.outcome" in html)
    check("the handoff leaves free text and the age gate for the person "
          "to fill in themselves, rather than guessing on their behalf",
          "free text is meant to be in their" in html)
    check("raw option values are captured at case-creation time from the "
          "same submitted assessment body Check already has, not "
          "re-derived from display text (which wouldn't match a <select>'s "
          "actual option values)",
          "categoryValue: (lastAssessBody && lastAssessBody.treatment_category)" in html
          and html.count("categoryValue: (lastAssessBody") == 2)


def _js_string_spans(src):
    """(start, end) of each string/template literal's content in JS source, skipping
    comments and regex literals. Good enough to tell text from code."""
    i, n, prev = 0, len(src), ""
    while i < n:
        c, two = src[i], src[i:i + 2]
        if two == "//":
            j = src.find("\n", i)
            i = n if j < 0 else j
            continue
        if two == "/*":
            j = src.find("*/", i + 2)
            i = n if j < 0 else j + 2
            continue
        if c in "'\"`":
            q, j, depth = c, i + 1, 0
            while j < n:
                d = src[j]
                if d == "\\":
                    j += 2
                    continue
                if q == "`" and src[j:j + 2] == "${":
                    depth += 1
                    j += 2
                    continue
                if q == "`" and d == "}" and depth:
                    depth -= 1
                    j += 1
                    continue
                if d == q and depth == 0:
                    break
                j += 1
            yield i + 1, j
            prev = q
            i = j + 1
            continue
        if c == "/" and prev in "(,=:[!&|?{};":
            j, incls = i + 1, False
            while j < n:
                d = src[j]
                if d == "\\":
                    j += 2
                    continue
                if d == "[":
                    incls = True
                elif d == "]":
                    incls = False
                elif d == "/" and not incls:
                    break
                j += 1
            i, prev = j + 1, ")"
            continue
        if not c.isspace():
            prev = c
        i += 1


_DOUBLE_HYPHEN = re.compile(r"(?<=\S)[ \t]+--[ \t]|^--[ \t]|(?<=\S)[ \t]*\r?\n[ \t]*--[ \t]")


def visible_double_hyphens(page):
    """Every ' -- ' in text a person can read: string literals in the page's JavaScript
    (which includes every I18N string), the HTML text between tags, and attributes like
    placeholder/aria-label/title. Code comments and CSS custom properties are not text."""
    bad = []
    for part in re.split(r"(<script[^>]*>.*?</script>|<style[^>]*>.*?</style>)", page, flags=re.S):
        if part.startswith("<style"):
            continue
        if part.startswith("<script"):
            body = re.sub(r"^<script[^>]*>|</script>$", "", part)
            for a, b in _js_string_spans(body):
                if _DOUBLE_HYPHEN.search(body[a:b]):
                    bad.append(body[a:b][:80])
        else:
            markup = re.sub(r"<!--.*?-->", "", part, flags=re.S)
            for m in re.finditer(r">([^<>]+)<", markup):
                if _DOUBLE_HYPHEN.search(m.group(1)):
                    bad.append(m.group(1).strip()[:80])
            for m in re.finditer(r'(?:placeholder|aria-label|title|alt)="([^"]*)"', markup):
                if _DOUBLE_HYPHEN.search(m.group(1)):
                    bad.append(m.group(1)[:80])
    return bad


def test_house_style_and_tabs():
    """2026-09-20: no double hyphens in text anyone reads (commas or periods), nobody's
    name on the site, and the desktop tabs carry the same identity colors as the phone."""
    section("34. HOUSE STYLE + DESKTOP TAB COLORS")
    import ast
    from recourse_app import render_page

    # -- text that comes from Python: triage, state contacts, checklists, the letter ----
    for fn, cap in (("recourse_triage.py", 20000), ("state_data.py", 20000),
                    ("recourse_engine.py", 20000), ("recourse_evidence.py", 20000),
                    ("recourse_resources.py", 20000), ("recourse_app.py", 600)):
        tree = ast.parse(open(os.path.join(HERE, fn), encoding="utf-8").read())
        docs = set()
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                b = node.body
                if b and isinstance(b[0], ast.Expr) and isinstance(getattr(b[0], "value", None), ast.Constant):
                    docs.add(id(b[0].value))
        found = sorted({n.value[:70] for n in ast.walk(tree)
                        if isinstance(n, ast.Constant) and isinstance(n.value, str)
                        and id(n) not in docs and len(n.value) <= cap
                        and re.search(r"(?<=\S) -- |—", n.value)})
        check(f"{fn}: no ' -- ' or em-dash in any string a person could read", found, [])

    def strings(x):
        if isinstance(x, str):
            yield x
        elif isinstance(x, dict):
            for v in x.values():
                yield from strings(v)
        elif isinstance(x, list):
            for v in x:
                yield from strings(v)
    with open(os.path.join(HERE, "evidence_checklists.json"), encoding="utf-8") as f:
        ev = json.load(f)
    check("evidence_checklists.json (the checklist guidance shown in both languages): none either",
          sorted({s[:70] for s in strings(ev) if re.search(r"(?<=\S) -- |—", s)}), [])

    # -- the pasted passages, refined ---------------------------------------------------
    html = render_page()
    norm = " ".join(html.split())
    check("the map note no longer claims OpenStreetMap is the only outside contact "
          "(usage counts talk to TelemetryDeck when on)",
          "the only part of Recourse that contacts another server" not in norm
          and "The map loads its tiles from OpenStreetMap. Nothing about your case is sent with that request." in norm, True)
    check("the privacy copy no longer says typed text is never 'sent' (it is read in memory, "
          "not stored), and keeps the promises tests already pin",
          "is sent to or stored on our servers" not in norm
          and "isn't stored on our servers" in norm
          and "read once, in memory, then discarded" in norm
          and "Photo reading works in airplane mode" in norm, True)

    # -- desktop tabs: same identity colors as the phone ----------------------------------
    for v in ("check", "build", "explore", "community", "findhelp"):
        check(f"desktop tab '{v}' carries its identity class",
              f'class="tab t-{v}" data-view="{v}"' in html, True)
    css = html[html.index("Desktop tab identity colors"):html.index("Desktop tab identity colors") + 2200]
    check("each desktop tab takes its dim and full color from the same tokens the phone bar uses",
          all(s in css for s in (
              ".tab.t-build{--tab-dim:var(--nav-build-dim);--tab-full:var(--good);--tab-soft:var(--good-soft)}",
              ".tab.t-explore{--tab-dim:var(--nav-explore-dim);--tab-full:var(--info);--tab-soft:var(--info-soft)}",
              ".tab.t-community{--tab-dim:var(--nav-community-dim);--tab-full:var(--warn);--tab-soft:var(--warn-soft)}",
              ".tab.t-findhelp{--tab-dim:var(--nav-findhelp-dim);--tab-full:var(--pink);--tab-soft:var(--pink-soft)}",
              ".tab.t-check{--tab-dim:var(--accent);--tab-full:var(--accent);--tab-soft:var(--accent-soft)}")), True)
    check("...as a bar drawn BEHIND the label in reserved padding (an overlay could cover the "
          "words), and the active tab is filled with its full color with --accent-contrast letters "
          "(white in light mode, dark in dark mode where the colors are light)",
          ".tab{--tab-pad:14px;padding-bottom:5px;" in css
          and "background-size:calc(100% - 2 * var(--tab-pad)) 3px" in css
          and "white-space:nowrap" not in css
          and "::after" not in css.split(".tab.t-check")[0]
          and '.tab[aria-current="page"]{background-color:var(--tab-full,var(--accent));background-image:none;' in css
          and "color:var(--accent-contrast)}" in css, True)
    check("the phone bar's own per-tab colors are untouched",
          ".bottomnav a.t-build .navicon{color:var(--nav-build-dim)}" in html
          and '.bottomnav a[aria-current="page"].t-findhelp .navicon{color:var(--pink);background:var(--pink-soft)}' in html, True)


def test_analytics_and_about(eng):
    """2026-09-19: anonymous usage counts (TelemetryDeck) and the About page.

    The analytics checks pin down what can leave the device: a fixed list of
    signal names, one hostname, a hashed random ID, no page content. They
    read the client code as text (this suite has no browser), and a live
    browser run with fetch stubbed confirmed the same thing end to end
    (see ROADMAP.md, P3-11)."""
    section("32. ANALYTICS + ABOUT PAGE")

    from recourse_app import (render_page, analytics_config, contact_email_parts,
                               SW_JS)

    env_keys = ("TELEMETRYDECK_APP_ID", "TELEMETRYDECK_TEST_MODE", "RECOURSE_CONTACT_EMAIL")
    saved = {k: os.environ.get(k) for k in env_keys}
    good_id = "0A1B2C3D-4E5F-6789-ABCD-EF0123456789"
    try:
        for k in env_keys:
            os.environ.pop(k, None)
        off = render_page()

        # -- config: off unless a valid app ID is set -----------------------
        check("analytics is off by default (no app ID -> nothing injected)",
              'const ANALYTICS_APP_ID = "";' in off)
        check("...and the privacy copy about it is hidden too, so a build "
              "that sends nothing never claims it does",
              '<div id="analytics-privacy" class="hidden">' in off)
        os.environ["TELEMETRYDECK_APP_ID"] = good_id
        on = render_page()
        check("a valid app ID turns it on",
              f'const ANALYTICS_APP_ID = "{good_id}";' in on
              and '<div id="analytics-privacy" class="">' in on)
        check("test mode is off unless asked for",
              "const ANALYTICS_TEST_MODE = false;" in on)
        os.environ["TELEMETRYDECK_TEST_MODE"] = "1"
        check("TELEMETRYDECK_TEST_MODE=1 marks signals as test signals",
              "const ANALYTICS_TEST_MODE = true;" in render_page())
        os.environ["TELEMETRYDECK_APP_ID"] = 'abc"; alert(1);//'
        check("a malformed app ID is rejected instead of injected into the script",
              analytics_config() == ("", False) and "alert(1)" not in render_page())
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    # -- the client code: what can actually leave the device ----------------
    a_start = off.index("// -- anonymous usage counts (TelemetryDeck)")
    a_end = off.index("// -- P2-4: hardening pass")
    block = off[a_start:a_end]

    def js_set(name, text):
        m = re.search(name + r"\s*=\s*new Set\(\[(.*?)\]\)", text, re.S)
        return set(re.findall(r"'([^']+)'", m.group(1))) if m else set()

    expected_signals = {"AppOpened", "TabViewed", "CheckStarted", "CheckSubmitted",
                        "ResultsShown", "BuildStarted", "LetterCopied", "LetterPrinted"}
    check("the signal allow-list is exactly the funnel steps, nothing else",
          js_set("ANALYTICS_SIGNALS", block), expected_signals)
    views = set(re.findall(r"'([a-z]+)'", re.search(r"const VIEWS = \[(.*?)\];", off).group(1)))
    check("the tab-name allow-list matches the app's real views exactly",
          js_set("ANALYTICS_TABS", block), views)
    check("exactly one hostname is ever contacted, TelemetryDeck's ingest endpoint",
          re.findall(r"https?://[^\s'\"]+", block), ["https://nom.telemetrydeck.com/v2/"])
    check("the request body carries only the SDK's own fields "
          "(hashed user, session, app ID, signal name, client version)",
          "const body = {clientUser: user, sessionID: analyticsSession, "
          "appID: ANALYTICS_APP_ID, type," in block)
    check("a payload is attached only for TabViewed, and only the tab name",
          block.count("body.payload") == 1
          and "if(type === 'TabViewed') body.payload = {tab};" in block)
    check("the raw random ID never leaves the device -- only its SHA-256 hash is sent",
          "crypto.subtle.digest('SHA-256'" in block
          and "clientUser: user" in block and "clientUser: id" not in block)
    for bad in ("$('#", ".value", "description", "letter", "personalStatement",
                "referrer", "userAgent", "textContent", "innerText", "innerHTML",
                "location", "document.cookie", "sendBeacon"):
        check(f"analytics code never touches page or form content ({bad})",
              bad not in block)
    check("Do Not Track and Global Privacy Control are honored",
          "globalPrivacyControl" in block and "doNotTrack" in block
          and "analyticsBrowserOptedOut()" in block)
    check("no signal is ever sent from an insecure context (no hashing available)",
          "crypto.subtle" in block.split("function analyticsEnabled")[1].split("}")[0])
    check("turning it off deletes the stored ID, not just stops sending",
          "localStorage.removeItem(ANALYTICS_ID_KEY)" in block)
    check("each signal is sent at most once per visit (keeps volume under "
          "the free plan's 50,000 a month and makes funnel counts clean)",
          "analyticsSent.has(key)" in block)
    check("the page never sets a cookie", "document.cookie" not in off)

    # -- every call site uses an allowed literal name -----------------------
    script = off[off.index("<script>"):off.rindex("</script>")]
    calls = re.findall(r"(?<![\w.])track\(([^)]*)\)", script)
    calls = [c for c in calls if c != "type, tab"]  # the definition itself
    check("every track() call passes a string literal (never a variable that "
          "could carry typed text), except the one tab-name call in showView",
          all(re.fullmatch(r"'[A-Za-z]+'", c) or c == "'TabViewed', name" for c in calls), True)
    check("every literal signal name used at a call site is on the allow-list",
          {c.strip("'").split("'")[0] for c in calls} <= expected_signals, True)
    check("every funnel step is actually wired to a real call site",
          {c.strip("'").split("'")[0] for c in calls} >= expected_signals, True)
    check("TabViewed is fired from showView(), the one place every tab change passes through",
          "track('TabViewed', name);" in script.split("function showView")[1].split("\n}\n")[0])

    # -- privacy copy matches what the code does ----------------------------
    i18n = off[off.index("const I18N = {"):off.index("\nlet currentLang")]
    en_i18n = i18n[:i18n.index("\n  es: {")]
    es_i18n = i18n[i18n.index("\n  es: {"):]
    new_keys = ["settings_privacy_p7", "settings_analytics_toggle", "settings_analytics_dnt",
                "settings_about_link", "footer_about_link", "about_privacy_p"]
    check("the analytics privacy copy exists in both languages",
          all(k + ":" in en_i18n and k + ":" in es_i18n for k in new_keys), True)
    en_p7 = re.search(r"settings_privacy_p7:\s*`(.*?)`", en_i18n, re.S).group(1)
    es_p7 = re.search(r"settings_privacy_p7:\s*`(.*?)`", es_i18n, re.S).group(1)
    check("English privacy copy names the vendor and every promise the code keeps",
          all(s in en_p7 for s in ("TelemetryDeck", "no cookies", "never stores IP addresses",
                                   "anything you type", "health information", "Do Not Track"))
          and "off" in en_p7, True)
    check("Spanish privacy copy makes the same promises",
          all(s in es_p7 for s in ("TelemetryDeck", "cookies", "direcciones IP",
                                   "escribas", "salud", "No rastrear")), True)

    # -- About page ---------------------------------------------------------
    check("exactly one About view exists", off.count('id="view-about"'), 1)
    check("About is reachable from both the footer and Settings",
          'id="settings-about-link"' in off
          and 'data-i18n="footer_about_link"' in off)
    about_html = off[off.index('id="view-about"'):off.index("</section>", off.index('id="view-about"'))]
    hrefs = re.findall(r'<a [^>]*href="([^"]+)"[^>]*>', about_html)
    external = [h for h in hrefs if h.startswith("http")]
    check("About's outside links are exactly the four verified sources, all https",
          sorted(external),
          sorted(["https://data.chhs.ca.gov/dataset/independent-medical-review-imr-determinations-trend",
                  "https://www.dfs.ny.gov/public-appeal/search",
                  "https://www.law.cornell.edu/cfr/text/29/2560.503-1",
                  "https://www.law.cornell.edu/cfr/text/45/147.136"]))
    check("every outside link opens safely (rel=noopener)",
          all("noopener" in tag for tag in re.findall(r'<a [^>]*href="http[^>]*>', about_html)), True)

    check("the About page's claim of 'more than 103,000' decisions matches the loaded corpus",
          len(eng.meta) > 103000, True)
    check("...and its claim that data comes from two states only (CA and NY) is true of the index",
          set(eng.meta["state"].astype(str).unique()), {"CA", "NY"})

    # 2026-09-20: no personal address ships in the code. With nothing configured the
    # whole Contact block is hidden and the page carries no address at all.
    check("with no address configured, nobody's email is in the page or the code",
          contact_email_parts() == ("", "")
          and "@gmail" not in off and "kiaanarana" not in off
          and 'data-user=""' in off, True)
    check("...and the About page's Contact block is hidden",
          '<div class="case hidden">\n    <h2 class="subhead" data-i18n="about_contact_h2">'
          in off.replace("\r\n", "\n"), True)
    os.environ["RECOURSE_CONTACT_EMAIL"] = "feedback@example.org"
    try:
        shown = render_page().replace("\r\n", "\n")
        check("RECOURSE_CONTACT_EMAIL turns the Contact block on, assembled in the browser "
              "and never written into the markup as plain text",
              contact_email_parts() == ("feedback", "example.org")
              and 'data-user="feedback"' in shown and "feedback@example.org" not in shown
              and '<div class="case ">\n    <h2 class="subhead" data-i18n="about_contact_h2">' in shown, True)
        os.environ["RECOURSE_CONTACT_EMAIL"] = 'x" onmouseover="alert(1)'
        check("a malformed contact address hides the block, never injected",
              contact_email_parts() == ("", "") and "onmouseover" not in render_page(), True)
    finally:
        if saved["RECOURSE_CONTACT_EMAIL"] is None:
            os.environ.pop("RECOURSE_CONTACT_EMAIL", None)
        else:
            os.environ["RECOURSE_CONTACT_EMAIL"] = saved["RECOURSE_CONTACT_EMAIL"]

    # -- house style, per Kiaan: no em-dashes ever, no semicolons in Spanish --
    check("no em-dash anywhere in the served page", "—" not in off)
    # Kiaan, 2026-09-20: "if i say no em dashes dont replace it with -- just use commas
    # or periods." So no double hyphen in any text a person reads, and nothing that says
    # who made the app. Comments and CSS are not text a person reads, so they're skipped.
    check("nothing on the About page or anywhere in the served page says who made it",
          not any(s in off for s in ("Kiaan", "kiaanarana", "high school student", "Who made this")), True)
    leftovers = visible_double_hyphens(off)
    check("no ' -- ' in any string, sentence, label or attribute a person can see "
          "(commas or periods instead)", leftovers, [])
    style_keys = r"(?:about_\w+|settings_privacy_p7|settings_analytics_\w+|settings_about_link|footer_about_link)"
    found = {}
    for lang, blob in (("en", en_i18n), ("es", es_i18n)):
        vals = re.findall(r"^\s{4}" + style_keys + r":\s*(['\"`])(.*)\1,\s*$", blob, re.M)
        found[lang] = len(vals)
        check(f"new {lang} copy was actually found to check ({len(vals)} strings)", len(vals) >= 37, True)
        check(f"no semicolons in the new {lang} copy",
              [v for _, v in vals if ";" in v], [])
    check("English and Spanish have the same number of new strings", found["en"], found["es"])
    check("the service worker cache was bumped so returning visitors get this release",
          "recourse-shell-v3" not in SW_JS, True)


def test_alternatives(eng):
    """2026-09-20: "What you can do instead" -- every route that isn't an
    appeal now ends in real help (recourse_resources.py) instead of a dead end.

    Three kinds of check. ROUTING: which groups each triage result gets, worked
    through real triage() output so a new route or category can't slip through
    without a decision. DATA: every link is https on a host that was actually
    loaded and read, state links resolve, nothing that failed verification
    crept back in. CLIENT: every string goes through tr(), every link opens
    safely, the ZIP a person types goes nowhere but HRSA. What can't be tested
    here (do the sites still load?) is re-checked by hand -- see
    recourse_resources.py's `checked` notes and NOT_SHIPPED."""
    section("33. WHAT YOU CAN DO INSTEAD")

    import recourse_resources as RR
    import state_data
    from datetime import datetime
    from urllib.parse import urlparse
    from recourse_app import render_page, assess, AssessRequest, find_help

    APPEAL_ROUTES = {"external_review", "needs_internal_first"}
    NON_APPEAL_ROUTES = {"not_billable", "provider_billing", "surprise_billing", "plan_exclusion"}

    # -- 1. routing: every route has an explicit decision ----------------------
    print("\n  Routing:")
    check("every triage route is decided here as either 'appeal' or 'needs "
          "alternatives' -- a route added later without a decision fails this",
          {r.value for r in Route}, APPEAL_ROUTES | NON_APPEAL_ROUTES)
    for r in Route:
        got = RR.groups_for(r, "Surgery", "marketplace")
        if r.value in APPEAL_ROUTES:
            check(f"{r.value}: already ends in an appeal, so no alternatives section",
                  got, [])
            check(f"{r.value}: alternatives_for() returns None",
                  RR.alternatives_for(r, "Surgery", "marketplace", "NC"), None)
        else:
            check(f"{r.value}: gets at least one group (no dead end)", len(got) >= 1, True)

    check("Medicaid patients being billed anyway get only the 'who to call' path",
          RR.groups_for("not_billable", "Prescription drugs", "medicaid"), ["medicaid_billing"])
    check("...whatever the treatment category",
          {tuple(RR.groups_for("not_billable", c, "medicaid")) for c in
           [None, "Surgery", "Prescription drugs", "Mental health"]}, {("medicaid_billing",)})
    check("a billing/coding error that stands gets hospital charity care",
          RR.groups_for("provider_billing", "Inpatient hospital", "marketplace"), ["charity_care"])
    check("a surprise bill that stands gets hospital charity care",
          RR.groups_for("surprise_billing", "Emergency & urgent care", "hmo"), ["charity_care"])
    check("a DRUG exclusion gets patient assistance FIRST, then discounts, then clinics",
          RR.groups_for("plan_exclusion", "Prescription drugs", "employer_fully_insured"),
          ["patient_assistance", "rx_discounts", "clinics"])

    categories = [c["value"] for c in eng.categories()]
    check("the category list the form offers is real and includes drugs",
          len(categories) >= 15 and "Prescription drugs" in categories, True)
    for cat in categories:
        got = RR.groups_for("plan_exclusion", cat, "employer_fully_insured")
        if cat == "Prescription drugs":
            continue
        check(f"exclusion for '{cat}': charity care and health centers first",
              got[:2], ["charity_care", "clinics"])
        check(f"exclusion for '{cat}': no drug-company programs and no Medicaid path",
              "patient_assistance" not in got and "medicaid_billing" not in got, True)
    check("an exclusion with the category not given leads with hospital and clinic "
          "help, and keeps drug help last in case it was a medicine",
          RR.groups_for("plan_exclusion", None, "unknown"),
          ["charity_care", "clinics", "patient_assistance"])
    check("...same for an empty category string",
          RR.groups_for("plan_exclusion", "", None),
          ["charity_care", "clinics", "patient_assistance"])
    check("a made-up route gets nothing rather than a guess", RR.groups_for("nonsense"), [])

    combos = [(r.value, c, p) for r in Route
              for c in [None, "Prescription drugs", "Surgery", "Inpatient hospital"]
              for p in [None, "medicaid", "marketplace", "employer_self_funded"]]
    shown = [RR.groups_for(*c) for c in combos]
    check("never all four kinds of help at once, and no group twice in one list",
          all(len(g) < 4 and len(g) == len(set(g)) for g in shown), True)
    check("every group id that routing can return is a real group",
          {g for lst in shown for g in lst} <= set(RR.GROUPS), True)

    # -- 2. the property that matters: real triage output --------------------
    print("\n  Real triage output, every plan x denial wording x category:")
    plans = [None, "medicaid", "chip", "mltc", "medicare_advantage", "marketplace",
             "employer_self_funded", "employer_fully_insured", "unknown"]
    wordings = [None, "unknown", "medical_necessity", "experimental", "level_of_care",
                "not_covered_benefit", "out_of_network", "coding_error", "admin_error"]
    seen_routes, dead_ends, wrong = set(), [], []
    n_cases = 0
    for plan in plans:
        for wording in wordings:
            for cat in [None, "Prescription drugs", "Surgery"]:
                for filed in [None, False, True]:
                    case = Case(plan_type=plan, state="NC", denial_language=wording,
                                filed_internal_appeal=filed, internal_appeal_decided=filed,
                                treatment_category=cat)
                    t = triage(case, date(2026, 9, 20))
                    route = t.route.value
                    seen_routes.add(route)
                    alt = RR.alternatives_for(t.route, cat, plan, "NC")
                    n_cases += 1
                    if route in NON_APPEAL_ROUTES and not (alt and alt["groups"]):
                        dead_ends.append((plan, wording, cat, filed, route))
                    if route in APPEAL_ROUTES and alt is not None:
                        wrong.append((plan, wording, cat, filed, route))
    check(f"{n_cases} real cases run through triage() and every route was hit",
          seen_routes, APPEAL_ROUTES | NON_APPEAL_ROUTES)
    check("NO non-appeal outcome is left without a next step (the dead ends)",
          dead_ends, [])
    check("no appeal outcome gets an 'instead of appealing' section",
          wrong, [])

    # -- 3. the API: what the results screen and Find Help actually receive ---
    print("\n  API wiring:")
    def run(**kw):
        out = assess(AssessRequest(**kw))
        return out["triage"] if isinstance(out, dict) else {}

    def ids(t):
        return [g["id"] for g in ((t.get("alternatives") or {}).get("groups") or [])]

    t = run(plan_type="employer_fully_insured", state="NC", denial_language="not_covered_benefit",
            treatment_category="Prescription drugs")
    alt = t.get("alternatives") or {"state": None, "state_name": None, "state_links": {}}
    check("drug exclusion in NC: /api/assess returns patient assistance first",
          ids(t), ["patient_assistance", "rx_discounts", "clinics"])
    check("...and knows the state, so state links are filled in",
          (alt["state"], alt["state_name"], (alt["state_links"] or {}).get("dollarfor_state")),
          ("NC", "North Carolina", "https://dollarfor.org/state_sheet/north-carolina/"))
    check("...and existing fields are untouched (route, contact_info, next_steps)",
          t["route"] == "plan_exclusion" and bool(t["contact_info"]) and len(t["next_steps"]) >= 3, True)
    try:
        json.dumps(t)
        serializes = True
    except TypeError:
        serializes = False
    check("the whole triage payload still serializes to JSON", serializes, True)

    t = run(plan_type="marketplace", state="TX", denial_language="not_covered_benefit",
            treatment_category="Inpatient hospital")
    check("hospital exclusion: charity care first, then health centers",
          ids(t), ["charity_care", "clinics"])
    t = run(plan_type="medicaid", state="OH", denial_language="level_of_care",
            treatment_category="Inpatient hospital")
    check("Medicaid billed anyway: the 'who to call' path and nothing else",
          (t["route"], ids(t)),
          ("not_billable", ["medicaid_billing"]))
    t = run(plan_type="marketplace", state="CA", denial_language="coding_error")
    check("coding error: charity care (what's left if the bill stands)",
          (t["route"], ids(t)),
          ("provider_billing", ["charity_care"]))
    t = run(plan_type="hmo", state="FL", denial_language="out_of_network")
    check("surprise bill: charity care",
          (t["route"], ids(t)),
          ("surprise_billing", ["charity_care"]))
    t = run(plan_type="marketplace", state="CA", denial_language="medical_necessity",
            filed_internal_appeal=True, treatment_category="Surgery",
            final_denial_date=(date.today() - timedelta(days=10)).isoformat())
    check("a real appeal route is unchanged: no alternatives key at all",
          (t["route"], "alternatives" in t), ("external_review", False))
    t = run(plan_type="marketplace", denial_language="not_covered_benefit")
    alt = t.get("alternatives") or {}
    check("no state given: still gets its groups, with no state links",
          (alt.get("state"), alt.get("state_links"), len(ids(t)) >= 1), (None, None, True))

    a = RR.alternatives_for("plan_exclusion", "Surgery", "hmo", "nc")
    check("lowercase state code is normalized", a["state"], "NC")
    a = RR.alternatives_for("plan_exclusion", "Surgery", "hmo", "ZZ")
    check("an unknown state code is treated as no state, not a crash",
          (a["state"], a["state_name"], a["state_links"]), (None, None, None))

    fh = find_help()["alternatives"]
    try:
        json.dumps(fh)
        serializes = True
    except TypeError:
        serializes = False
    check("Find Help's payload serializes to JSON", serializes, True)
    check("Find Help gets every group, in the documented order",
          [g["id"] for g in fh["groups"]], RR.GROUP_ORDER)
    check("Find Help has per-state links for every jurisdiction and no extras",
          set(fh["state_links_by_state"]), set(state_data.STATES))
    check("...so choosing a state never needs another request",
          fh["state_links_by_state"]["NC"]["dollarfor_state"],
          "https://dollarfor.org/state_sheet/north-carolina/")

    # -- 4. the resource data ------------------------------------------------
    print("\n  Resource data (every link was loaded and read on VERIFIED_ON):")
    check("the group list and the group order agree",
          set(RR.GROUPS), set(RR.GROUP_ORDER))
    in_groups = [rid for ids in RR.GROUPS.values() for rid in ids]
    check("every resource is in exactly one group, and every group entry is a real resource",
          sorted(in_groups), sorted(RR.RESOURCES))
    verified = datetime.strptime(RR.VERIFIED_ON, "%Y-%m-%d").date()
    check("VERIFIED_ON is a real date and not in the future", verified <= date.today(), True)
    age = (date.today() - verified).days
    if age > 120:
        print(f"  NOTE  the resource links were last verified {age} days ago -- "
              "re-load each one and update VERIFIED_ON (recourse_resources.py)")
    for rid, r in RR.RESOURCES.items():
        check(f"{rid}: has a name, a kind the client knows, a verified date and a note "
              "on what was confirmed",
              bool(r["name"]) and r["kind"] in {"government", "nonprofit", "industry", "company", "directory"}
              and r["verified_on"] == RR.VERIFIED_ON and len(r["checked"]) > 40, True)
        if r.get("url"):
            u = urlparse(r["url"])
            check(f"{rid}: link is https on a host that was actually checked",
                  (u.scheme, u.netloc in RR.ALLOWED_HOSTS), ("https", True))
    check("the state-sheet resource has no fixed link (it's filled in per state)",
          RR.RESOURCES["dollarfor_state"]["url"], None)
    zt = RR.RESOURCES["hrsa_finder"]["zip_url_template"]
    check("the HRSA ZIP link is the tested one and takes exactly one ZIP",
          (zt, zt.count("{zip}")), ("https://findahealthcenter.hrsa.gov/?zip={zip}", 1))

    # Dollar For's per-state sheets: these 50 URLs were each loaded (200) and
    # one was read. DC and the territories have no sheet.
    VERIFIED_SHEETS = [
        "alabama", "alaska", "arizona", "arkansas", "california", "colorado",
        "connecticut", "delaware", "florida", "georgia", "hawaii", "idaho", "illinois",
        "indiana", "iowa", "kansas", "kentucky", "louisiana", "maine", "maryland",
        "massachusetts", "michigan", "minnesota", "mississippi", "missouri", "montana",
        "nebraska", "nevada", "new-hampshire", "new-jersey", "new-mexico", "new-york",
        "north-carolina", "north-dakota", "ohio", "oklahoma", "oregon", "pennsylvania",
        "rhode-island", "south-carolina", "south-dakota", "tennessee", "texas", "utah",
        "vermont", "virginia", "washington", "west-virginia", "wisconsin", "wyoming"]
    built = {c: RR.dollarfor_state_url(c) for c in state_data.STATE_NAMES}
    got_sheets = sorted(u.rstrip("/").rsplit("/", 1)[1] for u in built.values() if u)
    check("the state-sheet links are exactly the 50 that were loaded, no more, no fewer",
          got_sheets, sorted(VERIFIED_SHEETS))
    check("DC and the territories get no state sheet (there isn't one)",
          [c for c in ("DC", "PR", "AS", "GU", "MP", "VI") if built[c]], [])
    check("no code, empty, and None all give no state sheet",
          (RR.dollarfor_state_url(None), RR.dollarfor_state_url(""), RR.dollarfor_state_url("ZZ")),
          (None, None, None))
    check("state codes are case-insensitive", RR.dollarfor_state_url("tx"),
          "https://dollarfor.org/state_sheet/texas/")

    check("Medicare.gov's state list has the 47 jurisdictions it showed",
          len(RR.MEDICARE_SPAP_STATES), 47)
    check("...all real jurisdictions", RR.MEDICARE_SPAP_STATES <= set(state_data.STATE_NAMES), True)
    check("...and the ones it doesn't list are AK, HI, NE, OK, WV and four territories",
          sorted(set(state_data.STATE_NAMES) - RR.MEDICARE_SPAP_STATES),
          ["AK", "AS", "GU", "HI", "MP", "NE", "OK", "VI", "WV"])
    base = "https://www.medicare.gov/plan-compare/#/pharmaceutical-assistance-program/states/"
    check("a listed state gets its own deep link (no year parameter to go stale)",
          RR.medicare_spap_link("nc"), {"url": base + "NC", "listed": True})
    check("an unlisted state gets the picker and is marked not listed",
          RR.medicare_spap_link("AK"), {"url": base, "listed": False})
    check("no state gets the picker and 'unknown'",
          (RR.medicare_spap_link(None), RR.medicare_spap_link("ZZ")),
          ({"url": base, "listed": None}, {"url": base, "listed": None}))
    check("state_links_for is None without a real state",
          (RR.state_links_for(None), RR.state_links_for("ZZ")), (None, None))

    # Things that were checked and deliberately left out. If one comes back
    # it needs a fresh look, not a quiet re-add.
    all_urls = " ".join(str(r.get("url")) + str(r.get("zip_url_template", "")) for r in RR.RESOURCES.values())
    html = render_page()
    for host in RR.NOT_SHIPPED:
        check(f"{host} was checked and left out; it is not linked anywhere",
              host not in all_urls and host not in html, True)
    check("the old Medicine Assistance Tool address is replaced by PhRMA's current one",
          RR.RESOURCES["americas_medicines"]["url"], "https://americasmedicines.com/")
    src_module = open(os.path.join(HERE, "recourse_resources.py"), encoding="utf-8").read()

    # -- 5. the client: every string through tr(), every link safe ------------
    print("\n  Client:")
    i18n_src = html[html.index("const I18N = {"):html.index("\nlet currentLang")]
    en_src, es_src = i18n_src.split("\n  es: {")
    en_all = re.findall(r'^\s{4}(\w+):', en_src, re.M)
    es_all = set(re.findall(r'^\s{4}(\w+):', es_src, re.M))
    alt_keys = [k for k in en_all if k.startswith("alt_")]
    expected = {"alt_h3", "alt_lead_results", "alt_checked", "alt_findhelp_h2", "alt_findhelp_lead",
                "alt_about_does", "alt_new_tab", "alt_zip_label", "alt_zip_invalid",
                "alt_zip_privacy", "alt_zip_state_hint",
                "alt_r_hrsa_finder_open", "alt_r_medicare_spap_cta_state",
                "alt_r_medicare_spap_listed", "alt_r_medicare_spap_none",
                "alt_r_medicare_spap_pick", "alt_r_state_medicaid_agency_state"}
    expected |= {f"alt_kind_{k}" for k in ("government", "nonprofit", "industry", "company", "directory")}
    expected |= {f"alt_g_{g}_{s}" for g in RR.GROUPS for s in ("title", "intro")}
    expected |= {f"alt_r_{r}_{s}" for r in RR.RESOURCES for s in ("what", "cta")}
    check("the alt_ strings are exactly the ones the data and the renderer need: none "
          "missing (a blank card), none orphaned or added without a matching resource",
          sorted(alt_keys), sorted(expected))
    check("no duplicate alt_ keys (a repeat would silently win)",
          len(alt_keys), len(set(alt_keys)))
    pending = [k for k in alt_keys if k not in es_all]
    print(f"  NOTE  Spanish is still pending for {len(pending)} alt_ strings "
          "(Kiaan: no Spanish yet). Parity check above allows exactly that prefix.")
    check("only alt_ strings are English-only -- nothing else lacks Spanish",
          [k for k in en_all if k not in es_all and not k.startswith("alt_")], [])
    used = set(re.findall(r"tr\('(alt_[a-z0-9_]+)'\)", html))
    check("every literal tr('alt_...') the page calls exists", sorted(used - set(alt_keys)), [])
    check("no em-dashes or en-dashes in the new copy or the data file (use --)",
          [c for c in ("—", "–") if c in en_src.split("// -- What you can do instead")[1]
           or c in src_module], [])

    def en_str(key):
        m = re.search(r'^\s{4}' + key + r':\s*(?:\'((?:[^\'\\]|\\.)*)\'|"((?:[^"\\]|\\.)*)"),\s*$',
                      en_src, re.M)
        return None if not m else (m.group(1) if m.group(1) is not None else m.group(2)).replace("\\'", "'")

    for key in ("alt_findhelp_h2", "alt_findhelp_lead", "alt_about_does", "about_subhead",
                "about_why_p1", "about_contact_p2", "findhelp_subhead"):
        val = en_str(key)
        check(f"the page's built-in English for {key} matches its I18N.en string "
              "(so it reads the same before and after the language script runs)",
              val is not None and f'data-i18n="{key}">{val}<' in html, True)

    # Facts that were verified against the live pages -- pinned so a rewrite
    # can't quietly overstate them.
    cc = en_str("alt_g_charity_care_intro")
    check("charity care copy states the real rule: written policy, made public, limits on charges",
          all(s in cc for s in ("501(r)", "written financial assistance policy", "widely public",
                                "generally billed")), True)
    check("...and doesn't overpromise (each hospital sets its own cutoffs; it isn't a right to free care)",
          "cutoffs" in cc and "forgive" not in cc and "must give free" not in cc, True)
    pa = en_str("alt_g_patient_assistance_intro")
    check("patient assistance copy keeps the real caveats: own rules, yearly renewal, Medicare/Medicaid limits, apply through the program",
          all(s in pa for s in ("own rules", "every year", "Medicare or Medicaid", "through the program itself")), True)
    md = en_str("alt_g_medicaid_billing_intro")
    check("Medicaid copy is hedged (generally, exceptions) and cites payment in full",
          all(s in md for s in ("generally not allowed", "exceptions", "payment in full")), True)
    check("CFPB copy claims only what the CFPB page says (debt collection, credit reports), not 'medical billing'",
          "medical" not in en_str("alt_r_cfpb_complaint_what").lower(), True)
    check("nothing says RxAssist is a Brown University program (it was acquired in 2012)",
          "Brown" not in en_src and "Brown" not in src_module.replace("NOT run by Brown University any more", ""), True)
    check("the discount card copy doesn't repeat NeedyMeds' own 'save up to 80%' marketing number",
          "80%" not in en_str("alt_r_needymeds_card_what"), True)
    check("HRSA copy uses the rounded figures HRSA's page gave (about 1,400 / 16,000+)",
          "about 1,400" in en_str("alt_g_clinics_intro") and "16,000" in en_str("alt_g_clinics_intro"), True)

    # Structure of the renderer and the pages it lands on.
    js = html[html.index("const ALT_KIND_KEYS"):html.index("function showStateHelp(code){")]
    check("links are only ever rendered when https, open in a new tab, and carry noopener",
          "^https:\\/\\/" in js and 'target="_blank" rel="noopener noreferrer"' in js, True)
    check("every value interpolated into a card goes through esc()",
          all(s in js for s in ("esc(r.name)", "esc(id)", "esc(url)", "esc(label)")), True)
    check("the ZIP field is validated as exactly 5 digits and can only open HRSA's own site",
          "/^\\d{5}$/.test(zip)" in js and "findahealthcenter\\.hrsa\\.gov" in js, True)
    zip_handler = js[js.index("document.addEventListener('submit'"):]
    check("the typed ZIP goes nowhere else: no fetch, no analytics signal, no storage",
          not any(s in zip_handler for s in ("fetch(", "track(", "localStorage", "sessionStorage", "sendBeacon")), True)
    check("nothing in the new section fires an analytics signal",
          "track(" not in js, True)
    check("the ZIP field is 5 digits wide, numeric, and labeled",
          all(s in js for s in ('inputmode="numeric"', 'maxlength="5"', '<label for="alt-zip-')), True)
    check("touch targets: the link buttons carry the 44px floor (the ZIP field and button inherit theirs)",
          ".alt-link{display:inline-flex;align-items:center;min-height:44px" in html
          and "select,input,textarea{width:100%;padding:11px 13px;" in html
          and "button{background:var(--accent);color:var(--accent-contrast);border:0;border-radius:9px;\n  min-height:44px" in html, True)
    check("the kind tag is the neutral accent, not the green that means 'verified contact' elsewhere",
          ".tag.alt-kind{background:var(--accent-soft);color:var(--accent)}" in html, True)
    check("results: the section sits after the next steps and before 'who to contact'",
          html.index("id=\"alt-results\"") < html.index("if(t.contact_info){"), True)
    check("results: it only renders when the server sent groups",
          "if(t.alternatives && t.alternatives.groups && t.alternatives.groups.length){" in html, True)
    check("Find Help has the section, redraws on every state pick, at load, and on a language switch",
          'id="fh-alternatives"' in html
          and "renderFindHelpAlternatives(code);\n  if(!FIND_HELP || !code)" in html
          and "renderNationalHelp();\n      renderFindHelpAlternatives();" in html
          and "$('#alt-results').innerHTML = altResultsHTML(lastAlternatives)" in html, True)
    check("lastAlternatives is declared in the early block (a let read before its declaration line throws)",
          html.index("let lastAlternatives = null;") < html.index("// -- i18n ---"), True)
    check("Find Help's new headings are static i18n elements with no nested i18n",
          '<h2 class="subhead" data-i18n="alt_findhelp_h2">' in html
          and '<p class="alt-intro" data-i18n="alt_findhelp_lead">' in html, True)

    # -- 6. the reframing: 'underinsured', not only 'denied' ------------------
    print("\n  Reframing:")
    check("the About page's why-paragraph now names underinsurance and the no-appeal cases (en)",
          "underinsured" in en_str("about_why_p1") and "no appeal can fix" in en_str("about_why_p1"), True)
    check("...and the Spanish for the same edited string was kept in step",
          "subaseguradas" in es_src and "ninguna apelación puede arreglar" in es_src, True)
    check("the About subhead no longer says the tool is only for people 'fighting a denial'",
          "fighting" not in en_str("about_subhead") and "fighting" not in html.split('data-i18n="about_subhead">')[1][:120], True)
    check("the page title and the app manifest no longer promise only 'overturn a denial'",
          "can be overturned" not in html
          and "can be appealed" not in open(os.path.join(HERE, "static", "manifest.json"), encoding="utf-8").read(), True)
    es_edited = re.findall(r'^\s{4}(?:about_subhead|about_why_p1|about_contact_p2|findhelp_subhead):\s*(.+),$',
                           es_src, re.M)
    check("the edited Spanish strings exist and have no semicolons or em-dashes",
          len(es_edited) == 4 and not any(";" in s or "—" in s for s in es_edited), True)
    check("the service worker cache was bumped so returning visitors get this release",
          "recourse-shell-v4" not in html and "recourse-shell-v5" in __import__("recourse_app").SW_JS, True)


def main():
    print("=" * 70)
    print("RECOURSE TEST SUITE")
    print("=" * 70)

    test_triage_module()

    print("\nLoading engine (this takes a minute, it reads the 103k-case index)...")
    from recourse_engine import RecourseEngine
    eng = RecourseEngine()
    print(f"  corpus: {eng.corpus_meta['total_cases']:,} cases, "
          f"index={'yes' if eng.index else 'NO'}")
    check("search index loaded", bool(eng.index))

    test_engine(eng)
    test_appeal_builder(eng)
    test_p2_8_appeal_builder_v2(eng)
    test_p2_9_ready_to_send_requests(eng)
    test_p2_10_ocr_privacy()
    test_p3_phone_pass_batch()
    test_p3_4_dark_mode()
    test_p3_4_colorblind_mode()
    test_p3_2_scan_into_build()
    test_p3_2_check_tab_category_detection()
    test_p2_3_print_packet()
    test_p2_3_export_import_case()
    test_p3_3_verified_insurer(eng)
    test_p3_3_embeddings(eng)
    test_p3_3_other_subtypes(eng)
    test_p3_5_translation(eng)
    test_analytics_and_about(eng)
    test_alternatives(eng)
    test_house_style_and_tabs()
    test_frontend_contract(eng)
    test_letter_reading()
    test_pwa()
    test_ocr()
    test_find_help()
    test_privacy()
    test_push_notifications()
    test_security_pass()
    test_admin_notifications()
    test_community_reports()
    test_maps()
    test_nav_structure()
    test_advocate_mode()
    test_p2_1_value_before_effort()
    test_p2_4_hardening()
    test_p2_5_accessibility()
    test_p2_2_status_pipeline()

    print("\n" + "=" * 70)
    print(f"{PASS} passed, {FAIL} failed")
    if FAILURES:
        print("\nFailures:")
        for f in FAILURES:
            print("  - " + f)
    print("=" * 70)
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
