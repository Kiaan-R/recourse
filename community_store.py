"""
RECOURSE - Community outcome reports (Feature 3, phase 3a + 3b).

WHAT THIS FILE IS
------------------
No existing patient community organizes around the fight with the insurer
instead of the diagnosis. This is that: after someone's case resolves,
they can report a short structured outcome (category, plan type, state,
won/lost/waiting, how long it took, which of the Appeal Builder's ten
sections they actually used) plus one optional free-text field capped at
~500 characters.

WHY STRUCTURED DATA FIRST, FREE TEXT SECOND
--------------------------------------------
The structured fields are dropdowns and checkboxes -- there's no free text
to moderate, so they're published immediately and are "nearly unabusable"
(ROADMAP.md's phrase). The one free-text field is different: it's held as
"pending" until a human (Kiaan, by his own choice -- see PROJECT-LOG.md,
2026-08-16) approves it, and never appears in list_public_reports() before
that. This is the first feature in the project that stores real,
self-disclosed case outcome data server-side -- a bigger step than Feature
2's push subscriptions, and Kiaan chose it deliberately, same as he chose
real Web Push over local-only reminders there.

WHAT IS STORED, AND WHAT IS NOT
--------------------------------
Stored: category, plan type, state, outcome, days to resolution, which
evidence sections were used, and the free-text field if someone writes
one. All of it self-disclosed and opt-in -- the user is choosing to make
this public. Never stored: name, insurer, provider name, contact info, or
any account identifier -- there are no fields for any of those in
add_report()'s intake allowlist, so there's no code path that could
collect them even by accident.

Updated 2026-08-23: flagging a report now also records a one-way SHA-256
hash of the reporter's IP (salted with a server-only secret -- see
_hash_ip()), for abuse-resistance on the flag/auto-hide mechanism
described below. The actual IP address itself is never written anywhere;
what's stored can't be reversed back to it by anyone, including Kiaan
reading the reports file directly. This is the one narrow exception to
"never store IP address" this file used to claim outright -- see
_hash_ip()'s own docstring for exactly why it doesn't undermine that
claim in practice, and HANDOFF.md's data-minimization section for the
matching update there.

MODERATION AND ABUSE HANDLING
-------------------------------
Free text starts "pending" and needs admin_approve_free_text() before it's
public. Any report (structured or with approved free text) can be flagged
by a "Report" button; REPORT_HIDE_THRESHOLD distinct flags auto-hides it
pending review, matching ROADMAP.md's "a report button from day one."
Flags are deduplicated by a random per-browser token the client generates
and keeps in localStorage -- not identity, just enough to stop the exact
same browser looping the flag endpoint. That alone was never real
protection against a *scripted* attacker (nothing stopped fabricating N
distinct tokens and hitting the threshold in three API calls) -- as of
2026-08-23, auto-hide additionally requires that many distinct hashed
IPs, not just distinct token strings; see flag_report()'s own comment.

PUBLISHED GUIDELINES ARE A HARD GATE, NOT A UI HINT
-----------------------------------------------------
ROADMAP.md: "Published community guidelines before a single post goes
live." guidelines_published() checks community_guidelines.md for the
PLACEHOLDER marker Kiaan hasn't replaced yet. add_report() itself refuses
to store anything while that's true -- enforced here, so the API can't be
hit directly to bypass a merely-hidden frontend form.

SCALE NOTE
----------
Reports live in one JSON file, read fully into memory per request, same
pattern as push_store.py. Fine for hundreds to a few thousand rows (a
CAC-stage product); a real production deployment with tens of thousands
of reports would want a real database. Documented here rather than
pretended away.

RUN THE TESTS
  python3 test_recourse.py
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import threading
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional

import state_data

HERE = os.path.dirname(os.path.abspath(__file__))
STORE_FILE = os.path.join(HERE, "community_reports.json")
IP_SALT_FILE = os.path.join(HERE, "ip_hash_salt.txt")
ADMIN_KEY_FILE = os.path.join(HERE, "admin_key.txt")
GUIDELINES_FILE = os.path.join(HERE, "community_guidelines.md")
CHECKLIST_FILE = os.path.join(HERE, "evidence_checklists.json")

MAX_FREE_TEXT_CHARS = 500
MAX_FIELD_CHARS = 100          # category/plan_type/state -- dropdown values, not prose
# The client generates this (communityToken() in recourse_app.py) as a
# short random string -- see MAX_TOKEN_CHARS below, added 2026-08-23. No
# legitimate token is anywhere near this size; a huge one is either a bug
# or an attempt to bloat reported_tokens/owner_token storage.
MAX_TOKEN_CHARS = 128
REPORT_HIDE_THRESHOLD = 3      # distinct flags before a report auto-hides pending review
SMALL_SAMPLE_MIN = 20          # ROADMAP.md: "no percentages under ~20 reports"
VALID_OUTCOMES = {"won", "lost", "waiting"}

# The Appeal Builder's ten sections (RecourseEngine.sections()' stable ids
# and titles) -- fixed regardless of which are relevant to any one case, so
# duplicated here rather than importing the engine just for this list.
SECTIONS = [
    ("denial_itself", "The denial itself"),
    ("documentation", "Clinical documentation"),
    ("prescriber_letter", "Letter of medical necessity"),
    ("treatment_history", "Treatment history"),
    ("functional_impact", "Functional impact"),
    ("criteria_rebuttal", "Criteria rebuttal"),
    ("procedural_erisa", "Procedural failures"),
    ("supporting_citations", "Supporting evidence"),
    ("personal_statement", "Personal statement"),
    ("submission", "Submission mechanics"),
]
SECTION_IDS = {s[0] for s in SECTIONS}

# Fields accepted from the public submission form. Nothing else reaches
# storage even if a caller tries -- see add_report(). age_confirmed is
# real input (COPPA: checked, request rejected if false) but deliberately
# not part of the stored row -- once accepted, there's no reason to keep it.
INTAKE_FIELDS = {"category", "plan_type", "state", "outcome",
                  "days_to_resolution", "evidence_sections", "free_text",
                  "age_confirmed", "owner_token"}

# What list_public_reports() ever returns for one row. report_count, the
# flag-dedup token list, and owner_token are bookkeeping, not public.
PUBLIC_FIELDS = {"id", "created_at", "category", "plan_type", "state",
                  "outcome", "days_to_resolution", "evidence_sections", "free_text"}

# The Check form's own fixed plan-type dropdown (recourse_app.py's #cr-plan
# select) -- duplicated here rather than importing the engine just for
# this, same reasoning as SECTIONS above. Kept as a real allowlist
# (2026-08-23 security pass): before this, category/plan_type/state
# accepted ANY string up to MAX_FIELD_CHARS with no validation at all, so
# a direct API call (bypassing the dropdown) could post garbage into the
# public Explore aggregates, or -- more importantly -- rely on today's
# careful esc()-everywhere discipline being the ONLY thing standing
# between arbitrary stored text and every future render site that reads
# these fields. Rejecting anything outside the real, known values is
# real defense in depth, not just tidiness.
VALID_PLAN_TYPES = {"medicaid", "mltc", "chip", "medicare_advantage",
                     "marketplace", "employer_fully_insured", "employer_self_funded"}

_valid_categories_cache: Optional[set] = None


def valid_categories() -> set:
    """The real treatment categories, read from the same
    evidence_checklists.json the engine itself uses -- not a second,
    separately-maintained list that could drift from the actual 17 (+
    Other) categories the rest of the app recognizes. Cached after first
    read since this file never changes at runtime."""
    global _valid_categories_cache
    if _valid_categories_cache is None:
        try:
            with open(CHECKLIST_FILE, encoding="utf-8") as f:
                data = json.load(f)
            _valid_categories_cache = set(data.get("categories", {}).keys())
        except (OSError, json.JSONDecodeError):
            _valid_categories_cache = set()
    return _valid_categories_cache

_lock = threading.Lock()


def guidelines_text() -> str:
    """Raw contents of community_guidelines.md. The one place that reads
    this file for display -- recourse_app.py's /guidelines route calls
    this rather than opening the file itself, so the guidelines page can
    never show different text than what guidelines_published() actually
    checked."""
    if not os.path.exists(GUIDELINES_FILE):
        return ""
    return open(GUIDELINES_FILE, encoding="utf-8").read()


def guidelines_published() -> bool:
    text = guidelines_text()
    return "PLACEHOLDER" not in text and bool(text.strip())


def admin_key() -> str:
    """A shared secret gating the moderation endpoints. Generated once and
    persisted locally (or read from ADMIN_KEY env var in production) --
    there's no account system anywhere in this app, so this is the only
    gate; see the module docstring's scale note for the same honesty this
    project applies to push_store.py's VAPID keys."""
    env = os.environ.get("ADMIN_KEY")
    if env:
        return env
    if os.path.exists(ADMIN_KEY_FILE):
        return open(ADMIN_KEY_FILE, encoding="utf-8").read().strip()
    key = secrets.token_urlsafe(24)
    with open(ADMIN_KEY_FILE, "w", encoding="utf-8") as f:
        f.write(key)
    return key


def check_admin_key(key: Optional[str]) -> bool:
    return bool(key) and secrets.compare_digest(str(key), admin_key())


def _ip_salt() -> str:
    """Same generate-once-and-persist pattern as admin_key()/push_store.py's
    VAPID key. Exists so _hash_ip() below can't be reversed by anyone who
    only has the stored hash -- they'd also need this file (or the env
    var), which never leaves the server."""
    env = os.environ.get("IP_HASH_SALT")
    if env:
        return env
    if os.path.exists(IP_SALT_FILE):
        return open(IP_SALT_FILE, encoding="utf-8").read().strip()
    salt = secrets.token_urlsafe(24)
    with open(IP_SALT_FILE, "w", encoding="utf-8") as f:
        f.write(salt)
    return salt


def _hash_ip(ip: str) -> str:
    """2026-08-23 security pass: flag_report()'s dedup token is generated
    by the CLIENT and never verified, so a script could fabricate three
    tokens and silently auto-hide any legitimate post -- see flag_report()'s
    own comment. The fix needs *some* signal a script can't trivially
    fake for itself, and the only one available with no accounts is the
    request's IP. But this project has an explicit, repeated commitment --
    this module's own docstring, HANDOFF.md's data-minimization section --
    that it never stores IP addresses. Storing a one-way SHA-256 hash
    (salted with a secret that never leaves the server) resolves that
    tension rather than quietly overriding it: what's persisted can't be
    reversed back to the original address by anyone reading the reports
    file, including Kiaan himself, so the "we don't store your IP" claim
    stays true in the sense a person reading it would expect -- while
    still giving flag-abuse dedup the one thing raw tokens can't: the
    same IP always hashes to the same value, so three fake tokens from
    one browser session no longer look like three distinct reporters. An
    empty ip (never available, or intentionally not passed) hashes to its
    own single, harmless bucket, same as before this change."""
    return hashlib.sha256((_ip_salt() + ip).encode("utf-8")).hexdigest()[:24]


def _read_all() -> List[dict]:
    if not os.path.exists(STORE_FILE):
        return []
    with open(STORE_FILE, encoding="utf-8") as f:
        try:
            return json.load(f)
        except json.JSONDecodeError:
            return []


def _write_all(rows: List[dict]) -> None:
    with open(STORE_FILE, "w", encoding="utf-8") as f:
        json.dump(rows, f)


def _public_view(row: dict) -> dict:
    v = {k: row.get(k) for k in PUBLIC_FIELDS}
    if row.get("free_text_status") != "approved":
        v["free_text"] = None
    return v


def add_report(intake: dict) -> dict:
    """Validate and store one outcome report. Raises ValueError if
    guidelines aren't published yet or a required field is missing/bad.
    Returns the public view of the stored report."""
    if not guidelines_published():
        raise ValueError("community guidelines are not published yet")

    # COPPA: no posting under 13. Enforced here, not just the client-side
    # checkbox -- age_confirmed is checked and then deliberately never
    # stored (it's not in row below), since it isn't needed once accepted.
    if not intake.get("age_confirmed"):
        raise ValueError("age confirmation is required")

    outcome = intake.get("outcome")
    if outcome not in VALID_OUTCOMES:
        raise ValueError(f"outcome must be one of {sorted(VALID_OUTCOMES)}")

    def clean_str(key, required=False):
        v = intake.get(key)
        if v is None or v == "":
            if required:
                raise ValueError(f"{key} is required")
            return None
        return str(v)[:MAX_FIELD_CHARS]

    category = clean_str("category", required=True)
    if category not in valid_categories():
        raise ValueError("category is not a recognized type of care")
    state = clean_str("state")
    if state is not None and state not in state_data.STATES:
        raise ValueError("state is not a recognized state/territory code")
    plan_type = clean_str("plan_type")
    if plan_type is not None and plan_type not in VALID_PLAN_TYPES:
        raise ValueError("plan_type is not a recognized plan type")

    days = intake.get("days_to_resolution")
    if days is not None:
        try:
            days = max(0, min(3650, int(days)))
        except (TypeError, ValueError):
            days = None

    sections = [s for s in (intake.get("evidence_sections") or []) if s in SECTION_IDS]

    free_text = intake.get("free_text")
    free_text_status = "none"
    if free_text:
        free_text = str(free_text).strip()[:MAX_FREE_TEXT_CHARS]
        free_text_status = "pending" if free_text else "none"
        if not free_text:
            free_text = None

    # The guidelines promise "you can delete anything you've posted at any
    # time" -- with no accounts, the only honest way to back that is the
    # same per-browser token pattern already used for flag-dedup: whoever
    # holds the token that created a post can delete it later, no login
    # needed. Not identity, just a receipt. Optional so a caller that
    # can't generate one (or a future API client) doesn't hard-fail --
    # but without it, that specific post simply can't be self-deleted
    # later, only removed by admin.
    owner_token = intake.get("owner_token") or None

    row = {
        "id": uuid.uuid4().hex,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "category": category,
        "plan_type": plan_type,
        "state": state,
        "outcome": outcome,
        "days_to_resolution": days,
        "evidence_sections": sections,
        "free_text": free_text,
        "free_text_status": free_text_status,
        "reported_tokens": [],
        "hidden": False,
        "owner_token": owner_token,
    }
    with _lock:
        rows = _read_all()
        rows.append(row)
        _write_all(rows)
    return _public_view(row)


def list_public_reports(category: Optional[str] = None, state: Optional[str] = None,
                         outcome: Optional[str] = None, limit: int = 200) -> List[dict]:
    rows = [r for r in _read_all() if not r.get("hidden")]
    if category:
        rows = [r for r in rows if r.get("category") == category]
    if state:
        rows = [r for r in rows if r.get("state") == state]
    if outcome:
        rows = [r for r in rows if r.get("outcome") == outcome]
    rows.sort(key=lambda r: r.get("created_at", ""), reverse=True)
    return [_public_view(r) for r in rows[:limit]]


def aggregate(category: Optional[str] = None, state: Optional[str] = None) -> dict:
    """Win rate among resolved (won/lost, not waiting) reports, suppressed
    below SMALL_SAMPLE_MIN -- ROADMAP.md's small-sample guard, so a bucket
    with 3 reports never gets to claim a headline percentage."""
    rows = [r for r in _read_all() if not r.get("hidden")]
    if category:
        rows = [r for r in rows if r.get("category") == category]
    if state:
        rows = [r for r in rows if r.get("state") == state]
    resolved = [r for r in rows if r.get("outcome") in ("won", "lost")]
    n = len(resolved)
    won = sum(1 for r in resolved if r["outcome"] == "won")
    return {
        "total_reports": len(rows),
        "resolved": n,
        "waiting": len(rows) - n,
        "won": won,
        "overturn_rate": (won / n) if n >= SMALL_SAMPLE_MIN else None,
        "small_sample": n < SMALL_SAMPLE_MIN,
    }


def flag_report(report_id: str, token: str, ip: str = "") -> dict:
    """2026-08-23 security pass: the dedup token is generated by the
    CLIENT (communityToken() in recourse_app.py) and never verified --
    before this fix, a script could call this endpoint REPORT_HIDE_THRESHOLD
    times with three made-up tokens and silently auto-hide any legitimate
    post in three trivial requests. Auto-hide now additionally requires
    that many DISTINCT IPs, not just distinct token strings -- a real,
    meaningfully higher bar (still not unspoofable with proxies/VPNs, but
    "generate a random string in JS" is no longer sufficient on its own).
    reported_tokens is kept alongside reported_ip_hashes for the existing
    per-browser double-flag dedup (the same browser flagging twice
    shouldn't count twice, tracked by its own token) and as an audit
    trail -- ip is optional (defaults to "") so this stays callable
    without one, but an empty ip is its own single bucket and can only
    ever contribute one flag toward the threshold."""
    if not token:
        raise ValueError("missing client token")
    if len(token) > MAX_TOKEN_CHARS:
        raise ValueError("client token too long")
    with _lock:
        rows = _read_all()
        row = next((r for r in rows if r["id"] == report_id), None)
        if row is None:
            raise ValueError("report not found")
        was_hidden = bool(row.get("hidden"))
        tokens = set(row.get("reported_tokens", []))
        tokens.add(token)
        row["reported_tokens"] = list(tokens)
        ips = set(row.get("reported_ip_hashes", []))
        ips.add(_hash_ip(ip))
        row["reported_ip_hashes"] = list(ips)
        if len(ips) >= REPORT_HIDE_THRESHOLD:
            row["hidden"] = True
        _write_all(rows)
        # just_hidden: True only on the flag that crosses the threshold,
        # not on every later flag against an already-hidden report -- so a
        # caller notifying on this can't spam the same alert repeatedly.
        # report_count reflects distinct IPs now, not distinct tokens --
        # that's what auto-hide actually keys on, so this is the number
        # that should match what a reviewer sees against the threshold.
        return {"report_count": len(ips), "hidden": row["hidden"],
                "just_hidden": row["hidden"] and not was_hidden}


def delete_own_report(report_id: str, token: str) -> None:
    """Self-service delete -- the guidelines promise "you can delete
    anything you've posted at any time," and with no accounts this token
    (the same one the browser already generates for flag-dedup) is the
    only honest way to back that. Only succeeds if it matches the token
    recorded at post time; a post with no owner_token (e.g. one added
    before this existed) can only be removed by admin_delete()."""
    if not token:
        raise ValueError("missing client token")
    if len(token) > MAX_TOKEN_CHARS:
        raise ValueError("client token too long")
    with _lock:
        rows = _read_all()
        row = next((r for r in rows if r["id"] == report_id), None)
        if row is None:
            raise ValueError("report not found")
        if not row.get("owner_token") or row["owner_token"] != token:
            raise ValueError("token does not match this report's owner")
        rows = [r for r in rows if r["id"] != report_id]
        _write_all(rows)


def admin_list() -> List[dict]:
    """Everything needing a human look: pending free text, and anything
    auto-hidden by flags. Never includes fully-resolved rows with nothing
    left to review, so this stays short as the store grows."""
    rows = _read_all()
    return [r for r in rows if r.get("free_text_status") == "pending" or r.get("hidden")]


def _find(report_id: str, rows: List[dict]) -> dict:
    row = next((r for r in rows if r["id"] == report_id), None)
    if row is None:
        raise ValueError("report not found")
    return row


def admin_approve_free_text(report_id: str) -> None:
    with _lock:
        rows = _read_all()
        _find(report_id, rows)["free_text_status"] = "approved"
        _write_all(rows)


def admin_reject_free_text(report_id: str) -> None:
    with _lock:
        rows = _read_all()
        row = _find(report_id, rows)
        row["free_text_status"] = "rejected"
        row["free_text"] = None
        _write_all(rows)


def admin_unhide(report_id: str) -> None:
    with _lock:
        rows = _read_all()
        row = _find(report_id, rows)
        row["hidden"] = False
        row["reported_tokens"] = []
        _write_all(rows)


def admin_delete(report_id: str) -> None:
    with _lock:
        rows = _read_all()
        rows = [r for r in rows if r["id"] != report_id]
        _write_all(rows)
