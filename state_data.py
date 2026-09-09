"""
RECOURSE - All 50 states, DC, and the territories.

WHY THIS FILE EXISTS
--------------------
Only California and New York publish case-level appeal outcomes, so the odds
and precedent parts of this product are built on those two. But EVERY state
guarantees external review rights, and the rules for who runs it, where you
file, and how long you have are public law. That part works everywhere.

So this file makes the useful half of the product national.

WHERE THE DATA COMES FROM
CMS's official classification of state external review processes:
https://www.cms.gov/cciio/resources/files/external_appeals
(CMS table updated July 9, 2024; page last modified July 7, 2026)

States fall into two groups:
  - 45 states + DC + Puerto Rico run their own process meeting the NAIC
    "parallel" standard.
  - 5 states (Alabama, Florida, Georgia, Texas, Wisconsin) plus four
    territories have no compliant state process, so plans there use the
    HHS-administered Federal External Review Process, or contract with
    accredited independent review organizations directly.

THE URGENT PART, AND WHY IT'S IN HERE
CMS's page carries this notice:

    "As of July 1, 2026, the HHS-Administered Federal External Review Process
     (FERP) is temporarily unavailable."

People in those five states and the territories may currently have no working
federal route, and HHS has said it will provide information about extending
deadlines. That is live, consequential, and as far as I can tell no other
appeal tool surfaces it. Anyone routed to the federal process gets warned.

HOW WE HANDLE DEADLINES, AND WHY IT'S CONSERVATIVE ON PURPOSE
--------------------------------------------------------------
Federal law guarantees AT LEAST four months from the final internal denial to
request external review. Some states give longer; California gives six months.

We do not have a verified deadline for all 52 jurisdictions, and inventing one
would be dangerous. So:

  - California and New York use verified state-specific values.
  - Everywhere else uses the federal four-month floor.
  - Every result says the date on the user's denial letter is authoritative.

This errs EARLY, always, and that's the only ethical direction. If a state
actually allows longer, filing early costs the user nothing. If we displayed a
longer deadline and were wrong, they would lose the right entirely.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Optional

# All verified and federal deadlines are legally specified in MONTHS, not
# days ("4 months", "6 months"). A month is not a fixed number of days, so we
# compute deadlines with real calendar-month arithmetic (add_months, below),
# landing on the same day-of-month N months later, clamped to the last day of
# the target month when that day doesn't exist (e.g. Aug 31 + 6mo -> Feb 28).
#
# The *_DAYS constants below are kept only as an emergency fallback, used
# solely if add_months() ever raises (e.g. a date outside datetime's range).
# They are deliberately close approximations (30.5 days/month) and must never
# be used as the primary calculation.

FEDERAL_FLOOR_MONTHS = 4
FEDERAL_FLOOR_DAYS = 122  # fallback only, see note above

# Verified, state-specific. Only add to this list with a citation.
VERIFIED_DEADLINES = {
    # code: (months, fallback_days, note)
    "CA": (6, 183, "California gives you 6 months from the date your plan sent its "
                   "written response to your appeal."),
    "NY": (4, 122, "New York gives you 4 months from the date of the plan's final "
                   "adverse determination."),
}


def add_months(d: date, months: int) -> date:
    """Add calendar months to a date, the way a person means "N months later".

    Clamps to the last valid day of the target month when the original day
    doesn't exist there (Jan 31 + 1 month -> Feb 28 or 29, not Mar 3).
    """
    month_index = d.month - 1 + months
    year = d.year + month_index // 12
    month = month_index % 12 + 1
    day = min(d.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def safe_deadline(final_denial: date, months: int, fallback_days: int) -> date:
    """Calendar-month deadline, falling back to an approximate day count only
    if the calendar math itself fails."""
    try:
        return add_months(final_denial, months)
    except (ValueError, OverflowError):
        return final_denial + timedelta(days=fallback_days)

FERP_STATES = {"AL", "FL", "GA", "TX", "WI"}
FERP_TERRITORIES = {"AS", "GU", "MP", "VI"}

FERP_OUTAGE_NOTICE = (
    "The federal external review process is temporarily unavailable as of "
    "July 1, 2026, per CMS -- don't assume your right has lapsed. File in "
    "writing anyway, call your state insurance department, and follow your "
    "denial letter's instructions; your plan may use an independent review "
    "organization directly."
)

STATE_NAMES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas",
    "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware",
    "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii",
    "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi",
    "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island",
    "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas",
    "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington",
    "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
    "PR": "Puerto Rico", "AS": "American Samoa", "GU": "Guam",
    "MP": "Northern Mariana Islands", "VI": "U.S. Virgin Islands",
}

# Arizona's own process took effect 1/1/2025 per the CMS table.
STATE_PROCESS_NOTES = {
    "AZ": "Arizona's own external review process took effect January 1, 2025.",
}


@dataclass
class StateInfo:
    code: str
    name: str
    process: str            # "state" | "federal"
    deadline_months: int    # the legally-specified figure; use deadline_from()
    deadline_days: int      # approximate fallback only, see module docstring
    deadline_note: str
    verified: bool          # True only for CA and NY
    warning: Optional[str]  # the FERP outage, where it applies
    note: Optional[str]

    def deadline_from(self, final_denial: date) -> date:
        """The actual filing deadline: calendar-month arithmetic, not a day count."""
        return safe_deadline(final_denial, self.deadline_months, self.deadline_days)

    def to_dict(self):
        return {
            "code": self.code, "name": self.name, "process": self.process,
            "deadline_months": self.deadline_months, "deadline_note": self.deadline_note,
            "verified": self.verified, "warning": self.warning, "note": self.note,
        }


def _build():
    out = {}
    for code, name in STATE_NAMES.items():
        federal = code in FERP_STATES or code in FERP_TERRITORIES
        if code in VERIFIED_DEADLINES:
            months, days, note = VERIFIED_DEADLINES[code]
            verified = True
        else:
            months, days = FEDERAL_FLOOR_MONTHS, FEDERAL_FLOOR_DAYS
            verified = False
            if federal:
                note = ("Your state does not run its own external review process, so "
                        "federal rules apply: about 4 months from your final internal "
                        "denial. The date on your denial letter is authoritative.")
            else:
                note = (f"{name} runs its own external review process. Federal law "
                        f"guarantees at least 4 months from your final internal denial, "
                        f"and your state may allow longer. We show the earlier date on "
                        f"purpose. Check your denial letter, it is authoritative.")
        out[code] = StateInfo(
            code=code, name=name,
            process="federal" if federal else "state",
            deadline_months=months, deadline_days=days, deadline_note=note,
            verified=verified,
            warning=FERP_OUTAGE_NOTICE if federal else None,
            note=STATE_PROCESS_NOTES.get(code),
        )
    return out


STATES = _build()


def get_state(code: Optional[str]) -> Optional[StateInfo]:
    if not code:
        return None
    return STATES.get(code.strip().upper())


def all_states_for_form():
    """Sorted list for the dropdown. States first, then territories."""
    terr = {"AS", "GU", "MP", "VI", "PR"}
    states = sorted((s for c, s in STATES.items() if c not in terr),
                    key=lambda s: s.name)
    territories = sorted((s for c, s in STATES.items() if c in terr),
                         key=lambda s: s.name)
    return [{"code": s.code, "name": s.name} for s in states + territories]


# ---------------------------------------------------------------------------
# Find Help: who to actually call. Getting this wrong is a real harm, not a
# cosmetic bug, so the bar here is different from most of this file: only
# individually-verified contacts get specific phone numbers. NAIC directory
# and SHIP: verified 2026-08-14.
#
# CA number: domain-brief-appeals.md (already in this project, sourced from
# dmhc.ca.gov). NY number: verified 2026-08-14 via dfs.ny.gov's own consumer
# contact page.
#
# The other 54 states/territories: verified 2026-08-27, after live testing
# turned up that "Find Help" looked genuinely thin for anyone outside CA/NY
# (a bare link to NAIC's directory, no agency name or number) -- Kiaan's own
# reaction using it, not a hypothetical. Each entry below is sourced from
# that jurisdiction's own official .gov page (agency name, phone, website),
# fetched directly wherever the state's server allowed it; a handful of
# state sites (Alaska, Massachusetts) block automated fetches with a 403, so
# those two rely on a web search whose snippet quoted the same official
# domain rather than a direct fetch -- noted here rather than silently
# treated as equally certain. Two territories (Guam, the Northern Mariana
# Islands) had a stale number floating around in secondary sources that
# didn't match the number on the live official page; the live page won both
# times, with the discrepancy noted next to that entry.
# ---------------------------------------------------------------------------

NAIC_DIRECTORY = "https://content.naic.org/state-insurance-departments"
SHIP_NATIONAL = {
    "name": "SHIP (State Health Insurance Assistance Program)",
    "note": "Free, unbiased one-on-one Medicare counseling in every state -- "
            "not just for appeals. Ask about your specific denial.",
    "phone": "1-877-839-2675",
    "website": "https://www.shiphelp.org/ships/",
}
NO_SURPRISES_HELP_DESK = {
    "name": "No Surprises Help Desk (federal)",
    "note": "For out-of-network and surprise billing disputes specifically.",
    "phone": "1-800-985-3059",
    "website": "https://www.cms.gov/nosurprises",
}
FIND_211 = {
    "name": "211",
    "note": "Free 24/7 call/text line covering 99% of the U.S. Trained "
            "specialists connect you to help that's actually local -- "
            "patient advocates, free/low-cost clinics, transportation, "
            "and more -- for whatever your state contact above can't cover.",
    "phone": "211",
    "website": "https://www.211.org/",
}
LAWHELP = {
    "name": "LawHelp.org",
    "note": "National directory of free and low-cost legal aid, "
            "organized by state -- useful if your appeal involves a "
            "legal dispute, not just a medical one.",
    "phone": None,
    "website": "https://www.lawhelp.org/",
}

STATE_CONTACTS = {
    "CA": {"agency": "California Department of Managed Health Care (DMHC)",
           "phone": "1-888-466-2219", "website": "https://www.dmhc.ca.gov",
           "verified": True},
    "NY": {"agency": "New York Department of Financial Services (DFS)",
           "phone": "1-800-342-3736", "website": "https://www.dfs.ny.gov",
           "verified": True},
    "AL": {"agency": "Alabama Department of Insurance",
           "phone": "1-800-433-3966", "website": "https://aldoi.gov",
           "verified": True},
    "AK": {"agency": "Alaska Division of Insurance",
           "phone": "907-269-7900", "website": "https://www.commerce.alaska.gov/web/ins/",
           "verified": True},
    # AK: state site blocks automated fetches (403) -- web-search-sourced only.
    "AZ": {"agency": "Arizona Department of Insurance and Financial Institutions",
           "phone": "1-800-325-2548", "website": "https://difi.az.gov",
           "verified": True},
    "AR": {"agency": "Arkansas Insurance Department",
           "phone": "1-800-852-5494", "website": "https://insurance.arkansas.gov",
           "verified": True},
    "CO": {"agency": "Colorado Division of Insurance",
           "phone": "1-800-930-3745", "website": "https://doi.colorado.gov",
           "verified": True},
    "CT": {"agency": "Connecticut Insurance Department",
           "phone": "1-800-203-3447", "website": "https://portal.ct.gov/cid",
           "verified": True},
    "DE": {"agency": "Delaware Department of Insurance",
           "phone": "1-800-282-8611", "website": "https://insurance.delaware.gov",
           "verified": True},
    "DC": {"agency": "DC Department of Insurance, Securities and Banking",
           "phone": "202-727-8000", "website": "https://disb.dc.gov",
           "verified": True},
    "FL": {"agency": "Florida Department of Financial Services, Division of Consumer Services",
           "phone": "1-877-693-5236", "website": "https://myfloridacfo.com/division/consumers/",
           "verified": True},
    "GA": {"agency": "Georgia Office of Commissioner of Insurance and Safety Fire",
           "phone": "404-656-2070", "website": "https://oci.georgia.gov",
           "verified": True},
    "HI": {"agency": "Hawaii Insurance Division (Dept. of Commerce and Consumer Affairs)",
           "phone": "1-844-808-3222", "website": "https://cca.hawaii.gov/ins/",
           "verified": True},
    "ID": {"agency": "Idaho Department of Insurance",
           "phone": "1-800-721-3272", "website": "https://doi.idaho.gov",
           "verified": True},
    "IL": {"agency": "Illinois Department of Insurance",
           "phone": "1-866-445-5364", "website": "https://idoi.illinois.gov",
           "verified": True},
    "IN": {"agency": "Indiana Department of Insurance",
           "phone": "1-800-622-4461", "website": "https://www.in.gov/idoi/",
           "verified": True},
    "IA": {"agency": "Iowa Insurance Division",
           "phone": "1-877-955-1212", "website": "https://iid.iowa.gov",
           "verified": True},
    "KS": {"agency": "Kansas Insurance Department",
           "phone": "1-800-432-2484", "website": "https://insurance.kansas.gov",
           "verified": True},
    "KY": {"agency": "Kentucky Department of Insurance",
           "phone": "1-800-595-6053", "website": "https://insurance.ky.gov",
           "verified": True},
    "LA": {"agency": "Louisiana Department of Insurance",
           "phone": "1-800-259-5300", "website": "https://ldi.la.gov",
           "verified": True},
    "ME": {"agency": "Maine Bureau of Insurance",
           "phone": "1-800-300-5000", "website": "https://www.maine.gov/pfr/insurance",
           "verified": True},
    "MD": {"agency": "Maryland Insurance Administration",
           "phone": "1-800-492-6116", "website": "https://insurance.maryland.gov",
           "verified": True},
    "MA": {"agency": "Massachusetts Division of Insurance",
           "phone": "1-877-563-4467", "website": "https://www.mass.gov/orgs/division-of-insurance",
           "verified": True},
    # MA: state site blocks automated fetches (403) -- web-search-sourced only.
    "MI": {"agency": "Michigan Department of Insurance and Financial Services",
           "phone": "1-877-999-6442", "website": "https://www.michigan.gov/difs",
           "verified": True},
    "MN": {"agency": "Minnesota Department of Commerce, Consumer Services Center",
           "phone": "1-800-657-3602", "website": "https://mn.gov/commerce/consumer/file-a-complaint/",
           "verified": True},
    "MS": {"agency": "Mississippi Insurance Department",
           "phone": "1-800-562-2957", "website": "https://www.mid.ms.gov",
           "verified": True},
    "MO": {"agency": "Missouri Department of Commerce and Insurance",
           "phone": "1-800-726-7390", "website": "https://insurance.mo.gov",
           "verified": True},
    "MT": {"agency": "Montana Commissioner of Securities and Insurance",
           "phone": "1-800-332-6148", "website": "https://csimt.gov",
           "verified": True},
    "NE": {"agency": "Nebraska Department of Insurance",
           "phone": "1-877-564-7323", "website": "https://doi.nebraska.gov",
           "verified": True},
    "NV": {"agency": "Nevada Division of Insurance",
           "phone": "1-888-872-3234", "website": "https://doi.nv.gov",
           "verified": True},
    "NH": {"agency": "New Hampshire Insurance Department",
           "phone": "1-800-852-3416", "website": "https://www.insurance.nh.gov",
           "verified": True},
    "NJ": {"agency": "New Jersey Department of Banking and Insurance",
           "phone": "1-800-446-7467", "website": "https://www.nj.gov/dobi/",
           "verified": True},
    "NM": {"agency": "New Mexico Office of Superintendent of Insurance",
           "phone": "1-855-427-5674", "website": "https://www.osi.state.nm.us",
           "verified": True},
    "NC": {"agency": "North Carolina Department of Insurance",
           "phone": "1-855-408-1212", "website": "https://www.ncdoi.gov",
           "verified": True},
    "ND": {"agency": "North Dakota Insurance Department",
           "phone": "1-800-247-0560", "website": "https://www.insurance.nd.gov",
           "verified": True},
    "OH": {"agency": "Ohio Department of Insurance",
           "phone": "1-800-686-1526", "website": "https://insurance.ohio.gov",
           "verified": True},
    "OK": {"agency": "Oklahoma Insurance Department",
           "phone": "1-800-522-0071", "website": "https://www.oid.ok.gov",
           "verified": True},
    "OR": {"agency": "Oregon Division of Financial Regulation",
           "phone": "1-888-877-4894", "website": "https://dfr.oregon.gov",
           "verified": True},
    "PA": {"agency": "Pennsylvania Insurance Department",
           "phone": "1-877-881-6388", "website": "https://www.insurance.pa.gov",
           "verified": True},
    "RI": {"agency": "Rhode Island Division of Insurance (Dept. of Business Regulation)",
           "phone": "401-462-9520", "website": "https://dbr.ri.gov/insurance-overview",
           "verified": True},
    "SC": {"agency": "South Carolina Department of Insurance",
           "phone": "1-800-768-3467", "website": "https://doi.sc.gov",
           "verified": True},
    "SD": {"agency": "South Dakota Division of Insurance",
           "phone": "605-773-3563", "website": "https://dlr.sd.gov/insurance/",
           "verified": True},
    "TN": {"agency": "Tennessee Department of Commerce and Insurance",
           "phone": "1-800-342-4029", "website": "https://www.tn.gov/commerce/insurance.html",
           "verified": True},
    "TX": {"agency": "Texas Department of Insurance",
           "phone": "1-800-252-3439", "website": "https://www.tdi.texas.gov",
           "verified": True},
    "UT": {"agency": "Utah Insurance Department",
           "phone": "1-800-439-3805", "website": "https://insurance.utah.gov",
           "verified": True},
    "VT": {"agency": "Vermont Department of Financial Regulation",
           "phone": "1-800-964-1784", "website": "https://dfr.vermont.gov",
           "verified": True},
    "VA": {"agency": "Virginia State Corporation Commission, Bureau of Insurance",
           "phone": "1-800-552-7945", "website": "https://www.scc.virginia.gov/pages/Insurance",
           "verified": True},
    # VA: the Bureau doesn't accept complaints by phone -- this number is for
    # questions/help; actual complaints go through their online portal or mail.
    "WA": {"agency": "Washington Office of the Insurance Commissioner",
           "phone": "1-800-562-6900", "website": "https://www.insurance.wa.gov",
           "verified": True},
    "WV": {"agency": "West Virginia Offices of the Insurance Commissioner",
           "phone": "1-888-879-9842", "website": "https://www.wvinsurance.gov",
           "verified": True},
    "WI": {"agency": "Wisconsin Office of the Commissioner of Insurance",
           "phone": "1-800-236-8517", "website": "https://oci.wi.gov",
           "verified": True},
    "WY": {"agency": "Wyoming Department of Insurance",
           "phone": "1-800-438-5768", "website": "https://doi.wyo.gov",
           "verified": True},
    "PR": {"agency": "Puerto Rico Oficina del Comisionado de Seguros",
           "phone": "1-888-722-8686", "website": "https://www.ocs.pr.gov",
           "verified": True},
    "AS": {"agency": "American Samoa Office of the Insurance Commissioner",
           "phone": "684-699-4626", "website": "https://www.americansamoa.gov/insurance",
           "verified": True},
    # AS: a small local office within the Office of the Governor, not a
    # standalone department -- this is a direct office line, not a
    # toll-free consumer hotline.
    "GU": {"agency": "Guam Department of Revenue and Taxation, Insurance Regulatory Division",
           "phone": "671-635-1844", "website": "https://www.guamtax.com/about/regulatory.html",
           "verified": True},
    # GU: a secondary source named a specific commissioner with a different
    # number (635-1816); the live official page (fetched directly) gave a
    # different one, used here. Named no individual on purpose -- titles
    # and staff change, and aren't load-bearing for this feature.
    "MP": {"agency": "CNMI Department of Commerce, Office of the Insurance Commissioner",
           "phone": "670-664-8020", "website": "https://commerce.gov.mp/divisions/office-secretary/insurance",
           "verified": True},
    # MP: a secondary source gave a different number (664-8018) than the
    # live official page fetched directly (664-8020) -- the live page won.
    "VI": {"agency": "USVI Division of Banking, Insurance and Financial Regulation",
           "phone": "340-774-2991", "website": "https://ltg.gov.vi/departments/banking-insurance-and-financial-regulation/",
           "verified": True},
    # VI: two regional offices exist (St. Thomas/St. John above; St. Croix
    # is 340-773-6449) -- St. Thomas used as primary, same population-
    # center-anchoring pattern already used for STATE_ANCHORS below.
}


def contact_info(code: Optional[str]) -> Optional[dict]:
    """Regulator contact for a state: the verified specific one for CA/NY,
    or a pointer to the NAIC's own directory for everywhere else. Carries the
    same FERP-outage warning the deadline calculator uses, since it's exactly
    as relevant here: if the federal process is down, that's what "find
    help" needs to say."""
    st = get_state(code)
    if not st:
        return None
    if st.code in STATE_CONTACTS:
        c = STATE_CONTACTS[st.code]
        return {"state": st.name, "verified": True, "warning": st.warning, **c}
    return {
        "state": st.name, "verified": False, "warning": st.warning,
        "agency": f"{st.name}'s state insurance regulator",
        "phone": None, "website": NAIC_DIRECTORY,
        "note": f"Not individually verified yet -- this is NAIC's own official "
                f"directory. Select {st.name} there to find the exact agency, "
                f"phone number, and complaint form.",
    }


# For "detect my state": major population centers per state, not one
# geometric centroid per state. This matters more than it sounds like it
# should -- a single centroid was tested against 10 major cities and got
# HALF of them wrong, including New York City itself, because a state's
# geometric middle is often nowhere near where people actually live (a
# small, densely-packed Northeast state's centroid can sit closer to a
# neighboring state's big city than that neighbor's own centroid does; a
# large state's population usually clusters near one edge, not the middle).
# Anchoring to real cities instead of administrative geometry fixed all 10.
#
# Matching happens entirely in the browser against this table -- coordinates
# from geolocation never leave the device, same privacy bar as on-device
# OCR. Still an approximation, not survey-grade or parcel-accurate: the
# dropdown is always editable and never overridden by a guess.
STATE_ANCHORS = {
    "AL": [(32.37, -86.30), (33.52, -86.80), (30.69, -88.04)],
    "AK": [(61.22, -149.90), (64.84, -147.72)],
    "AZ": [(33.45, -112.07), (32.22, -110.97), (35.20, -111.65)],
    "AR": [(34.75, -92.29), (36.06, -94.16)],
    "CA": [(34.05, -118.24), (37.77, -122.42), (32.72, -117.16), (38.58, -121.49)],
    "CO": [(39.74, -104.99), (38.83, -104.82)],
    "CT": [(41.31, -72.93), (41.77, -72.68)],
    "DE": [(39.74, -75.55), (38.91, -75.36)],
    "DC": [(38.90, -77.04)],
    "FL": [(25.76, -80.19), (30.33, -81.66), (28.54, -81.38), (27.95, -82.46)],
    "GA": [(33.75, -84.39), (32.08, -81.10)],
    "HI": [(21.31, -157.86)],
    "ID": [(43.62, -116.20), (47.68, -116.78)],
    "IL": [(41.88, -87.63), (39.80, -89.64)],
    "IN": [(39.77, -86.16), (41.08, -85.14)],
    "IA": [(41.60, -93.61), (41.53, -90.58)],
    "KS": [(39.11, -94.63), (37.69, -97.34)],
    "KY": [(38.25, -85.76), (38.04, -84.50)],
    "LA": [(29.95, -90.07), (30.45, -91.19)],
    "ME": [(43.66, -70.26), (44.31, -69.78)],
    "MD": [(39.29, -76.61), (38.98, -76.49)],
    "MA": [(42.36, -71.06), (42.10, -72.59)],
    "MI": [(42.33, -83.05), (42.96, -85.67), (44.76, -85.62)],
    "MN": [(44.98, -93.27), (46.79, -92.10)],
    "MS": [(32.30, -90.18), (30.42, -89.09)],
    "MO": [(38.63, -90.20), (39.10, -94.58)],
    "MT": [(45.78, -108.50), (46.59, -112.02)],
    "NE": [(41.26, -95.94), (40.81, -96.68)],
    "NV": [(36.17, -115.14), (39.53, -119.81)],
    "NH": [(42.99, -71.46), (43.21, -71.54)],
    "NJ": [(40.73, -74.17), (39.36, -74.42), (40.22, -74.76)],
    "NM": [(35.08, -106.65), (32.30, -106.77)],
    "NY": [(40.71, -74.01), (42.89, -78.88), (43.16, -77.61), (42.65, -73.75)],
    "NC": [(35.23, -80.84), (35.78, -78.64)],
    "ND": [(46.88, -96.79), (46.81, -100.78)],
    "OH": [(39.96, -83.00), (41.50, -81.69), (39.10, -84.51)],
    "OK": [(35.47, -97.52), (36.15, -95.99)],
    "OR": [(45.52, -122.68), (44.06, -123.10)],
    "PA": [(39.95, -75.17), (40.44, -79.99), (40.27, -76.88)],
    "RI": [(41.82, -71.41)],
    "SC": [(32.78, -79.93), (34.00, -81.03)],
    "SD": [(43.54, -96.73), (44.08, -103.23)],
    "TN": [(36.16, -86.78), (35.15, -90.05), (35.05, -85.31)],
    "TX": [(29.76, -95.37), (32.78, -96.80), (30.27, -97.74), (29.42, -98.49)],
    "UT": [(40.76, -111.89), (37.10, -113.58)],
    "VT": [(44.48, -73.21)],
    "VA": [(38.90, -77.04), (36.85, -76.29), (37.54, -77.44)],
    "WA": [(47.61, -122.33), (47.66, -117.43)],
    "WV": [(38.35, -81.63), (39.28, -80.35)],
    "WI": [(43.04, -87.91), (44.52, -88.02)],
    "WY": [(41.14, -104.82), (44.28, -105.50)],
    "PR": [(18.47, -66.11), (18.20, -66.62)],
    "GU": [(13.44, 144.79)],
    "AS": [(-14.28, -170.70)],
    "MP": [(15.19, 145.75)],
    "VI": [(18.34, -64.93)],
}


def coverage_summary():
    state_run = sum(1 for s in STATES.values() if s.process == "state")
    federal = sum(1 for s in STATES.values() if s.process == "federal")
    return {
        "jurisdictions": len(STATES),
        "state_run_process": state_run,
        "federal_process": federal,
        "verified_deadlines": sum(1 for s in STATES.values() if s.verified),
        "outcome_data_states": ["CA", "NY"],
        "source": "https://www.cms.gov/cciio/resources/files/external_appeals",
        "source_updated": "CMS table updated July 9, 2024; page last modified "
                          "July 7, 2026",
    }


# ---------------------------------------------------------------------------
# Feature 4a: the state choropleth map. FIPS state codes are the standard
# US Census Bureau numeric identifiers -- static/maps/states-10m.json (the
# us-atlas TopoJSON, public domain) keys every state polygon by this same
# code, so this table is the join key between real boundary data and our
# own STATES table. Not something to guess at case by case: this is a
# fixed federal reference table (ANSI INCITS 38), reproduced here in full,
# 56 entries matching STATES exactly (50 states + DC + 5 territories).
# ---------------------------------------------------------------------------
FIPS_TO_STATE = {
    "01": "AL", "02": "AK", "04": "AZ", "05": "AR", "06": "CA", "08": "CO",
    "09": "CT", "10": "DE", "11": "DC", "12": "FL", "13": "GA", "15": "HI",
    "16": "ID", "17": "IL", "18": "IN", "19": "IA", "20": "KS", "21": "KY",
    "22": "LA", "23": "ME", "24": "MD", "25": "MA", "26": "MI", "27": "MN",
    "28": "MS", "29": "MO", "30": "MT", "31": "NE", "32": "NV", "33": "NH",
    "34": "NJ", "35": "NM", "36": "NY", "37": "NC", "38": "ND", "39": "OH",
    "40": "OK", "41": "OR", "42": "PA", "44": "RI", "45": "SC", "46": "SD",
    "47": "TN", "48": "TX", "49": "UT", "50": "VT", "51": "VA", "53": "WA",
    "54": "WV", "55": "WI", "56": "WY",
    "60": "AS", "66": "GU", "69": "MP", "72": "PR", "78": "VI",
}


def states_for_map():
    """Everything the state map (4a) and find-help map (4b) need per
    jurisdiction, all sourced from the same STATES/contact_info() the rest
    of the app already uses -- so the map can never disagree with what
    Check a Denial or Know Your Rights says. anchor is the largest-
    population coordinate from STATE_ANCHORS (already used for browser-
    side "detect my state" matching), used as the map pin location -- not
    a fabricated street address, since only CA/NY have one of those on
    file anywhere in this project."""
    out = []
    for code, st in STATES.items():
        anchor = STATE_ANCHORS.get(code)
        out.append({
            **st.to_dict(),
            "fips": next((f for f, c in FIPS_TO_STATE.items() if c == code), None),
            "anchor": {"lat": anchor[0][0], "lon": anchor[0][1]} if anchor else None,
            "contact": contact_info(code),
        })
    return out


if __name__ == "__main__":
    import json

    s = coverage_summary()
    print(json.dumps(s, indent=2))
    print()
    print("Jurisdictions using the federal process (and therefore affected by the "
          "July 2026 FERP outage):")
    for c, st in sorted(STATES.items()):
        if st.process == "federal":
            print(f"  {c}  {st.name}")
    print()
    for c in ("CA", "NY", "TX", "OH"):
        st = STATES[c]
        print(f"{st.name}: {st.deadline_months} months, verified={st.verified}, "
              f"process={st.process}, warning={'yes' if st.warning else 'no'}")
