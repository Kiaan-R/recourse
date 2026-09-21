"""What to do when an appeal isn't the answer.

Roughly half of triage outcomes are not appealable: a flat plan exclusion, a
billing error, a surprise bill, a Medicaid patient who legally can't be
billed. Telling someone that and stopping is a dead end, so every one of those
routes ends here, with real places to go next.

Four kinds of help, plus one path for Medicaid patients being billed anyway:

    patient_assistance   free or low-cost medicine from the drug maker
    charity_care         hospital financial assistance (IRS section 501(r))
    clinics              community health centers and sliding-scale clinics
    rx_discounts         lower cash prices, plus state drug-cost programs
    medicaid_billing     "this is generally not allowed, here is who to call"

THE BAR FOR EVERYTHING IN THIS FILE: a person who is sick and out of options
must never be sent to a dead link or a defunct program. Nothing here shipped
without being loaded in a real browser and read. `verified_on` is that date and
`checked` is what was actually confirmed on the page, so the next person to
re-verify knows exactly what to look for. If you can't load it, it doesn't go
in. Things that were checked and left out on purpose are listed in
NOT_SHIPPED below so nobody re-adds them by accident.

This file holds structure (ids, links, which group a resource belongs to, which
groups each route gets). The wording lives in the browser's translation layer
(I18N in recourse_app.py, keys `alt_g_<group>_*` and `alt_r_<resource>_*`), so
it goes through tr() like every other string and can be translated later.
"""
from __future__ import annotations

from typing import Optional

import state_data

VERIFIED_ON = "2026-09-20"

DRUG_CATEGORY = "Prescription drugs"

# Order matters: this is the order Find Help shows them in.
GROUP_ORDER = ["patient_assistance", "charity_care", "clinics", "rx_discounts",
               "medicaid_billing"]

# Every host a link is allowed to point at. A test pins each resource URL to
# one of these, so a typo or a paste from the wrong tab can't quietly send
# someone somewhere unverified.
ALLOWED_HOSTS = {
    "americasmedicines.com", "www.rxassist.org", "www.needymeds.org",
    "dollarfor.org", "www.irs.gov", "findahealthcenter.hrsa.gov",
    "www.medicare.gov", "www.medicaid.gov", "www.ecfr.gov",
    "www.consumerfinance.gov", "www.lawhelp.org", "www.naag.org",
}

# ---------------------------------------------------------------------------
# The resources
# ---------------------------------------------------------------------------
# id      -> stable key; the translation keys are alt_r_<id>_what / _cta
# name    -> a proper noun, never translated
# kind    -> who runs it, for the small label on the card: government, nonprofit,
#            industry (PhRMA), company (RxAssist) or directory. Only claim a
#            kind that was read on the page.
# checked -> what was confirmed on the live page (for maintainers, not users)

RESOURCES: dict[str, dict] = {
    # -- 1. patient assistance programs ------------------------------------
    "americas_medicines": {
        "name": "America's Medicines (PhRMA)",
        "kind": "industry",
        "url": "https://americasmedicines.com/",
        "verified_on": VERIFIED_ON,
        "checked": "Loads. PhRMA's own search engine for manufacturer patient "
                   "support and direct purchase programs. FAQ says it is a free "
                   "service and does not process applications. This is the "
                   "current home of what used to be the Medicine Assistance "
                   "Tool: mat.org redirects here, and the old "
                   "medicineassistancetool.org address refused connections from "
                   "every route tried (see NOT_SHIPPED).",
    },
    "rxassist": {
        "name": "RxAssist",
        "kind": "company",
        "url": "https://www.rxassist.org/patients",
        "verified_on": VERIFIED_ON,
        "checked": "Patient Center loads with a working database search and "
                   "application forms. Footer: (c) 2026 RxVantage. About page: "
                   "established 1999 with Robert Wood Johnson Foundation "
                   "funding. It is NOT run by Brown University any more.",
    },
    "needymeds_pap": {
        "name": "NeedyMeds",
        "kind": "nonprofit",
        "url": "https://www.needymeds.org/search-programs?initialSearchTab=drugs",
        "verified_on": VERIFIED_ON,
        "checked": "Registered 501(c)(3) national nonprofit, (c) 2026. Drug "
                   "search by brand and generic name loads and lists programs.",
    },

    # -- 2. hospital charity care ------------------------------------------
    "irs_501r": {
        "name": "IRS: financial assistance policies",
        "kind": "government",
        "url": "https://www.irs.gov/charities-non-profits/financial-assistance-policy-and-emergency-medical-care-policy-section-501r4",
        "verified_on": VERIFIED_ON,
        "checked": "Page last reviewed 3 Jul 2026. Says section 501(r)(4) "
                   "requires a written FAP that must be widely publicized and "
                   "include eligibility criteria and how to apply, and that a "
                   "FAP-eligible person may not be charged more than Amounts "
                   "Generally Billed for emergency or medically necessary care.",
    },
    "dollarfor": {
        "name": "Dollar For",
        "kind": "nonprofit",
        "url": "https://dollarfor.org/help/",
        "verified_on": VERIFIED_ON,
        "checked": "Nonprofit. Free ('completely free, no strings attached', "
                   "donor funded). Eligibility screener has all 50 states and "
                   "DC and offers the current month. FAQ: hospital decides, "
                   "Dollar For does not pay bills.",
    },
    "dollarfor_state": {
        "name": "Dollar For: your state's charity care law",
        "kind": "nonprofit",
        "url": None,          # resolved per state, see dollarfor_state_url()
        "state_aware": True,
        "verified_on": VERIFIED_ON,
        "checked": "All 50 state sheets load (checked one by one). DC and "
                   "territories have no sheet. The sheets say plainly when a "
                   "state has no law of its own and federal law applies.",
    },

    # -- 3. free and sliding-scale clinics ---------------------------------
    "hrsa_finder": {
        "name": "HRSA Find a Health Center",
        "kind": "government",
        "url": "https://findahealthcenter.hrsa.gov/",
        "zip_url_template": "https://findahealthcenter.hrsa.gov/?zip={zip}",
        "verified_on": VERIFIED_ON,
        "checked": "About 1,400 health centers, 16,200+ sites, all states, "
                   "territories and DC. The ?zip= link was tested and runs a "
                   "real search (HRSA's own widget on bphc.hrsa.gov submits the "
                   "same parameter). There is no state or city link, only ZIP. "
                   "HRSA's 'What is a health center' page (reviewed Nov 2025) "
                   "says they adjust fees by income and family size, serve "
                   "everyone even if they cannot pay, and many have on-site "
                   "pharmacies with discounted drugs.",
    },
    "needymeds_clinics": {
        "name": "NeedyMeds clinic directory",
        "kind": "nonprofit",
        "url": "https://www.needymeds.org/search-programs?initialSearchTab=clinics",
        "verified_on": VERIFIED_ON,
        "checked": "Loads with a postal code search. Page says the clinics are "
                   "free, low cost or sliding scale, 'not necessarily free'. "
                   "Medical, dental, mental health and substance use clinics.",
    },

    # -- 4. prescription discounts and state programs ----------------------
    "needymeds_card": {
        "name": "NeedyMeds Drug Discount Card",
        "kind": "nonprofit",
        "url": "https://www.needymeds.org/drug-discount-card",
        "verified_on": VERIFIED_ON,
        "checked": "Page calls it 'the free NeedyMeds Drug Discount Card', free "
                   "app. Homepage also has a drug price and pharmacy look-up.",
    },
    "direct_purchase": {
        "name": "America's Medicines: direct purchase programs",
        "kind": "industry",
        "url": "https://americasmedicines.com/education/direct-purchase-programs",
        "verified_on": VERIFIED_ON,
        "checked": "Loads. FAQ: direct purchase programs let patients buy "
                   "directly from manufacturers at a transparent price, and "
                   "each manufacturer decides whether and how to offer one.",
    },
    "medicare_spap": {
        "name": "Medicare.gov: state drug-cost programs",
        "kind": "government",
        "url": "https://www.medicare.gov/plan-compare/#/pharmaceutical-assistance-program/states/",
        "state_aware": True,
        "verified_on": VERIFIED_ON,
        "checked": "Official CMS finder. Deep link "
                   "#/pharmaceutical-assistance-program/states/<CODE> works "
                   "without the year parameter (the site adds it). Lists 47 "
                   "jurisdictions, see MEDICARE_SPAP_STATES. North Carolina's "
                   "entry is HIV/AIDS only, which is why the copy never "
                   "promises a general program.",
    },

    # -- Medicaid: billed anyway -------------------------------------------
    "state_medicaid_agency": {
        "name": "Medicaid.gov: your state Medicaid agency",
        "kind": "government",
        "url": "https://www.medicaid.gov/about-us/where-can-people-get-help-medicaid-chip",
        "verified_on": VERIFIED_ON,
        "checked": "Loads. 'You must contact your state Medicaid agency to ... "
                   "check on Medicaid or CHIP claims.' Every state, DC and "
                   "territory with a phone number. State picker is on the page "
                   "(no state link).",
    },
    "medicaid_rule": {
        "name": "42 CFR 447.15",
        "kind": "government",
        "url": "https://www.ecfr.gov/current/title-42/chapter-IV/subchapter-C/part-447/subpart-A/section-447.15",
        "verified_on": VERIFIED_ON,
        "checked": "Text read: the Medicaid agency must limit participation to "
                   "providers who accept, as payment in full, the amounts paid "
                   "by the agency plus any deductible, coinsurance or copayment "
                   "the plan requires.",
    },
    "cfpb_complaint": {
        "name": "CFPB: submit a complaint",
        "kind": "government",
        "url": "https://www.consumerfinance.gov/complaint/",
        "verified_on": VERIFIED_ON,
        "checked": "Loads and is accepting complaints ('each week we send more "
                   "than 100,000 complaints ... to companies'). Product list "
                   "includes debt collection and credit reports. It does not "
                   "say 'medical billing' anywhere, so the copy only claims "
                   "collections and credit reports.",
    },
    "lawhelp": {
        "name": "LawHelp.org",
        "kind": "directory",
        "url": "https://www.lawhelp.org/",
        "verified_on": VERIFIED_ON,
        "checked": "Loads (c) 2001-2026. Free legal help from nonprofit legal "
                   "aid providers, by state. Blocks scripted requests, so only "
                   "a real browser can verify it.",
    },
    "naag": {
        "name": "NAAG: find your attorney general",
        "kind": "directory",
        "url": "https://www.naag.org/find-my-ag/",
        "verified_on": VERIFIED_ON,
        "checked": "Loads. Attorney general offices for all states, DC and "
                   "territories. Blocks scripted requests, so only a real "
                   "browser can verify it.",
    },
}

# ---------------------------------------------------------------------------
# The groups
# ---------------------------------------------------------------------------
# Translation keys: alt_g_<id>_title and alt_g_<id>_intro.

GROUPS: dict[str, list[str]] = {
    "patient_assistance": ["americas_medicines", "rxassist", "needymeds_pap"],
    "charity_care": ["irs_501r", "dollarfor", "dollarfor_state"],
    "clinics": ["hrsa_finder", "needymeds_clinics"],
    "rx_discounts": ["needymeds_card", "direct_purchase", "medicare_spap"],
    "medicaid_billing": ["state_medicaid_agency", "medicaid_rule",
                         "cfpb_complaint", "lawhelp", "naag"],
}

# Checked and deliberately NOT shipped. Re-adding one needs a fresh check.
NOT_SHIPPED = {
    "medicineassistancetool.org":
        "PhRMA's old address. Connection refused / timed out from a Windows "
        "machine, from the web-fetch service and from the in-app browser. "
        "PhRMA moved the tool to americasmedicines.com (mat.org redirects "
        "there), so that is what ships instead.",
    "costplusdrugs.com":
        "Loads and is a real online pharmacy, but nothing on the site (FAQ, "
        "terms) says which states it ships to, so 'operates nationally' could "
        "not be confirmed.",
    "goodrx.com":
        "Homepage loads, but deeper pages returned 'Access denied' to the "
        "browser, so its free-to-use and coverage claims could not be read. "
        "It also pushes paid subscriptions and telehealth.",
    "singlecare.com":
        "Returned 403; could not be loaded at all.",
}

# Medicare.gov's state drug-cost-program finder lists these 47 jurisdictions.
# Everywhere else it has no entry. Not in the list (as of VERIFIED_ON): AK, HI,
# NE, OK, WV and the territories other than PR.
MEDICARE_SPAP_STATES = frozenset(
    "AL AZ AR CA CO CT DE DC FL GA ID IL IN IA KS KY LA ME MD MA MI MN MS MO "
    "MT NV NH NJ NM NY NC ND OH OR PA PR RI SC SD TN TX UT VT VA WA WI WY".split())

# Dollar For publishes a charity care sheet for each of the 50 states (not DC,
# not territories): https://dollarfor.org/state_sheet/<slug>/
_NO_DOLLARFOR_SHEET = {"DC", "PR", "AS", "GU", "MP", "VI"}


def dollarfor_state_url(code: Optional[str]) -> Optional[str]:
    code = (code or "").strip().upper()
    name = state_data.STATE_NAMES.get(code)
    if not name or code in _NO_DOLLARFOR_SHEET:
        return None
    return "https://dollarfor.org/state_sheet/" + name.lower().replace(" ", "-") + "/"


def medicare_spap_link(code: Optional[str]) -> dict:
    """The state deep link when Medicare.gov lists a program for that state,
    otherwise the plain state picker. `listed` is None when no state is known."""
    base = RESOURCES["medicare_spap"]["url"]
    code = (code or "").strip().upper()
    if code not in state_data.STATE_NAMES:
        return {"url": base, "listed": None}
    if code in MEDICARE_SPAP_STATES:
        return {"url": base + code, "listed": True}
    return {"url": base, "listed": False}


def state_links_for(code: Optional[str]) -> Optional[dict]:
    """The two links that change with the state. None when no valid state."""
    code = (code or "").strip().upper()
    if code not in state_data.STATE_NAMES:
        return None
    return {"dollarfor_state": dollarfor_state_url(code),
            "medicare_spap": medicare_spap_link(code)}


# ---------------------------------------------------------------------------
# Routing: which groups a case gets, in order
# ---------------------------------------------------------------------------


def groups_for(route, treatment_category: Optional[str] = None,
               plan_type: Optional[str] = None) -> list[str]:
    """Which groups to show for a triage result, most relevant first. Empty
    for the routes that already end in an appeal.

    Not every group every time: a drug denial doesn't need hospital charity
    care, and a hospital bill doesn't need drug-company programs.
    """
    route = getattr(route, "value", route)

    # Medicaid patients being billed anyway. (triage() only sends people to
    # NOT_BILLABLE when the plan is Medicaid, so plan_type is implied.)
    if route == "not_billable":
        return ["medicaid_billing"]

    # A bill that stands after a coding fix or a network dispute: the hospital
    # financial assistance policy is the lever that's left.
    if route in ("provider_billing", "surprise_billing"):
        return ["charity_care"]

    if route == "plan_exclusion":
        if treatment_category == DRUG_CATEGORY:
            # Drug first. Health centers last: many have discounted pharmacies.
            return ["patient_assistance", "rx_discounts", "clinics"]
        if treatment_category:
            # A procedure, a stay, therapy, equipment...: charity care and
            # health centers first.
            return ["charity_care", "clinics"]
        # Category unknown: lead with the hospital and clinic help, and keep
        # drug help third in case the exclusion was for a medicine.
        return ["charity_care", "clinics", "patient_assistance"]

    return []


def _public(resource_id: str) -> dict:
    r = RESOURCES[resource_id]
    out = {"id": resource_id, "name": r["name"], "kind": r["kind"], "url": r["url"],
           "verified_on": r["verified_on"]}
    if r.get("zip_url_template"):
        out["zip_url_template"] = r["zip_url_template"]
    if r.get("state_aware"):
        out["state_aware"] = True
    return out


def _group(group_id: str) -> dict:
    return {"id": group_id, "resources": [_public(rid) for rid in GROUPS[group_id]]}


def alternatives_for(route, treatment_category: Optional[str] = None,
                     plan_type: Optional[str] = None,
                     state: Optional[str] = None) -> Optional[dict]:
    """The 'what you can do instead' payload for one triage result, or None
    when the route already ends in an appeal.

    State-aware resources (the state charity-care sheet and the state
    drug-cost program) come back with url None; the browser fills them in from
    `state_links`, which is None when no state was given.
    """
    ids = groups_for(route, treatment_category, plan_type)
    if not ids:
        return None
    code = (state or "").strip().upper()
    return {
        "groups": [_group(g) for g in ids],
        "state": code if code in state_data.STATE_NAMES else None,
        "state_name": state_data.STATE_NAMES.get(code),
        "state_links": state_links_for(code),
        "verified_on": VERIFIED_ON,
    }


def all_alternatives() -> dict:
    """Everything, for the Find Help tab: every group in order, plus the
    per-state links for every jurisdiction so picking a state never needs
    another request (nothing about the choice leaves the device)."""
    return {
        "groups": [_group(g) for g in GROUP_ORDER],
        "state_links_by_state": {c: state_links_for(c) for c in state_data.STATE_NAMES},
        "verified_on": VERIFIED_ON,
    }
