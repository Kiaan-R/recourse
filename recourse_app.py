"""
RECOURSE - The web app.

WHAT THIS IS, IN PLAIN LANGUAGE
-------------------------------
Everything up to now has been engine: data, model, retrieval, letter drafting.
This file is the part a person actually touches.

It's a single small web server that does two things:
  1. Serves the web page (the whole interface is one HTML page, built into
     this file so there's only one thing to deploy).
  2. Answers questions from that page over a small JSON API.

WHY ONE FILE
Deployment is where student projects die. One file with no build step, no
node_modules, no framework, means "python3 recourse_app.py" starts the whole
product on any machine. Fewer moving parts, fewer things to break on stage.

THE FLOW THE USER SEES
  One page. Paste or upload a denial letter (optional, beta -- read in memory
  and never stored), answer the same handful of questions Recourse has always
  needed, submit once.
  Result  Are you eligible -> how long do you have -> what are your odds ->
          what evidence wins -> real cases like yours -> a draft letter

  Eligibility and the deadline come FIRST, before the odds. That ordering is
  deliberate and comes from the research: most people who think they have an
  appealable denial do not, and the ones who do usually lose because a
  deadline passed while they were making phone calls.

RUN
  pip install fastapi uvicorn
  python3 recourse_app.py
  open http://localhost:8000
"""

from __future__ import annotations

import io
import json
import os
import re
import threading
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional

import pypdf
from fastapi import Depends, FastAPI, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import community_store
import push_store
import rate_limit
import recourse_resources
import state_data
from recourse_triage import Case
from recourse_engine import RecourseEngine

HERE = os.path.dirname(os.path.abspath(__file__))

# 2026-08-23 security pass: the interactive API docs enumerate every route
# -- including the admin/moderation endpoints -- for anyone who visits the
# URL. Not itself a bypass of admin_key(), but there's no reason to hand
# an attacker a map of the admin surface for free. Off by default; opt in
# locally with RECOURSE_API_DOCS=1 for development.
_DOCS_URL = "/api/docs" if os.environ.get("RECOURSE_API_DOCS") == "1" else None
app = FastAPI(title="Recourse", docs_url=_DOCS_URL, redoc_url=None, openapi_url=_DOCS_URL and "/api/openapi.json")
app.mount("/static", StaticFiles(directory=os.path.join(HERE, "static")), name="static")

# A request wildly larger than any real payload this app expects (the
# biggest legitimate one is a 5 MB PDF upload plus its multipart
# envelope) is rejected before the body is ever read, not after --
# otherwise Content-Length is just a suggestion nothing enforces, and an
# oversized POST to any JSON endpoint gets fully read into memory before
# any field-level length check in community_store.py/push_store.py ever
# runs. This checks the declared Content-Length header specifically: a
# client that lies about it or streams via chunked transfer-encoding
# without one isn't caught here -- see the PDF upload's own chunked-read
# cap below for the one endpoint that needed a stronger guarantee than a
# header check can give.
MAX_REQUEST_BODY_BYTES = 8 * 1024 * 1024


@app.middleware("http")
async def _limit_request_size(request: Request, call_next):
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > MAX_REQUEST_BODY_BYTES:
                return JSONResponse({"error": "Request too large."}, status_code=413)
        except ValueError:
            pass
    return await call_next(request)

# Feature 2: deadline push reminders. A daemon thread polls push_store for
# reminders whose time has come and sends them -- see push_store.py for what
# is and isn't stored. 30s keeps testing responsive without hammering disk;
# override via PUSH_POLL_SECONDS if that ever matters in production.
_push_scheduler_started = False


@app.on_event("startup")
def _start_push_scheduler():
    global _push_scheduler_started
    if _push_scheduler_started:
        return
    _push_scheduler_started = True
    poll_seconds = int(os.environ.get("PUSH_POLL_SECONDS", "30"))
    threading.Thread(
        target=push_store.scheduler_loop, kwargs={"poll_seconds": poll_seconds}, daemon=True
    ).start()


_engine: Optional[RecourseEngine] = None


def engine() -> RecourseEngine:
    global _engine
    if _engine is None:
        _engine = RecourseEngine()
    return _engine


@app.on_event("startup")
def _warm_engine():
    """P2-1's worked-example card (render_worked_example()) now calls
    engine() on every "/" load, not just /api/meta -- so a cold engine
    made the very first homepage view slow, directly undermining the
    "useful within 15 seconds" goal it exists for. This used to only be
    handled by the __main__ block below, which runs for `python
    recourse_app.py` but NOT for render.yaml's actual start command
    (`uvicorn recourse_app:app`) -- a real gap that would only have shown
    up on the first real deploy. FastAPI's own startup event fires either
    way, so this is the one place that actually covers both."""
    engine()


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------


class ReasonItem(BaseModel):
    text: str
    category: Optional[str] = None


class AssessRequest(BaseModel):
    plan_type: Optional[str] = None
    state: Optional[str] = None
    denial_language: Optional[str] = None
    filed_internal_appeal: Optional[bool] = None
    final_denial_date: Optional[str] = None
    is_urgent: bool = False
    treatment_category: Optional[str] = None
    # P3-3: only meaningful when treatment_category == "Other" -- see
    # OTHER_SUBTYPES in recourse_engine.py.
    treatment_subtype: Optional[str] = None
    age_range: Optional[str] = None
    sex: Optional[str] = None
    description: str = ""
    # Appeal Builder: {section_id: [confirmed item indices]}, one of the ten
    # sections from RecourseEngine.sections(). Only documentation,
    # treatment_history and functional_impact contribute to the letter's
    # evidence list -- see RecourseEngine.EVIDENCE_SECTIONS. A missing or
    # empty section means nothing confirmed there yet.
    have: Optional[Dict[str, List[int]]] = None
    # Appeal Builder section 9: the patient's own words, included in the
    # letter verbatim if non-empty. Never rewritten -- see ROADMAP.md's AI
    # policy for this feature.
    personal_statement: str = ""
    # P2-8: the specific reasons the plan's denial letter gave, extracted
    # (or manually entered) and confirmed by the user -- never sent
    # without confirmation, and never generated by anything but the
    # user's own letter or their own typing. See extract_denial_reasons().
    reasons: Optional[List[ReasonItem]] = None
    # P3-5: only affects out["checklist"] (evidence guidance) -- see
    # RecourseEngine.assess()'s own docstring for why the letter and the
    # triage/odds sentences stay English regardless of this value.
    lang: Optional[str] = None


def _parse_date(s: Optional[str]):
    if not s:
        return None, None
    try:
        d = datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        return None, JSONResponse({"error": "final_denial_date must be YYYY-MM-DD"}, 400)
    # P2-4 hardening: a denial letter dated in the future is essentially
    # always a data-entry mistake (wrong year typed, a date picker
    # mis-tapped), not a real scenario -- and left unchecked it silently
    # produced a technically-valid but nonsensical result (an 8,000+ day
    # countdown at "normal" urgency) rather than telling the person
    # something's off, found by testing an absurd future date directly,
    # not by a failing metric. One day of grace for timezone skew between
    # the browser and server; a genuinely ancient date is left alone --
    # that already correctly resolves to "past due," which is the honest,
    # useful answer for someone who found an old letter.
    if d > date.today() + timedelta(days=1):
        return None, JSONResponse(
            {"error": "final_denial_date can't be in the future. Check the date on your letter."},
            status_code=400,
        )
    return d, None


@app.get("/api/meta")
def meta(lang: str = "en"):
    e = engine()
    return {
        "corpus": e.corpus_meta,
        "categories": e.categories(lang=lang),
        "other_subtypes": e.other_subtypes(lang=lang),
        "index_loaded": bool(e.index),
        "states": state_data.all_states_for_form(),
        "state_coverage": state_data.coverage_summary(),
    }


@app.get("/api/explore")
def explore():
    return engine().explore_data()


@app.get("/api/states")
def states_detail():
    """Everything Feature 4's two maps need per jurisdiction -- deadline
    info, FERP-outage status, a real FIPS code to join against the
    self-hosted TopoJSON boundaries, and a real-city anchor coordinate for
    a pin. Same state_data.STATES source of truth as the deadline
    calculator and Know Your Rights' table, so the maps can never disagree
    with either."""
    return {"states": state_data.states_for_map()}


@app.get("/api/find-help")
def find_help():
    return {
        "anchors": state_data.STATE_ANCHORS,
        "contacts": {code: state_data.contact_info(code) for code in state_data.STATES},
        "ship": state_data.SHIP_NATIONAL,
        "no_surprises": state_data.NO_SURPRISES_HELP_DESK,
        "help_211": state_data.FIND_211,
        "lawhelp": state_data.LAWHELP,
        "naic_directory": state_data.NAIC_DIRECTORY,
        # Help paying for care (recourse_resources.py). Every state's links
        # ship in this one response so choosing a state never needs another
        # request -- same reason the regulator contacts above do.
        "alternatives": recourse_resources.all_alternatives(),
    }


# ---------------------------------------------------------------------------
# Reading a denial letter (beta). Paste text or upload a PDF; we look for the
# same wording the routing logic already knows and suggest a match. Nothing
# here ever touches disk -- the bytes and extracted text live only in memory
# for the length of this one request, and are never logged.
# ---------------------------------------------------------------------------

MAX_LETTER_BYTES = 5 * 1024 * 1024   # 5 MB
MAX_LETTER_PAGES = 15
MAX_LETTER_CHARS = 20_000
MAX_DESCRIPTION_CHARS = 4_000
MAX_PERSONAL_STATEMENT_CHARS = 8_000
MAX_REASON_CHARS = 400  # matches extract_denial_reasons()'s own sentence-length ceiling
MAX_EXTRACTED_REASONS = 5

# Ordered so the more specific/appealable phrases are checked first; first
# match wins. Mirrors the categories recourse_triage.py already routes on.
DENIAL_PHRASE_CUES = [
    ("medical_necessity", ["not medically necessary", "does not meet clinical criteria",
                            "medical necessity"]),
    ("level_of_care", ["lower level of care", "observation status",
                        "could have been managed at a lower level"]),
    ("experimental", ["experimental", "investigational"]),
    ("not_covered_benefit", ["not a covered benefit", "excluded from coverage",
                              "benefit exclusion", "is not covered under"]),
    ("out_of_network", ["out-of-network", "out of network", "surprise bill"]),
    ("coding_error", ["coding error", "incorrect procedure code", "diagnosis code",
                       "billing code"]),
    ("admin_error", ["administrative error", "given incorrect information"]),
]


def detect_denial_language(text: str) -> Optional[str]:
    low = text.lower()
    for value, phrases in DENIAL_PHRASE_CUES:
        if any(p in low for p in phrases):
            return value
    return None


# P3-2 Path A: which of the 17 evidence_checklists.json categories a letter
# is about. Values are the exact category keys the checklist file and
# treatment_category use, so a match can be submitted straight to
# /api/assess with no re-mapping. Kept deliberately conservative -- a wrong
# guess here would mislead someone about their actual odds, which is worse
# than admitting we can't tell and asking. Ordered specific-before-generic
# so a letter mentioning e.g. "reconstructive surgery" matches that
# category and not the much broader "Surgery" cues below it; "Surgery"
# itself only matches on phrasing unlikely to appear inside another
# category's own denial letter.
DENIAL_CATEGORY_CUES = [
    ("Autism services", ["applied behavior analysis", "aba therapy", "aba services",
                          "autism spectrum"]),
    ("Cancer care", ["chemotherapy", "oncology", "radiation therapy", "cancer treatment"]),
    ("Chiropractic & alt.", ["chiropractic", "acupuncture", "osteopathic manipulative",
                              "spinal manipulation"]),
    ("Dental & orthodontic", ["orthodontic", "orthodontia", "dental implant", "oral surgery"]),
    ("Diagnostic imaging", ["mri scan", "ct scan", "pet scan", "diagnostic imaging",
                             "magnetic resonance imaging", "computed tomography"]),
    ("Durable medical equip.", ["durable medical equipment", "wheelchair", "cpap machine",
                                 "prosthetic device", "orthotic device", "hospital bed"]),
    ("Emergency & urgent care", ["emergency room", "emergency department", "urgent care visit"]),
    ("Home health & long-term", ["home health aide", "skilled nursing facility",
                                  "home health care", "custodial care"]),
    ("Inpatient hospital", ["inpatient admission", "inpatient hospital stay",
                             "hospital admission"]),
    ("Mental health", ["psychiatric", "psychotherapy", "behavioral health treatment",
                        "mental health treatment"]),
    ("Pain management", ["epidural steroid injection", "nerve block",
                          "pain management program", "radiofrequency ablation"]),
    ("Prescription drugs", ["prescription drug", "pharmacy benefit", "formulary",
                             "step therapy"]),
    ("Reconstructive/plastic", ["reconstructive surgery", "plastic surgery",
                                 "cosmetic procedure"]),
    ("Rehabilitation (outpt)", ["physical therapy", "occupational therapy",
                                 "speech therapy", "outpatient rehabilitation"]),
    ("Substance use treatment", ["substance use treatment", "substance abuse treatment",
                                  "detoxification", "residential treatment program"]),
    ("Surgery", ["surgical procedure", "operative report"]),
]


def detect_treatment_category(text: str) -> Optional[str]:
    low = text.lower()
    for value, phrases in DENIAL_CATEGORY_CUES:
        if any(p in low for p in phrases):
            return value
    return None


def extract_denial_reasons(text: str, max_reasons: int = MAX_EXTRACTED_REASONS) -> List[Dict[str, str]]:
    """P2-8: pull out the specific sentences in a denial letter that state
    a rationale, rather than the single best-match category
    detect_denial_language() returns. A real letter often gives 2-4
    distinct reasons -- "does not meet InterQual criteria for inpatient
    admission" and "the record does not document failure of conservative
    therapy" can both be medical_necessity by category, but are different
    rationales needing separate rebuttals. This is deliberately
    rule-based, not model-based: running the letter through an LLM here
    would mean sending it to a model, which conflicts with this app's own
    "we don't store anything from Check or Build" claim and its policy
    against AI-generated legal content in the drafted letter (draft() in
    recourse_engine.py -- a template, never a language model). Splits on
    sentence boundaries, keeps sentences
    containing a known denial-phrase cue, dedupes near-identical
    sentences, caps at max_reasons. Never invents a reason not literally
    present in the text -- returns [] if nothing matches; the caller's
    job from there is to offer manual entry (P2-8's own requirement), not
    to guess on the user's behalf."""
    if not text:
        return []
    # Collapses every whitespace run -- not just \n -- into one space
    # before splitting. A bug caught while testing: real-world text can
    # carry Windows-style \r\n line endings (pasted from Word, Outlook,
    # a Windows-originated PDF), and replacing only \n left a stray \r
    # sitting mid-sentence in the extracted text.
    sentences = re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", text))
    seen = set()
    out: List[Dict[str, str]] = []
    for raw in sentences:
        s = raw.strip()
        # Denial-rationale sentences in real letters are short declarative
        # statements; this range filters out fragments too short to be a
        # real reason and boilerplate paragraphs too long to be one.
        if len(s) < 15 or len(s) > 400:
            continue
        low = s.lower()
        for value, phrases in DENIAL_PHRASE_CUES:
            if not any(p in low for p in phrases):
                continue
            key = re.sub(r"\W+", "", low)[:80]
            if key in seen:
                break
            seen.add(key)
            out.append({"text": s, "category": value})
            break
        if len(out) >= max_reasons:
            break
    return out


def extract_pdf_text(data: bytes) -> str:
    reader = pypdf.PdfReader(io.BytesIO(data))
    text = "\n".join((p.extract_text() or "") for p in reader.pages[:MAX_LETTER_PAGES])
    return text[:MAX_LETTER_CHARS]


async def _read_upload_capped(file: UploadFile, max_bytes: int) -> bytes:
    """Reads an upload in chunks, aborting the moment it exceeds max_bytes
    -- the previous version called file.read() with no limit and only
    checked the resulting size afterward, so an oversized upload was
    fully read into memory before ever being rejected. Raises ValueError
    once the cap is crossed, without ever holding more than
    max_bytes + one chunk in memory."""
    chunks = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise ValueError("file too large")
        chunks.append(chunk)
    return b"".join(chunks)


@app.post("/api/read-letter", dependencies=[Depends(rate_limit.rate_limit(10, 60))])
async def read_letter(file: Optional[UploadFile] = File(None), text: Optional[str] = Form(None)):
    if file is not None:
        try:
            data = await _read_upload_capped(file, MAX_LETTER_BYTES)
        except ValueError:
            return JSONResponse({"error": "That file is too large (5 MB max)."}, 400)
        # A real PDF starts with this signature -- checked on the actual
        # bytes, not the client-supplied (and trivially spoofable)
        # Content-Type header, before handing arbitrary uploaded bytes to
        # pypdf at all. Doesn't stop a deliberately malicious PDF, but
        # stops the much more common case (wrong file type entirely)
        # cheaply and with a clearer message than a parser exception would.
        if not data.startswith(b"%PDF-"):
            return JSONResponse(
                {"error": "That doesn't look like a PDF. Try pasting the text instead."}, 400)
        try:
            extracted = extract_pdf_text(data)
        except Exception:
            return JSONResponse(
                {"error": "Couldn't read that PDF. It may be a scanned photo without "
                          "embedded text. Try pasting the text instead."}, 400)
        if not extracted.strip():
            return JSONResponse(
                {"error": "No readable text found in that PDF. It may be a scanned "
                          "image. Try pasting the text instead."}, 400)
    elif text:
        extracted = text[:MAX_LETTER_CHARS]
    else:
        return JSONResponse({"error": "Send either a file or some text."}, 400)

    return {
        "text": extracted,
        "suggested_denial_language": detect_denial_language(extracted),
        # P2-8: only the paste/PDF path can extract server-side -- the
        # photo/OCR path never sends letter text here at all, and uses
        # extractDenialReasonsClientSide(), the JS mirror of this same
        # function, so the "never leaves the device" claim for photos
        # stays true. See P2-10.
        "extracted_reasons": extract_denial_reasons(extracted),
        # P3-2 Path A: same conservative, rule-based detection as
        # suggested_denial_language, just against the treatment-category
        # cue list instead of the denial-reason one. See detect_treatment_category().
        "suggested_treatment_category": detect_treatment_category(extracted),
    }


@app.post("/api/assess", dependencies=[Depends(rate_limit.rate_limit(20, 60))])
def assess(req: AssessRequest):
    d, err = _parse_date(req.final_denial_date)
    if err:
        return err

    # P2-4 hardening: cap free text server-side. The textareas carry a
    # matching client-side maxlength, but that's trivially bypassed by a
    # direct API call -- silently truncating (rather than rejecting) keeps
    # a pasted-too-much-detail case usable instead of an error dead end.
    description = (req.description or "")[:MAX_DESCRIPTION_CHARS]
    personal_statement = (req.personal_statement or "")[:MAX_PERSONAL_STATEMENT_CHARS]
    reasons = [
        {"text": r.text[:MAX_REASON_CHARS], "category": r.category}
        for r in (req.reasons or [])[:MAX_EXTRACTED_REASONS]
        if r.text and r.text.strip()
    ] or None

    case = Case(
        plan_type=req.plan_type, state=req.state,
        denial_language=req.denial_language,
        filed_internal_appeal=req.filed_internal_appeal,
        internal_appeal_decided=req.filed_internal_appeal,
        final_denial_date=d, is_urgent=req.is_urgent,
        treatment_category=req.treatment_category,
        treatment_subtype=req.treatment_subtype,
        age_range=req.age_range, sex=req.sex,
    )
    lang = req.lang if req.lang == "es" else "en"
    out = engine().assess(case, description, have=req.have,
                           personal_statement=personal_statement, reasons=reasons,
                           lang=lang)

    # For every route that sends someone somewhere other than an appeal
    # (billing, admin error, out-of-network, a flat exclusion), surface
    # their actual state regulator contact -- not just "here's your odds."
    non_appeal_routes = {"not_billable", "provider_billing", "surprise_billing",
                          "plan_exclusion"}
    if out["triage"]["route"] in non_appeal_routes:
        out["triage"]["contact_info"] = state_data.contact_info(case.state)
        # ...and what they can do instead of an appeal, so none of these
        # routes ends at "your denial isn't appealable" and a closed tab.
        # Which groups depends on the route and, for exclusions, on whether
        # it was a drug -- see recourse_resources.groups_for().
        out["triage"]["alternatives"] = recourse_resources.alternatives_for(
            out["triage"]["route"], treatment_category=case.treatment_category,
            plan_type=case.plan_type, state=case.state)

    return out


@app.get("/health")
def health():
    return {"ok": True, "index": bool(engine().index)}


# ---------------------------------------------------------------------------
# Feature 2: deadline push reminders. See push_store.py for exactly what is
# and isn't stored -- a subscription address and a send time only, never
# anything about the case. The saved case itself (deadline, category, plan
# type) lives entirely in the browser's localStorage and never reaches
# these endpoints.
# ---------------------------------------------------------------------------


class PushSubscribeRequest(BaseModel):
    subscription: Dict
    # Each item: {sendAt: ISO 8601 string, title: str, body: str}
    reminders: List[Dict]


class PushCancelRequest(BaseModel):
    ids: List[str]


class PushTestRequest(BaseModel):
    subscription: Dict


class AdminSubscribeRequest(BaseModel):
    subscription: Dict
    key: str


@app.get("/api/push/public-key")
def push_public_key():
    return {"publicKey": push_store.public_key_b64()}


@app.post("/api/push/subscribe")
def push_subscribe(req: PushSubscribeRequest):
    try:
        ids = push_store.add_reminders(req.subscription, req.reminders)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    return {"ids": ids}


@app.post("/api/push/cancel")
def push_cancel(req: PushCancelRequest):
    return {"removed": push_store.cancel_reminders(req.ids)}


@app.post("/api/push/test")
def push_test(req: PushTestRequest):
    if "endpoint" not in req.subscription or "keys" not in req.subscription:
        return JSONResponse({"error": "subscription missing endpoint/keys"}, status_code=400)
    ok = push_store.send_reminder({
        "endpoint": req.subscription["endpoint"],
        "keys": req.subscription["keys"],
        "title": "Recourse test notification",
        "body": "If you can see this, your deadline reminders will work.",
    })
    if not ok:
        return JSONResponse(
            {"error": "Push failed. Check your browser and device notification settings and try again."},
            status_code=502,
        )
    return {"ok": True}


# ---------------------------------------------------------------------------
# Feature 3: community outcome reports. See community_store.py for exactly
# what is and isn't stored -- self-disclosed outcome data only, gated
# entirely behind published community guidelines, which don't exist yet.
# ---------------------------------------------------------------------------


# 2026-08-23 security pass: field-level length caps at the request-model
# layer, not just the post-parse truncation community_store.py's own
# clean_str()/free_text handling already did -- that truncation is still
# correct and stays, but it ran AFTER Pydantic had already accepted
# (and FastAPI had already fully parsed) an arbitrarily large string. A
# cap here rejects an oversized field before it's held in memory at all,
# not just before it's stored.
class CommunityReportRequest(BaseModel):
    category: str = Field(max_length=community_store.MAX_FIELD_CHARS)
    plan_type: Optional[str] = Field(default=None, max_length=community_store.MAX_FIELD_CHARS)
    state: Optional[str] = Field(default=None, max_length=community_store.MAX_FIELD_CHARS)
    outcome: str = Field(max_length=community_store.MAX_FIELD_CHARS)
    days_to_resolution: Optional[int] = None
    evidence_sections: List[str] = Field(default=[], max_length=len(community_store.SECTIONS))
    free_text: str = Field(default="", max_length=community_store.MAX_FREE_TEXT_CHARS)
    # COPPA: defaults False on purpose -- an omitted field must fail
    # closed, not open. Checked again in add_report(); the client-side
    # checkbox alone isn't real enforcement.
    age_confirmed: bool = False
    # Backs the guidelines' "you can delete anything you've posted at any
    # time" promise -- see community_store.delete_own_report().
    owner_token: Optional[str] = Field(default=None, max_length=community_store.MAX_TOKEN_CHARS)


class CommunityFlagRequest(BaseModel):
    token: str = Field(max_length=community_store.MAX_TOKEN_CHARS)


class CommunityDeleteOwnRequest(BaseModel):
    token: str = Field(max_length=community_store.MAX_TOKEN_CHARS)


@app.get("/api/community/guidelines-status")
def community_guidelines_status():
    return {"published": community_store.guidelines_published()}


@app.get("/api/community/sections")
def community_sections():
    return {"sections": [{"id": i, "title": t} for i, t in community_store.SECTIONS]}


@app.post("/api/community/report")
def community_report(req: CommunityReportRequest):
    try:
        row = community_store.add_report(req.model_dump())
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    # A non-empty free_text field always enters "pending" review -- see
    # add_report()'s own logic -- so this is exactly the signal a new
    # report just joined admin_list(). Deliberately generic: no category,
    # state, or the free text itself in the push payload, matching the
    # rest of this app's discipline about what a push notification is
    # allowed to carry (see push_store.py's own module docstring). A
    # failed or unconfigured push must never fail the report submission
    # itself -- moderation working is not contingent on notification
    # working.
    if req.free_text:
        try:
            push_store.notify_admins(
                "Recourse: new report to review",
                "A Community report has a free-text field pending approval.",
            )
        except Exception:
            pass
    return row


@app.get("/api/community/reports")
def community_reports(category: Optional[str] = None, state: Optional[str] = None,
                       outcome: Optional[str] = None):
    return {"reports": community_store.list_public_reports(category, state, outcome)}


@app.get("/api/community/aggregate")
def community_aggregate(category: Optional[str] = None, state: Optional[str] = None):
    return community_store.aggregate(category, state)


@app.post("/api/community/report/{report_id}/flag",
          dependencies=[Depends(rate_limit.rate_limit(10, 60))])
def community_flag(report_id: str, req: CommunityFlagRequest, request: Request):
    try:
        result = community_store.flag_report(report_id, req.token, rate_limit.client_ip(request))
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    # just_hidden is True only on the one flag that crosses the auto-hide
    # threshold -- see flag_report()'s own comment -- so this fires once
    # per report, not once per flag against an already-hidden one.
    if result.get("just_hidden"):
        try:
            push_store.notify_admins(
                "Recourse: report auto-hidden",
                "A Community report was auto-hidden after multiple flags and needs review.",
            )
        except Exception:
            pass
    return result


@app.post("/api/community/report/{report_id}/delete-own")
def community_delete_own(report_id: str, req: CommunityDeleteOwnRequest):
    """Backs the published guidelines' "you can delete anything you've
    posted at any time." Only succeeds if the token matches what was
    recorded when the post was made -- see community_store.delete_own_report()."""
    try:
        community_store.delete_own_report(report_id, req.token)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=403)
    return {"ok": True}


# -- admin (moderation), gated by a shared key -- see community_store.py's
# admin_key() docstring for why a query-param secret is what a no-account
# app can do, and its limits. -------------------------------------------

def _require_admin(key: Optional[str]):
    if not community_store.check_admin_key(key):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    return None


@app.get("/api/community/admin/pending")
def community_admin_pending(key: Optional[str] = None):
    return _require_admin(key) or {"reports": community_store.admin_list()}


@app.post("/api/community/admin/{report_id}/approve")
def community_admin_approve(report_id: str, key: Optional[str] = None):
    if (err := _require_admin(key)):
        return err
    try:
        community_store.admin_approve_free_text(report_id)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=404)
    return {"ok": True}


@app.post("/api/community/admin/{report_id}/reject")
def community_admin_reject(report_id: str, key: Optional[str] = None):
    if (err := _require_admin(key)):
        return err
    try:
        community_store.admin_reject_free_text(report_id)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=404)
    return {"ok": True}


@app.post("/api/community/admin/{report_id}/unhide")
def community_admin_unhide(report_id: str, key: Optional[str] = None):
    if (err := _require_admin(key)):
        return err
    try:
        community_store.admin_unhide(report_id)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=404)
    return {"ok": True}


@app.post("/api/community/admin/{report_id}/delete")
def community_admin_delete(report_id: str, key: Optional[str] = None):
    if (err := _require_admin(key)):
        return err
    community_store.admin_delete(report_id)
    return {"ok": True}


@app.post("/api/community/admin/subscribe")
def community_admin_subscribe(req: AdminSubscribeRequest):
    """ROADMAP.md's own flagged process gap: 'nothing notifies the product owner when
    a report needs review.' Registering costs the same admin_key() every
    other moderation endpoint already requires -- this can't be used to
    push alerts meant for the admin onto an arbitrary subscriber."""
    if (err := _require_admin(req.key)):
        return err
    try:
        push_store.add_admin_subscription(req.subscription)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    return {"ok": True}


# ---------------------------------------------------------------------------
# PWA: service worker. Kept as a string constant next to PAGE (not a static
# file) because a service worker's default scope is the directory it's
# served from -- it has to come from "/" to cover the whole app.
#
# Only the app shell and icons are cached. /api/* is deliberately never
# intercepted: /api/meta carries a live, growing case count, and caching it
# would let the homepage show a stale number offline indefinitely. /api/assess
# and /api/read-letter are POST with no sane cached response anyway.
# ---------------------------------------------------------------------------

SW_JS = r"""const CACHE_NAME = 'recourse-shell-v5';
const APP_SHELL = [
  '/', '/static/manifest.json', '/static/icon-192.png', '/static/icon-512.png',
  '/static/icon-maskable-512.png', '/static/apple-touch-icon.png', '/static/favicon-32.png',
  '/static/tesseract/tesseract.min.js', '/static/tesseract/worker.min.js',
  '/static/tesseract/tesseract-core.wasm.js', '/static/tesseract/lang-data/eng.traineddata.gz',
  '/static/maps/states-10m.json', '/static/maps/d3-array.min.js', '/static/maps/d3-geo.min.js',
  '/static/maps/topojson-client.min.js', '/static/maps/leaflet/leaflet.js',
  '/static/maps/leaflet/leaflet.css'
];

self.addEventListener('install', event => {
  event.waitUntil(caches.open(CACHE_NAME).then(c => c.addAll(APP_SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys().then(names => Promise.all(names.filter(n => n !== CACHE_NAME).map(n => caches.delete(n))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', event => {
  const req = event.request;
  if (req.method !== 'GET' || new URL(req.url).pathname.startsWith('/api/')) return;
  event.respondWith(
    caches.match(req).then(cached => {
      const network = fetch(req).then(res => {
        if (res.ok) caches.open(CACHE_NAME).then(c => c.put(req, res.clone()));
        return res;
      }).catch(() => cached);
      return cached || network;
    })
  );
});

// Feature 2: deadline reminders. The push payload is always the generic
// {title, body} pair push_store.py sent -- never case-specific data, so
// there's nothing here that could leak a denial reason into a notification
// tray shared with other apps.
self.addEventListener('push', event => {
  let data = {};
  try { data = event.data ? event.data.json() : {}; } catch (e) {}
  const title = data.title || 'Recourse';
  const body = data.body || 'You have a deadline reminder.';
  event.waitUntil(self.registration.showNotification(title, {
    body,
    icon: '/static/icon-192.png',
    badge: '/static/icon-192.png',
    tag: 'recourse-deadline',
  }));
});

self.addEventListener('notificationclick', event => {
  event.notification.close();
  event.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(list => {
      for (const c of list) { if ('focus' in c) return c.focus(); }
      if (self.clients.openWindow) return self.clients.openWindow('/');
    })
  );
});
"""


@app.get("/sw.js")
def service_worker():
    return Response(content=SW_JS, media_type="application/javascript")


# ---------------------------------------------------------------------------
# Community moderation. A small standalone page, deliberately NOT built
# with Feature 0's visual identity -- that pass was scoped to the product
# surface a user sees; this is an internal tool only the product owner uses, gated by
# admin_key(). Functional, not polished, on purpose.
# ---------------------------------------------------------------------------

ADMIN_PAGE = r"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Recourse. Community moderation</title>
<style>
body{font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;max-width:760px;
  margin:0 auto;padding:24px 20px 80px;color:#111}
h1{font-size:20px}
.row{border:1px solid #ddd;border-radius:8px;padding:14px 16px;margin-bottom:14px}
.row .meta{font-size:12.5px;color:#666;margin-bottom:8px}
.row .free-text{background:#f7f7f7;border-radius:6px;padding:10px;margin:8px 0}
.row button{margin-right:8px;margin-top:8px;padding:8px 14px;border-radius:6px;
  border:1px solid #bbb;background:#fff;cursor:pointer}
.row button:hover{background:#f0f0f0}
.tag{display:inline-block;font-size:11px;font-weight:700;text-transform:uppercase;
  padding:2px 7px;border-radius:4px;background:#eee;margin-right:6px}
.tag.hidden-tag{background:#fbdcdc}
.tag.pending-tag{background:#fdf1cf}
#keybar{margin-bottom:20px}
#keybar input{padding:8px;width:280px}
#empty{color:#666}
#standard{background:#fafafa;border:1px solid #e5e5e5;border-radius:8px;
  padding:14px 16px;margin-bottom:20px;font-size:13.5px;line-height:1.6}
#standard b{display:block;margin-bottom:6px}
</style></head><body>
<h1>Community moderation</h1>
<div id="standard">
  <b>Review standard for free text (3b)</b>
  Remove if it: identifies anyone, gives medical or legal advice, attacks a person, advertises, or reads as AI-generated.<br>
  Keep if it: describes a real experience, names a specific document or argument that worked, or is honest about something that failed.<br>
  When unsure, hold it and ask -- there's no cost to a post going up a day late.
</div>
<div id="keybar">
  <label>Admin key: <input type="password" id="key" placeholder="paste your admin key"></label>
  <button onclick="load()">Load</button>
  <button onclick="enableNotifications()" id="notify-btn">Notify me when a report needs review</button>
  <span id="notify-status" style="font-size:12.5px;color:#666;margin-left:6px"></span>
</div>
<div id="list"></div>

<script>
const params = new URLSearchParams(location.search);
if(params.get('key')) document.getElementById('key').value = params.get('key');

function esc(s){ return String(s??"").replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])); }

async function load(){
  const key = document.getElementById('key').value;
  const list = document.getElementById('list');
  list.textContent = 'Loading…';
  const r = await fetch('/api/community/admin/pending?key=' + encodeURIComponent(key));
  if(!r.ok){ list.textContent = 'Wrong key, or something went wrong (' + r.status + ').'; return; }
  const {reports} = await r.json();
  if(!reports.length){ list.innerHTML = '<p id="empty">Nothing needs review right now.</p>'; return; }
  list.innerHTML = reports.map(rep => `
    <div class="row">
      <div class="meta">
        ${rep.free_text_status === 'pending' ? '<span class="tag pending-tag">Pending free text</span>' : ''}
        ${rep.hidden ? '<span class="tag hidden-tag">Auto-hidden (' + (rep.reported_ip_hashes||[]).length + ' distinct reporters)</span>' : ''}
        ${esc(rep.category)} &middot; ${esc(rep.outcome)} &middot; ${esc(rep.state || 'no state given')}
        &middot; ${new Date(rep.created_at).toLocaleDateString()}
      </div>
      ${rep.free_text ? `<div class="free-text">${esc(rep.free_text)}</div>` : ''}
      ${rep.free_text_status === 'pending' ? `
        <button onclick="act('${rep.id}','approve')">Approve free text</button>
        <button onclick="act('${rep.id}','reject')">Reject free text</button>` : ''}
      ${rep.hidden ? `<button onclick="act('${rep.id}','unhide')">Unhide</button>` : ''}
      <button onclick="act('${rep.id}','delete')" style="color:#a00">Delete entire report</button>
    </div>`).join('');
}

async function act(id, action){
  const key = document.getElementById('key').value;
  await fetch(`/api/community/admin/${id}/${action}?key=${encodeURIComponent(key)}`, {method:'POST'});
  load();
}

// -- admin push alerts: "nothing notifies the product owner when a report needs
// review" was ROADMAP.md's own flagged gap. This page is standalone (not
// part of the main app's <script>), so it registers its own service
// worker rather than assuming one is already active for this origin --
// visiting /admin/community directly, without ever having opened the main
// app in this browser first, must still work.
function urlBase64ToUint8Array(base64String){
  const padding = '='.repeat((4 - base64String.length % 4) % 4);
  const base64 = (base64String + padding).replace(/-/g, '+').replace(/_/g, '/');
  const raw = atob(base64);
  const arr = new Uint8Array(raw.length);
  for(let i=0;i<raw.length;i++) arr[i] = raw.charCodeAt(i);
  return arr;
}

async function enableNotifications(){
  const status = document.getElementById('notify-status');
  const key = document.getElementById('key').value;
  if(!key){ status.textContent = 'Enter your admin key first.'; return; }
  if(!('serviceWorker' in navigator) || !('PushManager' in window) || typeof Notification === 'undefined'){
    status.textContent = "This browser doesn't support push notifications.";
    return;
  }
  status.textContent = 'Requesting permission…';
  try{
    await navigator.serviceWorker.register('/sw.js');
    const reg = await navigator.serviceWorker.ready;
    let sub = await reg.pushManager.getSubscription();
    if(!sub){
      const perm = await Notification.requestPermission();
      if(perm !== 'granted'){ status.textContent = 'Permission denied.'; return; }
      const r = await fetch('/api/push/public-key');
      const {publicKey} = await r.json();
      sub = await reg.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: urlBase64ToUint8Array(publicKey),
      });
    }
    const res = await fetch('/api/community/admin/subscribe', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({subscription: sub.toJSON(), key}),
    });
    if(!res.ok){ status.textContent = 'Wrong admin key -- subscription not saved.'; return; }
    status.textContent = 'Enabled -- this browser will get a push when a report needs review.';
  }catch(e){
    status.textContent = 'Something went wrong enabling notifications.';
  }
}

if(document.getElementById('key').value) load();
</script>
</body></html>"""


@app.get("/admin/community")
def community_admin_page():
    return HTMLResponse(content=ADMIN_PAGE)


def render_guidelines_page() -> str:
    """A real, permanent-URL page for community_guidelines.md -- required
    before Community could go live (see HANDOFF.md's "before a single
    post goes live" checklist), and the same reason the Community tab's
    posting screen links here rather than to a second hand-copied version
    of this text. Reads via community_store.guidelines_text() rather than
    touching the filesystem directly -- this file has zero file I/O of
    its own, on purpose; see test_recourse.py's privacy sweep."""
    import html as _html
    import re

    text = community_store.guidelines_text()
    parts = []
    for block in text.strip().split("\n\n"):
        block = block.strip()
        if not block:
            continue
        if block.startswith("## "):
            parts.append(f"<h2>{_html.escape(block[3:])}</h2>")
        elif block.startswith("# "):
            parts.append(f"<h1>{_html.escape(block[2:])}</h1>")
        else:
            escaped = _html.escape(block)
            escaped = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped)
            parts.append(f"<p>{escaped}</p>")
    body = "\n".join(parts)

    return f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Recourse. Community Guidelines</title>
<style>
body{{font:16px/1.7 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;
  max-width:680px;margin:0 auto;padding:40px 20px 80px;color:#111113;background:#f2f2f5}}
h1{{font-size:26px;margin:0 0 24px}}
h2{{font-size:18px;margin:32px 0 10px;color:#111113}}
p{{margin:0 0 14px;color:#3f3e43}}
a.back{{display:inline-block;margin-bottom:24px;color:#111113;min-height:44px;line-height:44px}}
</style></head><body>
<a class="back" href="/#community">&larr; Back to Recourse</a>
{body}
</body></html>"""


@app.get("/guidelines", response_class=HTMLResponse)
def guidelines_page():
    return render_guidelines_page()


# ---------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------

PAGE = r"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>Recourse. What to do about a health insurance denial or a bill you can't pay</title>
<link rel="manifest" href="/static/manifest.json">
<link rel="stylesheet" href="/static/maps/leaflet/leaflet.css">
<meta name="theme-color" content="#ffffff">
<script>
// Runs synchronously, before first paint, so an explicit Light/Dark choice
// (or colorblind-safe mode) never flashes the wrong colors for a frame.
// 2026-09-02, the product owner's explicit instruction: the app must open in light mode
// regardless of the device's own OS-level dark-mode setting -- previously
// "System" (the default, nothing stored) deferred to prefers-color-scheme,
// which is exactly what put the app in dark mode on his own phone without
// him asking for it. Default (and "System") now force data-theme="light"
// explicitly instead of leaving it unset; only an explicit "Dark" choice
// in Settings still applies dark, and it still persists as before. The
// prefers-color-scheme block in the stylesheet below is now unreachable
// in normal use (data-theme is always set by the time it would apply) --
// kept only as a no-JS fallback, not deleted.
(function(){
  var t = null, cb = null;
  try{ t = localStorage.getItem('recourse_theme'); }catch(e){}
  try{ cb = localStorage.getItem('recourse_colorblind'); }catch(e){}
  document.documentElement.setAttribute('data-theme', t === 'dark' ? 'dark' : 'light');
  if(cb === 'on') document.documentElement.setAttribute('data-colorblind', 'true');
})();
</script>
<link rel="icon" href="/static/favicon-32.png" sizes="32x32">
<link rel="apple-touch-icon" href="/static/apple-touch-icon.png">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="default">
<meta name="apple-mobile-web-app-title" content="Recourse">
<style>
@font-face{font-family:'Geist';src:url(/static/fonts/geist-400.woff2) format('woff2');
  font-weight:400;font-style:normal;font-display:swap}
@font-face{font-family:'Geist';src:url(/static/fonts/geist-500.woff2) format('woff2');
  font-weight:500;font-style:normal;font-display:swap}
@font-face{font-family:'Geist';src:url(/static/fonts/geist-600.woff2) format('woff2');
  font-weight:600;font-style:normal;font-display:swap}
@font-face{font-family:'Geist';src:url(/static/fonts/geist-700.woff2) format('woff2');
  font-weight:700;font-style:normal;font-display:swap}
:root{
  /* Feature 0 visual identity (2026-08-16), approved by the product owner from a set of
     phone-mockup rounds -- grouped-gray iOS-style surface, near-black as
     the primary accent (not a brand-blue/navy), three-state semantic color
     (good/warn/deadline) instead of one-off decoration. Every pair below is
     computed against WCAG 2.1, not eyeballed -- see
     design-system/recourse/MASTER.md for the full verified table.
     2026-09-02: --accent/--accent-soft repointed from ink to the same
     teal-blue as --info, per the product owner's explicit request for real, visible
     color ("we are at 5% color, I need 15-20%") -- see the dated MASTER.md
     entry for the full reasoning. This one change reaches every button,
     link, chip/choice pressed-state, progress bar, and list bullet in the
     app at once, since they all already read this same token; headings,
     body text, card/page backgrounds, and the two protected bold-moment
     numbers (the deadline/odds .gauge, not touched by --accent at all)
     stay exactly ink/gray/white as before. */
  --ink:#111113; --body:#3f3e43; --muted:#6e6e73;
  /* --line is decorative dividers only (no contrast floor applies).
     --border is for form-control boundaries, which DO need 3:1 as a UI
     component. */
  --line:#e4e4e8; --border:#75757c;
  --bg:#f2f2f5; --card:#fff;
  /* --accent-contrast is the text/icon color for anything sitting ON a
     --accent-colored surface (the primary button, the pressed .chip) --
     tokenized so dark mode can invert it independently of --accent's own
     value. #fff still passes comfortably against the teal below
     (10.07:1, recomputed 2026-09-02 -- see MASTER.md). */
  --accent:#17475a; --accent-soft:#dce9ee; --accent-contrast:#fff;
  --good:#175c39; --good-soft:#deeee3; --warn:#8a5a0f; --warn-soft:#f3e8d6;
  /* Border for the FERP-outage box -- was hardcoded #e8d3ab, tokenized for
     the same reason as --accent-contrast above. */
  --warn-border:#e8d3ab;
  /* Reserved for genuinely urgent/critical states (deadline <15 days, and
     nowhere else) so red keeps meaning something when it appears. See
     recourse_triage.py's urgency_for() for the day thresholds this maps to. */
  --deadline:#93291b; --deadline-soft:#f8dfda;
  /* Tab-identity colors for Explore and Find Help (2026-08-18, the product owner's
     explicit reassignment) -- deliberately NOT --good/--warn/--deadline.
     Those are reserved-meaning tokens elsewhere (favorable odds, caution,
     genuine urgency); reusing them as decorative tab color would dilute
     what they mean when they appear in a result. Computed the same way
     as every other pair here (WCAG relative luminance, not eyeballed):
     dimmed values land at ~3.2-3.4:1 against white to match the existing
     dimmed icons' own ~3.2-3.3:1, active values at 9-10:1 to match
     --good/--warn's active-state weight. */
  --info:#17475a; --info-soft:#dce9ee;
  --pink:#7a2c4a; --pink-soft:#f3dfe6;
  /* Bottom-nav dimmed-icon colors, one per tab -- were hardcoded hex at
     each .bottomnav a.t-X .navicon rule; tokenized so dark mode can give
     each one its own recomputed value instead of reusing a ratio picked
     for a white background. */
  --nav-build-dim:#6d9882; --nav-explore-dim:#6d96aa;
  --nav-community-dim:#ac8a55; --nav-findhelp-dim:#b17b93;
  --font-serif:'Geist',-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;
  --font-sans:'Geist',-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;
  /* A real spacing scale instead of ad hoc px values scattered per rule. */
  --space-xs:4px; --space-sm:8px; --space-md:16px; --space-lg:24px;
  --space-xl:32px; --space-2xl:48px;
}

/* ---------------------------------------------------------------------
   Dark mode (2026-08-22, the product owner's explicit approval). Same architecture as
   this project's own Artifact-authoring convention: bare :root above is
   the light default; prefers-color-scheme covers "System" (the default,
   no attribute set); [data-theme] is the explicit Settings override and
   wins in both directions since it's a plain attribute selector, not
   nested inside a media query. Every pair below is freshly computed
   against WCAG 2.1 for a DARK background -- reusing the light-mode hexes
   here would NOT preserve their ratios, contrast is context-dependent.
   See design-system/recourse/MASTER.md for the verified table. --card
   is deliberately LIGHTER than --bg (elevation-by-lightness), the
   opposite relationship from light mode where --card is the brighter
   white surface floating on a dimmer gray canvas -- same idea, inverted.
   ------------------------------------------------------------------- */
@media (prefers-color-scheme: dark){
  :root:not([data-theme="light"]){
    --ink:#f1f0f3; --body:#c6c5cc; --muted:#9d9ca5;
    --line:#2d2d32; --border:#75747c;
    --bg:#18181b; --card:#222226;
    --accent:#7ec2dd; --accent-soft:#122c36; --accent-contrast:#111113;
    --good:#5fcf94; --good-soft:#173325; --warn:#e8b463; --warn-soft:#3a2c15;
    --warn-border:#5a4322;
    --deadline:#ff8f7d; --deadline-soft:#3d1a15;
    --info:#7ec2dd; --info-soft:#122c36; --pink:#f0a8c2; --pink-soft:#3a1b26;
    --nav-build-dim:#6fae8c; --nav-explore-dim:#6ea9c4;
    --nav-community-dim:#c7a165; --nav-findhelp-dim:#c98fa8;
  }
}
:root[data-theme="dark"]{
  --ink:#f1f0f3; --body:#c6c5cc; --muted:#9d9ca5;
  --line:#2d2d32; --border:#75747c;
  --bg:#18181b; --card:#222226;
  --accent:#7ec2dd; --accent-soft:#122c36; --accent-contrast:#111113;
  --good:#5fcf94; --good-soft:#173325; --warn:#e8b463; --warn-soft:#3a2c15;
  --warn-border:#5a4322;
  --deadline:#ff8f7d; --deadline-soft:#3d1a15;
  --info:#7ec2dd; --info-soft:#122c36; --pink:#f0a8c2; --pink-soft:#3a1b26;
  --nav-build-dim:#6fae8c; --nav-explore-dim:#6ea9c4;
  --nav-community-dim:#c7a165; --nav-findhelp-dim:#c98fa8;
}
/* A printed/PDF appeal letter should never come out with a dark
   background -- forced back to the light palette regardless of the
   active theme, placed last so normal cascade order (not just
   specificity) makes it win. Directly relevant to this session's own
   Print/Save-as-PDF button (P2-3). */
@media print{
  :root{
    --ink:#111113; --body:#3f3e43; --muted:#6e6e73;
    --line:#e4e4e8; --border:#75757c;
    --bg:#f2f2f5; --card:#fff;
    --accent:#111113; --accent-soft:#e7e7ea; --accent-contrast:#fff;
    --good:#175c39; --good-soft:#deeee3; --warn:#8a5a0f; --warn-soft:#f3e8d6;
    --warn-border:#e8d3ab;
    --deadline:#93291b; --deadline-soft:#f8dfda;
    --info:#17475a; --info-soft:#dce9ee; --pink:#7a2c4a; --pink-soft:#f3dfe6;
  }
}

/* ---------------------------------------------------------------------
   Colorblind-safe palette (2026-08-22, the product owner's explicit approval,
   requested alongside dark mode). Independent of the light/dark toggle
   above -- a colorblind user may want either, so this is a second
   attribute (data-colorblind), not folded into data-theme.

   Deliberately narrow: only --good/--warn/--deadline change. Those three
   are this app's one real "traffic light" signal (the deadline urgency
   badge, the odds gauge, the evidence checklist's yes/no coloring), and
   red/green is specifically the pair protanopia and deuteranopia (the
   two most common forms, ~8% of men) confuse with each other -- both can
   read as a similar muddy brown. --info/--pink are decorative tab
   identity, not a meaning-bearing signal pair, so leaving them alone
   doesn't reintroduce the problem this exists to fix.

   Okabe-Ito inspired, not copied verbatim (their exact hexes don't clear
   this app's contrast floors against its own backgrounds -- recomputed
   fresh, same discipline as everything else in this file): --good moves
   to blue (unambiguous against red for every common CVD type, which is
   the actual fix that matters), --warn moves toward true gold rather
   than amber-brown (which can also sit close to red/green under CVD),
   --deadline moves toward vermillion rather than a brown-leaning red,
   maximally separated from both of the above by hue, not just lightness.

   Two contexts (light/dark) because contrast is background-dependent,
   same lesson as the dark-mode block above -- these are NOT the same
   hex values lightened or darkened by a formula, each was independently
   verified against its own background. */
:root[data-colorblind="true"]{
  --good:#0a5c8f; --good-soft:#d7e7f0;
  --warn:#7a5c00; --warn-soft:#f2e6bf;
  --deadline:#9c3d0a; --deadline-soft:#f5ddce;
}
@media (prefers-color-scheme: dark){
  :root:not([data-theme="light"])[data-colorblind="true"]{
    --good:#7cc4f0; --good-soft:#123246;
    --warn:#e0bb4d; --warn-soft:#3a2f0e;
    --deadline:#f0956a; --deadline-soft:#3d1f10;
  }
}
:root[data-theme="dark"][data-colorblind="true"]{
  --good:#7cc4f0; --good-soft:#123246;
  --warn:#e0bb4d; --warn-soft:#3a2f0e;
  --deadline:#f0956a; --deadline-soft:#3d1f10;
}
@media print{
  :root[data-colorblind="true"]{
    --good:#175c39; --good-soft:#deeee3; --warn:#8a5a0f; --warn-soft:#f3e8d6;
    --deadline:#93291b; --deadline-soft:#f8dfda;
  }
}
*{box-sizing:border-box}
a,button,.tab,.chip,.choice,.icon-btn,.upload-btn{transition:background-color 180ms ease,
  border-color 180ms ease,color 180ms ease,opacity 180ms ease}
@media(prefers-reduced-motion:reduce){
  *{transition-duration:0.001ms!important;animation-duration:0.001ms!important;
    scroll-behavior:auto!important}
}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--body);
  font:16px/1.6 var(--font-sans);
  -webkit-font-smoothing:antialiased}
/* Visible focus everywhere, keyboard or otherwise -- never remove this. */
:focus-visible{outline:3px solid var(--accent);outline-offset:2px}
.wrap{max-width:760px;margin:0 auto;padding:0 20px 90px}
h1,h2,h3{color:var(--ink);line-height:1.25;margin:0 0 .5em}
h1,h2{font-family:var(--font-serif);font-weight:600}
h1{font-size:38px;letter-spacing:-.01em}
h2{font-size:23px;letter-spacing:-.005em}
h3{font-size:15px;text-transform:uppercase;letter-spacing:.07em;color:var(--muted);
  font-weight:600;font-family:var(--font-sans)}
/* P2-5: each view's top header is now a real <h1> (screen reader heading
   navigation needs exactly one per page, and there was none before), and
   its direct-child section headings moved from <h3> to <h2> to avoid
   skipping a level. Visual size is deliberately NOT tied to heading level
   here -- these two classes keep every promoted heading looking exactly
   as it did before, so this is a semantics-only fix, not a redesign. */
.view-h1{font-size:23px;letter-spacing:-.005em}
.subhead{font-size:15px;text-transform:uppercase;letter-spacing:.07em;color:var(--muted);
  font-weight:600;font-family:var(--font-sans)}
p{margin:0 0 1em}
a{color:var(--accent)}
header{padding:56px 0 30px}
.brand{font-weight:700;color:var(--ink);letter-spacing:-.02em;font-size:18px;
  display:flex;align-items:center;gap:9px;text-decoration:none;min-height:44px}
/* The logo mark. Round 4, 2026-09-05: pink was rejected too ("dont like
   ht epink just make it teal for the check mark") -- back to --accent, so
   the badge now matches the same teal used everywhere else (buttons, the
   bottom-nav Check button, the PWA icon files -- see gen_icons.py). Stays
   a circle with the bolder checkmark from round 3; only the fill color
   changed. */
.logo-mark{width:28px;height:28px;border-radius:50%;background:var(--accent);
  color:var(--accent-contrast);display:flex;align-items:center;justify-content:center;
  flex-shrink:0}
.logo-mark svg{width:16px;height:16px}
.lede{font-size:19px;color:var(--body);max-width:60ch}
.stat{display:flex;gap:26px;flex-wrap:wrap;margin:30px 0 8px;padding:20px 22px;
  background:var(--accent-soft);border-radius:12px}
.stat div{min-width:110px}
.stat b{display:block;font-size:25px;color:var(--accent);letter-spacing:-.02em}
.stat span{font-size:12.5px;color:var(--muted);line-height:1.4;display:block}
label{display:block;font-weight:600;color:var(--ink);margin:0 0 7px;font-size:15px}
.hint{font-size:13.5px;color:var(--muted);margin:-3px 0 11px}
select,input,textarea{width:100%;padding:11px 13px;border:1px solid var(--border);
  border-radius:9px;font:inherit;font-size:16px;color:var(--ink);background:var(--card);
  min-height:44px}
/* 16px, not 15px: iOS Safari auto-zooms the whole page on any input/select/
   textarea under 16px receiving focus. Switching tabs doesn't blur a field
   hidden via our own .hidden class -- it stays focused in the DOM -- so
   flipping back to a tab with a still-focused sub-16px field re-triggered
   the zoom. This is the actual fix for "switching tabs zooms in a little",
   not a cosmetic size bump. */
select:focus,input:focus,textarea:focus{outline:2px solid var(--accent);
  outline-offset:-1px;border-color:transparent}
textarea{min-height:118px;resize:vertical;line-height:1.55}
.field{margin-bottom:22px}
.row{display:flex;gap:14px;flex-wrap:wrap}
.row .field{flex:1;min-width:165px}
button{background:var(--accent);color:var(--accent-contrast);border:0;border-radius:9px;
  min-height:44px;padding:13px 26px;font:inherit;font-weight:600;cursor:pointer;
  font-size:15px}
button:hover{filter:brightness(1.08)}
button[disabled]{opacity:.5;cursor:default}
.ghost{background:transparent;color:var(--accent);min-height:44px;padding:9px 14px;
  font-weight:600}
.check{display:flex;gap:10px;align-items:flex-start;font-weight:400;color:var(--body)}
.check input{width:auto;margin-top:4px}
.reason-draft-row{margin-bottom:12px}
.reason-draft-row .reason-draft-text{min-height:60px;flex:1}
.reason-draft-row input[type="checkbox"]{margin-top:10px}
.request-row{display:flex;align-items:center;justify-content:space-between;
  gap:10px;flex-wrap:wrap;padding:6px 0;font-size:13.5px;color:var(--body)}
.verdict{border-radius:16px;padding:26px;margin:18px 0;
  box-shadow:0 1px 2px rgba(17,17,19,.04),0 14px 28px -20px rgba(17,17,19,.3)}
.v-good{background:var(--good-soft)}
.v-warn{background:var(--warn-soft)}
.v-neutral{background:var(--accent-soft)}
.verdict h2{margin-bottom:.35em}
.ferp{background:var(--warn-soft);border:1px solid var(--warn-border);border-radius:12px;
  padding:18px 20px;margin:16px 0;
  box-shadow:0 1px 2px rgba(17,17,19,.04),0 10px 22px -18px rgba(17,17,19,.25)}
.ferp b{display:block;color:var(--ink);margin-bottom:.3em}
.rule{border:0;border-top:1px solid var(--line);margin:34px 0}
/* The first bold moment: the deadline. Large, typographic, no box around it
   competing for attention -- this should read as the biggest thing on the
   page. --deadline (red) appears here and nowhere else in the app, and only
   when recourse_triage.py's urgency_for() actually says critical (<15 days)
   -- a comfortable deadline must never render as an emergency, both because
   it's not true and because it burns the one signal that matters when a
   real user has 3 days left. Color is never the only signal either: the
   badge text and icon say the same thing a different way. */
.clock{margin:30px 0 8px}
.metric-head{display:flex;align-items:center;justify-content:space-between;gap:10px}
.metric-icon{width:34px;height:34px;border-radius:10px;flex-shrink:0;
  display:flex;align-items:center;justify-content:center;
  color:var(--ink);background:var(--accent-soft)}
.metric-icon svg{width:18px;height:18px}
.metric-icon.crit{color:var(--deadline);background:var(--deadline-soft)}
.metric-icon.soon{color:var(--warn);background:var(--warn-soft)}
.metric-icon.good{color:var(--good);background:var(--good-soft)}
.clock-num{font-family:var(--font-serif);font-weight:600;font-size:76px;
  letter-spacing:-.02em;color:var(--ink);line-height:1;margin-top:8px}
.clock.crit .clock-num{color:var(--deadline)}
.clock.soon .clock-num{color:var(--warn)}
.badge{display:inline-flex;align-items:center;font-weight:600;font-size:12.5px;
  padding:5px 12px;border-radius:99px;margin-top:12px;color:var(--ink);background:var(--accent-soft)}
.badge.crit{color:var(--deadline);background:var(--deadline-soft)}
.badge.soon{color:var(--warn);background:var(--warn-soft)}
.badge.good{color:var(--good);background:var(--good-soft)}
.est-label{font-size:11px;font-weight:600;letter-spacing:.06em;text-transform:uppercase;
  color:var(--muted);margin:18px 0 3px}
.est-value{font-size:15px;color:var(--ink)}
.clock-label{font-size:14.5px;color:var(--muted);margin-top:8px}
.case-context{display:flex;align-items:center;gap:7px;font-size:13.5px;
  color:var(--muted);margin:-8px 0 10px}
.case-context svg{width:14px;height:14px;flex-shrink:0}
/* The second bold moment: the odds. Same treatment -- green only when the
   band is genuinely favorable, never a discouraging color for a harder
   case, since the product's own stance is that filing is worth it either
   way (see o.plain's copy for every band). */
.gauge{margin:22px 0 8px}
.gauge .num{font-family:var(--font-serif);font-size:72px;font-weight:600;
  letter-spacing:-.02em;color:var(--ink);line-height:1}
.gauge .num.good{color:var(--good)}
.bar{height:9px;background:var(--line);border-radius:99px;overflow:hidden;margin:16px 0 9px}
.bar i{display:block;height:100%;background:var(--accent);border-radius:99px}
.bar-note{display:flex;justify-content:space-between;font-size:12.5px;color:var(--muted)}

/* -- Explore tab charts. Plain HTML/CSS bars, not a charting library --
   reuses the same .bar pattern the odds gauge already uses, so a bar means
   the same thing everywhere in the app. Only the year trend needs real SVG
   (a sparkline), since that's a shape-over-time story a bar list can't tell. */
.chart-head{display:flex;align-items:center;justify-content:space-between;
  flex-wrap:wrap;gap:10px;margin-top:22px}
.chart-sort{display:flex;gap:8px}
.chip{min-height:44px;padding:0 14px;border:1px solid var(--border);border-radius:99px;
  background:var(--card);color:var(--muted);font:inherit;font-size:13px;font-weight:600;
  cursor:pointer}
.chip[aria-pressed="true"]{background:var(--accent);border-color:var(--accent);color:var(--accent-contrast)}
.explore-row{padding:10px 0}
.explore-row-head{display:flex;justify-content:space-between;align-items:baseline;
  font-size:14px;margin-bottom:5px;gap:10px}
.explore-row-head b{color:var(--ink);font-weight:600}
.explore-row-head span{color:var(--muted);font-size:12.5px;white-space:nowrap}
.sparkline{width:100%;height:auto;overflow:visible}
.sparkline .line{fill:none;stroke:var(--accent);stroke-width:2.5}
.sparkline .area{fill:var(--accent-soft);stroke:none}
.sparkline text{font-size:11px;fill:var(--muted);font-family:var(--font-sans)}

/* Feature 4a: state choropleth map. Fill/stroke reuse the same tokens
   the rest of the app already uses for these exact meanings -- --good for
   verified overturn data, --deadline for a genuine outage, --line for
   "we have no outcome data here" -- rather than inventing a new palette
   just for the map. Color is a supplementary layer, not the only signal:
   every state's real info is always available as text via click (the
   detail panel) or in the full accessible table below the map. */
.map-legend{display:flex;flex-wrap:wrap;gap:16px;font-size:12.5px;color:var(--muted);
  margin:14px 0}
.map-legend span{display:inline-flex;align-items:center;gap:6px}
.map-swatch{display:inline-block;width:12px;height:12px;border-radius:3px}
.map-swatch.good{background:var(--good-soft);border:1px solid var(--good)}
.map-swatch.outage{background:var(--deadline-soft);border:1px solid var(--deadline)}
.map-swatch.neutral{background:var(--line);border:1px solid var(--border)}
#state-map-wrap{background:var(--card);border:1px solid var(--line);border-radius:16px;
  padding:12px;box-shadow:0 1px 2px rgba(17,17,19,.04),0 10px 22px -18px rgba(17,17,19,.3)}
#state-map{width:100%;height:auto;display:block}
.state-path{fill:var(--line);stroke:var(--card);stroke-width:1;cursor:pointer;
  transition:fill 120ms ease}
.state-path.has-data{fill:var(--good-soft)}
.state-path.outage{fill:var(--deadline-soft)}
.state-path:hover{fill:var(--accent-soft)}
.state-path:focus-visible{outline:none;stroke:var(--accent);stroke-width:2.5}
#state-map-detail{margin-top:14px}
#state-map-detail h3{margin-bottom:6px}

/* Feature 4b: Leaflet find-help map. Same card elevation as the state
   map above, so both maps read as one visual family. */
#findhelp-map-wrap{background:var(--card);border:1px solid var(--line);border-radius:16px;
  padding:8px;box-shadow:0 1px 2px rgba(17,17,19,.04),0 10px 22px -18px rgba(17,17,19,.3);
  overflow:hidden}
#findhelp-map{height:360px;border-radius:11px}
.map-pin-verified{color:var(--good)}
.map-pin-unverified{color:var(--muted)}
.leaflet-popup-content-wrapper{border-radius:12px;font-family:var(--font-sans);
  background:var(--card);color:var(--ink)}
.leaflet-popup-content{font-size:13.5px;line-height:1.5;margin:12px 14px}
.leaflet-popup-tip{background:var(--card)}
/* OpenStreetMap tiles are a fixed light-colored image, not something this
   app can recolor at the source -- self-hosting a second, dark tile set
   is out of scope for this pass. The standard trick for existing tiles:
   invert luminance, then rotate hue back so it doesn't read as a color
   negative. Only the tile imagery is touched -- markers, popups and
   zoom controls sit in a later Leaflet pane and are unaffected, so pins
   keep their real colors instead of also inverting. */
@media (prefers-color-scheme: dark){
  :root:not([data-theme="light"]) .leaflet-tile-pane{
    filter:invert(1) hue-rotate(180deg) brightness(0.94) contrast(0.92);
  }
}
:root[data-theme="dark"] .leaflet-tile-pane{
  filter:invert(1) hue-rotate(180deg) brightness(0.94) contrast(0.92);
}
.leaflet-popup-content b{color:var(--ink)}

ul.clean{list-style:none;padding:0;margin:0}
ul.clean li{padding:11px 0 11px 25px;border-bottom:1px solid var(--line);position:relative;
  font-size:15px}
ul.clean li:last-child{border-bottom:0}
ul.clean li:before{content:"";position:absolute;left:3px;top:19px;width:6px;height:6px;
  border-radius:50%;background:var(--accent)}
ul.warn li:before{background:var(--warn)}
ol.steps{padding-left:22px;margin:0}
ol.steps li{margin-bottom:12px;font-size:15px}
.state-table{width:100%;border-collapse:collapse;font-size:14px;min-width:480px}
.state-table th{text-align:left;font-size:11.5px;text-transform:uppercase;letter-spacing:.06em;
  color:var(--muted);font-weight:600;padding:8px 12px;border-bottom:2px solid var(--line)}
.state-table td{padding:9px 12px;border-bottom:1px solid var(--line);color:var(--body)}
.state-table tr:last-child td{border-bottom:0}
/* Feature 0: real tactile surfaces, not a flat divided list -- each case is
   its own raised card now, stacked with a gap instead of separated by a
   rule. (Superseded the old "no cards nested inside cards" anti-pattern --
   that was the right call for the previous flat design language; this one
   is built around raised surfaces throughout, and a card of cards reads as
   intentional hierarchy here, not clutter.) */
.case{padding:16px 18px;background:var(--card);border:1px solid var(--line);
  border-radius:14px;margin-bottom:12px;
  box-shadow:0 1px 2px rgba(17,17,19,.04),0 10px 22px -18px rgba(17,17,19,.3)}
.case:last-child{margin-bottom:0}
.case-head{display:flex;gap:9px;align-items:center;flex-wrap:wrap;margin-bottom:9px;
  font-size:12.5px;color:var(--muted)}
.tag{font-size:11.5px;font-weight:700;letter-spacing:.05em;text-transform:uppercase;
  padding:3px 8px;border-radius:5px}
.t-won{background:var(--good-soft);color:var(--good)}
.t-lost{background:var(--warn-soft);color:var(--warn)}
.case p{font-size:14.5px;color:var(--body);margin:0;line-height:1.6}
/* What you can do instead (recourse_resources.py): reuses .case cards. Every
   link is a real <a> at the same 44px floor as every other target here, and
   the kind tag is deliberately neutral (accent, not the green .t-won that
   means "verified contact" elsewhere) -- it says who runs the thing, it
   doesn't vouch for it. */
.alt-group{margin:0 0 28px}
.alt-group-title{font-size:17px;text-transform:none;letter-spacing:0;color:var(--ink);
  font-weight:600;font-family:var(--font-sans);margin:0 0 6px}
.alt-intro{font-size:14.5px;color:var(--body);line-height:1.6;margin:0 0 14px}
.tag.alt-kind{background:var(--accent-soft);color:var(--accent)}
.alt-res .alt-name{margin:0 0 4px}
.alt-res .alt-what{margin:0 0 10px}
.alt-res .alt-note{font-size:13.5px;color:var(--muted);margin:-2px 0 10px}
.alt-link{display:inline-flex;align-items:center;min-height:44px;padding:9px 16px;
  border:1px solid var(--border);border-radius:9px;font-size:14.5px;font-weight:600;
  color:var(--accent);text-decoration:none;background:var(--card)}
.alt-link:hover{border-color:var(--accent)}
.alt-zip{display:flex;gap:10px;flex-wrap:wrap;align-items:flex-end;margin:4px 0 8px}
.alt-zip-field{flex:0 1 160px;min-width:120px}
.alt-zip-field label{margin-bottom:6px}
.alt-res .alt-zip-err{color:var(--ink);font-size:13.5px;margin:0 0 8px}
.alt-checked{font-size:13px;color:var(--muted);margin:6px 0 0}
.alt-sr{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;
  clip:rect(0,0,0,0);white-space:nowrap;border:0}
/* Feature 2: tracked-deadline list on the Check tab. Reuses .case's raised
   surface and the same crit/soon color logic as the results screen's own
   deadline clock -- one urgency vocabulary across the app, not a second one
   invented for this list. */
#saved-cases{margin-bottom:22px}
#saved-cases h3{font-size:13px;text-transform:uppercase;letter-spacing:.06em;
  color:var(--muted);margin:0 0 12px}
.saved-case-row{display:flex;align-items:center;justify-content:space-between;gap:12px}
.saved-case-label{font-size:14.5px;font-weight:600;color:var(--ink)}
.saved-case-days{font-size:13.5px;color:var(--body);margin-top:2px}
.saved-case-days.crit{color:var(--deadline);font-weight:600}
.saved-case-days.soon{color:var(--warn);font-weight:600}
.saved-case .hint{margin:8px 0 0}
.track-cta{margin-top:16px}
.track-cta .hint{margin:8px 0 0}
pre.letter{white-space:pre-wrap;font:13.5px/1.7 ui-monospace,SFMono-Regular,Menlo,monospace;
  background:var(--card);border:1px solid var(--line);border-radius:11px;padding:22px;
  color:var(--ink);max-height:460px;overflow:auto}
.disc{font-size:13px;color:var(--muted);border-top:1px solid var(--line);
  padding-top:18px;margin-top:34px}
.hidden{display:none}
.spin{text-align:center;padding:46px;color:var(--muted)}
/* Deliberately NOT red -- a network hiccup or a required field isn't a
   deadline, and --deadline is reserved for the one thing that actually is. */
.err{background:var(--card);border:1px solid var(--line);color:var(--ink);
  padding:14px 18px;border-radius:10px}
#formwrap{background:var(--card);border:1px solid var(--line);border-radius:14px;
  padding:26px;margin:18px 0}
.choice-row{display:flex;gap:12px;margin-top:4px}
.choice{flex:1;min-height:64px;padding:16px;border:2px solid var(--border);
  border-radius:12px;background:var(--card);font:inherit;font-weight:700;font-size:16px;
  cursor:pointer;text-align:center;color:var(--ink)}
.choice[aria-pressed="true"]{border-color:var(--accent);background:var(--accent-soft);
  color:var(--accent)}
.opt{font-weight:400;color:var(--muted);text-transform:none;letter-spacing:0}
.beta-tag{display:inline-block;font-size:10.5px;font-weight:700;letter-spacing:.05em;
  text-transform:uppercase;color:var(--accent);background:var(--accent-soft);
  padding:2px 7px;border-radius:5px;margin-left:6px;vertical-align:1px}
.letter-actions{display:flex;align-items:center;gap:12px;margin-top:10px;flex-wrap:wrap}
.upload-btn{display:inline-flex;align-items:center;min-height:44px;padding:9px 16px;
  border:1px solid var(--border);border-radius:9px;font-size:14px;font-weight:600;
  color:var(--ink);cursor:pointer;background:var(--card)}
.upload-btn:hover{border-color:var(--accent);color:var(--accent)}
details.optional-details{margin:22px 0;border-top:1px solid var(--line);padding-top:18px}
details.optional-details summary{cursor:pointer;font-weight:600;color:var(--ink);
  font-size:14.5px}

/* -- results-page sections: collapsible, so the page reads what to do ->
   deadline -> odds -> everything else, instead of one long undifferentiated
   scroll. The Appeal Builder opens by default -- it's the point of the
   product, not something to bury again. -- */
/* Feature 0: sections are raised cards now too, not a flat collapsible
   list -- same reasoning as .case above. Consistent with everything else
   on a grouped-gray canvas being a white surface with real elevation. */
details.section{background:var(--card);border:1px solid var(--line);border-left-width:4px;
  border-radius:16px;padding:6px 20px;margin-bottom:14px;
  box-shadow:0 1px 2px rgba(17,17,19,.04),0 14px 28px -20px rgba(17,17,19,.28)}
details.section:last-child{margin-bottom:0}
/* The product owner, 2026-09-02: "different colors not all just teal." The 10 Appeal
   Builder sections are the most-scrolled-through screen in the app, so a
   repeating 4-hue cycle down their left edge is where real, visible color
   variety pays off most for the least risk -- purely decorative
   categorization (which section you're looking at), not a status signal,
   so it's safe to draw from the same --good/--warn/--pink family already
   used (narrowly) for bottom-nav tab identity elsewhere in this file,
   without implying "this section is favorable" the way those tokens do
   when they appear on the actual results screen. */
details.section:nth-of-type(4n+1){border-left-color:var(--accent)}
details.section:nth-of-type(4n+2){border-left-color:var(--good)}
details.section:nth-of-type(4n+3){border-left-color:var(--warn)}
details.section:nth-of-type(4n+4){border-left-color:var(--pink)}
details.section summary{cursor:pointer;list-style:none;display:flex;
  align-items:center;justify-content:space-between;min-height:44px}
details.section summary::-webkit-details-marker{display:none}
details.section summary h3{margin:0}
details.section summary .chev{color:var(--muted);transition:transform 180ms ease}
details.section[open] summary .chev{transform:rotate(90deg)}
details.section[open]{padding-bottom:20px}

.completeness{margin:18px 0 22px}
.completeness-label{font-size:14px;font-weight:600;color:var(--ink);margin-top:8px}
.evidence-item{padding:16px 0;border-top:1px solid var(--line)}
.evidence-item:first-child{border-top:0;padding-top:0}
.evidence-item-text{font-size:15px;color:var(--ink);margin-bottom:10px;line-height:1.5}
.evidence-tri{display:flex;gap:8px}
.evidence-tri button{flex:1;min-height:44px;padding:0 10px;border:1px solid var(--border);
  border-radius:8px;background:var(--card);color:var(--body);font:inherit;font-size:13.5px;
  font-weight:600;cursor:pointer}
.evidence-tri button[aria-pressed="true"][data-val="yes"]{background:var(--good-soft);
  border-color:var(--good);color:var(--good)}
.evidence-tri button[aria-pressed="true"][data-val="no"]{background:var(--warn-soft);
  border-color:var(--warn);color:var(--warn)}
.evidence-tri button[aria-pressed="true"][data-val="unsure"]{background:var(--accent-soft);
  border-color:var(--accent);color:var(--accent)}
.evidence-howto{margin-top:10px;padding:10px 12px;background:var(--accent-soft);
  border-radius:8px;font-size:13.5px;color:var(--body);line-height:1.5}
.note-box{margin-top:14px;padding:10px 12px;background:var(--accent-soft);border-radius:8px;
  font-size:13.5px;color:var(--body);line-height:1.5}
.section-complete{font-size:13px;color:var(--muted);margin:6px 0 14px}
.citation-list{display:flex;flex-direction:column;gap:12px}
#print-area{position:absolute;left:-9999px;top:0}
@media print{
  body *{visibility:hidden}
  #print-area,#print-area *{visibility:visible}
  #print-area{position:absolute;left:0;top:0;width:100%}
}
/* ---------------------------------------------------------------------
   Navigation: top tabs on desktop, bottom bar on mobile. Same five
   destinations either way -- this is a responsive swap, not two features.
   Both carry real elevation now (Feature 0): the bar itself is a raised
   surface, and the active destination sits on its own raised pill rather
   than just a color change. */
.topbar{display:flex;align-items:center;justify-content:space-between;
  max-width:760px;margin:0 auto;padding:14px 20px;gap:16px;
  background:var(--card);border-radius:0 0 18px 18px;
  box-shadow:0 1px 0 var(--line),0 10px 24px -18px rgba(17,17,19,.25)}
.tabs{display:flex;gap:4px;padding:4px;background:var(--bg);border-radius:12px}
.tab{display:flex;align-items:center;min-height:44px;padding:0 14px;
  border-radius:9px;font-weight:600;font-size:14px;color:var(--muted);
  text-decoration:none;font-family:var(--font-sans)}
.tab:hover{color:var(--ink)}
.tab[aria-current="page"]{color:var(--ink);background:var(--card);
  box-shadow:0 1px 2px rgba(17,17,19,.06),0 6px 14px -8px rgba(17,17,19,.28)}
/* Desktop tab identity colors, matching the phone's bottom bar (same tokens, so dark
   and colorblind modes follow for free). The color is a bar drawn as a BACKGROUND layer
   in reserved padding under the label, so it can never sit on top of the words, even if
   a label wraps to two lines. Dim when idle, full color when active, plus a tinted pill
   behind the active tab. Text stays --muted/--ink so it keeps its own contrast. */
.tab{--tab-pad:14px;padding-bottom:5px;
  background-image:linear-gradient(var(--tab-dim,var(--line)),var(--tab-dim,var(--line)));
  background-repeat:no-repeat;background-size:calc(100% - 2 * var(--tab-pad)) 3px;
  background-position:center calc(100% - 1px)}
.tab.t-check{--tab-dim:var(--accent);--tab-full:var(--accent);--tab-soft:var(--accent-soft)}
.tab.t-build{--tab-dim:var(--nav-build-dim);--tab-full:var(--good);--tab-soft:var(--good-soft)}
.tab.t-explore{--tab-dim:var(--nav-explore-dim);--tab-full:var(--info);--tab-soft:var(--info-soft)}
.tab.t-community{--tab-dim:var(--nav-community-dim);--tab-full:var(--warn);--tab-soft:var(--warn-soft)}
.tab.t-findhelp{--tab-dim:var(--nav-findhelp-dim);--tab-full:var(--pink);--tab-soft:var(--pink-soft)}
/* Active tab: filled with its full identity color and white letters (--accent-contrast is
   white in light mode and near-black in dark mode, where the identity colors are light, so
   the letters are always readable). The filled pill is the indicator, so no bar under it. */
.tab[aria-current="page"]{background-color:var(--tab-full,var(--accent));background-image:none;
  color:var(--accent-contrast)}
.icon-btn{display:flex;align-items:center;justify-content:center;width:44px;height:44px;
  padding:0;border-radius:12px;border:0;background:var(--card);color:var(--ink);
  cursor:pointer;flex-shrink:0;box-shadow:0 1px 2px rgba(17,17,19,.05),0 6px 14px -10px rgba(17,17,19,.3)}
.icon-btn:hover{color:var(--accent);box-shadow:0 1px 2px rgba(17,17,19,.08),0 8px 18px -8px rgba(17,17,19,.35)}
/* Reported hard to see on a real phone in both themes -- the icon had no
   explicit size (it was stretching to fill the full 44px button with no
   breathing room) and a 2px stroke that got lost against the topbar at a
   glance. Explicit size + bolder stroke, still using --ink so it stays the
   correct opposite-of-background color in both themes, not a fixed color
   that would break if the theme changes. */
.icon-btn svg{width:22px;height:22px;stroke-width:2.5}
/* Feature 5: only ever visible with advocate mode on -- see
   applyAdvocateModeUI(). A quiet status strip, not a second topbar. */
#advocate-banner{max-width:760px;margin:10px auto 0;padding:9px 20px;
  display:flex;align-items:center;justify-content:space-between;gap:12px;
  background:var(--accent-soft);color:var(--ink);font-size:13.5px;font-weight:600}
#advocate-banner.hidden{display:none}
#advocate-banner a{color:var(--ink);text-decoration:underline;min-height:44px;
  display:inline-flex;align-items:center}
.bottomnav{display:none}
@media(max-width:680px){
  .topbar .tabs{display:none}
  /* z-index 1500, not 20: same bug class as the Settings modal above (see
     that comment) -- Leaflet's own panes/controls go up to z-index 1000,
     so the fixed bottom nav needs to clear that ceiling too or the Find
     Help map's tiles/zoom controls scroll on top of it instead of staying
     under it. Kept below Settings' 2000+ so that invariant still holds. */
  .bottomnav{display:flex;position:fixed;left:0;right:0;bottom:0;background:var(--card);
    border-top:1px solid var(--line);z-index:1500;box-shadow:0 -8px 24px -18px rgba(17,17,19,.3);
    padding-bottom:max(6px, env(safe-area-inset-bottom))}
  .bottomnav a{flex:1;display:flex;flex-direction:column;align-items:center;
    justify-content:center;gap:3px;min-height:56px;padding:8px 4px 6px;text-decoration:none;
    color:var(--muted);font-size:11px;font-weight:500;font-family:var(--font-sans)}
  .bottomnav a .navicon{display:flex;align-items:center;justify-content:center;
    width:40px;height:26px;border-radius:10px}
  .bottomnav a[aria-current="page"]{color:var(--ink);font-weight:600}
  .bottomnav a[aria-current="page"] .navicon{background:var(--accent-soft)}
  .bottomnav svg{width:21px;height:21px}
  /* Per-tab identity color, always visible (not just on tap), matching the
     approved mockup. Dimmed tints below are hand-computed to clear the 3:1
     WCAG floor for meaningful graphical objects -- a straight opacity-based
     dim (as in the static mockup) fails that floor for these hues, so the
     icon (3:1) carries the identity color while the text label stays
     --muted/--ink (4.5:1 text floor) rather than tinted per tab.
     2026-08-18, the product owner's explicit reassignment (icons only, not the text
     labels): Community takes the amber Explore used to carry, Explore
     moves to a new blue (--info), Find Help gets a new pink (--pink) --
     see the --info/--pink definitions in :root for why those are new,
     dedicated tokens rather than reusing --good/--warn/--deadline. */
  .bottomnav a.t-build .navicon{color:var(--nav-build-dim)}
  .bottomnav a.t-explore .navicon{color:var(--nav-explore-dim)}
  .bottomnav a.t-community .navicon{color:var(--nav-community-dim)}
  .bottomnav a.t-findhelp .navicon{color:var(--nav-findhelp-dim)}
  .bottomnav a[aria-current="page"]::after{content:'';display:block;width:4px;
    height:4px;border-radius:50%;margin-top:2px}
  .bottomnav a[aria-current="page"].t-build .navicon{color:var(--good);background:var(--good-soft)}
  .bottomnav a[aria-current="page"].t-build::after{background:var(--good)}
  .bottomnav a[aria-current="page"].t-explore .navicon{color:var(--info);background:var(--info-soft)}
  .bottomnav a[aria-current="page"].t-explore::after{background:var(--info)}
  .bottomnav a[aria-current="page"].t-community .navicon{color:var(--warn);background:var(--warn-soft)}
  .bottomnav a[aria-current="page"].t-community::after{background:var(--warn)}
  .bottomnav a[aria-current="page"].t-findhelp .navicon{color:var(--pink);background:var(--pink-soft)}
  .bottomnav a[aria-current="page"].t-findhelp::after{background:var(--pink)}
  /* 2026-09-05, the product owner's explicit layout: Check is "the main feature," raised
     above the bar in a filled teal circle with a white icon, like the
     center action button pattern other apps use (he named Too Good To Go).
     Unlike the other four tabs it never dims/changes on tap -- it's a
     constant, prominent anchor, not a normal tab -- so it's pulled out of
     the shared per-tab dim/active rules above entirely rather than added
     to them. Text label hidden: a floating label below a raised circle
     reads as detached from it, and none of the reference apps he pointed
     at label their raised center button either. Order in the HTML itself
     was changed to match his layout call (least-used two on the far
     corners, Explore directly left since it's the other core
     "informational" tab most tied to Check's own function -- flagged as
     my own judgment call, not something he specified, easy to swap if
     wrong), Build directly right as he explicitly asked. */
  .bottomnav a.t-check{flex:0 0 64px;min-height:64px;position:relative;top:-18px;
    border-radius:50%;background:var(--accent);
    box-shadow:0 6px 16px -4px rgba(17,17,19,.4),0 2px 6px rgba(17,17,19,.22);
    justify-content:center;padding:0}
  .bottomnav a.t-check span:not(.navicon){display:none}
  .bottomnav a.t-check .navicon{width:auto;height:auto;background:transparent}
  .bottomnav a.t-check svg{width:26px;height:26px;stroke-width:2.5;color:var(--accent-contrast)}
  .bottomnav a[aria-current="page"].t-check{
    box-shadow:0 8px 20px -4px rgba(17,17,19,.45),0 2px 6px rgba(17,17,19,.28)}
  body{padding-bottom:64px}
}

/* -- settings panel: simple centered dialog, not a whole new route -- */
/* z-index 2000+: a real bug found live -- Leaflet's own panes/controls go
   up to z-index 1000 (leaflet.css), so opening Settings while on Find
   Help left the live map's tiles and zoom controls rendering on top of
   the modal. Settings needs to beat the highest thing on any screen it
   can be opened from, not just look right in isolation. */
#settings-backdrop{position:fixed;inset:0;background:rgba(33,30,26,.4);z-index:2000}
#settings-panel{position:fixed;top:50%;left:50%;transform:translate(-50%,-50%);
  width:min(92vw,480px);max-height:85vh;overflow:auto;background:var(--card);
  border-radius:16px;padding:28px;z-index:2001;box-shadow:0 20px 60px rgba(33,30,26,.25)}
#settings-panel h2{margin-bottom:.2em}
#settings-panel h3{margin-top:24px}
#settings-panel h3:first-of-type{margin-top:20px}
.panel-close{position:absolute;top:16px;right:16px}

@media(max-width:620px){
  h1{font-size:29px}
  .clock-num{font-size:56px}
  .gauge .num{font-size:52px}
  header{padding:36px 0 22px}
}
</style></head><body>
<div id="app">
<div class="topbar">
  <a href="#check" class="brand"><span class="logo-mark" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg"><path d="M4.5 12.5l5 5.5L19.5 6" stroke="currentColor" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round"/></svg></span>Recourse</a>
  <nav class="tabs" aria-label="Main">
    <a href="#check" class="tab t-check" data-view="check" data-i18n="nav_check">Check a denial</a>
    <a href="#build" class="tab t-build" data-view="build" data-i18n="nav_build">Build my appeal</a>
    <a href="#explore" class="tab t-explore" data-view="explore" data-i18n="nav_explore">Explore &amp; Rights</a>
    <a href="#community" class="tab t-community" data-view="community" data-i18n="nav_community">Community</a>
    <a href="#findhelp" class="tab t-findhelp" data-view="findhelp" data-i18n="nav_findhelp">Find help</a>
  </nav>
  <button type="button" class="icon-btn" id="settings-btn" aria-haspopup="dialog"
    aria-label="Settings">
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
      stroke-linecap="round" aria-hidden="true">
      <path d="M4 7h16"></path>
      <path d="M4 12h16"></path>
      <path d="M4 17h16"></path>
    </svg>
  </button>
</div>

<div id="advocate-banner" class="hidden">
  <span id="advocate-banner-text"></span>
  <a href="#caseload" data-i18n="advocate_view_caseload">View caseload</a>
</div>

<div class="wrap">
<main>

<section id="view-check" class="view">
  <header style="padding:24px 0 10px">
    <h1 class="view-h1" tabindex="-1" data-i18n="check_h1">Check your denial</h1>
    <p class="hint" style="font-size:14.5px;margin-bottom:0" data-i18n="check_subhead">A few questions.
    Then your deadline, your odds, and a draft letter.</p>
  </header>

  __WORKED_EXAMPLE__

  <div id="saved-cases" class="hidden"></div>

<div id="formwrap">
  <form id="form">

    <div class="field">
      <label for="cat" id="cat-field-anchor"><span data-i18n="check_cat_label">Type of care</span> <span class="hint" style="display:inline;font-weight:400" data-i18n="check_cat_starthere">(start here)</span></label>
      <p class="hint" data-i18n="check_cat_hint">Gets you a real number. Everything after just sharpens it.</p>
      <select id="cat"><option value="" data-i18n="check_choose">Choose…</option></select>
      <div id="instant-estimate" class="hidden case" style="margin-top:12px"></div>
    </div>

    <div class="field hidden" id="othersub-field">
      <label for="othersub"><span data-i18n="check_othersub_label">What kind of service was this, more specifically?</span> <span class="opt" data-i18n="check_optional">(optional)</span></label>
      <p class="hint" data-i18n="check_othersub_hint">Sharpens your odds and evidence tips beyond the generic "Other" guidance.</p>
      <select id="othersub"><option value="" data-i18n="check_othersub_notlisted">Not listed / prefer not to say</option></select>
    </div>

    <p class="hint" style="margin:22px 0 4px" data-i18n="check_rest_optional">The rest is optional.</p>

    <div class="field">
      <label for="letter" data-i18n="check_letter_label">Your denial letter</label>
      <p class="hint"><span data-i18n="check_letter_hint">Paste the text, upload a PDF, or take a photo. Photos are
      read entirely on your device, never uploaded.</span> <span class="beta-tag" data-i18n="check_beta">Beta</span></p>
      <textarea id="letter" placeholder="Paste the text of your denial letter here…" data-i18n-placeholder="check_letter_placeholder"></textarea>
      <div class="letter-actions">
        <label class="upload-btn" for="letter-file" data-i18n="check_upload_btn">Upload or photograph your letter</label>
        <input type="file" id="letter-file" accept="application/pdf,image/*" class="hidden">
        <span class="hint" id="letter-status" style="margin:0" role="status" aria-live="polite"></span>
      </div>
    </div>

    <div class="field">
      <label for="denial" data-i18n="check_denial_label">What reason did your plan give?</label>
      <p class="hint" data-i18n="check_denial_hint">The most important question. Use your letter's exact wording.</p>
      <select id="denial">
        <option value="" data-i18n="check_denial_choose">Choose the closest match…</option>
        <option value="medical_necessity" data-i18n="check_denial_opt_necessity">"Not medically necessary" or "does not meet clinical criteria"</option>
        <option value="level_of_care" data-i18n="check_denial_opt_loc">"Lower level of care" / inpatient vs. observation</option>
        <option value="experimental" data-i18n="check_denial_opt_experimental">"Experimental" or "investigational"</option>
        <option value="not_covered_benefit" data-i18n="check_denial_opt_notcovered">"Not a covered benefit" / excluded by the plan</option>
        <option value="out_of_network" data-i18n="check_denial_opt_oon">Out-of-network or surprise billing</option>
        <option value="coding_error" data-i18n="check_denial_opt_coding">A billing or coding problem</option>
        <option value="admin_error" data-i18n="check_denial_opt_admin">I was given wrong information / an administrative issue</option>
      </select>
    </div>

    <div class="row">
      <div class="field">
        <label for="state" data-i18n="check_state_label">What state are you in?</label>
        <select id="state"><option value="" data-i18n="check_notsure">Not sure</option></select>
      </div>
      <div class="field">
        <label for="plan" data-i18n="check_plan_label">What kind of plan do you have?</label>
        <select id="plan">
          <option value="unknown" data-i18n="check_notsure">Not sure</option>
          <option value="medicaid" data-i18n="check_plan_medicaid">Medicaid</option>
          <option value="mltc" data-i18n="check_plan_mltc">Managed long-term care</option>
          <option value="chip" data-i18n="check_plan_chip">CHIP</option>
          <option value="medicare_advantage" data-i18n="check_plan_ma">Medicare Advantage</option>
          <option value="marketplace" data-i18n="check_plan_marketplace">Marketplace / ACA plan</option>
          <option value="employer_fully_insured" data-i18n="check_plan_employer">Through an employer</option>
          <option value="employer_self_funded" data-i18n="check_plan_selffunded">Through an employer (self-funded)</option>
        </select>
      </div>
    </div>

    <div class="row">
      <div class="field">
        <label for="internal" data-i18n="check_internal_label">Have you already appealed directly to your plan?</label>
        <select id="internal">
          <option value="" data-i18n="check_notsure">Not sure</option>
          <option value="no" data-i18n="check_internal_no">No, not yet</option>
          <option value="yes" data-i18n="check_internal_yes">Yes, and they denied it again</option>
        </select>
      </div>
      <div class="field hidden" id="ddate-field">
        <label for="ddate" data-i18n="check_ddate_label">Date of their most recent written denial</label>
        <p class="hint" data-i18n="check_ddate_hint">Starts your clock.</p>
        <input type="date" id="ddate">
      </div>
    </div>

    <div class="field">
      <label for="desc" data-i18n="check_desc_label">Describe what happened, in your own words</label>
      <p class="hint" data-i18n="check_desc_hint">What was requested, what the plan said, what evidence you have.</p>
      <textarea id="desc" maxlength="__MAX_DESCRIPTION_CHARS__" placeholder="Example: My 4-year-old has level 3 autism and has been getting 40 hours a week of ABA. The plan denied continuing it, saying she has no problem behaviors. We have progress reports and session data showing she regressed when services stopped." data-i18n-placeholder="check_desc_placeholder"></textarea>
    </div>

    <div class="field">
      <label id="urgent-label"><span data-i18n="check_urgent_label">Would waiting for a decision seriously harm your health?</span>
        <span class="opt" data-i18n="check_optional">(optional)</span></label>
      <div class="choice-row" role="group" aria-labelledby="urgent-label">
        <button type="button" class="choice" id="urgent-yes" aria-pressed="false" data-i18n="check_urgent_yes">Yes, this is urgent</button>
        <button type="button" class="choice" id="urgent-no" aria-pressed="false" data-i18n="check_urgent_no">No, not urgent</button>
      </div>
    </div>

    <details class="optional-details">
      <summary data-i18n="check_agesex_summary">Optional: patient age and sex (helps us match closer cases)</summary>
      <div class="row" style="margin-top:16px">
        <div class="field">
          <label for="age" data-i18n="check_age_label">Patient age</label>
          <select id="age"><option value="" data-i18n="check_prefernotsay">Prefer not to say</option>
            <option>0-10</option><option>11-20</option><option>21-30</option>
            <option>31-40</option><option>41-50</option><option>51-64</option>
            <option>65+</option></select>
        </div>
        <div class="field">
          <label for="sex" data-i18n="check_sex_label">Patient sex</label>
          <select id="sex"><option value="" data-i18n="check_prefernotsay">Prefer not to say</option>
            <option data-i18n="check_sex_female">Female</option><option data-i18n="check_sex_male">Male</option><option data-i18n="check_sex_other">Other</option></select>
        </div>
      </div>
    </details>

    <button type="submit" id="go" data-i18n="check_submit">See what my options are</button>
  </form>
</div>

<div id="loading" class="spin hidden" role="status" aria-live="polite" data-i18n="check_loading">Comparing your situation against 103,606 real decisions…</div>
<div id="out" tabindex="-1"></div>

<p class="disc" id="disc"></p>
<p class="disc"><a href="#about" data-i18n="footer_about_link">About Recourse and where the data comes from</a></p>
</section>

<section id="view-build" class="view hidden">
  <header style="padding:24px 0 10px">
    <h1 class="view-h1" tabindex="-1" data-i18n="build_h2">Build your appeal</h1>
    <p class="hint" style="font-size:14.5px" data-i18n="build_subhead">A real appeal
    has ten parts, not one checklist. Confirm what you have, and your letter builds
    itself.</p>
  </header>
  <div id="build-empty" class="case">
    <p data-i18n="build_empty_body">Check a denial first. Your appeal builder will
    be ready here.</p>
    <p class="hint" style="margin:14px 0 8px"><span data-i18n="build_scan_hint">Have the letter? Scan it and we'll
    fill in what we can find.</span> <span class="beta-tag" data-i18n="check_beta">Beta</span></p>
    <div class="letter-actions" style="margin-bottom:14px">
      <label class="upload-btn" for="build-letter-file" data-i18n="build_scan_btn">Scan your denial letter</label>
      <input type="file" id="build-letter-file" accept="application/pdf,image/*" class="hidden">
      <span class="hint" id="build-letter-status" style="margin:0" role="status" aria-live="polite"></span>
    </div>
    <p class="hint" style="margin:14px 0 8px" data-i18n="build_import_intro">Already started on another device?</p>
    <div class="letter-actions" style="margin-bottom:14px">
      <label class="upload-btn" for="case-file-input" data-i18n="build_import">Import case file</label>
      <input type="file" id="case-file-input" accept="application/json" class="hidden">
      <span class="hint" id="case-file-status" style="margin:0" role="status" aria-live="polite"></span>
    </div>
    <a class="ghost ib-goto-check" href="#check" data-i18n="build_empty_cta"
      style="display:inline-block;padding:11px 18px;border:1px solid var(--border);
      border-radius:9px;text-decoration:none;color:var(--body);min-height:44px;
      line-height:22px">Check a denial</a>
  </div>
  <div id="build-content" class="hidden"></div>
</section>

<section id="view-explore" class="view hidden">
  <header style="padding:24px 0 10px">
    <h1 class="view-h1" tabindex="-1" data-i18n="explore_h1">Explore the data</h1>
    <p class="hint" style="font-size:14.5px" data-i18n="explore_subhead">All 103,606 published decisions
    this tool is built on, no competitor lets you see the underlying data.</p>
  </header>
  <div class="stat" id="stat"></div>
  <p class="hint" id="statnote"></p>

  <hr class="rule">
  <div class="chart-head">
    <h2 class="subhead" style="margin:0" data-i18n="explore_chart_category">Overturn rate by type of care</h2>
    <div class="chart-sort" role="group" aria-label="Sort categories by">
      <button type="button" class="chip" id="sort-n" aria-pressed="true" data-i18n="explore_sort_common">Most common</button>
      <button type="button" class="chip" id="sort-rate" aria-pressed="false" data-i18n="explore_sort_highest">Highest odds</button>
    </div>
  </div>
  <p class="hint" id="cat-caption"></p>
  <div id="chart-category"></div>

  <hr class="rule">
  <h2 class="subhead" data-i18n="explore_chart_trend">The trend, 2001–2026</h2>
  <p class="hint" id="year-caption"></p>
  <div id="chart-year"></div>

  <hr class="rule">
  <h2 class="subhead" data-i18n="explore_chart_coverage">Overturn rate by type of coverage</h2>
  <p class="hint" id="coverage-caption"></p>
  <div id="chart-coverage"></div>

  <hr class="rule">
  <h2 class="subhead" data-i18n="explore_chart_castate">California vs. New York</h2>
  <p class="hint" id="state-caption"></p>
  <div id="chart-state"></div>

  <hr class="rule">
  <h2 class="subhead" data-i18n="explore_map_h2">Your deadline and process, all 56 jurisdictions</h2>
  <p class="hint" data-i18n="explore_map_intro">Green shading is a real overturn rate (California and New
  York only. Elsewhere, no outcome data exists yet). Every state has real
  deadline data below; outage-affected states are marked in red.</p>
  <div class="map-legend">
    <span><i class="map-swatch good"></i> <span data-i18n="explore_map_legend_good">Overturn data (CA/NY)</span></span>
    <span><i class="map-swatch outage"></i> <span data-i18n="explore_map_legend_outage">Federal outage</span></span>
    <span><i class="map-swatch neutral"></i> <span data-i18n="explore_map_legend_neutral">No outcome data</span></span>
  </div>
  <div id="state-map-wrap">
    <svg id="state-map" viewBox="0 0 975 610" role="img" aria-label="Map of the United States, click or tab to a state for its filing deadline"></svg>
  </div>
  <div id="state-map-detail" class="case hidden" role="status" aria-live="polite"></div>
  <details class="section" style="margin-top:14px">
    <summary><h3 data-i18n="explore_map_table_toggle">See this as a table instead</h3><svg class="chev" width="18" height="18" viewBox="0 0 24 24" fill="none"
      stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"
      aria-hidden="true"><path d="M9 18l6-6-6-6"></path></svg></summary>
    <div id="state-map-table"></div>
  </details>
  <p class="hint" style="margin-top:10px" data-i18n="explore_map_territories_note">Puerto Rico, Guam, American Samoa,
  the Northern Mariana Islands, and the U.S. Virgin Islands don't have a
  standard place on this map projection. Find them in the table above.</p>

  <div class="case hidden" id="verified-insurer" style="margin-top:28px"></div>
  <p class="hint" style="margin-top:14px" data-i18n="explore_insurer_note">Every other insurer name in this
  corpus, and every reviewer organization, is still an unverified merge or
  an uncontrolled comparison. Neither is shown until that's checked.</p>

  <hr class="rule">
  <header style="padding:10px 0">
    <h2 data-i18n="explore_rights_h2">Know your rights</h2>
    <p class="hint" style="font-size:14.5px" data-i18n="explore_rights_subhead">Useful even if you never run an
    assessment. The same facts Check a Denial uses, laid out on their own.</p>
  </header>

  <h3 data-i18n="explore_ladder_h3">The three-step ladder</h3>
  <p data-i18n="explore_ladder_intro">Every denial follows the same escalation path. Most people quit at step
  zero. That's the single biggest reason denials stand.</p>
  <ol class="steps">
    <li><b data-i18n="explore_ladder1_b">The denial.</b> <span data-i18n="explore_ladder1_rest">Your plan denies, delays, or modifies a requested
    service. Common stated reasons: not medically necessary, experimental or
    investigational, out of network, or not covered.</span></li>
    <li><b data-i18n="explore_ladder2_b">Internal grievance, with the insurer.</b> <span data-i18n="explore_ladder2_rest">You file a complaint
    with your own plan. This step is usually mandatory before you can
    escalate, but not always: many states let you skip straight to external
    review for experimental/investigational denials or genuinely urgent
    cases.</span></li>
    <li><b data-i18n="explore_ladder3_b">External review, independent, and binding.</b> <span data-i18n="explore_ladder3_rest">If the plan says
    no again, an outside reviewer decides, and if they rule in your favor,
    the plan is legally required to cover it and cannot appeal that
    decision. This is the step Recourse is built around.</span></li>
  </ol>

  <hr class="rule">
  <h3 data-i18n="explore_appealable_h3">What's appealable, and what isn't</h3>
  <ul class="clean">
    <li><b data-i18n="explore_appealable1_b">Appealable by external review:</b> <span data-i18n="explore_appealable1_rest">"not medically necessary,"
    "experimental or investigational," and "lower level of care" denials. These are clinical judgment calls, exactly what an outside reviewer has
    authority to overturn.</span></li>
    <li><b data-i18n="explore_appealable2_b">Not an external-review case:</b> <span data-i18n="explore_appealable2_rest">billing/coding errors (call the
    provider's billing department, not the insurer), being given wrong
    information (file a grievance and a regulator complaint instead), and
    flat plan exclusions (a reviewer can't add coverage your plan document
    excludes).</span></li>
    <li><b data-i18n="explore_appealable3_b">Its own federal process:</b> <span data-i18n="explore_appealable3_rest">out-of-network and surprise bills go
    through the No Surprises Act, not medical review.</span></li>
  </ul>
  <p class="hint" data-i18n="explore_appealable_hint">Recourse's Check tab runs this exact routing logic on your
  actual denial and tells you which of these you're in.</p>

  <hr class="rule">
  <h3 data-i18n="explore_erisa_h3">Your rights under ERISA</h3>
  <p data-i18n="explore_erisa_intro">If your coverage is through a self-funded employer plan (roughly
  two-thirds of people with employer coverage), your state's regulator
  doesn't oversee it, but you still have binding federal appeal rights, and
  you're entitled to demand three things from your plan in writing:</p>
  <ol class="steps">
    <li data-i18n="explore_erisa_li1">The specific clinical rationale for the denial, applied to your
    actual medical circumstances.</li>
    <li data-i18n="explore_erisa_li2">A copy of the internal rule, guideline, or clinical criteria the
    plan relied on.</li>
    <li data-i18n="explore_erisa_li3">A description of exactly what additional information would get the
    claim approved.</li>
  </ol>
  <p class="hint" data-i18n="explore_erisa_hint">If the plan doesn't provide these, that failure is itself
  grounds for overturning the denial on appeal.</p>

  <hr class="rule">
  <h3 data-i18n="explore_deadlines_h3">Filing deadlines by state</h3>
  <p class="hint" data-i18n="explore_deadlines_hint">Only California and New York are individually verified.
  Everywhere else uses the conservative federal four-month floor. Your
  denial letter's own date is always authoritative.</p>
  <div style="overflow-x:auto">__STATE_DEADLINE_TABLE__</div>

  <div class="ferp"><b data-i18n="explore_ferp_important">Important. Live as of July 2026</b>__FERP_OUTAGE_NOTICE__</div>

  <hr class="rule">
  <h3 data-i18n="explore_medicaid_h3">If you're on Medicaid</h3>
  <p data-i18n="explore_medicaid_p">Federal law prohibits providers from billing a Medicaid beneficiary for
  covered services, even when a plan denies the claim. This is usually
  settled between the hospital and the plan without you. If care was
  refused going forward, not just a past claim disputed, that's appealable.</p>

  <hr class="rule">
  <p><a href="#check" class="ghost" style="display:inline-flex" data-i18n="explore_check_own_denial">Check your own denial &rarr;</a></p>
</section>

<section id="view-findhelp" class="view hidden">
  <header style="padding:24px 0 10px">
    <h1 class="view-h1" tabindex="-1" data-i18n="findhelp_h1">Find help</h1>
    <p class="hint" style="font-size:14.5px" data-i18n="findhelp_subhead">Find your state's regulator, free counseling, and ways to cut a bill or the price of a medicine, whether or not you're appealing anything right now.</p>
  </header>

  <div id="findhelp-map-wrap">
    <div id="findhelp-map" role="application"
      aria-label="Map of state insurance regulator contacts. Click a pin for that state's contact info, or use the state selector below instead."></div>
  </div>
  <p class="hint" style="margin:8px 0 20px" data-i18n="findhelp_map_note">The map loads its tiles from OpenStreetMap. Nothing about your case is sent with that request. The selector below shows the same information if you'd rather skip the map.</p>

  <div class="field">
    <button type="button" class="ghost" id="detect-state-btn" style="padding:11px 18px;
      border:1px solid var(--border);border-radius:9px" data-i18n="findhelp_detect_btn">Detect my state automatically</button>
    <p class="hint" id="detect-status" style="margin-top:8px" role="status" aria-live="polite"></p>
  </div>

  <div class="field">
    <label for="fh-state" data-i18n="findhelp_state_label">Or choose your state</label>
    <select id="fh-state"><option value="" data-i18n="check_choose">Choose…</option></select>
  </div>

  <div id="fh-result"></div>

  <hr class="rule">
  <h2 class="subhead" data-i18n="alt_findhelp_h2">Help paying for care</h2>
  <p class="alt-intro" data-i18n="alt_findhelp_lead">Ways to cut a bill or the price of a medicine, whether or not you're appealing anything. Choose your state above to add the state-specific links.</p>
  <div id="fh-alternatives"></div>

  <hr class="rule">
  <h2 class="subhead" data-i18n="findhelp_national_h2">Always available, in every state</h2>
  <div id="fh-national"></div>
</section>

<section id="view-community" class="view hidden">
  <header style="padding:24px 0 10px">
    <h1 class="view-h1" tabindex="-1" data-i18n="community_h1">Community</h1>
    <p class="hint" style="font-size:14.5px" data-i18n="community_subhead">What happened after the review
    decision, self-reported, anonymous, structured. No other patient
    community does this.</p>
    <p class="hint"><a href="/guidelines" target="_blank" rel="noopener" data-i18n="community_guidelines_read">Read our community guidelines</a></p>
  </header>

  <div id="community-gate"></div>
  <div id="community-live" class="hidden">
    <div class="field">
      <button type="button" class="ghost" id="community-new-btn" style="padding:11px 18px;
        border:1px solid var(--border);border-radius:9px" data-i18n="community_new_btn">Report your outcome</button>
    </div>

    <form id="community-form" class="hidden">
      <div class="field">
        <label for="cr-category" data-i18n="check_cat_label">Type of care</label>
        <select id="cr-category" required><option value="" data-i18n="check_choose">Choose…</option></select>
      </div>
      <div class="field">
        <label for="cr-plan"><span data-i18n="check_plan_label">What kind of plan do you have?</span> <span class="opt" data-i18n="check_optional">(optional)</span></label>
        <select id="cr-plan">
          <option value="" data-i18n="community_plan_notsure">Not sure / prefer not to say</option>
          <option value="medicaid" data-i18n="check_plan_medicaid">Medicaid</option>
          <option value="mltc" data-i18n="check_plan_mltc">Managed long-term care</option>
          <option value="chip" data-i18n="check_plan_chip">CHIP</option>
          <option value="medicare_advantage" data-i18n="check_plan_ma">Medicare Advantage</option>
          <option value="marketplace" data-i18n="check_plan_marketplace">Marketplace / ACA plan</option>
          <option value="employer_fully_insured" data-i18n="check_plan_employer">Through an employer</option>
          <option value="employer_self_funded" data-i18n="check_plan_selffunded">Through an employer (self-funded)</option>
        </select>
      </div>
      <div class="field">
        <label for="cr-state"><span data-i18n="community_state_label">State</span> <span class="opt" data-i18n="check_optional">(optional)</span></label>
        <select id="cr-state"><option value="" data-i18n="check_prefernotsay">Prefer not to say</option></select>
      </div>
      <div class="field">
        <label for="cr-outcome" data-i18n="community_outcome_label">What happened?</label>
        <select id="cr-outcome" required>
          <option value="" data-i18n="check_choose">Choose…</option>
          <option value="won" data-i18n="community_outcome_won">Won, denial overturned</option>
          <option value="lost" data-i18n="community_outcome_lost">Lost, denial upheld</option>
          <option value="waiting" data-i18n="community_outcome_waiting">Still waiting</option>
        </select>
      </div>
      <div class="field">
        <label for="cr-days"><span data-i18n="community_days_label">How many days did it take, start to decision?</span> <span class="opt" data-i18n="check_optional">(optional)</span></label>
        <input type="number" id="cr-days" min="0" max="3650">
      </div>
      <div class="field">
        <label><span data-i18n="community_sections_label">Which parts of the Appeal Builder did you actually use?</span> <span class="opt" data-i18n="check_optional">(optional)</span></label>
        <div id="cr-sections"></div>
      </div>
      <div class="field">
        <label for="cr-freetext"><span data-i18n="community_freetext_label">What would you tell someone in your situation?</span> <span class="opt" data-i18n="community_freetext_optional">(optional, up to 500 characters)</span></label>
        <p class="hint" data-i18n="community_freetext_hint">Read by a person before it's shown to anyone else. Don't include your name, your provider's name, or anything else
        identifying.</p>
        <textarea id="cr-freetext" maxlength="500" rows="4"></textarea>
      </div>
      <div class="field">
        <label class="check">
          <input type="checkbox" id="cr-age-gate" required>
          <span data-i18n="community_agegate">I am 13 years of age or older</span>
        </label>
      </div>
      <button type="submit" data-i18n="community_submit">Submit report</button>
      <p class="hint"><span data-i18n="community_agree_prefix">By posting, you agree to our</span> <a href="/guidelines" target="_blank" rel="noopener" data-i18n="community_guidelines_link">community guidelines</a>.</p>
      <p class="hint" id="community-submit-status" role="status"></p>
    </form>

    <hr class="rule">
    <h2 class="subhead" data-i18n="community_reported_h2">Reported outcomes</h2>
    <div class="field">
      <label for="cr-filter-category" data-i18n="community_filter_label">Filter by type of care</label>
      <select id="cr-filter-category"><option value="" data-i18n="community_filter_all">All</option></select>
    </div>
    <p class="hint" id="community-aggregate"></p>
    <div id="community-list"></div>
  </div>
</section>

<section id="view-caseload" class="view hidden">
  <header style="padding:24px 0 10px">
    <h1 class="view-h1" tabindex="-1" data-i18n="caseload_h1">Your caseload</h1>
    <p class="hint" style="font-size:14.5px" data-i18n="caseload_subhead">Everyone you're helping,
    sorted by urgency. Saved on this device only.</p>
  </header>

  <div class="stat" id="caseload-stats"></div>

  <div class="chart-head" style="margin-top:20px">
    <h2 class="subhead" style="margin:0" data-i18n="caseload_sort_h2">Sort by</h2>
    <div class="chart-sort" role="group" aria-label="Sort caseload by">
      <button type="button" class="chip" id="caseload-sort-urgency" aria-pressed="true" data-i18n="caseload_sort_urgency">Urgency</button>
      <button type="button" class="chip" id="caseload-sort-label" aria-pressed="false" data-i18n="caseload_sort_client">Client</button>
      <button type="button" class="chip" id="caseload-sort-category" aria-pressed="false" data-i18n="check_cat_label">Type of care</button>
    </div>
  </div>
  <div id="caseload-list" style="margin-top:14px"></div>

  <hr class="rule">
  <p class="hint"><span data-i18n="caseload_footer_prefix">Done helping people for now? Turning this off in</span>
  <a href="#" onclick="event.preventDefault(); openSettings();" data-i18n="settings_title">Settings</a>
  <span data-i18n="caseload_footer_suffix">just hides this view. It doesn't delete your caseload.</span></p>
</section>

<section id="view-about" class="view hidden">
  <header style="padding:24px 0 10px">
    <h1 class="view-h1" tabindex="-1" data-i18n="about_h1">About Recourse</h1>
    <p class="hint" style="font-size:14.5px;margin-bottom:0" data-i18n="about_subhead">A free tool for people whose health insurance isn't covering what they need.</p>
  </header>

  <div class="case">
    <h2 class="subhead" data-i18n="about_why_h2">Why it exists</h2>
    <p style="margin:0 0 12px" data-i18n="about_why_p1">A lot of people are underinsured: they have health insurance, but it doesn't cover what they actually need. Some get a denial they could win on appeal, and most never appeal. Many don't know they're allowed to, or how long they have, or whether it's worth trying. Others hit a limit no appeal can fix, like a drug the plan excludes or a hospital bill they can't pay, and no one tells them what to do next.</p>
    <p style="margin:0" data-i18n="about_why_p2">The answers already exist. States publish the results of thousands of appeals, but not in a form a person dealing with a denial can easily use. Recourse turns those public decisions into your deadline, your odds, and a first draft of your appeal letter.</p>
  </div>

  <div class="case">
    <h2 class="subhead" data-i18n="about_data_h2">Where the data comes from</h2>
    <p style="margin:0 0 8px" data-i18n="about_data_p1">The odds come from more than 103,000 real independent medical review decisions, from 2001 to 2026, published by two states:</p>
    <ul class="clean">
      <li><a href="https://data.chhs.ca.gov/dataset/independent-medical-review-imr-determinations-trend" target="_blank" rel="noopener noreferrer">California Department of Managed Health Care, Independent Medical Review determinations</a>
        <span class="hint" style="display:block;margin:0" data-i18n="about_src_ca">Published through the state's open data portal.</span></li>
      <li><a href="https://www.dfs.ny.gov/public-appeal/search" target="_blank" rel="noopener noreferrer">New York Department of Financial Services, External Appeal database</a>
        <span class="hint" style="display:block;margin:0" data-i18n="about_src_ny">A public search of external appeal decisions.</span></li>
    </ul>
    <p style="margin:14px 0 8px" data-i18n="about_data_p2">Filing deadlines come from the federal claim rules and from each state's own rules:</p>
    <ul class="clean">
      <li><a href="https://www.law.cornell.edu/cfr/text/29/2560.503-1" target="_blank" rel="noopener noreferrer">29 CFR 2560.503-1</a>
        <span class="hint" style="display:block;margin:0" data-i18n="about_rule_erisa">The rule for employer plans.</span></li>
      <li><a href="https://www.law.cornell.edu/cfr/text/45/147.136" target="_blank" rel="noopener noreferrer">45 CFR 147.136</a>
        <span class="hint" style="display:block;margin:0" data-i18n="about_rule_aca">The rule for ACA plans.</span></li>
    </ul>
    <p style="margin:14px 0 0" data-i18n="about_data_p3">California's data is free to use for noncommercial purposes, and Recourse is free and noncommercial. Treatments are grouped into categories so similar cases can be counted together, and the excerpts you see are shortened but not reworded. Recourse isn't affiliated with or endorsed by California, New York, or either agency.</p>
  </div>

  <div class="case">
    <h2 class="subhead" data-i18n="about_does_h2">What it does</h2>
    <ul class="clean" style="margin:0">
      <li data-i18n="about_does_1">Estimates your odds from similar past decisions and shows how many cases the estimate rests on.</li>
      <li data-i18n="about_does_2">Works out your filing deadline from your state and plan type. Deadlines are estimates, and the date on your denial letter is the one that counts.</li>
      <li data-i18n="about_does_3">Lists the evidence that has mattered in similar cases, so you know what to ask your doctor for.</li>
      <li data-i18n="about_does_4">Drafts an appeal letter from a fixed template, with real excerpts from overturned cases.</li>
      <li data-i18n="alt_about_does">Points you to real help when an appeal isn't the answer, such as drug company assistance programs, hospital charity care, and low-cost clinics.</li>
      <li data-i18n="about_does_5">Keeps your progress and deadlines on your own device.</li>
      <li data-i18n="about_does_6">Reads a photo or PDF of your denial letter to fill in the form. Photos are read on your device and never uploaded. It's still in beta.</li>
    </ul>
  </div>

  <div class="case">
    <h2 class="subhead" data-i18n="about_doesnt_h2">What it doesn't do</h2>
    <ul class="clean warn" style="margin:0">
      <li data-i18n="about_doesnt_1">It isn't legal or medical advice, and it can't promise an outcome.</li>
      <li data-i18n="about_doesnt_2">It doesn't use AI to write anything. The odds come from a standard statistical model, and the letter is a template plus real quotes. An AI can make up a citation, and you'd be mailing it to your insurer under your own name.</li>
      <li data-i18n="about_doesnt_3">It only learns from California and New York decisions. Other states have their own rules and reviewers, so treat odds for other states as a rough guide.</li>
      <li data-i18n="about_doesnt_4">It doesn't store what you type in Check or Build. The only things stored are the two opt-in features described under Privacy in Settings: deadline reminders and Community reports.</li>
      <li data-i18n="about_doesnt_5">The Spanish version is a first draft and hasn't been reviewed by a professional translator yet.</li>
    </ul>
  </div>

  <div class="case __ANALYTICS_HIDDEN__">
    <h2 class="subhead" data-i18n="about_privacy_h2">Counting users</h2>
    <p style="margin:0" data-i18n="about_privacy_p">Recourse counts how many people use it and which screens they reach, using TelemetryDeck. It uses no cookies, never stores IP addresses, and never receives anything you type. There's an off switch under Privacy in Settings.</p>
  </div>

  <div class="case __CONTACT_HIDDEN__">
    <h2 class="subhead" data-i18n="about_contact_h2">Contact</h2>
    <p style="margin:0 0 8px" data-i18n="about_contact_p">Questions, corrections, and feedback are welcome.</p>
    <p style="font-weight:600;margin:0 0 8px"><a id="about-email" href="#about" data-user="__CONTACT_USER__" data-domain="__CONTACT_DOMAIN__">email</a></p>
    <p style="margin:0" data-i18n="about_contact_p2">If you work with people who are dealing with denials or bills they can't pay, we'd especially like to hear what's missing.</p>
  </div>

  <p class="hint"><a href="#check" data-i18n="about_back">Back to Check a denial</a></p>
</section>

</main>
</div>

<!-- 2026-09-05: reordered per the product owner's explicit layout call -- Check (raised,
     center) with Build directly right of it and the two least-used tabs
     (Community, Find Help) pushed to the far corners. Explore directly
     left of Check is my own judgment call, not something he specified --
     flagged in the CSS comment above, easy to swap. -->
<nav class="bottomnav" aria-label="Main">
  <a href="#community" data-view="community" class="t-community">
    <span class="navicon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
      stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"></path>
      <circle cx="9" cy="7" r="4"></circle>
      <path d="M23 21v-2a4 4 0 0 0-3-3.87"></path>
      <path d="M16 3.13a4 4 0 0 1 0 7.75"></path>
    </svg></span>
    <span data-i18n="nav_community">Community</span>
  </a>
  <a href="#explore" data-view="explore" class="t-explore">
    <span class="navicon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
      stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <path d="M3 3v18h18"></path><path d="M18.7 8l-5.1 5.1-2.8-2.8L7 14"></path>
    </svg></span>
    <span data-i18n="nav_explore_short">Explore</span>
  </a>
  <a href="#check" data-view="check" class="t-check">
    <span class="navicon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
      stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <path d="M9 11l3 3L22 4"></path>
      <path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"></path>
    </svg></span>
    <span data-i18n="nav_check_short">Check</span>
  </a>
  <a href="#build" data-view="build" class="t-build">
    <span class="navicon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
      stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <path d="M9 12l2 2 4-4"></path>
      <rect x="3" y="4" width="18" height="17" rx="2"></rect>
      <path d="M3 9h18"></path>
    </svg></span>
    <span data-i18n="nav_build_short">Build</span>
  </a>
  <a href="#findhelp" data-view="findhelp" class="t-findhelp">
    <span class="navicon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
      stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1-1.1a5.5 5.5 0 0 0-7.8 7.8l1 1L12 21l7.8-7.8 1-1a5.5 5.5 0 0 0 0-7.8z"></path>
    </svg></span>
    <span data-i18n="nav_findhelp_short">Help</span>
  </a>
</nav>
</div>

<div id="settings-backdrop" class="hidden"></div>
<div id="settings-panel" class="hidden" role="dialog" aria-modal="true" aria-labelledby="settings-title">
  <button type="button" class="ghost panel-close" id="settings-close" aria-label="Close settings" data-i18n="settings_close">Close</button>
  <h2 id="settings-title" data-i18n="settings_title">Settings</h2>
  <p class="hint" style="margin:0 0 14px"><a href="#about" id="settings-about-link" data-i18n="settings_about_link">About Recourse and where the data comes from</a></p>

  <details class="section">
    <summary><h3 style="display:inline" data-i18n="settings_privacy_h3">Privacy</h3><svg class="chev" width="18" height="18" viewBox="0 0 24 24" fill="none"
      stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"
      aria-hidden="true"><path d="M9 18l6-6-6-6"></path></svg></summary>
  <p class="hint"><b data-i18n="settings_privacy_bold">We don't store anything from the Check or Build
  tools. If you post to the Community, we store what you post.</b></p>
  <p class="hint" data-i18n="settings_privacy_p1">What you type, paste, or upload in Check or Build isn't stored on our servers. Photos are read entirely on your device. The image and its text never leave your phone.</p>
  <p class="hint" data-i18n="settings_privacy_p2">Photo reading works in airplane mode. Once the reading tool has downloaded, it never needs a connection again. Pasted text and PDFs are read once, in memory, then discarded.</p>
  <p class="hint" data-i18n="settings_privacy_p3">Appeal Builder progress and tracked deadlines are saved on your device only (in your browser's storage). They're never sent to us, and you can clear them any time.</p>
  <p class="hint" data-i18n="settings_privacy_p4">Two exceptions, both opt-in. Reminders store only a push address and the reminder date, never your denial reason, treatment, plan, or state. They're deleted as soon as the reminder is sent or you stop tracking.</p>
  <p class="hint" data-i18n="settings_privacy_p5">Posting a Community report stores what you share (category, outcome, state, plan, and any note) so others can see it. It never includes your name, so don't add identifying details yourself. A person reviews each report first, and you can delete yours any time.</p>
  <p class="hint" data-i18n="settings_privacy_p6">Advocate mode works the same way for its caseload and client labels: they're saved on this device only and never sent to us.</p>
  <div id="analytics-privacy" class="__ANALYTICS_HIDDEN__">
    <p class="hint" data-i18n="settings_privacy_p7">Usage counts. To see how many people use Recourse and which screens they reach, this app sends anonymous counts to TelemetryDeck, a privacy-focused service that uses no cookies and never stores IP addresses. Each count is only a step name, like "opened the Build tab", plus a random ID your device makes, sent only as a scrambled hash. It never includes anything you type, any health information, or your location. Turn it off below, or with your browser's Do Not Track setting.</p>
    <label class="check" style="font-weight:600">
      <input type="checkbox" id="analytics-toggle">
      <span data-i18n="settings_analytics_toggle">Share anonymous usage counts</span>
    </label>
    <p class="hint hidden" id="analytics-dnt-note" data-i18n="settings_analytics_dnt">Your browser's Do Not Track setting is on, so this is already off.</p>
  </div>
  </details>

  <h3 data-i18n="settings_appearance_h3">Appearance</h3>
  <p class="hint" data-i18n="settings_appearance_hint">Defaults to matching your phone or browser's own setting.</p>
  <div class="chart-sort" role="group" aria-label="Theme" style="margin-bottom:16px">
    <button type="button" class="chip" id="theme-system" aria-pressed="true" data-i18n="settings_theme_system">System</button>
    <button type="button" class="chip" id="theme-light" aria-pressed="false" data-i18n="settings_theme_light">Light</button>
    <button type="button" class="chip" id="theme-dark" aria-pressed="false" data-i18n="settings_theme_dark">Dark</button>
  </div>
  <label class="check" style="font-weight:600;margin-bottom:20px">
    <input type="checkbox" id="colorblind-toggle">
    <span data-i18n="settings_colorblind_label">Colorblind-safe colors</span>
  </label>
  <p class="hint" style="margin:-14px 0 20px" data-i18n="settings_colorblind_hint">Changes the deadline, odds, and
  evidence colors to a blue/gold/orange set that stays distinguishable for
  red-green color blindness. Works with any theme above.</p>

  <h3 data-i18n="settings_language_h3">Language</h3>
  <p class="hint" data-i18n="settings_language_hint">Your generated appeal
  letter always stays in English, since it's addressed to your insurer.</p>
  <div class="chart-sort" role="group" aria-label="Language" style="margin-bottom:20px">
    <button type="button" class="chip" id="lang-en" aria-pressed="true">English</button>
    <button type="button" class="chip" id="lang-es" aria-pressed="false">Español</button>
  </div>

  <h3 data-i18n="settings_advocate_h3">Advocate mode</h3>
  <p class="hint" data-i18n="settings_advocate_hint">Helping more than one person? Turn this on for a
  caseload sorted by urgency, with stats across everyone you're helping.</p>
  <label class="check" style="font-weight:600">
    <input type="checkbox" id="advocate-mode-toggle">
    <span data-i18n="settings_advocate_checkbox">I'm helping multiple people with their appeals</span>
  </label>
</div>

<script src="/static/tesseract/tesseract.min.js"></script>
<script src="/static/maps/d3-array.min.js"></script>
<script src="/static/maps/d3-geo.min.js"></script>
<script src="/static/maps/topojson-client.min.js"></script>
<script src="/static/maps/leaflet/leaflet.js"></script>
<script>
const $ = s => document.querySelector(s);
const esc = s => String(s??"").replace(/[&<>"]/g, c =>
  ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const pct = x => (x*100).toFixed(0) + '%';
// P2-4: localStorage can throw just by being touched (private browsing in
// older Safari, some corporate policies, a browser extension) -- not only
// on write, on read too. A handful of reads happen at top-level script
// scope (ADVOCATE_MODE below), so an unguarded throw there would halt the
// entire script before boot() or any event listener is ever wired up.
// This is the one place that needs to be safe by default rather than
// wrapped inline each time.
const safeLocalGet = key => { try{ return localStorage.getItem(key); }catch(e){ return null; } };

// -- anonymous usage counts (TelemetryDeck) ----------------------------
// Off unless the server injects an app ID. Sends only the fixed signal names
// below (plus a tab name from a fixed list), never form values or page content.
const ANALYTICS_APP_ID = __ANALYTICS_APP_ID__;
const ANALYTICS_TEST_MODE = __ANALYTICS_TEST_MODE__;
const ANALYTICS_URL = 'https://nom.telemetrydeck.com/v2/';
const ANALYTICS_ID_KEY = 'recourse_analytics_id';
const ANALYTICS_OFF_KEY = 'recourse_analytics_off';
const ANALYTICS_SIGNALS = new Set(['AppOpened', 'TabViewed', 'CheckStarted', 'CheckSubmitted',
  'ResultsShown', 'BuildStarted', 'LetterCopied', 'LetterPrinted']);
const ANALYTICS_TABS = new Set(['check', 'build', 'explore', 'community', 'findhelp', 'caseload', 'about']);
const analyticsSession = Math.random().toString(36).slice(2);
const analyticsSent = new Set();
let analyticsUserHash = null;

function analyticsBrowserOptedOut(){
  return navigator.globalPrivacyControl === true || navigator.doNotTrack === '1'
    || window.doNotTrack === '1' || navigator.msDoNotTrack === '1';
}
function analyticsWanted(){
  return !analyticsBrowserOptedOut() && safeLocalGet(ANALYTICS_OFF_KEY) !== '1';
}
function analyticsEnabled(){
  return !!ANALYTICS_APP_ID && analyticsWanted() && !!(window.crypto && crypto.subtle);
}
function setAnalyticsOn(on){
  try{
    if(on) localStorage.removeItem(ANALYTICS_OFF_KEY);
    else { localStorage.setItem(ANALYTICS_OFF_KEY, '1'); localStorage.removeItem(ANALYTICS_ID_KEY); }
  }catch(e){}
  if(!on) analyticsUserHash = null;
}
async function analyticsHashedUser(){
  if(analyticsUserHash) return analyticsUserHash;
  let id = safeLocalGet(ANALYTICS_ID_KEY);
  if(!id){
    id = crypto.randomUUID ? crypto.randomUUID()
      : Array.from(crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2, '0')).join('');
    try{ localStorage.setItem(ANALYTICS_ID_KEY, id); }catch(e){}
  }
  const buf = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(id));
  analyticsUserHash = Array.from(new Uint8Array(buf), b => b.toString(16).padStart(2, '0')).join('');
  return analyticsUserHash;
}
function track(type, tab){
  try{
    if(!ANALYTICS_SIGNALS.has(type) || !analyticsEnabled()) return;
    if(type === 'TabViewed' && !ANALYTICS_TABS.has(tab)) return;
    const key = type + ':' + (type === 'TabViewed' ? tab : '');
    if(analyticsSent.has(key)) return;
    analyticsSent.add(key);
    analyticsHashedUser().then(user => {
      const body = {clientUser: user, sessionID: analyticsSession, appID: ANALYTICS_APP_ID, type,
        telemetryClientVersion: 'Recourse 1 (TelemetryDeck JavaScriptSDK 2.0.4 wire format)'};
      if(type === 'TabViewed') body.payload = {tab};
      if(ANALYTICS_TEST_MODE) body.isTestMode = true;
      return fetch(ANALYTICS_URL, {method: 'POST', mode: 'cors',
        signal: AbortSignal.timeout ? AbortSignal.timeout(8000) : undefined,
        headers: {'Content-Type': 'application/json'}, body: JSON.stringify([body])});
    }).catch(() => {});
  }catch(e){}
}

// -- P2-4: hardening pass ---------------------------------------------
// One fetch wrapper for the whole app so every API call times out
// instead of hanging forever on a dead connection, and so every failure
// is one of three clearly distinguishable kinds -- never a raw JS error
// message like "Cannot read properties of undefined" that gives someone
// nothing to act on.
class FetchError extends Error {
  constructor(kind, message, detail){
    super(message);
    this.kind = kind; // 'network' | 'timeout' | 'server'
    this.detail = detail;
  }
}

async function fetchJSON(url, options={}, timeoutMs=20000){
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  let r;
  try{
    r = await fetch(url, {...options, signal: controller.signal});
  }catch(e){
    if(e.name === 'AbortError') throw new FetchError('timeout', 'timed out');
    throw new FetchError('network', 'network request failed', e.message);
  }finally{
    clearTimeout(timer);
  }
  if(!r.ok){
    let detail = '';
    try{ const body = await r.json(); detail = body.error || ''; }catch(e){}
    throw new FetchError('server', `server returned ${r.status}`, detail);
  }
  try{
    return await r.json();
  }catch(e){
    throw new FetchError('server', 'unreadable response', e.message);
  }
}

function friendlyFetchError(e){
  if(e instanceof FetchError){
    if(e.kind === 'timeout') return "That's taking too long. Check your connection and try again.";
    if(e.kind === 'network') return "Couldn't reach the server. Check your internet connection and try again.";
    if(e.kind === 'server') return e.detail || 'The server had a problem processing this. Try again in a moment.';
  }
  return 'Something went wrong. Try again.';
}

// All declared this early (not further down near where each is actually
// used) because showView() runs synchronously at page load -- possibly
// with #findhelp already in the URL -- and calls into code that reads
// several of these before the script has finished running the rest of
// its top-level statements. A `let` referenced before its own declaration
// line executes throws, even though the reference only happens inside a
// function body that isn't called until later; declaring them all up
// here sidesteps that entirely, rather than fixing this one variable at a
// time as each new caller trips over the same class of bug (which is
// exactly how this was found -- live, not a caching artifact).
let EXPLORE = null;
let FIND_HELP = null;
let lastAlternatives = null; // the results screen's "What you can do instead" payload, kept so a language switch can redraw it
let lastAssessBody = null; // so the Appeal Builder can re-request just the letter
let lastCaseLabel = null;  // {category, plan, state} for the results screen's case-context line
let lastDeadlineInfo = null; // {deadline, days_left, urgency} -- what "Track this deadline" reads
let findHelpMapInstance = null;
// Feature 5: off by default, read synchronously (not fetched) so anything
// that checks it during page bootstrap -- the top banner, in particular --
// sees the real saved value on the very first render, not a flash of the
// wrong state.
let ADVOCATE_MODE = safeLocalGet('recourse_advocate_mode_v1') === 'on';
const reducedMotion = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const scrollTo = (el, opts={}) => el.scrollIntoView({...opts, behavior: reducedMotion() ? 'auto' : 'smooth'});

// Injected at serve time from the same Python constants recourse_app.py
// uses server-side, so there is exactly one place anyone ever edits the
// phrase list -- see detect_denial_language() in recourse_app.py.
const DENIAL_PHRASE_CUES = __DENIAL_PHRASE_CUES_JSON__;
const MAX_LETTER_CHARS = __MAX_LETTER_CHARS__;

// -- i18n ----------------------------------------------------------------
// ROADMAP.md standing rule: every user-facing string goes through this
// wrapper from the start, but no Spanish translations exist yet -- those
// are the last thing built, after every other feature ships, so a moving
// target only needs translating once. I18N has only an `en` table right
// now; tr() is written so adding `es` later needs no call-site changes.
const I18N = {
  en: {
    nav_build: 'Build my appeal', nav_build_short: 'Build',
    build_h2: 'Build your appeal',
    build_subhead: "A real appeal has ten parts, not one checklist. Confirm what you have, and your letter builds itself.",
    build_empty_body: "Check a denial first. Your appeal builder will be ready here.",
    build_empty_cta: 'Check a denial',
    build_cta_title: 'Your appeal builder is ready',
    build_cta_body: 'Ten sections, filtered to your case. Confirm your evidence and your letter builds itself.',
    build_cta_link: 'Go to Build my appeal',
    build_overall_complete: (have, total) => `${have} of ${total} confirmed across every section`,
    build_section_complete: (have, total) => `${have} of ${total} confirmed in this section`,
    build_yes: 'Yes', build_no: 'No', build_unsure: 'Not sure',
    build_letter_h3: 'Your draft appeal letter',
    build_letter_hint: "Confirm evidence above and this builds itself. Replace every bracketed field and have your clinician review it before sending.",
    build_copy: 'Copy letter', build_copied: 'Copied',
    build_clear: 'Clear my progress',
    build_clear_confirm: 'Clear your saved answers and letter? This only affects what’s saved on this device.',
    build_print: 'Print this checklist',
    build_print_packet: 'Print / Save as PDF',
    build_export: 'Download case file',
    build_import: 'Import case file',
    build_import_intro: 'Already started on another device?',
    build_scan_hint: "Have the letter? Scan it and we'll fill in what we can find.",
    build_scan_btn: 'Scan your denial letter',
    map_summary_outage: 'federal review process affected by the July 2026 outage',
    map_summary_state: 'runs its own external review process',
    map_summary_federal: 'uses the federal review process',
    map_detail_state_process: 'Runs its own external review process.',
    map_detail_federal_process: 'Uses the federal external review process.',
    map_detail_filing_window: (months) => `Filing window: about ${months} months`,
    map_detail_federal_floor_est: '(federal floor estimate)',
    map_detail_overturned: (n) => `of ${n} published decisions were overturned.`,
    map_detail_website: 'website',
    map_table_own_review: 'Runs its own review',
    map_table_federal_process: 'Federal process',
    map_table_months: 'months',
    map_table_federal_floor: '(federal floor)',
    map_table_verified: 'Verified', map_table_estimate: 'Estimate',
    map_table_th_state: 'State', map_table_th_process: 'Process',
    map_table_th_filing: 'Filing window', map_table_th_confidence: 'Confidence',
    rebuttal_rate_line: (n) => `of ${n} similarly-reasoned cases were overturned.`,
    rebuttal_small_sample: (n) => `Only ${n} closely matching case${n === 1 ? '' : 's'} found in the published record. Too few for a reliable rate.`,
    tag_overturned: 'overturned',
    rebuttal_no_example: 'No closely matching overturned case was found for this specific reasoning. The general evidence and criteria guidance elsewhere in this builder still applies.',
    rebuttal_reason_n: (n) => `Reason ${n}:`,
    rebuttal_edit_reasons: 'Edit reasons',
    reason_confirm_found: (n) => `${n} likely reason${n===1?'':'s'} found. Edit, uncheck, or add what's missing.`,
    reason_confirm_none: 'No specific reasons found. Add what your plan said, in their words.',
    reason_confirm_add: '+ Add a reason',
    reason_confirm_build: 'Build my rebuttal',
    reason_confirm_skip: 'Skip',
    reason_confirm_aria_n: (n) => `Reason ${n}`,
    reason_confirm_aria_additional: 'Additional reason',
    reason_confirm_placeholder: 'e.g. Does not meet InterQual criteria for inpatient admission',
    print_stated_reasons: (n) => `The plan's stated reason${n === 1 ? '' : 's'} for denial:`,
    reqdocs_h2: 'Two more requests you can send right now',
    reqdocs_intro: "Neither depends on your appeal being finished. Send the ERISA request now, since what it gets back is what your appeal should rebut.",
    reqdocs_erisa_h2: 'ERISA records request (to your plan)',
    reqdocs_erisa_hint: "Demands the three things you're legally entitled to in writing: the clinical rationale, the guideline applied, and what would get this approved.",
    reqdocs_copy: 'Copy',
    reqdocs_medrec_h2: 'Medical records request (to your provider)',
    reqdocs_medrec_hint: 'Requests the specific records this type of appeal actually needs, already filled in for your category.',
    detect_success: (name) => `Detected: ${name}. Not right? Pick your state below instead. This never overrides your own choice.`,
    detect_failed: "Couldn't detect your location, no problem, just pick your state below.",
    letter_found_reasons_no_cat: (n) => `Found ${n} likely reason${n === 1 ? '' : 's'} in your letter, but couldn't tell what type of care this is for. Choose it above to continue.`,
    letter_found_nothing: "Got the text, but couldn't automatically tell the type of care or the reason. Choose the type of care above, and check the reason below.",
    caseload_empty: 'No cases yet. Run a Check assessment for a client, then click "Add to caseload" on their results.',
    caseload_advocate_off: "This view is for people helping more than one person with an appeal. Turn on Advocate mode in Settings to start building a caseload.",
    caseload_stat_total: (n) => `total case${n===1?'':'s'}`,
    caseload_stat_open: 'open',
    caseload_stat_urgent: 'urgent, ≤14 days',
    caseload_stat_overdue: (n) => `overdue response${n===1?'':'s'}`,
    community_coming_soon: 'Coming soon',
    community_gate_hint: "Community guidelines are still being finalized. This section stays off until they're published, so nobody posts before the rules exist.",
    community_delete_post: 'Delete my post',
    community_no_reports: 'No reports yet. Be the first.',
    community_no_reports_cat: 'No reports yet for this type of care. Be the first.',
    community_agg_small: (n) => `${n} report${n === 1 ? '' : 's'} so far, not enough yet for a reliable percentage (need 20).`,
    community_agg_full: (n, ratePct) => `${n} reports. ${ratePct} of resolved cases were overturned.`,
    community_outcome_won_tag: 'Won', community_outcome_lost_tag: 'Lost',
    community_outcome_waiting_tag: 'Still waiting',
    community_report_btn: 'Report',
    stage_label_denied: 'Denied',
    stage_label_internal_filed: 'Internal appeal filed',
    stage_label_internal_decided: 'Internal decision received',
    stage_label_external_filed: 'External review filed',
    stage_label_external_decided: 'External decision received',
    stage_label_resolved: 'Resolved',
    stage_label_prefix: 'Stage:',
    stage_expected_by: 'Expected by',
    stage_overdue: 'overdue',
    stage_expected_within: (h) => `Expected within ${h}`,
    stage_overdue_warning: (who) => `This response is overdue. An unanswered appeal is itself grounds for escalation. Consider calling your ${who} directly, or your state insurance regulator (see Find Help).`,
    stage_reviewer: 'external reviewer', stage_plan: 'plan',
    stage_mark_won: 'Mark as won', stage_mark_lost: 'Mark as lost',
    stage_mark_as: (label) => `Mark '${label}'`,
    request_type_label_erisa: 'ERISA records request',
    request_type_label_medical_records: 'Medical records request',
    request_type_label_lmn: 'Letter of medical necessity',
    request_type_to_erisa: 'your plan', request_type_to_medical_records: 'your provider',
    request_type_to_lmn: 'your prescriber',
    request_mark_sent: (to) => `Mark sent to ${to}`,
    request_sent_on: (date) => `sent ${date}`,
    request_days_ago_followup: (days) => `${days} days ago, consider following up`,
    request_sent_header: 'Requests sent',
    build_no_citations: 'No closely matching overturned New York case was found for this description.',
    build_statement_placeholder: 'Write what happened, in your own words.',
    build_statement_note: 'Your own words, included verbatim. Nothing here is rewritten for you.',
    track_deadline_cta: 'Track this deadline',
    track_deadline_on: 'Tracking ✓',
    track_deadline_note: "We'll save this on this device and, if you allow notifications, remind you at 30, 14, 3 and 1 days out.",
    saved_cases_h2: 'Your tracked deadlines',
    saved_case_untitled: 'Saved case',
    saved_case_delete: 'Remove',
    saved_case_delete_confirm: 'Stop tracking this deadline? This removes it from this device and cancels any reminders.',
    saved_case_past_due: 'Past due',
    saved_case_one_day: '1 day left',
    saved_case_days_left: (n) => `${n} days left`,
    saved_case_reminders_on: 'Reminders on',
    push_permission_denied: "Notifications are off for this site, so reminders can't reach you in the background. This deadline is still tracked and will show whenever you open the app.",
    push_unsupported: "This browser doesn't support push notifications, but this deadline is still tracked below.",
    settings_language_h3: 'Language',
    settings_language_hint: "Your generated appeal letter always stays in English, since it's addressed to your insurer.",
    check_h1: 'Check your denial',
    check_subhead: 'A few questions. Then your deadline, your odds, and a draft letter.',
    check_cat_label: 'Type of care', check_cat_starthere: '(start here)',
    check_cat_hint: 'Gets you a real number. Everything after just sharpens it.',
    check_choose: 'Choose…',
    check_othersub_label: 'What kind of service was this, more specifically?',
    check_optional: '(optional)',
    check_othersub_hint: 'Sharpens your odds and evidence tips beyond the generic "Other" guidance.',
    check_othersub_notlisted: 'Not listed / prefer not to say',
    check_rest_optional: 'The rest is optional.',
    check_letter_label: 'Your denial letter',
    check_letter_hint: 'Paste the text, upload a PDF, or take a photo. Photos are read entirely on your device, never uploaded.',
    check_beta: 'Beta',
    check_letter_placeholder: 'Paste the text of your denial letter here…',
    check_upload_btn: 'Upload or photograph your letter',
    check_denial_label: 'What reason did your plan give?',
    check_denial_hint: "The most important question. Use your letter's exact wording.",
    check_denial_choose: 'Choose the closest match…',
    check_denial_opt_necessity: '"Not medically necessary" or "does not meet clinical criteria"',
    check_denial_opt_loc: '"Lower level of care" / inpatient vs. observation',
    check_denial_opt_experimental: '"Experimental" or "investigational"',
    check_denial_opt_notcovered: '"Not a covered benefit" / excluded by the plan',
    check_denial_opt_oon: 'Out-of-network or surprise billing',
    check_denial_opt_coding: 'A billing or coding problem',
    check_denial_opt_admin: 'I was given wrong information / an administrative issue',
    check_state_label: 'What state are you in?', check_notsure: 'Not sure',
    check_plan_label: 'What kind of plan do you have?',
    check_plan_medicaid: 'Medicaid', check_plan_mltc: 'Managed long-term care',
    check_plan_chip: 'CHIP', check_plan_ma: 'Medicare Advantage',
    check_plan_marketplace: 'Marketplace / ACA plan',
    check_plan_employer: 'Through an employer',
    check_plan_selffunded: 'Through an employer (self-funded)',
    check_internal_label: 'Have you already appealed directly to your plan?',
    check_internal_no: 'No, not yet', check_internal_yes: 'Yes, and they denied it again',
    check_ddate_label: "Date of their most recent written denial",
    check_ddate_hint: 'Starts your clock.',
    check_desc_label: 'Describe what happened, in your own words',
    check_desc_hint: 'What was requested, what the plan said, what evidence you have.',
    check_desc_placeholder: 'Example: My 4-year-old has level 3 autism and has been getting 40 hours a week of ABA. The plan denied continuing it, saying she has no problem behaviors. We have progress reports and session data showing she regressed when services stopped.',
    check_urgent_label: 'Would waiting for a decision seriously harm your health?',
    check_urgent_yes: 'Yes, this is urgent', check_urgent_no: 'No, not urgent',
    check_agesex_summary: 'Optional: patient age and sex (helps us match closer cases)',
    check_age_label: 'Patient age', check_prefernotsay: 'Prefer not to say',
    check_sex_label: 'Patient sex', check_sex_female: 'Female',
    check_sex_male: 'Male', check_sex_other: 'Other',
    check_submit: 'See what my options are',
    check_loading: 'Comparing your situation against 103,606 real decisions…',
    nav_check: 'Check a denial', nav_explore: 'Explore & Rights',
    nav_community: 'Community', nav_findhelp: 'Find help',
    nav_check_short: 'Check', nav_explore_short: 'Explore',
    nav_findhelp_short: 'Help',
    settings_close: 'Close', settings_title: 'Settings',
    settings_privacy_h3: 'Privacy',
    settings_privacy_bold: "We don't store anything from the Check or Build tools. If you post to the Community, we store what you post.",
    settings_privacy_p1: "What you type, paste, or upload in Check or Build isn't stored on our servers. Photos are read entirely on your device. The image and its text never leave your phone.",
    settings_privacy_p2: 'Photo reading works in airplane mode. Once the reading tool has downloaded, it never needs a connection again. Pasted text and PDFs are read once, in memory, then discarded.',
    settings_privacy_p3: "Appeal Builder progress and tracked deadlines are saved on your device only (in your browser's storage). They're never sent to us, and you can clear them any time.",
    settings_privacy_p4: "Two exceptions, both opt-in. Reminders store only a push address and the reminder date, never your denial reason, treatment, plan, or state. They're deleted as soon as the reminder is sent or you stop tracking.",
    settings_privacy_p5: "Posting a Community report stores what you share (category, outcome, state, plan, and any note) so others can see it. It never includes your name, so don't add identifying details yourself. A person reviews each report first, and you can delete yours any time.",
    settings_privacy_p6: "Advocate mode works the same way for its caseload and client labels: they're saved on this device only and never sent to us.",
    settings_privacy_p7: `Usage counts. To see how many people use Recourse and which screens they reach, this app sends anonymous counts to TelemetryDeck, a privacy-focused service that uses no cookies and never stores IP addresses. Each count is only a step name, like "opened the Build tab", plus a random ID your device makes, sent only as a scrambled hash. It never includes anything you type, any health information, or your location. Turn it off below, or with your browser's Do Not Track setting.`,
    settings_analytics_toggle: 'Share anonymous usage counts',
    settings_analytics_dnt: "Your browser's Do Not Track setting is on, so this is already off.",
    settings_about_link: 'About Recourse and where the data comes from',
    footer_about_link: 'About Recourse and where the data comes from',
    about_h1: 'About Recourse',
    about_subhead: "A free tool for people whose health insurance isn't covering what they need.",
    about_why_h2: 'Why it exists',
    about_why_p1: "A lot of people are underinsured: they have health insurance, but it doesn't cover what they actually need. Some get a denial they could win on appeal, and most never appeal. Many don't know they're allowed to, or how long they have, or whether it's worth trying. Others hit a limit no appeal can fix, like a drug the plan excludes or a hospital bill they can't pay, and no one tells them what to do next.",
    about_why_p2: 'The answers already exist. States publish the results of thousands of appeals, but not in a form a person dealing with a denial can easily use. Recourse turns those public decisions into your deadline, your odds, and a first draft of your appeal letter.',
    about_data_h2: 'Where the data comes from',
    about_data_p1: 'The odds come from more than 103,000 real independent medical review decisions, from 2001 to 2026, published by two states:',
    about_src_ca: "Published through the state's open data portal.",
    about_src_ny: 'A public search of external appeal decisions.',
    about_data_p2: "Filing deadlines come from the federal claim rules and from each state's own rules:",
    about_rule_erisa: 'The rule for employer plans.',
    about_rule_aca: 'The rule for ACA plans.',
    about_data_p3: "California's data is free to use for noncommercial purposes, and Recourse is free and noncommercial. Treatments are grouped into categories so similar cases can be counted together, and the excerpts you see are shortened but not reworded. Recourse isn't affiliated with or endorsed by California, New York, or either agency.",
    about_does_h2: 'What it does',
    about_does_1: 'Estimates your odds from similar past decisions and shows how many cases the estimate rests on.',
    about_does_2: 'Works out your filing deadline from your state and plan type. Deadlines are estimates, and the date on your denial letter is the one that counts.',
    about_does_3: 'Lists the evidence that has mattered in similar cases, so you know what to ask your doctor for.',
    about_does_4: 'Drafts an appeal letter from a fixed template, with real excerpts from overturned cases.',
    about_does_5: 'Keeps your progress and deadlines on your own device.',
    about_does_6: "Reads a photo or PDF of your denial letter to fill in the form. Photos are read on your device and never uploaded. It's still in beta.",
    about_doesnt_h2: "What it doesn't do",
    about_doesnt_1: "It isn't legal or medical advice, and it can't promise an outcome.",
    about_doesnt_2: "It doesn't use AI to write anything. The odds come from a standard statistical model, and the letter is a template plus real quotes. An AI can make up a citation, and you'd be mailing it to your insurer under your own name.",
    about_doesnt_3: 'It only learns from California and New York decisions. Other states have their own rules and reviewers, so treat odds for other states as a rough guide.',
    about_doesnt_4: "It doesn't store what you type in Check or Build. The only things stored are the two opt-in features described under Privacy in Settings: deadline reminders and Community reports.",
    about_doesnt_5: "The Spanish version is a first draft and hasn't been reviewed by a professional translator yet.",
    about_privacy_h2: 'Counting users',
    about_privacy_p: "Recourse counts how many people use it and which screens they reach, using TelemetryDeck. It uses no cookies, never stores IP addresses, and never receives anything you type. There's an off switch under Privacy in Settings.",
    about_contact_h2: 'Contact',
    about_contact_p: 'Questions, corrections, and feedback are welcome.',
    about_contact_p2: "If you work with people who are dealing with denials or bills they can't pay, we'd especially like to hear what's missing.",
    about_back: 'Back to Check a denial',
    settings_appearance_h3: 'Appearance',
    settings_appearance_hint: "Defaults to matching your phone or browser's own setting.",
    settings_theme_system: 'System', settings_theme_light: 'Light', settings_theme_dark: 'Dark',
    settings_colorblind_label: 'Colorblind-safe colors',
    settings_colorblind_hint: 'Changes the deadline, odds, and evidence colors to a blue/gold/orange set that stays distinguishable for red-green color blindness. Works with any theme above.',
    settings_advocate_h3: 'Advocate mode',
    settings_advocate_hint: "Helping more than one person? Turn this on for a caseload sorted by urgency, with stats across everyone you're helping.",
    settings_advocate_checkbox: "I'm helping multiple people with their appeals",
    explore_h1: 'Explore the data',
    explore_subhead: 'All 103,606 published decisions this tool is built on, no competitor lets you see the underlying data.',
    explore_chart_category: 'Overturn rate by type of care',
    explore_sort_common: 'Most common', explore_sort_highest: 'Highest odds',
    explore_chart_trend: 'The trend, 2001–2026',
    explore_chart_coverage: 'Overturn rate by type of coverage',
    explore_chart_castate: 'California vs. New York',
    explore_map_h2: 'Your deadline and process, all 56 jurisdictions',
    explore_map_intro: 'Green shading is a real overturn rate (California and New York only. Elsewhere, no outcome data exists yet). Every state has real deadline data below; outage-affected states are marked in red.',
    explore_map_legend_good: 'Overturn data (CA/NY)',
    explore_map_legend_outage: 'Federal outage',
    explore_map_legend_neutral: 'No outcome data',
    explore_map_table_toggle: 'See this as a table instead',
    explore_map_territories_note: "Puerto Rico, Guam, American Samoa, the Northern Mariana Islands, and the U.S. Virgin Islands don't have a standard place on this map projection. Find them in the table above.",
    explore_insurer_note: "Every other insurer name in this corpus, and every reviewer organization, is still an unverified merge or an uncontrolled comparison. Neither is shown until that's checked.",
    explore_rights_h2: 'Know your rights',
    explore_rights_subhead: 'Useful even if you never run an assessment. The same facts Check a Denial uses, laid out on their own.',
    explore_ladder_h3: 'The three-step ladder',
    explore_ladder_intro: "Every denial follows the same escalation path. Most people quit at step zero. That's the single biggest reason denials stand.",
    explore_ladder1_b: 'The denial.',
    explore_ladder1_rest: 'Your plan denies, delays, or modifies a requested service. Common stated reasons: not medically necessary, experimental or investigational, out of network, or not covered.',
    explore_ladder2_b: 'Internal grievance, with the insurer.',
    explore_ladder2_rest: 'You file a complaint with your own plan. This step is usually mandatory before you can escalate, but not always: many states let you skip straight to external review for experimental/investigational denials or genuinely urgent cases.',
    explore_ladder3_b: 'External review, independent, and binding.',
    explore_ladder3_rest: 'If the plan says no again, an outside reviewer decides, and if they rule in your favor, the plan is legally required to cover it and cannot appeal that decision. This is the step Recourse is built around.',
    explore_appealable_h3: "What's appealable, and what isn't",
    explore_appealable1_b: 'Appealable by external review:',
    explore_appealable1_rest: '"not medically necessary," "experimental or investigational," and "lower level of care" denials. These are clinical judgment calls, exactly what an outside reviewer has authority to overturn.',
    explore_appealable2_b: 'Not an external-review case:',
    explore_appealable2_rest: "billing/coding errors (call the provider's billing department, not the insurer), being given wrong information (file a grievance and a regulator complaint instead), and flat plan exclusions (a reviewer can't add coverage your plan document excludes).",
    explore_appealable3_b: 'Its own federal process:',
    explore_appealable3_rest: 'out-of-network and surprise bills go through the No Surprises Act, not medical review.',
    explore_appealable_hint: "Recourse's Check tab runs this exact routing logic on your actual denial and tells you which of these you're in.",
    explore_erisa_h3: 'Your rights under ERISA',
    explore_erisa_intro: "If your coverage is through a self-funded employer plan (roughly two-thirds of people with employer coverage), your state's regulator doesn't oversee it, but you still have binding federal appeal rights, and you're entitled to demand three things from your plan in writing:",
    explore_erisa_li1: 'The specific clinical rationale for the denial, applied to your actual medical circumstances.',
    explore_erisa_li2: 'A copy of the internal rule, guideline, or clinical criteria the plan relied on.',
    explore_erisa_li3: 'A description of exactly what additional information would get the claim approved.',
    explore_erisa_hint: "If the plan doesn't provide these, that failure is itself grounds for overturning the denial on appeal.",
    explore_deadlines_h3: 'Filing deadlines by state',
    explore_deadlines_hint: "Only California and New York are individually verified. Everywhere else uses the conservative federal four-month floor. Your denial letter's own date is always authoritative.",
    explore_ferp_important: 'Important. Live as of July 2026',
    explore_medicaid_h3: "If you're on Medicaid",
    explore_medicaid_p: "Federal law prohibits providers from billing a Medicaid beneficiary for covered services, even when a plan denies the claim. This is usually settled between the hospital and the plan without you. If care was refused going forward, not just a past claim disputed, that's appealable.",
    explore_check_own_denial: 'Check your own denial →',
    findhelp_h1: 'Find help',
    findhelp_subhead: "Find your state's regulator, free counseling, and ways to cut a bill or the price of a medicine, whether or not you're appealing anything right now.",
    findhelp_map_note: "The map loads its tiles from OpenStreetMap. Nothing about your case is sent with that request. The selector below shows the same information if you'd rather skip the map.",
    findhelp_detect_btn: 'Detect my state automatically',
    findhelp_state_label: 'Or choose your state',
    findhelp_national_h2: 'Always available, in every state',
    community_h1: 'Community',
    community_subhead: 'What happened after the review decision, self-reported, anonymous, structured. No other patient community does this.',
    community_guidelines_read: 'Read our community guidelines',
    community_new_btn: 'Report your outcome',
    community_plan_notsure: 'Not sure / prefer not to say',
    community_state_label: 'State',
    community_outcome_label: 'What happened?',
    community_outcome_won: 'Won, denial overturned',
    community_outcome_lost: 'Lost, denial upheld',
    community_outcome_waiting: 'Still waiting',
    community_days_label: 'How many days did it take, start to decision?',
    community_sections_label: 'Which parts of the Appeal Builder did you actually use?',
    community_freetext_label: 'What would you tell someone in your situation?',
    community_freetext_optional: '(optional, up to 500 characters)',
    community_freetext_hint: "Read by a person before it's shown to anyone else. Don't include your name, your provider's name, or anything else identifying.",
    community_agegate: 'I am 13 years of age or older',
    community_submit: 'Submit report',
    community_agree_prefix: 'By posting, you agree to our',
    community_guidelines_link: 'community guidelines',
    community_reported_h2: 'Reported outcomes',
    community_filter_label: 'Filter by type of care',
    community_filter_all: 'All',
    caseload_h1: 'Your caseload',
    caseload_subhead: "Everyone you're helping, sorted by urgency. Saved on this device only.",
    caseload_sort_h2: 'Sort by', caseload_sort_urgency: 'Urgency', caseload_sort_client: 'Client',
    caseload_footer_prefix: 'Done helping people for now? Turning this off in',
    caseload_footer_suffix: "just hides this view. It doesn't delete your caseload.",
    result_check_different: 'Check a different denial',
    result_important: 'Important',
    result_next_steps: 'What to do next',
    result_who_to_contact: 'Who to actually contact',
    result_urgent: 'Urgent', result_act_soon: 'Act soon', result_comfortable: 'Comfortable',
    result_deadline_h3: 'Deadline',
    result_past_due: 'Past due',
    result_est_deadline: 'Estimated deadline',
    result_call_regulator_today: 'Call your regulator today; exceptions exist.',
    result_days: 'days',
    result_est_filing_date: 'Estimated filing date',
    result_client_label: 'Client label (for your reference only)',
    result_client_placeholder: 'e.g. initials or a case number',
    result_add_to_caseload: 'Add to caseload',
    result_your_odds: 'Your odds', result_favorable: 'Favorable',
    result_denial_upheld: 'Denial upheld', result_denial_overturned: 'Denial overturned',
    result_wins_sinks_h3: 'What wins and sinks cases like yours',
    result_sinks_h3: 'What tends to sink them',
    result_real_cases_h3: 'Real cases like yours',
    result_closest_matches: 'Closest matches from the published record.',
    result_n_overturned: (won, total) => `${won} of these ${total} were overturned.`,
    result_try_again: 'Try again',
    result_phone_label: 'Phone:',
    result_verified_contact: 'Verified contact',
    result_unverified_directory: 'Official directory, not individually verified',
    stat_decisions_analyzed: 'real decisions analyzed',
    stat_overturned_since_2019: 'overturned since 2019',
    stat_patients_appeal: 'of patients ever appeal',
    stat_note: (yearMin, yearMax) => `Independent review decisions published by California (DMHC) and New York (DFS), ${yearMin}–${yearMax}.`,
    n_cases_suffix: (label, n) => `${label} (${n.toLocaleString()} cases)`,
    disclaimer_text: 'Recourse provides information and drafting assistance. It is not legal or medical advice and cannot guarantee an outcome. Deadlines shown are estimates; the date on your denial letter is authoritative.',
    advocate_view_caseload: 'View caseload',
    advocate_banner_text: (n) => `Advocate mode · ${n} case${n === 1 ? '' : 's'}`,
    bar_row_cases: (ratePct, n) => `${ratePct} · ${n} cases`,
    cat_caption: (label, ratePct, n) => `${label} has the highest overturn rate shown here, at ${ratePct} across ${n} cases.`,
    year_caption: (firstRate, firstYear, lastRate, lastYear, firstN, lastN) =>
      `Overturn rate rose from ${firstRate} in ${firstYear} to ${lastRate} in ${lastYear} `
      + `(combined CA and NY). Early years have far fewer cases and are noisier. ${firstYear} is only `
      + `${firstN} decisions, versus ${lastN} in ${lastYear}.`,
    coverage_caption: (key, ratePct, n) => `${key} is overturned most often, at ${ratePct} across ${n} cases. `
      + `This is where the strongest human stakes are, and often where the fighter is an unpaid family caregiver.`,
    state_name_ny: 'New York',
    state_caption: (nameA, nameB) => `${nameA} and ${nameB} `
      + `run separate, independent review programs. This compares their overturn rates side by side, `
      + `not one national number.`,

    // -- What you can do instead (recourse_resources.py) --------------------
    // The product owner, 2026-09-20: strings go through the translation layer, but NO
    // Spanish yet -- every key below is English-only on purpose and is listed
    // as pending in test_recourse.py's parity check (all of them start with
    // alt_, and that prefix is the only thing the check lets go untranslated).
    // Group keys are alt_g_<group>_title/_intro; resource keys are
    // alt_r_<resource>_what/_cta, matching the ids in recourse_resources.py.
    alt_h3: 'What you can do instead',
    alt_lead_results: "An appeal won't fix this one, but you still have options. These are real places to start. Recourse isn't affiliated with any of them, none can promise a result, and anything you type on their sites goes to them, not to Recourse.",
    alt_checked: (date) => `We last checked every link on this page on ${date}. Programs change, so if a site looks different from what we describe, go by the site.`,
    alt_findhelp_h2: 'Help paying for care',
    alt_findhelp_lead: "Ways to cut a bill or the price of a medicine, whether or not you're appealing anything. Choose your state above to add the state-specific links.",
    alt_about_does: "Points you to real help when an appeal isn't the answer, such as drug company assistance programs, hospital charity care, and low-cost clinics.",
    alt_new_tab: '(opens in a new tab)',
    alt_kind_government: 'Government site',
    alt_kind_nonprofit: 'Nonprofit',
    alt_kind_industry: 'Drug industry group',
    alt_kind_company: 'Company',
    alt_kind_directory: 'Directory',
    alt_zip_label: 'Your ZIP code',
    alt_zip_invalid: 'Enter a 5-digit ZIP code.',
    alt_zip_privacy: "Your ZIP code goes straight to HRSA's site. Recourse doesn't see it.",
    alt_zip_state_hint: (name) => `Search near a ZIP code in ${name}.`,

    alt_g_patient_assistance_title: 'Ask the drug maker for free or low-cost medicine',
    alt_g_patient_assistance_intro: "Many drug companies run programs that give free or reduced-price medicine to people who can't afford it, and some accept people who have insurance. They're called patient assistance programs, and most people never hear about them. Each program sets its own rules, usually based on your income, your insurance, and the medicine. Some need to be renewed every year, and some limit or exclude people who qualify for Medicare or Medicaid. The sites below let you look up your medicine and see what exists. You apply through the program itself, not through these sites.",
    alt_r_americas_medicines_what: "A free search tool from PhRMA, the drug industry's trade group. Enter your medicine and a few details about you, and it lists manufacturer programs that might help. It doesn't take applications itself. It used to be called the Medicine Assistance Tool.",
    alt_r_americas_medicines_cta: 'Search your medicine',
    alt_r_rxassist_what: "A directory of patient assistance programs, with the application forms for each. It's run by a health-tech company, RxVantage, and started in 1999 with funding from the Robert Wood Johnson Foundation.",
    alt_r_rxassist_cta: 'Search the directory',
    alt_r_needymeds_pap_what: 'A national nonprofit that keeps searchable lists of drug company assistance programs, coupons, and low-cost clinics. Look up your medicine by brand or generic name.',
    alt_r_needymeds_pap_cta: 'Look up your medicine',

    alt_g_charity_care_title: 'Ask the hospital to reduce or cancel the bill',
    alt_g_charity_care_intro: "Nonprofit hospitals are required by federal tax law (section 501(r), added by the Affordable Care Act) to have a written financial assistance policy, often called charity care, and to make it widely public. It has to say who qualifies and how to apply. People who qualify can't be charged more than insured patients are generally billed for emergency or medically necessary care. Each hospital sets its own income cutoffs and decides who qualifies, but it can't skip having the policy. Many for-profit hospitals have one too. Ask the billing office for the 'financial assistance policy' by name.",
    alt_r_irs_501r_what: "The IRS's own explanation of what a nonprofit hospital's financial assistance policy has to include. Handy if the billing office says it doesn't have one.",
    alt_r_irs_501r_cta: 'Read the IRS page',
    alt_r_dollarfor_what: "A nonprofit that helps you apply for hospital financial assistance, free. You answer a short screening form, they prepare the application and send it to the hospital, and they work with the hospital for you. Donors fund it. It can't promise a result, because the hospital makes the final decision.",
    alt_r_dollarfor_cta: 'Get help from Dollar For',
    alt_r_dollarfor_state_what: "Dollar For's plain-language summary of your state's charity care law, such as application deadlines. Some states add rules on top of the federal ones, and some have none of their own.",
    alt_r_dollarfor_state_cta: (name) => `See ${name}'s rules`,

    alt_g_clinics_title: 'Get care at a low-cost or sliding-scale clinic',
    alt_g_clinics_intro: "Community health centers are federally funded clinics. HRSA, the agency that funds them, says they adjust fees based on your income and family size and serve everyone, even people who can't pay. Many have on-site pharmacies with discounted prescriptions. There are about 1,400 of them, at more than 16,000 locations in every state and territory, and they offer medical, dental, and mental health care, among other services.",
    alt_r_hrsa_finder_what: "HRSA's official search for health centers. Type your ZIP code to see the ones nearest you.",
    alt_r_hrsa_finder_cta: 'Find health centers',
    alt_r_hrsa_finder_open: 'Open the finder',
    alt_r_needymeds_clinics_what: "A separate directory from NeedyMeds of free, low-cost, and sliding-scale clinics, including dental, mental health, and substance use clinics. NeedyMeds notes that a listed clinic isn't necessarily free, so call first.",
    alt_r_needymeds_clinics_cta: 'Search clinics',

    alt_g_rx_discounts_title: 'Lower the price of a medicine',
    alt_g_rx_discounts_intro: "If your plan won't cover a medicine, there are still ways to pay less. A discount card can lower the cash price at the pharmacy, some drug makers sell directly to patients at a listed price, and some states run programs that help with drug costs. Prices can differ between pharmacies, so compare before you fill the prescription.",
    alt_r_needymeds_card_what: 'A free discount card, and phone app, from the nonprofit NeedyMeds. Show it at the pharmacy to pay a lower cash price on many prescriptions. NeedyMeds also has a price look-up so you can compare pharmacies.',
    alt_r_needymeds_card_cta: 'Get the free card',
    alt_r_direct_purchase_what: "Some drug makers let you buy directly from them at a listed price. These are called direct purchase programs, and each manufacturer decides whether and how to offer one. America's Medicines, the same PhRMA tool as above, explains how they work.",
    alt_r_direct_purchase_cta: 'Read about direct purchase',
    alt_r_medicare_spap_what: 'Some states run their own programs to help pay for prescriptions. Many are limited to certain groups, such as older adults, people with disabilities, or people living with HIV, and some work alongside Medicare Part D. Medicare.gov keeps an official list by state.',
    alt_r_medicare_spap_cta: 'Check your state',
    alt_r_medicare_spap_cta_state: (name) => `See what ${name} offers`,
    alt_r_medicare_spap_listed: (name) => `Medicare.gov lists a program for ${name}. Read who it covers, since some are limited to specific groups.`,
    alt_r_medicare_spap_none: (name) => `Medicare.gov's list doesn't show a state program for ${name}, but it may not include everything. The free SHIP counselors under the Help tab can double-check.`,
    alt_r_medicare_spap_pick: 'Choose your state on that page to see if it has one.',

    alt_g_medicaid_billing_title: "If you have Medicaid and you're being billed",
    alt_g_medicaid_billing_intro: "Under federal rules, a provider that takes part in Medicaid has to accept Medicaid's payment as payment in full, plus any small copay Medicaid allows. So if a Medicaid provider bills you for a service Medicaid covers, that's generally not allowed. There are exceptions, such as a provider that doesn't take Medicaid or a service Medicaid doesn't cover, so confirm with the people below. Start by telling the billing office you have Medicaid, giving them your Medicaid ID, and asking them to bill Medicaid instead. Ask for their answer in writing.",
    alt_r_state_medicaid_agency_what: "Medicaid.gov lists every state's Medicaid agency and phone number, including who to call about claims. Pick your state on the page.",
    alt_r_state_medicaid_agency_cta: 'Find your state agency',
    alt_r_state_medicaid_agency_state: (name) => `Choose ${name} from the list on that page.`,
    alt_r_medicaid_rule_what: 'The federal rule itself (42 CFR 447.15). You can point to it when you talk to the billing office.',
    alt_r_medicaid_rule_cta: 'Read the rule',
    alt_r_cfpb_complaint_what: 'If the bill has gone to a debt collector or shown up on your credit report, you can file a complaint with the Consumer Financial Protection Bureau. It takes complaints about debt collection and credit reports and sends them to the company for a response.',
    alt_r_cfpb_complaint_cta: 'File a complaint',
    alt_r_lawhelp_what: "A national directory of free legal help from nonprofit legal aid groups, organized by state. Useful if the billing doesn't stop.",
    alt_r_lawhelp_cta: 'Find legal help',
    alt_r_naag_what: "Lists the attorney general's office for every state, DC, and the territories. Check your attorney general's site for how to report a billing problem.",
    alt_r_naag_cta: 'Find your attorney general',
  },
  // P3-5, started 2026-08-27 per the product owner's explicit go-ahead ("translate
  // everything but the letter"). The generated appeal letter itself is
  // deliberately excluded (settings_language_hint says so directly) --
  // it's addressed to an English-speaking insurer either way. This table
  // is a first draft, not yet reviewed by a fluent Spanish speaker --
  // legal/medical terms carry real consequences if wrong, same standard
  // this project already held itself to for state regulator contacts.
  // Flagged to the product owner; do not treat this as final until reviewed.
  es: {
    nav_build: 'Preparar mi apelación', nav_build_short: 'Preparar',
    build_h2: 'Prepara tu apelación',
    build_subhead: 'Una apelación real tiene diez partes, no una sola lista. Confirma lo que tienes y tu carta se genera sola.',
    build_empty_body: 'Primero verifica una negación. Tu creador de apelaciones estará listo aquí.',
    build_empty_cta: 'Verificar una negación',
    build_cta_title: 'Tu creador de apelaciones está listo',
    build_cta_body: 'Diez secciones, filtradas según tu caso. Confirma tu evidencia y tu carta se genera sola.',
    build_cta_link: 'Ir a Preparar mi apelación',
    build_overall_complete: (have, total) => `${have} de ${total} confirmadas en todas las secciones`,
    build_section_complete: (have, total) => `${have} de ${total} confirmadas en esta sección`,
    build_yes: 'Sí', build_no: 'No', build_unsure: 'No estoy seguro/a',
    build_letter_h3: 'Tu borrador de carta de apelación',
    build_letter_hint: 'Confirma la evidencia de arriba y esto se genera solo. Reemplaza cada campo entre corchetes y pide a tu médico que lo revise antes de enviarlo.',
    build_copy: 'Copiar carta', build_copied: 'Copiado',
    build_clear: 'Borrar mi progreso',
    build_clear_confirm: '¿Borrar tus respuestas guardadas y la carta? Esto solo afecta lo guardado en este dispositivo.',
    build_print: 'Imprimir esta lista',
    build_print_packet: 'Imprimir / Guardar como PDF',
    build_export: 'Descargar archivo del caso',
    build_import: 'Importar archivo del caso',
    build_import_intro: '¿Ya empezaste en otro dispositivo?',
    build_scan_hint: '¿Tienes la carta? Escanéala y completaremos lo que encontremos.',
    build_scan_btn: 'Escanea tu carta de negación',
    map_summary_outage: 'proceso de revisión federal afectado por la interrupción de julio de 2026',
    map_summary_state: 'tiene su propio proceso de revisión externa',
    map_summary_federal: 'usa el proceso de revisión federal',
    map_detail_state_process: 'Tiene su propio proceso de revisión externa.',
    map_detail_federal_process: 'Usa el proceso federal de revisión externa.',
    map_detail_filing_window: (months) => `Plazo de presentación: aproximadamente ${months} meses`,
    map_detail_federal_floor_est: '(estimación del mínimo federal)',
    map_detail_overturned: (n) => `de ${n} decisiones publicadas fueron revocadas.`,
    map_detail_website: 'sitio web',
    map_table_own_review: 'Tiene su propio proceso',
    map_table_federal_process: 'Proceso federal',
    map_table_months: 'meses',
    map_table_federal_floor: '(mínimo federal)',
    map_table_verified: 'Verificado', map_table_estimate: 'Estimación',
    map_table_th_state: 'Estado', map_table_th_process: 'Proceso',
    map_table_th_filing: 'Plazo de presentación', map_table_th_confidence: 'Confianza',
    rebuttal_rate_line: (n) => `de ${n} casos con razonamiento similar fueron revocados.`,
    rebuttal_small_sample: (n) => `Solo se encontraron ${n} caso${n === 1 ? '' : 's'} muy similares en el registro publicado. Muy pocos para una tasa confiable.`,
    tag_overturned: 'revocado',
    rebuttal_no_example: 'No se encontró ningún caso revocado que coincida de cerca con este razonamiento específico. La evidencia general y la guía de criterios en otras partes de este creador siguen aplicando.',
    rebuttal_reason_n: (n) => `Motivo ${n}:`,
    rebuttal_edit_reasons: 'Editar motivos',
    reason_confirm_found: (n) => `${n} motivo${n===1?'':'s'} probable${n===1?'':'s'} encontrado${n===1?'':'s'}. Edítalos, desmárcalos o añade lo que falte.`,
    reason_confirm_none: 'No se encontraron motivos específicos. Añade lo que dijo tu plan, en sus propias palabras.',
    reason_confirm_add: '+ Añadir un motivo',
    reason_confirm_build: 'Preparar mi refutación',
    reason_confirm_skip: 'Omitir',
    reason_confirm_aria_n: (n) => `Motivo ${n}`,
    reason_confirm_aria_additional: 'Motivo adicional',
    reason_confirm_placeholder: 'p. ej., no cumple con los criterios de InterQual para admisión hospitalaria',
    print_stated_reasons: (n) => `El motivo${n === 1 ? '' : 's'} declarado${n === 1 ? '' : 's'} del plan para la negación:`,
    reqdocs_h2: 'Dos solicitudes más que puedes enviar ahora mismo',
    reqdocs_intro: 'Ninguna depende de que termines tu apelación. Envía la solicitud ERISA ahora, ya que lo que responda es lo que tu apelación debe refutar.',
    reqdocs_erisa_h2: 'Solicitud de expedientes ERISA (a tu plan)',
    reqdocs_erisa_hint: 'Exige por escrito las tres cosas a las que tienes derecho legal: el razonamiento clínico, la guía aplicada, y qué se necesitaría para aprobar esto.',
    reqdocs_copy: 'Copiar',
    reqdocs_medrec_h2: 'Solicitud de expedientes médicos (a tu proveedor)',
    reqdocs_medrec_hint: 'Solicita los expedientes específicos que este tipo de apelación realmente necesita, ya completados para tu categoría.',
    detect_success: (name) => `Detectado: ${name}. ¿No es correcto? Elige tu estado abajo en su lugar. Esto nunca anula tu propia elección.`,
    detect_failed: 'No se pudo detectar tu ubicación, no hay problema, solo elige tu estado abajo.',
    letter_found_reasons_no_cat: (n) => `Encontramos ${n} motivo${n === 1 ? '' : 's'} probable${n === 1 ? '' : 's'} en tu carta, pero no pudimos determinar el tipo de atención, elígelo arriba para continuar.`,
    letter_found_nothing: 'Obtuvimos el texto, pero no pudimos determinar automáticamente el tipo de atención ni el motivo. Elige el tipo de atención arriba, y verifica el motivo abajo.',
    caseload_empty: 'Aún no hay casos. Haz una evaluación en Verificar para un cliente, luego haz clic en "Añadir a la lista de casos" en sus resultados.',
    caseload_advocate_off: 'Esta vista es para personas que ayudan a más de una persona con su apelación. Activa el modo defensor(a) en Configuración para empezar a crear una lista de casos.',
    caseload_stat_total: (n) => `caso${n===1?'':'s'} en total`,
    caseload_stat_open: 'abiertos',
    caseload_stat_urgent: 'urgente, ≤14 días',
    caseload_stat_overdue: (n) => `respuesta${n===1?'':'s'} vencida${n===1?'':'s'}`,
    community_coming_soon: 'Próximamente',
    community_gate_hint: 'Las normas de la comunidad todavía se están finalizando. Esta sección permanece desactivada hasta que se publiquen, para que nadie publique antes de que existan las reglas.',
    community_delete_post: 'Eliminar mi publicación',
    community_no_reports: 'Aún no hay reportes. Sé el primero/la primera.',
    community_no_reports_cat: 'Aún no hay reportes para este tipo de atención. Sé el primero/la primera.',
    community_agg_small: (n) => `${n} reporte${n === 1 ? '' : 's'} hasta ahora. Todavía no son suficientes para un porcentaje confiable (se necesitan 20).`,
    community_agg_full: (n, ratePct) => `${n} reportes. ${ratePct} de los casos resueltos fueron revocados.`,
    community_outcome_won_tag: 'Ganado', community_outcome_lost_tag: 'Perdido',
    community_outcome_waiting_tag: 'Todavía esperando',
    community_report_btn: 'Reportar',
    stage_label_denied: 'Negado',
    stage_label_internal_filed: 'Apelación interna presentada',
    stage_label_internal_decided: 'Decisión interna recibida',
    stage_label_external_filed: 'Revisión externa presentada',
    stage_label_external_decided: 'Decisión externa recibida',
    stage_label_resolved: 'Resuelto',
    stage_label_prefix: 'Etapa:',
    stage_expected_by: 'Se espera para el',
    stage_overdue: 'vencido',
    stage_expected_within: (h) => `Se espera dentro de ${h}`,
    stage_overdue_warning: (who) => `Esta respuesta está vencida. Una apelación sin respuesta es en sí misma motivo de escalamiento. Considera llamar directamente a tu ${who}, o al regulador de seguros de tu estado (ver Buscar ayuda).`,
    stage_reviewer: 'revisor externo', stage_plan: 'plan',
    stage_mark_won: 'Marcar como ganado', stage_mark_lost: 'Marcar como perdido',
    stage_mark_as: (label) => `Marcar '${label}'`,
    request_type_label_erisa: 'Solicitud de expedientes ERISA',
    request_type_label_medical_records: 'Solicitud de expedientes médicos',
    request_type_label_lmn: 'Carta de necesidad médica',
    request_type_to_erisa: 'tu plan', request_type_to_medical_records: 'tu proveedor',
    request_type_to_lmn: 'tu médico',
    request_mark_sent: (to) => `Marcar como enviado a ${to}`,
    request_sent_on: (date) => `enviado ${date}`,
    request_days_ago_followup: (days) => `hace ${days} días, considera dar seguimiento`,
    request_sent_header: 'Solicitudes enviadas',
    build_no_citations: 'No se encontró ningún caso de Nueva York con resultado revocado que coincida de cerca con esta descripción.',
    build_statement_placeholder: 'Escribe lo que pasó, con tus propias palabras.',
    build_statement_note: 'Tus propias palabras, incluidas tal cual. Nada aquí se reescribe por ti.',
    track_deadline_cta: 'Seguir este plazo',
    track_deadline_on: 'Siguiendo ✓',
    track_deadline_note: 'Guardaremos esto en este dispositivo y, si permites notificaciones, te avisaremos a los 30, 14, 3 y 1 días.',
    saved_cases_h2: 'Tus plazos guardados',
    saved_case_untitled: 'Caso guardado',
    saved_case_delete: 'Eliminar',
    saved_case_delete_confirm: '¿Dejar de seguir este plazo? Esto lo elimina de este dispositivo y cancela cualquier recordatorio.',
    saved_case_past_due: 'Vencido',
    saved_case_one_day: '1 día restante',
    saved_case_days_left: (n) => `${n} días restantes`,
    saved_case_reminders_on: 'Recordatorios activados',
    push_permission_denied: 'Las notificaciones están desactivadas para este sitio, así que los recordatorios no pueden llegarte en segundo plano. Este plazo se sigue registrando y aparecerá cada vez que abras la app.',
    push_unsupported: 'Este navegador no admite notificaciones push, pero este plazo se sigue registrando abajo.',
    settings_language_h3: 'Idioma',
    settings_language_hint: 'Tu carta de apelación generada siempre queda en inglés, ya que está dirigida a tu aseguradora.',
    check_h1: 'Verifica tu negación',
    check_subhead: 'Unas pocas preguntas. Luego tu plazo, tus probabilidades y un borrador de carta.',
    check_cat_label: 'Tipo de atención', check_cat_starthere: '(empieza aquí)',
    check_cat_hint: 'Te da un número real. Todo lo demás solo lo afina.',
    check_choose: 'Elige…',
    check_othersub_label: '¿Qué tipo de servicio fue, más específicamente?',
    check_optional: '(opcional)',
    check_othersub_hint: 'Afina tus probabilidades y consejos de evidencia más allá de la guía genérica de "Otro".',
    check_othersub_notlisted: 'No aparece en la lista / prefiero no decir',
    check_rest_optional: 'El resto es opcional.',
    check_letter_label: 'Tu carta de negación',
    check_letter_hint: 'Pega el texto, sube un PDF o toma una foto. Las fotos se leen completamente en tu dispositivo, nunca se suben.',
    check_beta: 'Beta',
    check_letter_placeholder: 'Pega aquí el texto de tu carta de negación…',
    check_upload_btn: 'Sube o fotografía tu carta',
    check_denial_label: '¿Qué motivo dio tu plan?',
    check_denial_hint: 'La pregunta más importante. Usa las palabras exactas de tu carta.',
    check_denial_choose: 'Elige la opción más parecida…',
    check_denial_opt_necessity: '"No es médicamente necesario" o "no cumple los criterios clínicos"',
    check_denial_opt_loc: '"Nivel de atención más bajo" / hospitalización vs. observación',
    check_denial_opt_experimental: '"Experimental" o "en investigación"',
    check_denial_opt_notcovered: '"No es un beneficio cubierto" / excluido por el plan',
    check_denial_opt_oon: 'Fuera de la red o facturación sorpresa',
    check_denial_opt_coding: 'Un problema de facturación o codificación',
    check_denial_opt_admin: 'Me dieron información incorrecta / un problema administrativo',
    check_state_label: '¿En qué estado vives?', check_notsure: 'No estoy seguro/a',
    check_plan_label: '¿Qué tipo de plan tienes?',
    check_plan_medicaid: 'Medicaid', check_plan_mltc: 'Cuidado administrado a largo plazo',
    check_plan_chip: 'CHIP', check_plan_ma: 'Medicare Advantage',
    check_plan_marketplace: 'Marketplace / plan de la ACA',
    check_plan_employer: 'A través de un empleador',
    check_plan_selffunded: 'A través de un empleador (autofinanciado)',
    check_internal_label: '¿Ya apelaste directamente ante tu plan?',
    check_internal_no: 'No, todavía no', check_internal_yes: 'Sí, y lo negaron de nuevo',
    check_ddate_label: 'Fecha de su negación por escrito más reciente',
    check_ddate_hint: 'Con esto empieza tu plazo.',
    check_desc_label: 'Describe lo que pasó, con tus propias palabras',
    check_desc_hint: 'Qué se solicitó, qué dijo el plan, qué evidencia tienes.',
    check_desc_placeholder: 'Ejemplo: Mi hijo de 4 años tiene autismo de nivel 3 y ha estado recibiendo 40 horas semanales de terapia ABA. El plan negó continuar el tratamiento, alegando que no tiene comportamientos problemáticos. Tenemos informes de progreso y datos de sesiones que muestran que retrocedió cuando se suspendieron los servicios.',
    check_urgent_label: '¿Esperar una decisión dañaría seriamente tu salud?',
    check_urgent_yes: 'Sí, esto es urgente', check_urgent_no: 'No, no es urgente',
    check_agesex_summary: 'Opcional: edad y sexo del paciente (nos ayuda a encontrar casos más parecidos)',
    check_age_label: 'Edad del paciente', check_prefernotsay: 'Prefiero no decir',
    check_sex_label: 'Sexo del paciente', check_sex_female: 'Femenino',
    check_sex_male: 'Masculino', check_sex_other: 'Otro',
    check_submit: 'Ver cuáles son mis opciones',
    check_loading: 'Comparando tu situación con 103,606 decisiones reales…',
    nav_check: 'Verificar una negación', nav_explore: 'Explorar y derechos',
    nav_community: 'Comunidad', nav_findhelp: 'Buscar ayuda',
    nav_check_short: 'Verificar', nav_explore_short: 'Explorar',
    nav_findhelp_short: 'Ayuda',
    settings_close: 'Cerrar', settings_title: 'Configuración',
    settings_privacy_h3: 'Privacidad',
    settings_privacy_bold: 'No guardamos nada de las herramientas Verificar o Preparar. Si publicas en la Comunidad, guardamos lo que publiques.',
    settings_privacy_p1: 'Lo que escribes, pegas o subes en Verificar o Preparar no se guarda en nuestros servidores. Las fotos se leen completamente en tu dispositivo. La imagen y su texto nunca salen de tu teléfono.',
    settings_privacy_p2: 'La lectura de fotos funciona en modo avión. Una vez que se descarga la herramienta de lectura, ya no necesita conexión. El texto pegado y los PDF se leen una sola vez, en memoria, y luego se descartan.',
    settings_privacy_p3: 'El progreso del Creador de Apelaciones y los plazos guardados se conservan solo en tu dispositivo (en el almacenamiento del navegador). Nunca se nos envían, y puedes borrarlos cuando quieras.',
    settings_privacy_p4: 'Dos excepciones, ambas opcionales. Los recordatorios guardan solo una dirección de notificación y la fecha del recordatorio, nunca el motivo de tu negación, tratamiento, plan o estado. Se eliminan en cuanto se envía el recordatorio o dejas de seguir el caso.',
    settings_privacy_p5: 'Publicar un reporte en la Comunidad guarda lo que compartas (categoría, resultado, estado, plan y cualquier nota) para que otros puedan verlo. Nunca incluye tu nombre, así que no agregues tú mismo/a detalles que te identifiquen. Una persona revisa cada reporte primero, y puedes eliminar el tuyo cuando quieras.',
    settings_privacy_p6: 'El modo defensor(a) funciona igual para su lista de casos y las etiquetas de clientes: se guardan solo en este dispositivo y nunca se nos envían.',
    settings_privacy_p7: `Conteo de uso. Para saber cuántas personas usan Recourse y a qué pantallas llegan, esta app envía conteos anónimos a TelemetryDeck, un servicio enfocado en la privacidad que no usa cookies y nunca guarda direcciones IP. Cada conteo es solo el nombre de un paso, como "abrió la pestaña Preparar", más un ID aleatorio que crea tu dispositivo y que se envía solo como un código cifrado. Nunca incluye nada de lo que escribas, información de salud ni tu ubicación. Puedes desactivarlo abajo o con la opción No rastrear de tu navegador.`,
    settings_analytics_toggle: 'Compartir conteos de uso anónimos',
    settings_analytics_dnt: 'Tu navegador tiene activada la opción No rastrear, así que esto ya está desactivado.',
    settings_about_link: 'Acerca de Recourse y de dónde vienen los datos',
    footer_about_link: 'Acerca de Recourse y de dónde vienen los datos',
    about_h1: 'Acerca de Recourse',
    about_subhead: 'Una herramienta gratuita para personas cuyo seguro médico no cubre lo que necesitan.',
    about_why_h2: 'Por qué existe',
    about_why_p1: 'Muchas personas están subaseguradas: tienen seguro médico, pero no cubre lo que realmente necesitan. Algunas reciben una negación que podrían ganar apelando, y la mayoría nunca apela. Muchas no saben que pueden hacerlo, ni cuánto tiempo tienen, ni si vale la pena intentarlo. Otras chocan con un límite que ninguna apelación puede arreglar, como un medicamento que el plan excluye o una factura de hospital que no pueden pagar, y nadie les dice qué hacer después.',
    about_why_p2: 'Las respuestas ya existen. Los estados publican los resultados de miles de apelaciones, pero no de una forma que alguien que enfrenta una negación pueda usar fácilmente. Recourse convierte esas decisiones públicas en tu plazo, tus probabilidades y un primer borrador de tu carta de apelación.',
    about_data_h2: 'De dónde vienen los datos',
    about_data_p1: 'Las probabilidades salen de más de 103,000 decisiones reales de revisión médica independiente, de 2001 a 2026, publicadas por dos estados:',
    about_src_ca: 'Publicado en el portal de datos abiertos del estado.',
    about_src_ny: 'Una búsqueda pública de decisiones de apelaciones externas.',
    about_data_p2: 'Los plazos para presentar vienen de las reglas federales de reclamaciones y de las reglas de cada estado:',
    about_rule_erisa: 'La regla para planes de empleadores.',
    about_rule_aca: 'La regla para planes de la ACA.',
    about_data_p3: 'Los datos de California son de uso gratuito para fines no comerciales, y Recourse es gratuito y no comercial. Los tratamientos se agrupan en categorías para poder contar casos parecidos juntos, y los extractos que ves están acortados pero no reescritos. Recourse no está afiliado a California, a Nueva York ni a ninguna de las dos agencias, y no cuenta con su respaldo.',
    about_does_h2: 'Qué hace',
    about_does_1: 'Estima tus probabilidades a partir de decisiones pasadas parecidas y muestra en cuántos casos se basa la estimación.',
    about_does_2: 'Calcula tu plazo para presentar según tu estado y tipo de plan. Los plazos son estimaciones, y la fecha que cuenta es la de tu carta de negación.',
    about_does_3: 'Enumera la evidencia que ha importado en casos parecidos, para que sepas qué pedirle a tu médico.',
    about_does_4: 'Redacta una carta de apelación a partir de una plantilla fija, con extractos reales de casos revocados.',
    about_does_5: 'Guarda tu progreso y tus plazos en tu propio dispositivo.',
    about_does_6: 'Lee una foto o un PDF de tu carta de negación para llenar el formulario. Las fotos se leen en tu dispositivo y nunca se suben. Todavía está en fase beta.',
    about_doesnt_h2: 'Qué no hace',
    about_doesnt_1: 'No es asesoría legal ni médica, y no puede prometer un resultado.',
    about_doesnt_2: 'No usa IA para escribir nada. Las probabilidades salen de un modelo estadístico estándar, y la carta es una plantilla con citas reales. Una IA puede inventar una cita, y tú la enviarías a tu aseguradora con tu propio nombre.',
    about_doesnt_3: 'Solo aprende de decisiones de California y Nueva York. Otros estados tienen sus propias reglas y revisores, así que toma las probabilidades de otros estados como una guía aproximada.',
    about_doesnt_4: 'No guarda lo que escribes en Verificar ni en Preparar. Lo único que se guarda son las dos funciones opcionales que se describen en Privacidad, dentro de Configuración: los recordatorios de plazos y los reportes de la Comunidad.',
    about_doesnt_5: 'La versión en español es un primer borrador y todavía no la ha revisado un traductor profesional.',
    about_privacy_h2: 'Conteo de usuarios',
    about_privacy_p: 'Recourse cuenta cuántas personas lo usan y a qué pantallas llegan, con TelemetryDeck. No usa cookies, nunca guarda direcciones IP y nunca recibe nada de lo que escribes. Hay un interruptor para desactivarlo en Privacidad, dentro de Configuración.',
    about_contact_h2: 'Contacto',
    about_contact_p: 'Las preguntas, correcciones y comentarios son bienvenidos.',
    about_contact_p2: 'Si trabajas con personas que enfrentan negaciones o facturas que no pueden pagar, nos gustaría saber especialmente qué falta.',
    about_back: 'Volver a Verificar una negación',
    settings_appearance_h3: 'Apariencia',
    settings_appearance_hint: 'Por defecto, coincide con la configuración de tu teléfono o navegador.',
    settings_theme_system: 'Sistema', settings_theme_light: 'Claro', settings_theme_dark: 'Oscuro',
    settings_colorblind_label: 'Colores aptos para daltonismo',
    settings_colorblind_hint: 'Cambia los colores de plazo, probabilidades y evidencia a una paleta azul/dorado/naranja que se distingue con daltonismo rojo-verde. Funciona con cualquier tema de arriba.',
    settings_advocate_h3: 'Modo defensor(a)',
    settings_advocate_hint: '¿Ayudas a más de una persona? Activa esto para tener una lista de casos ordenada por urgencia, con estadísticas de todos a quienes ayudas.',
    settings_advocate_checkbox: 'Estoy ayudando a varias personas con sus apelaciones',
    explore_h1: 'Explora los datos',
    explore_subhead: 'Las 103,606 decisiones publicadas en las que se basa esta herramienta. Ningún competidor te deja ver los datos subyacentes.',
    explore_chart_category: 'Tasa de revocación por tipo de atención',
    explore_sort_common: 'Más comunes', explore_sort_highest: 'Mayores probabilidades',
    explore_chart_trend: 'La tendencia, 2001–2026',
    explore_chart_coverage: 'Tasa de revocación por tipo de cobertura',
    explore_chart_castate: 'California vs. Nueva York',
    explore_map_h2: 'Tu plazo y proceso, las 56 jurisdicciones',
    explore_map_intro: 'El sombreado verde es una tasa de revocación real (solo California y Nueva York. En los demás lugares, todavía no existen datos de resultados). Cada estado tiene datos reales de plazos abajo. Los estados afectados por la interrupción del servicio federal están marcados en rojo.',
    explore_map_legend_good: 'Datos de revocación (CA/NY)',
    explore_map_legend_outage: 'Interrupción federal',
    explore_map_legend_neutral: 'Sin datos de resultados',
    explore_map_table_toggle: 'Ver esto como tabla',
    explore_map_territories_note: 'Puerto Rico, Guam, Samoa Americana, las Islas Marianas del Norte y las Islas Vírgenes de EE. UU. no tienen un lugar estándar en esta proyección del mapa. Búscalos en la tabla de arriba.',
    explore_insurer_note: 'Todos los demás nombres de aseguradoras en este conjunto de datos, y cada organización revisora, siguen siendo una fusión no verificada o una comparación no controlada. Ninguna se muestra hasta que se verifique.',
    explore_rights_h2: 'Conoce tus derechos',
    explore_rights_subhead: 'Útil incluso si nunca haces una evaluación. Los mismos datos que usa Verificar una negación, presentados por separado.',
    explore_ladder_h3: 'La escalera de tres pasos',
    explore_ladder_intro: 'Toda negación sigue el mismo camino de escalamiento. La mayoría de las personas se rinden en el paso cero. Esa es la razón principal por la que las negaciones se mantienen.',
    explore_ladder1_b: 'La negación.',
    explore_ladder1_rest: 'Tu plan niega, retrasa o modifica un servicio solicitado. Motivos comunes citados: no es médicamente necesario, experimental o en investigación, fuera de la red, o no cubierto.',
    explore_ladder2_b: 'Queja interna, con la aseguradora.',
    explore_ladder2_rest: 'Presentas una queja ante tu propio plan. Este paso suele ser obligatorio antes de poder escalar. Pero no siempre: muchos estados te permiten pasar directamente a la revisión externa en negaciones experimentales/en investigación o en casos genuinamente urgentes.',
    explore_ladder3_b: 'Revisión externa, independiente y vinculante.',
    explore_ladder3_rest: 'Si el plan vuelve a decir que no, un revisor externo decide, y si falla a tu favor, el plan está legalmente obligado a cubrirlo y no puede apelar esa decisión. Este es el paso alrededor del cual está construido Recourse.',
    explore_appealable_h3: 'Qué se puede apelar y qué no',
    explore_appealable1_b: 'Apelable por revisión externa:',
    explore_appealable1_rest: '"no es médicamente necesario", "experimental o en investigación" y negaciones de "nivel de atención más bajo". Son decisiones de criterio clínico, exactamente lo que un revisor externo tiene autoridad para revocar.',
    explore_appealable2_b: 'No es un caso de revisión externa:',
    explore_appealable2_rest: 'errores de facturación o codificación (llama al departamento de facturación del proveedor, no a la aseguradora), que te hayan dado información incorrecta (presenta una queja y una denuncia ante el regulador en su lugar), y exclusiones directas del plan (un revisor no puede añadir cobertura que tu documento de plan excluye).',
    explore_appealable3_b: 'Tiene su propio proceso federal:',
    explore_appealable3_rest: 'las facturas fuera de la red y las facturas sorpresa pasan por la No Surprises Act, no por la revisión médica.',
    explore_appealable_hint: 'La pestaña Verificar de Recourse aplica esta misma lógica de enrutamiento a tu negación real y te dice en cuál de estos casos estás.',
    explore_erisa_h3: 'Tus derechos bajo ERISA',
    explore_erisa_intro: 'Si tu cobertura es a través de un plan de empleador autofinanciado (aproximadamente dos tercios de las personas con cobertura de un empleador), el regulador de tu estado no lo supervisa. Pero aun así tienes derechos federales vinculantes de apelación, y tienes derecho a exigirle por escrito tres cosas a tu plan:',
    explore_erisa_li1: 'El razonamiento clínico específico de la negación, aplicado a tus circunstancias médicas reales.',
    explore_erisa_li2: 'Una copia de la regla interna, guía o criterio clínico en que se basó el plan.',
    explore_erisa_li3: 'Una descripción exacta de qué información adicional lograría que se apruebe la reclamación.',
    explore_erisa_hint: 'Si el plan no proporciona esto, esa omisión es en sí misma motivo para revocar la negación en la apelación.',
    explore_deadlines_h3: 'Plazos de presentación por estado',
    explore_deadlines_hint: 'Solo California y Nueva York están verificados individualmente. En todos los demás lugares se usa el mínimo federal conservador de cuatro meses. La fecha de tu propia carta de negación siempre tiene la autoridad final.',
    explore_ferp_important: 'Importante. Vigente desde julio de 2026',
    explore_medicaid_h3: 'Si tienes Medicaid',
    explore_medicaid_p: 'La ley federal prohíbe a los proveedores facturarle a un beneficiario de Medicaid por servicios cubiertos, incluso cuando un plan niega la reclamación. Esto normalmente se resuelve entre el hospital y el plan sin tu intervención. Si se negó la atención de aquí en adelante, no solo se disputó una reclamación pasada, eso sí es apelable.',
    explore_check_own_denial: 'Verifica tu propia negación →',
    findhelp_h1: 'Buscar ayuda',
    findhelp_subhead: 'Encuentra el regulador de tu estado, asesoría gratuita y formas de reducir una factura o el precio de un medicamento, apeles o no en este momento.',
    findhelp_map_note: 'El mapa carga sus mosaicos desde OpenStreetMap. Nada sobre tu caso se envía con esa solicitud. El selector de abajo muestra la misma información si prefieres no usar el mapa.',
    findhelp_detect_btn: 'Detectar mi estado automáticamente',
    findhelp_state_label: 'O elige tu estado',
    findhelp_national_h2: 'Disponible siempre, en todos los estados',
    community_h1: 'Comunidad',
    community_subhead: 'Qué pasó después de la decisión de revisión, autoinformado, anónimo, estructurado. Ninguna otra comunidad de pacientes hace esto.',
    community_guidelines_read: 'Lee nuestras normas de la comunidad',
    community_new_btn: 'Reporta tu resultado',
    community_plan_notsure: 'No estoy seguro/a / prefiero no decir',
    community_state_label: 'Estado',
    community_outcome_label: '¿Qué pasó?',
    community_outcome_won: 'Ganado, negación revocada',
    community_outcome_lost: 'Perdido, negación confirmada',
    community_outcome_waiting: 'Todavía esperando',
    community_days_label: '¿Cuántos días tomó, desde el inicio hasta la decisión?',
    community_sections_label: '¿Qué partes del Creador de Apelaciones usaste realmente?',
    community_freetext_label: '¿Qué le dirías a alguien en tu situación?',
    community_freetext_optional: '(opcional, hasta 500 caracteres)',
    community_freetext_hint: 'Una persona lo revisa antes de mostrarlo a alguien más, no incluyas tu nombre, el nombre de tu proveedor, ni ningún otro dato que te identifique.',
    community_agegate: 'Tengo 13 años de edad o más',
    community_submit: 'Enviar reporte',
    community_agree_prefix: 'Al publicar, aceptas nuestras',
    community_guidelines_link: 'normas de la comunidad',
    community_reported_h2: 'Resultados reportados',
    community_filter_label: 'Filtrar por tipo de atención',
    community_filter_all: 'Todos',
    caseload_h1: 'Tu lista de casos',
    caseload_subhead: 'Todas las personas a quienes ayudas, ordenadas por urgencia. Guardado solo en este dispositivo.',
    caseload_sort_h2: 'Ordenar por', caseload_sort_urgency: 'Urgencia', caseload_sort_client: 'Cliente',
    caseload_footer_prefix: '¿Terminaste de ayudar a otras personas por ahora? Desactivar esto en',
    caseload_footer_suffix: 'solo oculta esta vista, no elimina tu lista de casos.',
    result_check_different: 'Verificar otra negación',
    result_important: 'Importante',
    result_next_steps: 'Qué hacer a continuación',
    result_who_to_contact: 'A quién contactar realmente',
    result_urgent: 'Urgente', result_act_soon: 'Actúa pronto', result_comfortable: 'Con margen',
    result_deadline_h3: 'Plazo',
    result_past_due: 'Vencido',
    result_est_deadline: 'Plazo estimado',
    result_call_regulator_today: 'Llama a tu regulador hoy mismo, existen excepciones.',
    result_days: 'días',
    result_est_filing_date: 'Fecha estimada de presentación',
    result_client_label: 'Etiqueta del cliente (solo para tu referencia)',
    result_client_placeholder: 'p. ej. iniciales o un número de caso',
    result_add_to_caseload: 'Añadir a la lista de casos',
    result_your_odds: 'Tus probabilidades', result_favorable: 'Favorable',
    result_denial_upheld: 'Negación confirmada', result_denial_overturned: 'Negación revocada',
    result_wins_sinks_h3: 'Qué gana y qué hunde casos como el tuyo',
    result_sinks_h3: 'Qué tiende a hundirlos',
    result_real_cases_h3: 'Casos reales como el tuyo',
    result_closest_matches: 'Las coincidencias más cercanas del registro publicado.',
    result_n_overturned: (won, total) => `${won} de estos ${total} fueron revocados.`,
    result_try_again: 'Intentar de nuevo',
    result_phone_label: 'Teléfono:',
    result_verified_contact: 'Contacto verificado',
    result_unverified_directory: 'Directorio oficial, no verificado individualmente',
    stat_decisions_analyzed: 'decisiones reales analizadas',
    stat_overturned_since_2019: 'revocadas desde 2019',
    stat_patients_appeal: 'de pacientes alguna vez apela',
    stat_note: (yearMin, yearMax) => `Decisiones de revisión independiente publicadas por California (DMHC) y Nueva York (DFS), ${yearMin}–${yearMax}.`,
    n_cases_suffix: (label, n) => `${label} (${n.toLocaleString()} casos)`,
    disclaimer_text: 'Recourse ofrece información y asistencia para redactar. No es asesoría legal ni médica y no puede garantizar un resultado. Los plazos mostrados son estimaciones. La fecha de tu carta de negación es la que tiene autoridad final.',
    advocate_view_caseload: 'Ver lista de casos',
    advocate_banner_text: (n) => `Modo defensor(a) · ${n} caso${n === 1 ? '' : 's'}`,
    bar_row_cases: (ratePct, n) => `${ratePct} · ${n} casos`,
    cat_caption: (label, ratePct, n) => `${label} tiene la tasa de revocación más alta mostrada aquí, con ${ratePct} entre ${n} casos.`,
    year_caption: (firstRate, firstYear, lastRate, lastYear, firstN, lastN) =>
      `La tasa de revocación subió de ${firstRate} en ${firstYear} a ${lastRate} en ${lastYear} `
      + `(CA y NY combinados). Los primeros años tienen muchos menos casos y son más ruidosos. ${firstYear} tiene solo `
      + `${firstN} decisiones, frente a ${lastN} en ${lastYear}.`,
    coverage_caption: (key, ratePct, n) => `${key} se revoca con más frecuencia, con ${ratePct} entre ${n} casos. `
      + `Aquí es donde está en juego lo más humano, y a menudo donde quien lucha es un cuidador familiar sin remuneración.`,
    state_name_ny: 'Nueva York',
    state_caption: (nameA, nameB) => `${nameA} y ${nameB} `
      + `tienen programas de revisión independiente separados. Esto compara sus tasas de revocación una junto a la otra, `
      + `no un número nacional único.`,
  },
};

let currentLang = 'en'; // reset below, before boot(), from the saved preference if any

function tr(key){
  const v = (I18N[currentLang] && I18N[currentLang][key]);
  return v !== undefined ? v : I18N.en[key];
}

function applyI18n(){
  document.documentElement.lang = currentLang;
  document.querySelectorAll('[data-i18n]').forEach(el => {
    const v = tr(el.dataset.i18n);
    if(typeof v === 'string') el.textContent = v;
  });
  // placeholder text isn't a text node applyI18n() above can reach --
  // same tr()/data-* pattern, separate attribute so a translated
  // placeholder doesn't require restructuring the element's own markup.
  document.querySelectorAll('[data-i18n-placeholder]').forEach(el => {
    const v = tr(el.dataset.i18nPlaceholder);
    if(typeof v === 'string') el.placeholder = v;
  });
}

function detectDenialLanguageClientSide(text){
  const low = text.toLowerCase();
  for(const [value, phrases] of DENIAL_PHRASE_CUES){
    if(phrases.some(p => low.includes(p))) return value;
  }
  return null;
}

const DENIAL_CATEGORY_CUES = __DENIAL_CATEGORY_CUES_JSON__;

// P3-2 Path A: structural port of detect_treatment_category() in
// recourse_app.py, same reasoning as detectDenialLanguageClientSide()
// above -- used by the photo/OCR path so a scanned letter never has to
// leave the device to guess its treatment category.
function detectTreatmentCategoryClientSide(text){
  const low = text.toLowerCase();
  for(const [value, phrases] of DENIAL_CATEGORY_CUES){
    if(phrases.some(p => low.includes(p))) return value;
  }
  return null;
}

const MAX_EXTRACTED_REASONS = __MAX_EXTRACTED_REASONS__;

// P2-8/P2-10: a structural port of extract_denial_reasons() in
// recourse_app.py -- same algorithm, same DENIAL_PHRASE_CUES, kept in
// sync by construction since both read the one server-injected list.
// This is what the photo/OCR path uses, entirely on-device: a photo's
// extracted text is never sent anywhere, so reason extraction for it
// can't happen server-side the way the paste/PDF path's does. See P2-10.
function extractDenialReasonsClientSide(text, maxReasons=MAX_EXTRACTED_REASONS){
  if(!text) return [];
  const sentences = text.replace(/\s+/g, ' ').split(/(?<=[.!?])\s+/);
  const seen = new Set();
  const out = [];
  for(const raw of sentences){
    const s = raw.trim();
    if(s.length < 15 || s.length > 400) continue;
    const low = s.toLowerCase();
    for(const [value, phrases] of DENIAL_PHRASE_CUES){
      if(!phrases.some(p => low.includes(p))) continue;
      const key = low.replace(/\W+/g, '').slice(0, 80);
      if(seen.has(key)) break;
      seen.add(key);
      out.push({text: s, category: value});
      break;
    }
    if(out.length >= maxReasons) break;
  }
  return out;
}

// -- PWA: service worker registration (best-effort, never blocks the app) --
if('serviceWorker' in navigator){
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js').catch(()=>{});
  });
}

let META = null;
let urgentAnswer = null; // 'yes' | 'no' | null

// -- view routing: hash-based so back/forward and deep links work --------

// 'caseload' is a real view (Feature 5) but deliberately has no matching
// .tab/.bottomnav entry -- it's reached via the advocate banner link or
// Settings, not a permanent nav item every patient would see.
const VIEWS = ['check', 'build', 'explore', 'community', 'findhelp', 'caseload', 'about'];

function currentView(){
  const h = location.hash.replace('#', '');
  return VIEWS.includes(h) ? h : 'check';
}

function showView(name){
  VIEWS.forEach(v => $('#view-' + v).classList.toggle('hidden', v !== name));
  document.querySelectorAll('.tab, .bottomnav a').forEach(el=>{
    if(el.dataset.view === name) el.setAttribute('aria-current', 'page');
    else el.removeAttribute('aria-current');
  });
  window.scrollTo(0, 0);
  if(name === 'findhelp' && typeof initFindHelpMap === 'function') initFindHelpMap();
  if(name === 'caseload' && typeof renderCaseloadView === 'function') renderCaseloadView();
  if(name === 'about') wireAboutEmail();
  track('TabViewed', name);
  const heading = $('#view-' + name + ' .view-h1');
  if(heading) heading.focus({preventScroll: true});
}

// The address is assembled here, not written into the page, so it isn't sitting in plain markup for scrapers.
function wireAboutEmail(){
  const a = $('#about-email');
  if(!a || a.dataset.wired || !a.dataset.user) return;
  const addr = a.dataset.user + '@' + a.dataset.domain;
  a.href = 'mailto:' + addr;
  a.textContent = addr;
  a.dataset.wired = '1';
}

window.addEventListener('hashchange', ()=> showView(currentView()));

// -- settings panel --------------------------------------------------------

let settingsOpener = null;
function openSettings(){
  settingsOpener = document.activeElement;
  $('#settings-backdrop').classList.remove('hidden');
  $('#settings-panel').classList.remove('hidden');
  $('#settings-close').focus();
}
function closeSettings(){
  $('#settings-backdrop').classList.add('hidden');
  $('#settings-panel').classList.add('hidden');
  if(settingsOpener) settingsOpener.focus();
}
$('#settings-btn').addEventListener('click', openSettings);
$('#settings-close').addEventListener('click', closeSettings);
$('#settings-about-link').addEventListener('click', closeSettings);
$('#settings-backdrop').addEventListener('click', closeSettings);
document.addEventListener('keydown', ev=>{
  if(ev.key === 'Escape' && !$('#settings-panel').classList.contains('hidden')) closeSettings();
});
// Simple focus trap: Tab/Shift+Tab cycles within the panel while it's open.
// P2-5 fix: this selector used to be just 'button, a[href]' -- missed the
// advocate-mode checkbox entirely, so it wasn't part of the trap's known
// element list. Since the checkbox sits after the last link in DOM order,
// tabbing forward from that link hit the trap's (wrong) "last" element
// and wrapped straight back to the close button, silently skipping the
// checkbox -- confirmed live before this fix: a keyboard user could never
// reach it at all. querySelectorAll already returns elements in DOM
// order, so as long as every focusable type is listed here, "last" is
// guaranteed to mean the real last one, not just the last button/link.
$('#settings-panel').addEventListener('keydown', ev=>{
  if(ev.key !== 'Tab') return;
  const focusable = $('#settings-panel').querySelectorAll(
    'button, a[href], input, select, textarea, [tabindex]:not([tabindex="-1"])');
  const list = [...focusable];
  if(!list.length) return;
  const first = list[0], last = list[list.length - 1];
  if(ev.shiftKey && document.activeElement === first){ ev.preventDefault(); last.focus(); }
  else if(!ev.shiftKey && document.activeElement === last){ ev.preventDefault(); first.focus(); }
});

// -- Feature 5: Advocate mode -- off by default, a Settings toggle, not a
// new tab. Deliberately does not touch the patient experience at all when
// off: no banner, no extra button anywhere, nothing rendered differently.
function applyAdvocateModeUI(){
  $('#advocate-banner')?.classList.toggle('hidden', !ADVOCATE_MODE);
  $('#advocate-add-block')?.classList.toggle('hidden', !ADVOCATE_MODE || !lastDeadlineInfo);
  if(ADVOCATE_MODE && typeof renderAdvocateBanner === 'function') renderAdvocateBanner();
}
$('#advocate-mode-toggle')?.addEventListener('change', ev => {
  ADVOCATE_MODE = ev.target.checked;
  try{ localStorage.setItem('recourse_advocate_mode_v1', ADVOCATE_MODE ? 'on' : 'off'); }catch(e){}
  applyAdvocateModeUI();
});
if($('#advocate-mode-toggle')) $('#advocate-mode-toggle').checked = ADVOCATE_MODE;

// -- Appearance: Light / Dark / System (2026-08-22, the product owner's explicit
// approval). Revised 2026-09-02: 'system' no longer defers to
// prefers-color-scheme -- it renders identically to 'light' now, since
// that's what "always open in light mode" requires (see the head script's
// own comment). Still stores nothing, so "System" stays the pressed button
// when nothing's been explicitly chosen -- only the CSS effect changed,
// not which button shows as active. An explicit Light/Dark choice sets
// data-theme on <html>, which the head's own inline script (see
// render_page()) already applied before first paint if one was saved --
// this just keeps the three Settings buttons' pressed state in sync with
// whatever's actually active, not a second source of truth.
const THEME_KEY = 'recourse_theme';
function applyTheme(value){
  if(value === 'light' || value === 'dark'){
    document.documentElement.setAttribute('data-theme', value);
    try{ localStorage.setItem(THEME_KEY, value); }catch(e){}
  }else{
    document.documentElement.setAttribute('data-theme', 'light');
    try{ localStorage.removeItem(THEME_KEY); }catch(e){}
  }
  ['system', 'light', 'dark'].forEach(v=>{
    $('#theme-' + v)?.setAttribute('aria-pressed', String(v === value));
  });
}
$('#theme-system')?.addEventListener('click', ()=> applyTheme('system'));
$('#theme-light')?.addEventListener('click', ()=> applyTheme('light'));
$('#theme-dark')?.addEventListener('click', ()=> applyTheme('dark'));
(function(){
  let saved = null;
  try{ saved = localStorage.getItem(THEME_KEY); }catch(e){}
  const current = (saved === 'light' || saved === 'dark') ? saved : 'system';
  ['system', 'light', 'dark'].forEach(v=>{
    $('#theme-' + v)?.setAttribute('aria-pressed', String(v === current));
  });
})();

// Colorblind-safe palette -- independent of theme (see the CSS block's own
// comment for which tokens this touches and why). Same on/off, synced-with-
// <head> pattern as applyTheme() above, deliberately not merged into it:
// theme is one-of-three, this is a plain toggle, and a colorblind user may
// want it with either light or dark.
const COLORBLIND_KEY = 'recourse_colorblind';
function applyColorblind(on){
  if(on){
    document.documentElement.setAttribute('data-colorblind', 'true');
    try{ localStorage.setItem(COLORBLIND_KEY, 'on'); }catch(e){}
  }else{
    document.documentElement.removeAttribute('data-colorblind');
    try{ localStorage.removeItem(COLORBLIND_KEY); }catch(e){}
  }
  if($('#colorblind-toggle')) $('#colorblind-toggle').checked = on;
}
$('#colorblind-toggle')?.addEventListener('change', ev => applyColorblind(ev.target.checked));
if($('#colorblind-toggle'))
  $('#colorblind-toggle').checked = document.documentElement.getAttribute('data-colorblind') === 'true';

// -- Language: English / Español (P3-5) -- same saved-preference pattern
// as Appearance above, deliberately a separate key/toggle rather than
// folded into it: language and theme are independent choices. No pre-
// paint <head> script the way theme has one -- the page is always served
// in English first (this is what render_page() renders server-side), so
// there's an unavoidable brief flash of English on load before this runs
// and swaps [data-i18n] text; that's an accepted v1 tradeoff, not a bug.
const LANG_KEY = 'recourse_lang';
// 2026-08-30, real bug the product owner found live: switching language only ever
// updated [data-i18n] elements (applyI18n()). Everything rendered by JS
// as a one-time template string -- the Build tab's whole content, the
// category/state/subtype dropdown OPTIONS, the Explore chart captions,
// Community's list, the caseload -- was built once with whatever
// language was active at render time and then just sat there,
// unaffected by a later switch. Worse: none of the three /api/assess
// call sites ever sent `lang` at all, so the server-generated checklist
// and build-instructions content was ALWAYS English regardless of the
// toggle, not just stale after a switch -- fixed by adding lang:
// currentLang to each (see the submit handler, rebuildWithReasons(),
// regenerateLetter()) as well as this function actually re-rendering
// the dynamic surfaces below.
async function applyLang(value){
  currentLang = (value === 'es') ? 'es' : 'en';
  try{ localStorage.setItem(LANG_KEY, currentLang); }catch(e){}
  ['en', 'es'].forEach(v=>{
    $('#lang-' + v)?.setAttribute('aria-pressed', String(v === currentLang));
  });
  applyI18n();
  await refreshDynamicContentForLanguage();
}

// Re-renders every piece of the page that was built as a one-time JS
// template rather than a [data-i18n] element, so a language switch
// actually reaches it. Each piece is independently guarded (only
// touches what's actually loaded/open), and a failure in one doesn't
// block the others -- a stale caseload card is a much smaller problem
// than a broken language switch.
async function refreshDynamicContentForLanguage(){
  try{
    META = await fetchJSON('/api/meta?lang=' + encodeURIComponent(currentLang));
    populateCategoryDropdowns();
    if(EXPLORE){
      renderCategoryChart(document.querySelector('#sort-rate[aria-pressed="true"]') ? 'rate' : 'n');
      renderYearChart();
      renderCoverageChart();
      renderStateChart();
    }
  }catch(e){ /* META refresh failing shouldn't block the rest below */ }

  // The Build tab: re-request the same case in the new language,
  // WITHOUT resetting evidenceState/personalStatement the way a fresh
  // render(d) call would -- same preserve-progress pattern already
  // established by rebuildWithReasons()/regenerateLetter().
  if(lastAssessBody && currentSections){
    try{
      const d = await fetchJSON('/api/assess', {method:'POST',
        headers:{'Content-Type':'application/json'},
        body:JSON.stringify({...lastAssessBody, lang: currentLang})});
      if(d.appeal_sections) currentSections = d.appeal_sections;
      if(d.letter) currentLetter = d.letter;
      if(d.erisa_request_letter) currentErisaLetter = d.erisa_request_letter;
      if(d.medical_records_request_letter) currentMedRecordsLetter = d.medical_records_request_letter;
      renderBuildTab();
    }catch(e){ /* Build tab just keeps its previous-language content this round */ }
  }

  // "What you can do instead" is built as a JS template (results screen and
  // Find Help), so a language switch has to redraw it -- same reason as the
  // surfaces around it.
  if(lastAlternatives && $('#alt-results')) $('#alt-results').innerHTML = altResultsHTML(lastAlternatives);
  if(typeof renderFindHelpAlternatives === 'function') renderFindHelpAlternatives();

  if(typeof renderSavedCases === 'function') renderSavedCases();
  if(typeof renderCaseloadView === 'function' && $('#view-caseload') && !$('#view-caseload').classList.contains('hidden'))
    renderCaseloadView();
  if(typeof loadCommunityReports === 'function' && $('#community-live') && !$('#community-live').classList.contains('hidden'))
    loadCommunityReports().catch(()=>{});
}

// Rebuilds the #cat/#othersub/#fh-state option lists from a freshly
// re-fetched META, preserving whatever was already selected -- a
// language switch must not silently clear the user's own choice.
function populateCategoryDropdowns(){
  const sel = $('#cat');
  if(sel){
    const prev = sel.value;
    sel.querySelectorAll('option:not(:first-child)').forEach(o => o.remove());
    (META.categories || []).forEach(k=>{
      const o = document.createElement('option');
      o.value = k.value;
      o.textContent = tr('n_cases_suffix')(k.label, k.n);
      sel.appendChild(o);
    });
    if(prev) sel.value = prev;
  }
  const otherSel = $('#othersub');
  if(otherSel){
    const prev = otherSel.value;
    otherSel.querySelectorAll('option:not(:first-child)').forEach(o => o.remove());
    (META.other_subtypes || []).forEach(k=>{
      const o = document.createElement('option');
      o.value = k.value;
      o.textContent = tr('n_cases_suffix')(k.label, k.n);
      otherSel.appendChild(o);
    });
    if(prev) otherSel.value = prev;
  }
}
$('#lang-en')?.addEventListener('click', ()=> applyLang('en'));
$('#lang-es')?.addEventListener('click', ()=> applyLang('es'));
(function(){
  let saved = null;
  try{ saved = localStorage.getItem(LANG_KEY); }catch(e){}
  currentLang = (saved === 'es') ? 'es' : 'en';
  ['en', 'es'].forEach(v=>{
    $('#lang-' + v)?.setAttribute('aria-pressed', String(v === currentLang));
  });
})();

// P2-4 hardening: a first line of defense against a future-dated denial
// letter (almost always a typo) -- most browsers' native date pickers
// won't even offer a later date. The real enforcement is server-side
// (_parse_date() in recourse_app.py), since this alone is trivial to
// bypass by typing a value directly.
if($('#ddate')) $('#ddate').max = new Date().toISOString().slice(0, 10);

// Show the right view immediately -- don't wait on the /api/meta round trip.
showView(currentView());
track('AppOpened');
applyAdvocateModeUI();

(function(){
  const toggle = $('#analytics-toggle');
  if(!toggle) return;
  toggle.checked = analyticsWanted();
  if(analyticsBrowserOptedOut()){
    toggle.disabled = true;
    $('#analytics-dnt-note')?.classList.remove('hidden');
  }
  toggle.addEventListener('change', () => setAnalyticsOn(toggle.checked));
})();
applyI18n();

async function boot(){
  try{
    META = await fetchJSON('/api/meta?lang=' + encodeURIComponent(currentLang));
    const c = META.corpus;
    $('#stat').innerHTML = `
      <div><b>${c.total_cases.toLocaleString()}</b><span>${esc(tr('stat_decisions_analyzed'))}</span></div>
      <div><b>${pct(c.overall_overturn_rate_recent ?? c.overall_overturn_rate)}</b><span>${esc(tr('stat_overturned_since_2019'))}</span></div>
      <div><b>&lt;11%</b><span>${esc(tr('stat_patients_appeal'))}</span></div>`;
    $('#statnote').textContent = tr('stat_note')(c.year_min, c.year_max);
    const sel = $('#cat');
    META.categories.forEach(k=>{
      const o = document.createElement('option');
      o.value = k.value;
      o.textContent = tr('n_cases_suffix')(k.label, k.n);
      sel.appendChild(o);
    });
    const otherSel = $('#othersub');
    (META.other_subtypes || []).forEach(k=>{
      const o = document.createElement('option');
      o.value = k.value;
      o.textContent = tr('n_cases_suffix')(k.label, k.n);
      otherSel.appendChild(o);
    });
    sel.addEventListener('change', ()=>{
      showInstantEstimate();
      $('#othersub-field').classList.toggle('hidden', sel.value !== 'Other');
    });
    const stateSel = $('#state');
    (META.states||[]).forEach(s=>{
      const o = document.createElement('option');
      o.value = s.code;
      o.textContent = s.name;
      stateSel.appendChild(o);
    });
    $('#disc').textContent = tr('disclaimer_text');

    const fhSel = $('#fh-state');
    (META.states||[]).forEach(s=>{
      const o = document.createElement('option');
      o.value = s.code;
      o.textContent = s.name;
      fhSel.appendChild(o);
    });

    renderCategoryChart('n');
    try{
      EXPLORE = await fetchJSON('/api/explore');
      renderYearChart();
      renderCoverageChart();
      renderStateChart();
      renderVerifiedInsurer();
    }catch(e){ /* Check-a-denial still works fully without Explore's charts */ }

    try{
      await initStateMap();
    }catch(e){ /* Explore's charts still work without the map */ }

    try{
      FIND_HELP = await fetchJSON('/api/find-help');
      renderNationalHelp();
      renderFindHelpAlternatives();
      initFindHelpMap();
    }catch(e){ /* Find Help degrades to "couldn't load" on that tab only, and to
                  the existing dropdown-only flow if just the map init fails */ }

    try{
      await initCommunity();
    }catch(e){ /* Community tab degrades to its own empty state, doesn't block the rest */ }
  }catch(e){
    $('#out').innerHTML = `<div class="err" role="alert">${esc(friendlyFetchError(e))}
      <p style="margin-top:10px"><button type="button" class="ghost" onclick="location.reload()">Try again</button></p></div>`;
  }
}

// -- Explore tab: plain HTML/CSS bars (same .bar the odds gauge uses) plus
// one hand-built SVG sparkline for the year trend. No charting library --
// consistent with the rest of the app's "few dependencies" approach, and it
// means every bar in the whole product means the same thing.

function barRows(rows, labelOf){
  return rows.map(r => `
    <div class="explore-row">
      <div class="explore-row-head"><b>${esc(labelOf(r))}</b>
        <span>${esc(tr('bar_row_cases')(pct(r.rate), r.n.toLocaleString()))}</span></div>
      <div class="bar"><i style="width:${(r.rate*100).toFixed(1)}%"></i></div>
    </div>`).join('');
}

function renderCategoryChart(sortBy){
  const rows = [...(META.categories||[])];
  rows.sort((a,b) => sortBy === 'rate' ? b.rate - a.rate : b.n - a.n);
  $('#chart-category').innerHTML = barRows(rows, r => r.label);
  const top = [...rows].sort((a,b)=>b.rate-a.rate)[0];
  $('#cat-caption').textContent = top
    ? tr('cat_caption')(top.label, pct(top.rate), top.n.toLocaleString())
    : '';
}

$('#sort-n').addEventListener('click', ()=>{
  $('#sort-n').setAttribute('aria-pressed','true'); $('#sort-rate').setAttribute('aria-pressed','false');
  renderCategoryChart('n');
});
$('#sort-rate').addEventListener('click', ()=>{
  $('#sort-rate').setAttribute('aria-pressed','true'); $('#sort-n').setAttribute('aria-pressed','false');
  renderCategoryChart('rate');
});

function sparkline(rows, width, height){
  const pad = 26;
  const w = width - pad*2, h = height - pad*2;
  const minY = Math.min(...rows.map(r=>r.rate)), maxY = Math.max(...rows.map(r=>r.rate));
  const x = i => pad + (i/(rows.length-1)) * w;
  const y = v => pad + h - ((v-minY)/((maxY-minY)||1)) * h;
  const line = rows.map((r,i)=>`${x(i).toFixed(1)},${y(r.rate).toFixed(1)}`).join(' ');
  const area = `${x(0).toFixed(1)},${(pad+h).toFixed(1)} ${line} ${x(rows.length-1).toFixed(1)},${(pad+h).toFixed(1)}`;
  const first = rows[0], last = rows[rows.length-1];
  return `<svg class="sparkline" viewBox="0 0 ${width} ${height}" role="img"
      aria-label="Overturn rate by year, from ${pct(first.rate)} in ${first.key} to ${pct(last.rate)} in ${last.key}">
    <polygon class="area" points="${area}"></polygon>
    <polyline class="line" points="${line}"></polyline>
    <text x="${pad}" y="${height-6}">${first.key}</text>
    <text x="${width-pad}" y="${height-6}" text-anchor="end">${last.key}</text>
    <text x="${pad}" y="${pad-10}">${pct(maxY)}</text>
    <text x="${width-pad}" y="${height-pad+16}" text-anchor="end">${pct(minY)}</text>
  </svg>`;
}

function renderYearChart(){
  const rows = EXPLORE.by_year;
  if(!rows || !rows.length) return;
  $('#chart-year').innerHTML = sparkline(rows, 700, 160);
  const first = rows[0], last = rows[rows.length-1];
  $('#year-caption').textContent = tr('year_caption')(
    pct(first.rate), first.key, pct(last.rate), last.key,
    first.n.toLocaleString(), last.n.toLocaleString());
}

function renderCoverageChart(){
  const rows = (EXPLORE.by_coverage||[]).filter(r => r.key !== 'Unknown');
  $('#chart-coverage').innerHTML = barRows(rows, r => r.key);
  const top = [...rows].sort((a,b)=>b.rate-a.rate)[0];
  $('#coverage-caption').textContent = top
    ? tr('coverage_caption')(top.key, pct(top.rate), top.n.toLocaleString())
    : '';
}

function stateNameLocalized(code){
  return code === 'CA' ? 'California' : tr('state_name_ny');
}

function renderStateChart(){
  const rows = EXPLORE.by_state || [];
  $('#chart-state').innerHTML = barRows(rows, r => stateNameLocalized(r.key));
  if(rows.length === 2){
    const [a, b] = rows;
    $('#state-caption').textContent =
      tr('state_caption')(stateNameLocalized(a.key), stateNameLocalized(b.key));
  }
}

// P3-3: a single named exception to "no insurer-level number goes public
// until checked" -- Fidelis Care's merge is specifically verified (see
// ROADMAP.md's P3-3 item 2), every other insurer isn't. Deliberately not
// styled or worded as a leaderboard/breakdown -- it's one spotlighted,
// sourced fact, and the copy says so explicitly so it can't be misread as
// "insurer data is now available."
function renderVerifiedInsurer(){
  const v = EXPLORE.verified_insurer;
  const host = $('#verified-insurer');
  if(!host) return;
  if(!v){ host.classList.add('hidden'); host.innerHTML = ''; return; }
  host.classList.remove('hidden');
  host.innerHTML = `<p style="margin:0"><b>${esc(v.name)}</b> is the one insurer
    name in this corpus we could independently verify. A single confirmed
    legal entity (a New York Medicaid managed-care plan), not a merge of
    separate companies.</p>
    <p style="margin:8px 0 0"><b>${pct(v.rate)}</b> of ${v.n.toLocaleString()}
    ${esc(v.name)} cases were overturned. Every other insurer name in this
    corpus is still an unverified merge and isn't shown.</p>`;
}

// -- Feature 4a: state choropleth map ---------------------------------------
// Real boundary data (us-atlas TopoJSON, self-hosted, public domain), not
// hand-drawn paths. d3-geo's AlbersUsa projection is the standard tool for
// exactly this -- correctly insets Alaska and Hawaii -- but it has one real
// limitation: it has no defined position for the 5 territories, which is
// why they're in the accessible table below the map instead of on it,
// disclosed in the paragraph right above the map rather than silently
// dropped. viewBox handles responsive sizing, so this doesn't need the
// container's actual pixel width at build time -- meaning it can build
// correctly even while the Explore tab is still hidden behind Check.

let STATE_MAP_DATA = null; // {CODE: {...states_for_map() row...}}

async function initStateMap(){
  const [topo, statesBody] = await Promise.all([
    fetchJSON('/static/maps/states-10m.json'),
    fetchJSON('/api/states'),
  ]);
  const {states} = statesBody;
  STATE_MAP_DATA = {};
  states.forEach(s => { STATE_MAP_DATA[s.fips] = s; });

  const geojson = topojson.feature(topo, topo.objects.states);
  const projection = d3.geoAlbersUsa().fitSize([975, 610], geojson);
  const path = d3.geoPath(projection);

  const svg = $('#state-map');
  svg.innerHTML = geojson.features.map(f => {
    const s = STATE_MAP_DATA[f.id];
    if(!s) return '';
    const d = path(f);
    if(!d) return ''; // AlbersUsa has no defined position for the 5 territories -- table only, see the note under the map
    const cls = s.warning ? 'outage' : (s.verified && (s.code === 'CA' || s.code === 'NY') ? 'has-data' : '');
    return `<path class="state-path ${cls}" d="${d}" tabindex="0" role="button"
      aria-label="${esc(s.name)}: ${esc(stateMapSummary(s))}" data-code="${s.code}"></path>`;
  }).join('');

  svg.querySelectorAll('.state-path').forEach(el => {
    el.addEventListener('click', () => showStateMapDetail(el.dataset.code));
    el.addEventListener('keydown', ev => {
      if(ev.key === 'Enter' || ev.key === ' '){ ev.preventDefault(); showStateMapDetail(el.dataset.code); }
    });
  });

  renderStateMapTable(states);
}

function stateMapSummary(s){
  if(s.warning) return tr('map_summary_outage');
  return s.process === 'state' ? tr('map_summary_state') : tr('map_summary_federal');
}

function showStateMapDetail(code){
  const s = STATE_MAP_DATA && Object.values(STATE_MAP_DATA).find(x => x.code === code);
  const host = $('#state-map-detail');
  if(!s){ host.classList.add('hidden'); return; }
  const rate = (EXPLORE && EXPLORE.by_state || []).find(r => r.key === code);
  host.classList.remove('hidden');
  host.innerHTML = `
    <h3>${esc(s.name)}</h3>
    <p>${s.process === 'state' ? esc(tr('map_detail_state_process')) : esc(tr('map_detail_federal_process'))}
    ${esc(tr('map_detail_filing_window')(s.deadline_months))}${s.verified ? '' : ' ' + esc(tr('map_detail_federal_floor_est'))}.</p>
    ${s.warning ? `<div class="ferp"><b>${esc(tr('result_important'))}</b>${esc(s.warning)}</div>` : ''}
    ${rate ? `<p><b>${pct(rate.rate)}</b> ${esc(tr('map_detail_overturned')(rate.n.toLocaleString()))}</p>` : ''}
    <p class="hint">${esc(s.contact.agency)}${s.contact.phone ? ' · ' + esc(s.contact.phone) : ''}
    ${s.contact.website ? `· <a href="${esc(s.contact.website)}" target="_blank" rel="noopener">${esc(tr('map_detail_website'))}</a>` : ''}</p>
    ${!s.contact.verified ? `<p class="hint">${esc(s.contact.note)}</p>` : ''}`;
}

function renderStateMapTable(states){
  const rows = states.slice().sort((a, b) => a.name.localeCompare(b.name)).map(s => `
    <tr><td>${esc(s.name)}${s.warning ? ' ⚠' : ''}</td>
      <td>${s.process === 'state' ? esc(tr('map_table_own_review')) : esc(tr('map_table_federal_process'))}</td>
      <td>${s.deadline_months} ${esc(tr('map_table_months'))}${s.verified ? '' : ' ' + esc(tr('map_table_federal_floor'))}</td>
      <td>${s.verified ? esc(tr('map_table_verified')) : esc(tr('map_table_estimate'))}</td></tr>`).join('');
  $('#state-map-table').innerHTML = `<table class="state-table">
    <thead><tr><th>${esc(tr('map_table_th_state'))}</th><th>${esc(tr('map_table_th_process'))}</th><th>${esc(tr('map_table_th_filing'))}</th><th>${esc(tr('map_table_th_confidence'))}</th></tr></thead>
    <tbody>${rows}</tbody></table>`;
}

// -- Find Help: state regulator contacts + national resources --------------
// Geolocation is opt-in via an explicit button (the browser's own native
// permission prompt only fires on that click, never automatically), and the
// coordinates never leave the device -- matching is done locally against a
// small per-state anchor-point table (major population centers, not
// geometric centroids -- fetched from the server as reference data, not
// user data). The dropdown below is always there and always wins if you use it.

function renderContact(c){
  if(!c) return '';
  const phone = c.phone ? `<p>${esc(tr('result_phone_label'))} <a href="tel:${c.phone.replace(/[^0-9+]/g,'')}">${esc(c.phone)}</a></p>` : '';
  const site = c.website ? `<p><a href="${esc(c.website)}" target="_blank" rel="noopener">${esc(c.website)}</a></p>` : '';
  const note = c.note ? `<p class="hint">${esc(c.note)}</p>` : '';
  const badge = c.verified
    ? `<span class="tag t-won">${esc(tr('result_verified_contact'))}</span>`
    : `<span class="tag t-lost">${esc(tr('result_unverified_directory'))}</span>`;
  return `<div class="case"><div class="case-head">${badge}</div>
    <p><b>${esc(c.agency)}</b></p>${phone}${site}${note}</div>`;
}

function renderNationalHelp(){
  if(!FIND_HELP) return;
  const items = [FIND_HELP.help_211, FIND_HELP.ship, FIND_HELP.no_surprises, FIND_HELP.lawhelp];
  $('#fh-national').innerHTML = items.map(r => `
    <div class="case"><p><b>${esc(r.name)}</b></p>
      ${r.phone ? `<p>${esc(tr('result_phone_label'))} <a href="tel:${r.phone.replace(/[^0-9+]/g,'')}">${esc(r.phone)}</a></p>` : ''}
      <p><a href="${esc(r.website)}" target="_blank" rel="noopener">${esc(r.website)}</a></p>
      <p class="hint">${esc(r.note)}</p></div>`).join('');
}

// -- Feature 4b: Leaflet + OpenStreetMap find-help map -----------------
// Pins sit at the same real-city coordinates already used for browser-side
// "detect my state" (state_data.STATE_ANCHORS, via FIND_HELP.anchors) --
// not a fabricated street address, since only CA/NY have a verified one
// anywhere in this project. Clicking a pin calls the exact same
// showStateHelp() the dropdown below already uses, so the map is a second
// way to reach one answer, not a second answer that could disagree.

function pinIcon(verified){
  // The visual pin is 26x34 -- true to a normal map-pin shape -- but the
  // tappable element is the full 44x44 box around it, bottom-anchored so
  // the pin's tip still points at its real coordinate. Same 44px touch
  // target floor as every other interactive element in this app; a
  // visually-correct-but-too-small pin would be a real regression, not a
  // cosmetic one, on exactly the audience this product is built for.
  const color = verified ? 'var(--good)' : 'var(--muted)';
  return L.divIcon({
    className: 'findhelp-pin',
    html: `<div style="width:44px;height:44px;display:flex;align-items:flex-end;justify-content:center">
      <svg width="26" height="34" viewBox="0 0 26 34" fill="none" xmlns="http://www.w3.org/2000/svg">
        <path d="M13 0C5.8 0 0 5.8 0 13c0 9.5 13 21 13 21s13-11.5 13-21C26 5.8 20.2 0 13 0z"
          fill="${color}"></path>
        <circle cx="13" cy="13" r="5" fill="#fff"></circle>
      </svg></div>`,
    iconSize: [44, 44], iconAnchor: [22, 44], popupAnchor: [0, -36],
  });
}

function findHelpPopupHTML(code, name, c){
  if(!c) return `<b>${esc(name)}</b>`;
  const badge = c.verified ? tr('result_verified_contact') : tr('result_unverified_directory');
  const phone = c.phone ? `<br>${esc(c.phone)}` : '';
  const site = c.website ? `<br><a href="${esc(c.website)}" target="_blank" rel="noopener">${esc(c.website)}</a>` : '';
  return `<b>${esc(name)}</b><br>${esc(c.agency)}${phone}${site}
    <br><span style="color:var(--muted);font-size:12px">${esc(badge)}</span>`;
}

function initFindHelpMap(){
  if(findHelpMapInstance || !FIND_HELP) return; // don't re-init on repeated calls
  const el = $('#findhelp-map');
  if(!el || typeof L === 'undefined') return;
  const view = $('#view-findhelp');
  // Leaflet reads the container's actual pixel size at construction time --
  // building it while the tab is display:none (zero size) breaks the tile
  // grid permanently, not just cosmetically. Wait until Find Help is the
  // visible tab; showView() calls this again on every tab switch, so this
  // just no-ops until that's true. This also means the OSM tile request
  // (this app's one live third-party call) never fires until someone
  // actually opens this tab, not on every page load.
  if(!view || view.classList.contains('hidden')) return;

  const map = L.map(el, {scrollWheelZoom: false}).setView([39.8, -98.6], 4);
  findHelpMapInstance = map;
  L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 10,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors',
  }).addTo(map);

  const names = Object.fromEntries((META.states || []).map(s => [s.code, s.name]));
  Object.entries(FIND_HELP.anchors).forEach(([code, points]) => {
    if(!points || !points.length) return;
    const [lat, lon] = points[0];
    const c = FIND_HELP.contacts[code];
    const name = names[code] || code;
    const marker = L.marker([lat, lon], {
      icon: pinIcon(c && c.verified),
      alt: `${name}: ${c && c.verified ? 'verified contact' : 'state regulator directory'}`,
      keyboard: true,
    }).addTo(map);
    marker.bindPopup(findHelpPopupHTML(code, name, c));
    // 'popupopen', not 'click': a keyboard Enter on a Leaflet marker calls
    // _openPopup() directly and never fires 'click' at all (checked
    // against Leaflet's own source, not assumed) -- 'popupopen' is the one
    // event both a mouse click and a keyboard activation actually share,
    // so this is what keeps the dropdown/result panel in sync either way.
    marker.on('popupopen', () => {
      $('#fh-state').value = code;
      showStateHelp(code);
    });
  });
}

// -- What you can do instead (recourse_resources.py) ---------------------------
// One renderer for two places: the results screen (the server picks the groups
// for this case) and the Find Help tab (every group, with the per-state links
// already in FIND_HELP so choosing a state never makes another request). Every
// word comes from tr('alt_...'); the one thing that isn't translated is a
// resource's own name, since that's a proper noun.

const ALT_KIND_KEYS = {government: 'alt_kind_government', nonprofit: 'alt_kind_nonprofit',
  industry: 'alt_kind_industry', company: 'alt_kind_company', directory: 'alt_kind_directory'};
let altZipSeq = 0;

// State-aware resources take their link from the server's per-state table.
// null means there's nothing honest to show: Dollar For has no sheet for DC or
// a territory, and with no state chosen there's no state sheet to link to.
function altResolve(r, stateLinks){
  if(!r.state_aware) return r;
  if(r.id === 'dollarfor_state'){
    const u = stateLinks && stateLinks.dollarfor_state;
    return u ? {...r, url: u} : null;
  }
  if(r.id === 'medicare_spap'){
    const s = stateLinks && stateLinks.medicare_spap;
    return {...r, url: s ? s.url : r.url, listed: s ? s.listed : null};
  }
  return r;
}

// Only https links are ever rendered, and always in a new tab with noopener.
function altLink(url, label){
  if(!/^https:\/\//.test(url || '')) return '';
  return `<a class="alt-link" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(label)}<span class="alt-sr"> ${esc(tr('alt_new_tab'))}</span></a>`;
}

function altCardHTML(r, stateName){
  const id = r.id;
  const kind = ALT_KIND_KEYS[r.kind]
    ? `<span class="tag alt-kind">${esc(tr(ALT_KIND_KEYS[r.kind]))}</span>` : '';
  let cta = tr('alt_r_' + id + '_cta');
  if(typeof cta === 'function') cta = cta(stateName || ''); // the state-sheet link's label names the state
  let note = tr('alt_r_' + id + '_note') || '';
  if(id === 'medicare_spap'){
    if(r.listed === true){
      cta = tr('alt_r_medicare_spap_cta_state')(stateName);
      note = tr('alt_r_medicare_spap_listed')(stateName);
    } else if(r.listed === false){
      note = tr('alt_r_medicare_spap_none')(stateName);
    } else {
      note = tr('alt_r_medicare_spap_pick');
    }
  }
  if(id === 'state_medicaid_agency' && stateName) note = tr('alt_r_state_medicaid_agency_state')(stateName);
  let body;
  if(r.zip_url_template){
    // HRSA's finder takes a ZIP code in its link (tested) and nothing else --
    // no state or city -- so the state we know shapes the wording, and the ZIP
    // is the one thing the person has to type.
    const n = ++altZipSeq;
    body = `${stateName ? `<p class="alt-note">${esc(tr('alt_zip_state_hint')(stateName))}</p>` : ''}
      <form class="alt-zip" data-template="${esc(r.zip_url_template)}" novalidate>
        <div class="alt-zip-field"><label for="alt-zip-${n}">${esc(tr('alt_zip_label'))}</label>
          <input id="alt-zip-${n}" type="text" inputmode="numeric" autocomplete="postal-code"
            maxlength="5" pattern="[0-9]{5}" aria-describedby="alt-zip-note-${n}"></div>
        <button type="submit">${esc(tr('alt_r_hrsa_finder_cta'))}<span class="alt-sr"> ${esc(tr('alt_new_tab'))}</span></button>
      </form>
      <p class="alt-zip-err hidden" role="alert"></p>
      <p class="alt-note" id="alt-zip-note-${n}">${esc(tr('alt_zip_privacy'))}</p>
      ${altLink(r.url, tr('alt_r_hrsa_finder_open'))}`;
  } else {
    body = altLink(r.url, cta);
  }
  return `<div class="case alt-res" data-res="${esc(id)}">
    <div class="case-head">${kind}</div>
    <p class="alt-name"><b>${esc(r.name)}</b></p>
    <p class="alt-what">${esc(tr('alt_r_' + id + '_what'))}</p>
    ${note && !r.zip_url_template ? `<p class="alt-note">${esc(note)}</p>` : ''}${body}</div>`;
}

function renderAltGroups(groups, stateLinks, stateName, headingTag){
  return groups.map(g => {
    const cards = g.resources.map(r => altResolve(r, stateLinks)).filter(Boolean)
      .map(r => altCardHTML(r, stateName)).join('');
    return `<div class="alt-group" data-group="${esc(g.id)}">
      <${headingTag} class="alt-group-title">${esc(tr('alt_g_' + g.id + '_title'))}</${headingTag}>
      <p class="alt-intro">${esc(tr('alt_g_' + g.id + '_intro'))}</p>${cards}</div>`;
  }).join('');
}

function altDate(iso){
  const [y, m, d] = String(iso || '').split('-').map(Number);
  if(!y || !m || !d) return '';
  // The date follows the language of the sentence around it, and that sentence
  // is English until its Spanish is written -- so no half-Spanish "on 20 de
  // septiembre" line while alt_checked has no es string.
  const spanishReady = currentLang === 'es' && I18N.es.alt_checked !== undefined;
  return new Date(y, m - 1, d).toLocaleDateString(spanishReady ? 'es-US' : 'en-US',
    {year: 'numeric', month: 'long', day: 'numeric'});
}

function altResultsHTML(a){
  return `<hr class="rule"><h3>${esc(tr('alt_h3'))}</h3>
    <p class="alt-intro">${esc(tr('alt_lead_results'))}</p>`
    + renderAltGroups(a.groups, a.state_links, a.state_name || '', 'h4')
    + `<p class="alt-checked">${esc(tr('alt_checked')(altDate(a.verified_on)))}</p>`;
}

function renderFindHelpAlternatives(code = $('#fh-state').value){
  const el = $('#fh-alternatives');
  if(!el || !FIND_HELP || !FIND_HELP.alternatives) return;
  const A = FIND_HELP.alternatives;
  const stateLinks = (code && A.state_links_by_state && A.state_links_by_state[code]) || null;
  const stateName = code ? ((META.states || []).find(s => s.code === code)?.name || '') : '';
  el.innerHTML = renderAltGroups(A.groups, stateLinks, stateName, 'h3')
    + `<p class="alt-checked">${esc(tr('alt_checked')(altDate(A.verified_on)))}</p>`;
}

// One delegated handler for every "Find a health center" ZIP form (the results
// screen and Find Help can both have one on the page at once). The ZIP is only
// ever used to build the link that opens HRSA's own site: it isn't stored, isn't
// sent to Recourse's server, and isn't part of any analytics signal.
document.addEventListener('submit', ev => {
  const form = ev.target.closest && ev.target.closest('form.alt-zip');
  if(!form) return;
  ev.preventDefault();
  const input = form.querySelector('input');
  const err = form.parentElement.querySelector('.alt-zip-err');
  const zip = input.value.trim();
  if(!/^\d{5}$/.test(zip)){
    err.textContent = tr('alt_zip_invalid');
    err.classList.remove('hidden');
    input.focus();
    return;
  }
  err.classList.add('hidden');
  const url = form.dataset.template.replace('{zip}', zip);
  if(!/^https:\/\/findahealthcenter\.hrsa\.gov\//.test(url)) return;
  // A real link click (not a scripted popup) so it's treated as the user's own
  // action and opens in a new tab without being blocked.
  const a = document.createElement('a');
  a.href = url; a.target = '_blank'; a.rel = 'noopener noreferrer';
  document.body.appendChild(a); a.click(); a.remove();
});

function showStateHelp(code){
  renderFindHelpAlternatives(code);
  if(!FIND_HELP || !code){ $('#fh-result').innerHTML = ''; return; }
  const c = FIND_HELP.contacts[code];
  let html = renderContact(c);
  if(c && c.warning) html = `<div class="ferp"><b>${esc(tr('result_important'))}</b>${esc(c.warning)}</div>` + html;
  $('#fh-result').innerHTML = html;
}

$('#fh-state').addEventListener('change', () => showStateHelp($('#fh-state').value));

function nearestState(lat, lng){
  if(!FIND_HELP) return null;
  let best = null, bestDist = Infinity;
  for(const [code, points] of Object.entries(FIND_HELP.anchors)){
    for(const [clat, clng] of points){
      const d = Math.pow(lat-clat, 2) + Math.pow(lng-clng, 2); // flat-earth approx is fine at this scale
      if(d < bestDist){ bestDist = d; best = code; }
    }
  }
  return best;
}

$('#detect-state-btn').addEventListener('click', () => {
  if(!('geolocation' in navigator)){
    $('#detect-status').textContent = "Your browser doesn't support automatic detection, pick your state below.";
    return;
  }
  // Geolocation is a browser-enforced "secure context" feature: it silently
  // refuses to run at all on a plain http:// origin unless that origin is
  // literally localhost. A phone hitting this server's LAN IP over http://
  // hits exactly that wall -- not a bug in this code, and not fixable from
  // here, but the old generic failure message below made it look broken
  // instead of explaining why. Checked up front so we skip straight to the
  // real explanation instead of a misleading "asking permission" message
  // for a permission prompt that will never appear.
  const insecureOrigin = location.protocol !== 'https:'
    && location.hostname !== 'localhost' && location.hostname !== '127.0.0.1';
  if(insecureOrigin){
    $('#detect-status').textContent = "Automatic detection needs a secure (https) "
      + "connection, which this test address doesn't have. It'll work once the "
      + "site is live. For now, just pick your state below.";
    return;
  }
  $('#detect-status').textContent = 'Asking your browser for permission…';
  navigator.geolocation.getCurrentPosition(
    pos => {
      const code = nearestState(pos.coords.latitude, pos.coords.longitude);
      if(!code){ $('#detect-status').textContent = "Couldn't match that to a state, pick yours below."; return; }
      const name = (META.states||[]).find(s => s.code === code)?.name || code;
      $('#fh-state').value = code;
      showStateHelp(code);
      $('#detect-status').textContent = tr('detect_success')(name);
    },
    () => { $('#detect-status').textContent = tr('detect_failed'); },
    {timeout: 8000}
  );
});

$('#urgent-yes').addEventListener('click', ()=> setUrgent('yes'));
$('#urgent-no').addEventListener('click', ()=> setUrgent('no'));
function setUrgent(v){
  urgentAnswer = v;
  $('#urgent-yes').setAttribute('aria-pressed', String(v === 'yes'));
  $('#urgent-no').setAttribute('aria-pressed', String(v === 'no'));
}

$('#internal').addEventListener('change', ()=>{
  $('#ddate-field').classList.toggle('hidden', $('#internal').value !== 'yes');
});

// -- reading a denial letter (beta) ------------------------------------------
// Paste updates the suggestion only (never overwrites what's being typed).
// Uploading a PDF fills the textarea for them, since there's nothing there
// to clobber.

// P3-2: Check's own letter-reading paths (paste, PDF, photo) stop at the
// denial reason -- they never fill in Type of care, even though Build's
// scan entry point (added this session) already proves the same detection
// works. That's a real gap, not a style choice: Check is the far more
// common entry point, so most of the value of category auto-detection was
// only reaching people who scan from Build first. category is optional and
// respects whatever's already chosen, same as the denial-reason guard right
// above it -- a scan never overwrites an answer the person already gave.
function applySuggestion(suggested, statusMsg, category){
  if(suggested && !$('#denial').value) $('#denial').value = suggested;
  if(category && !$('#cat').value){
    $('#cat').value = category;
    showInstantEstimate();
    $('#othersub-field').classList.toggle('hidden', category !== 'Other');
  }
  $('#letter-status').textContent = statusMsg;
}

let letterDebounce = null;
$('#letter').addEventListener('input', ()=>{
  clearTimeout(letterDebounce);
  const text = $('#letter').value;
  if(text.trim().length < 30){ $('#letter-status').textContent = ''; return; }
  letterDebounce = setTimeout(async ()=>{
    const fd = new FormData();
    fd.append('text', text);
    try{
      const json = await fetchJSON('/api/read-letter', {method:'POST', body: fd});
      applySuggestion(json.suggested_denial_language, json.suggested_denial_language
        ? 'We pre-selected a reason below based on this. Double check it looks right.'
        : "Couldn't tell the reason automatically, please choose it below.",
        json.suggested_treatment_category);
      extractedReasonCandidates = json.extracted_reasons || [];
      refreshReasonDraftIfOpen();
    }catch(e){ /* silent -- this is a convenience, not required */ }
  }, 700);
});

async function handlePdfUpload(f){
  $('#letter-status').textContent = 'Reading your PDF…';
  const fd = new FormData();
  fd.append('file', f);
  try{
    const json = await fetchJSON('/api/read-letter', {method:'POST', body: fd});
    $('#letter').value = json.text;
    applySuggestion(json.suggested_denial_language, json.suggested_denial_language
      ? 'Got it. We pre-selected a reason below. Double check it looks right.'
      : "Got the text, but couldn't tell the reason automatically, please choose it below.",
      json.suggested_treatment_category);
    extractedReasonCandidates = json.extracted_reasons || [];
    refreshReasonDraftIfOpen();
  }catch(e){
    $('#letter-status').textContent = friendlyFetchError(e);
  }
}

// The actual OCR call, pulled out so both Check's letter field and Build's
// scan-to-start entry point (P3-2 Path A) share one implementation instead
// of two copies of the Tesseract wiring drifting apart. No fetch() in here
// either -- see handleImageOCR's own comment for why that matters.
// P3-7: grayscale + a min/max contrast stretch, done entirely on-device via
// canvas before the image ever reaches Tesseract. Tested against a real
// photographed denial letter (angled, creased, uneven lighting): this alone
// removed a whole line of garbage Tesseract produced trying to read the
// plan's logo graphic as text, and fixed several words nothing else here
// changed ("Ify ou disagree" -> "If you disagree"). Falls back to the
// original file untouched if canvas processing fails for any reason (e.g.
// an unsupported image format) rather than blocking the OCR attempt.
async function preprocessForOCR(file){
  try{
    const bmp = await createImageBitmap(file);
    const canvas = document.createElement('canvas');
    canvas.width = bmp.width;
    canvas.height = bmp.height;
    const ctx = canvas.getContext('2d');
    ctx.drawImage(bmp, 0, 0);
    const imgData = ctx.getImageData(0, 0, canvas.width, canvas.height);
    const d = imgData.data;
    const gray = new Uint8ClampedArray(d.length / 4);
    for(let i = 0, j = 0; i < d.length; i += 4, j++){
      gray[j] = 0.299*d[i] + 0.587*d[i+1] + 0.114*d[i+2];
    }
    let min = 255, max = 0;
    for(let j = 0; j < gray.length; j++){
      if(gray[j] < min) min = gray[j];
      if(gray[j] > max) max = gray[j];
    }
    const range = Math.max(1, max - min);
    for(let i = 0, j = 0; i < d.length; i += 4, j++){
      const v = Math.round((gray[j] - min) * 255 / range);
      d[i] = d[i+1] = d[i+2] = v;
    }
    ctx.putImageData(imgData, 0, 0);
    return await new Promise(res => canvas.toBlob(b => res(b || file), 'image/png'));
  }catch(e){
    return file;
  }
}

async function runOCR(f, onProgress){
  // P2-10: a real bug found by testing with an actual photo, not assumed
  // working from the plan that built it -- Tesseract.js spins up its own
  // Web Worker internally and calls importScripts() with these paths from
  // *inside* that worker, where a root-relative URL ('/static/...')
  // doesn't resolve against the page's origin the way it does everywhere
  // else in this app. That silently broke every photo-OCR attempt (a
  // SyntaxError inside the worker, caught by the caller as a generic
  // failure) until these became absolute URLs.
  const base = location.origin;
  const preprocessed = await preprocessForOCR(f);
  const { data: { text } } = await Tesseract.recognize(preprocessed, 'eng', {
    langPath: base + '/static/tesseract/lang-data',
    corePath: base + '/static/tesseract/tesseract-core.wasm.js',
    workerPath: base + '/static/tesseract/worker.min.js',
    logger: onProgress
  });
  return text;
}

function ocrProgressLabel(m){
  return {
    'loading tesseract core': 'Loading the reading tool…',
    'loading language traineddata': 'Downloading language data (first time only)…',
    'recognizing text': `Reading your photo… ${Math.round(m.progress*100)}%`
  }[m.status];
}

// OCR, entirely on-device. No fetch() anywhere in this function -- the photo
// and the text pulled from it never leave the browser. Tesseract.js itself
// is self-hosted under /static/tesseract/ for the same reason: a CDN script
// would be this app's first-ever third-party network request, and it would
// silently break offline once installed as a PWA.
async function handleImageOCR(f){
  if(typeof Tesseract === 'undefined'){
    $('#letter-status').textContent = "Photo reading isn't available right now. Try pasting the text instead.";
    return;
  }
  $('#letter-status').textContent = 'Getting ready…';
  try{
    const text = await runOCR(f, m => {
      const label = ocrProgressLabel(m);
      if(label) $('#letter-status').textContent = label;
    });
    if(text.trim().length < 30){
      $('#letter-status').textContent = "Couldn't read much from that photo. Try better lighting or a straighter angle, or paste the text instead.";
      return;
    }
    $('#letter').value = text.slice(0, MAX_LETTER_CHARS);
    const suggested = detectDenialLanguageClientSide(text);
    // P2-10/P3-2: detectTreatmentCategoryClientSide() is the same on-device
    // mirror the Build-tab scan handler already uses -- the photo's text
    // still never leaves the browser for this path either.
    applySuggestion(suggested, suggested
      ? 'Got it. Read entirely on your device. We pre-selected a reason below; double check it looks right.'
      : "Got the text, but couldn't tell the reason automatically, please choose it below.",
      detectTreatmentCategoryClientSide(text));
    // P2-10: extracted entirely on-device, same as the OCR text itself --
    // this never becomes a network request, unlike the paste/PDF path's
    // server-side extraction.
    extractedReasonCandidates = extractDenialReasonsClientSide(text);
    refreshReasonDraftIfOpen();
  }catch(e){
    $('#letter-status').textContent = "Couldn't read that photo. Try a clearer photo, or paste the text instead.";
  }
}

$('#letter-file').addEventListener('change', async ()=>{
  const f = $('#letter-file').files[0];
  if(!f) return;
  if(f.type.startsWith('image/')) await handleImageOCR(f);
  else await handlePdfUpload(f);
});

// -- P3-2 Path A: scan a denial letter straight from the Build tab ---------
// The Build tab is otherwise gated entirely on a finished Check (there's
// nothing to build until treatment_category is known), so this is a real
// second entry point, not a cosmetic shortcut: read the letter, fill in
// treatment_category, denial_language and the extracted reasons wherever
// they can genuinely be found, and only ask the person for what scanning
// actually couldn't tell us. Never invents a category it isn't confident
// about -- see detect_treatment_category()'s own reasoning in
// recourse_app.py -- so the honest outcome on an ambiguous letter is
// landing on Check with the reason(s) already filled in and a plain
// notice of what's still needed, not a guess.
async function handleBuildScan(f){
  const statusEl = $('#build-letter-status');
  statusEl.textContent = 'Reading your letter…';
  let text = '', reasons = [], denialLanguage = null, category = null;
  try{
    if(f.type.startsWith('image/')){
      if(typeof Tesseract === 'undefined'){
        statusEl.textContent = "Photo reading isn't available right now. Try the Check tab and paste the text instead.";
        return;
      }
      text = await runOCR(f, m => {
        const label = ocrProgressLabel(m);
        if(label) statusEl.textContent = label;
      });
      if(text.trim().length < 30){
        statusEl.textContent = "Couldn't read much from that photo. Try better lighting, or use the Check tab to paste the text instead.";
        return;
      }
      // P2-10: on-device only, same as Check's own photo path -- never sent
      // anywhere. See extractDenialReasonsClientSide()/detectDenialLanguageClientSide().
      reasons = extractDenialReasonsClientSide(text);
      denialLanguage = detectDenialLanguageClientSide(text);
      category = detectTreatmentCategoryClientSide(text);
    }else{
      const fd = new FormData();
      fd.append('file', f);
      const json = await fetchJSON('/api/read-letter', {method:'POST', body: fd});
      text = json.text;
      reasons = json.extracted_reasons || [];
      denialLanguage = json.suggested_denial_language;
      category = json.suggested_treatment_category;
    }
  }catch(e){
    statusEl.textContent = f.type.startsWith('image/')
      ? "Couldn't read that photo. Try a clearer photo, or use the Check tab to paste the text instead."
      : friendlyFetchError(e);
    return;
  }

  $('#letter').value = text.slice(0, MAX_LETTER_CHARS);
  if(denialLanguage) $('#denial').value = denialLanguage;
  extractedReasonCandidates = reasons;
  statusEl.textContent = '';

  if(category){
    $('#cat').value = category;
    showInstantEstimate();
    location.hash = 'check';
    $('#form').requestSubmit();
  }else{
    location.hash = 'check';
    scrollToCheckForm();
    $('#letter-status').textContent = reasons.length
      ? tr('letter_found_reasons_no_cat')(reasons.length)
      : tr('letter_found_nothing');
  }
}

$('#build-letter-file').addEventListener('change', async ()=>{
  const f = $('#build-letter-file').files[0];
  if(!f) return;
  await handleBuildScan(f);
});

// -- P2-1: value before effort -------------------------------------------
// The single highest-information question answered alone (type of care)
// produces a real number immediately, using META.categories' real base
// rates already loaded in boot() -- zero network round trip, so this is
// genuinely instant, not just fast. Everything else in the form is framed
// as sharpening this number, not a prerequisite to seeing one.

function showInstantEstimate(){
  const host = $('#instant-estimate');
  const val = $('#cat').value;
  if(!val || !META){ host.classList.add('hidden'); host.innerHTML = ''; return; }
  const cat = (META.categories || []).find(k => k.value === val);
  if(!cat){ host.classList.add('hidden'); return; }
  host.classList.remove('hidden');
  host.innerHTML = `<p style="margin:0"><b>${pct(cat.rate)}</b> of ${cat.n.toLocaleString()}
    ${esc(cat.label.toLowerCase())} cases like this were historically overturned.</p>
    <p class="hint" style="margin:6px 0 0">Based only on type of care so far. Answer more below to sharpen this into your actual odds and deadline.</p>`;
}

function scrollToCheckForm(){
  const target = $('#cat-field-anchor');
  if(!target) return;
  target.scrollIntoView({behavior: reducedMotion() ? 'auto' : 'smooth', block: 'center'});
  $('#cat').focus();
}

// A real bug found live: once someone completed a Check, there was no way
// back to a blank form except a "Start over" link buried at the very
// bottom of a long results screen -- reported as "it just defaults when
// opening" because that's genuinely what it looked like from the top.
// This resets in place (no location.reload(), which would also be
// noticeably slower) and is called from a button shown immediately,
// before any scrolling, not just at the end.
function resetCheckForm(){
  $('#out').innerHTML = '';
  $('#formwrap').classList.remove('hidden');
  $('#form').reset();
  // form.reset() doesn't fire change events on the fields it resets, so
  // anything driven by a change listener needs updating by hand.
  urgentAnswer = null;
  $('#urgent-yes')?.setAttribute('aria-pressed', 'false');
  $('#urgent-no')?.setAttribute('aria-pressed', 'false');
  $('#ddate-field')?.classList.add('hidden');
  $('#instant-estimate')?.classList.add('hidden');
  $('#othersub-field')?.classList.add('hidden');
  if($('#letter-status')) $('#letter-status').textContent = '';
  extractedReasonCandidates = [];
  scrollToCheckForm();
}

// -- submit -------------------------------------------------------------

['input', 'change'].forEach(evt => $('#form').addEventListener(evt, () => track('CheckStarted'), {once: true}));

$('#form').addEventListener('submit', async ev=>{
  ev.preventDefault();
  track('CheckSubmitted');
  const internal = $('#internal').value;
  const body = {
    denial_language: $('#denial').value || null,
    plan_type: $('#plan').value || null,
    state: $('#state').value || null,
    filed_internal_appeal: internal === '' ? null : internal === 'yes',
    final_denial_date: $('#ddate').value || null,
    is_urgent: urgentAnswer === 'yes',
    treatment_category: $('#cat').value || null,
    treatment_subtype: $('#cat').value === 'Other' ? ($('#othersub').value || null) : null,
    age_range: $('#age').value || null,
    sex: $('#sex').value || null,
    description: $('#desc').value || "",
    have: {},  // nothing confirmed yet -- the first letter must not claim
               // evidence the user hasn't said they have (see AssessRequest.have)
    lang: currentLang,
  };
  lastAssessBody = body;
  // Case-context line on the results screen reads these -- pulled straight
  // from the dropdown text the user actually saw, not a second hand-kept
  // label map that could drift from the option list.
  lastCaseLabel = {
    category: $('#cat').selectedOptions[0]?.textContent.replace(/\s*\(.*\)$/, '') || '',
    plan: $('#plan').selectedOptions[0]?.textContent || '',
    state: $('#state').selectedOptions[0]?.textContent || '',
  };
  $('#out').innerHTML=''; $('#loading').classList.remove('hidden');
  $('#go').disabled = true;
  try{
    const d = await fetchJSON('/api/assess', {method:'POST',
      headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
    // Only hide the form (and lose the chance to just retry in place)
    // once we actually have a usable result -- a P2-4 fix: this used to
    // hide the form and call render() before checking the response was
    // even ok, so a 500 produced a cryptic "Cannot read properties of
    // undefined" instead of a real message, with the form already gone.
    $('#formwrap').classList.add('hidden');
    render(d);
    track('ResultsShown');
    $('#out').insertAdjacentHTML('beforeend',
      `<p><button type="button" class="ghost" onclick="resetCheckForm()">Start over</button></p>`);
  }catch(e){
    $('#out').innerHTML = `<div class="err" role="alert">${esc(friendlyFetchError(e))}
      <p style="margin-top:10px"><button type="button" class="ghost" onclick="$('#form').requestSubmit()">${esc(tr('result_try_again'))}</button></p></div>`;
  }finally{
    $('#loading').classList.add('hidden'); $('#go').disabled = false;
    scrollTo($('#out'), {block:'start'});
    // P2-4: a screen reader user's focus otherwise just stays on the
    // submit button after this -- nothing announces that the page changed
    // underneath them. #out has tabindex="-1" (in PAGE's markup) so this
    // is a legal, silent focus move: no visible outline, no tab-order
    // side effect, just repositions where a screen reader reads from
    // next. preventScroll avoids fighting the smooth scrollTo() above.
    $('#out').focus({preventScroll: true});
  }
});

const CHEV = `<svg class="chev" width="18" height="18" viewBox="0 0 24 24" fill="none"
  stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"
  aria-hidden="true"><path d="M9 18l6-6-6-6"></path></svg>`;

function render(d){
  // Hierarchy: what to do -> deadline -> odds -> everything else collapsed.
  // The Appeal Builder is the one exception that opens by default -- it was
  // buried at the bottom of a long scroll before, and the whole point of
  // this restructure is that it doesn't get lost again.
  const t = d.triage, out = [];
  const cls = {external_review:'v-good', not_billable:'v-good',
    needs_internal_first:'v-neutral', provider_billing:'v-warn',
    surprise_billing:'v-warn', plan_exclusion:'v-warn'}[t.route] || 'v-neutral';

  // Case context: what this screen is actually about. Uses the exact label
  // text the user saw in the form -- not a fabricated insurer name, since
  // the app doesn't collect one yet. Matters once more than one case can be
  // open at a time (deadline tracking, Feature 2).
  if(lastCaseLabel && lastCaseLabel.category){
    const bits = [lastCaseLabel.category, lastCaseLabel.plan].filter(Boolean);
    out.push(`<div class="case-context">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"
        stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <path d="M9 3h6l1 4H8z"></path><path d="M6 7h12l1 13H5z"></path>
      </svg>${esc(bits.join(' · '))}</div>
      <p style="margin:-4px 0 10px"><button type="button" class="ghost"
        onclick="resetCheckForm()" style="min-height:44px;padding:9px 14px;
        font-size:13px">${esc(tr('result_check_different'))}</button></p>`);
  }

  out.push(`<div class="verdict ${cls}">
    <h2>${esc(t.headline)}</h2><p>${esc(t.explanation)}</p></div>`);

  if(t.warning){
    out.push(`<div class="ferp"><b>${esc(tr('result_important'))}</b>${esc(t.warning)}</div>`);
  }

  if(t.next_steps && t.next_steps.length){
    out.push(`<hr class="rule"><h3>${esc(tr('result_next_steps'))}</h3>
      <ol class="steps">${t.next_steps.map(s=>`<li>${esc(s)}</li>`).join('')}</ol>`);
  }

  // The routes that don't end in an appeal used to end here, with "your
  // denial isn't appealable" and nothing else. This is the real next step:
  // which groups show depends on the route and the kind of care (see
  // recourse_resources.groups_for()), so a drug denial never sees hospital
  // charity care and a hospital bill never sees drug-company programs.
  if(t.alternatives && t.alternatives.groups && t.alternatives.groups.length){
    lastAlternatives = t.alternatives;
    out.push(`<div id="alt-results">${altResultsHTML(t.alternatives)}</div>`);
  } else {
    lastAlternatives = null;
  }

  // Not every route ends in an appeal. When it doesn't, the real next step
  // is often a phone call -- so give the actual number, not just advice.
  if(t.contact_info){
    const c = t.contact_info;
    let block = `<hr class="rule"><h3>${esc(tr('result_who_to_contact'))}</h3>` + renderContact(c);
    if(c.warning) block += `<div class="ferp"><b>${esc(tr('result_important'))}</b>${esc(c.warning)}</div>`;
    out.push(block);
  }

  if(t.days_left !== null && t.days_left !== undefined){
    const u = t.urgency;
    // 'expired' (past due) rides the same red as 'critical' -- a missed
    // deadline is at least as urgent as a 3-day-left one. The original
    // code left this state uncolored; that was a real gap, not a choice.
    const k = (u==='critical'||u==='expired')?'crit':(u==='soon'?'soon':'');
    // Same three-way split recourse_triage.py's urgency_for() already
    // computes (<15 critical, <=45 soon, else normal) -- one source of
    // truth for "is this actually urgent," not a second guess made here.
    const clockIcon = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
      stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <circle cx="12" cy="12" r="9"></circle><path d="M12 7v5l3 3"></path></svg>`;
    const badgeText = {critical:tr('result_urgent'), soon:tr('result_act_soon')}[u] || tr('result_comfortable');
    const head = `<div class="metric-head"><h3>${esc(tr('result_deadline_h3'))}</h3>
      <div class="metric-icon ${k}">${clockIcon}</div></div>`;
    const txt = t.days_left < 0
      ? `${head}<div class="clock-num">${esc(tr('result_past_due'))}</div>
         <span class="badge crit">${esc(tr('result_past_due'))}</span>
         <div class="est-label">${esc(tr('result_est_deadline'))}</div>
         <div class="est-value">${esc(t.deadline)}</div>
         <div class="clock-label">${esc(tr('result_call_regulator_today'))}</div>`
      : `${head}<div class="clock-num">${t.days_left} ${esc(tr('result_days'))}</div>
         <span class="badge ${k}">${esc(badgeText)}</span>
         <div class="est-label">${esc(tr('result_est_filing_date'))}</div>
         <div class="est-value">${esc(t.deadline)}</div>`;
    out.push(`<hr class="rule"><div class="clock ${k}">${txt}</div>`);
    if(t.deadline_note) out.push(`<p class="hint">${esc(t.deadline_note)}</p>`);

    // Feature 2: deadline tracking. lastDeadlineInfo is what
    // trackCurrentDeadline() reads when the button below is clicked -- kept
    // as a variable rather than re-parsed from the DOM, same pattern as
    // lastAssessBody/lastCaseLabel above.
    lastDeadlineInfo = {deadline: t.deadline, days_left: t.days_left, urgency: u};
    out.push(`<div class="track-cta">
      <button type="button" class="ghost" id="track-deadline-btn" onclick="trackCurrentDeadline()">${esc(tr('track_deadline_cta'))}</button>
      <p class="hint">${esc(tr('track_deadline_note'))}</p>
    </div>`);

    // Feature 5: only ever rendered (and only ever shown -- see
    // applyAdvocateModeUI's class toggle) when advocate mode is on. A
    // second person's case, so it needs its own label; nothing here is
    // sent anywhere, same local-only storage as Feature 2's tracking.
    out.push(`<div class="track-cta hidden" id="advocate-add-block">
      <label for="advocate-client-label" style="font-weight:600;display:block;margin-bottom:6px">${esc(tr('result_client_label'))}</label>
      <input type="text" id="advocate-client-label" placeholder="${esc(tr('result_client_placeholder'))}" style="margin-bottom:8px">
      <button type="button" class="ghost" id="advocate-add-btn" onclick="addToCaseload()">${esc(tr('result_add_to_caseload'))}</button>
      <p class="hint" id="advocate-add-status"></p>
    </div>`);
  } else {
    lastDeadlineInfo = null;
  }

  if(d.odds){
    const o = d.odds;
    const cf = {strong:'t-won', moderate:'', limited:'t-lost'}[o.confidence] || '';
    // Green only for a genuinely favorable band -- an average or harder
    // case stays neutral ink, never a discouraging color, since the
    // product's own stance (see o.plain below) is that filing is worth it
    // either way. Same "don't cry wolf" principle as the deadline color.
    const favorable = o.band === 'strong' || o.band === 'favourable';
    const oddsIcon = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
      stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <path d="M4 16l5-6 4 4 7-9"></path><path d="M15 5h5v5"></path></svg>`;
    out.push(`<hr class="rule">
      <div class="gauge">
      <div class="metric-head"><h3>${esc(tr('result_your_odds'))}</h3>
        <div class="metric-icon ${favorable?'good':''}">${oddsIcon}</div></div>
      <div class="num ${favorable?'good':''}">${pct(o.probability)}</div>
      ${favorable ? `<span class="badge good">${esc(tr('result_favorable'))}</span>` : ''}
      <p style="margin:.8em 0 0">${esc(o.plain)}</p>
      <div class="bar"><i style="width:${(o.probability*100).toFixed(1)}%"></i></div>
      <div class="bar-note"><span>${esc(tr('result_denial_upheld'))}</span><span>${esc(tr('result_denial_overturned'))}</span></div>
      <p style="margin-top:16px">
        <span class="tag ${cf}">${esc(o.confidence)} evidence</span></p>
      <p class="hint">${esc(o.confidence_note)}</p>
      <p class="hint">${esc(o.comparison)}</p></div>`);
  }

  if(d.appeal_sections && d.letter){
    currentSections = d.appeal_sections;
    currentLetter = d.letter;
    currentErisaLetter = d.erisa_request_letter || '';
    currentMedRecordsLetter = d.medical_records_request_letter || '';
    evidenceState = {};
    personalStatement = '';
    renderBuildTab();
    saveAppealProgress();
    out.push(`<hr class="rule"><div class="case">
      <p><b data-i18n="build_cta_title">${esc(tr('build_cta_title'))}</b></p>
      <p class="hint" data-i18n="build_cta_body">${esc(tr('build_cta_body'))}</p>
      <a class="ghost" href="#build" data-i18n="build_cta_link" style="display:inline-block;
        padding:11px 18px;border:1px solid var(--border);border-radius:9px;
        text-decoration:none;color:var(--body);min-height:44px;line-height:22px">
        ${esc(tr('build_cta_link'))}</a></div>`);
  }

  if(d.checklist){
    const c = d.checklist;
    out.push(`<details class="section"><summary><h3>${esc(tr('result_wins_sinks_h3'))}</h3>${CHEV}</summary>
      <ul class="clean">${c.document_this.map(x=>`<li>${esc(x)}</li>`).join('')}</ul>
      <h3 style="margin-top:26px">${esc(tr('result_sinks_h3'))}</h3>
      <ul class="clean warn">${c.watch_out_for.map(x=>`<li>${esc(x)}</li>`).join('')}</ul></details>`);
  }

  if(d.precedents && d.precedents.length){
    const w = d.precedents.filter(p=>p.outcome==='overturned').length;
    out.push(`<details class="section"><summary><h3>${esc(tr('result_real_cases_h3'))}</h3>${CHEV}</summary>
      <p class="hint">${esc(tr('result_closest_matches'))}
      ${esc(tr('result_n_overturned')(w, d.precedents.length))}</p>
      ${d.precedents.map(p=>`<div class="case">
        <div class="case-head">
          <span class="tag ${p.outcome==='overturned'?'t-won':'t-lost'}">${p.outcome}</span>
          <span>${esc(p.state)} ${p.year ?? ''}</span>
          <span>·</span><span>${esc(p.category)}</span>
        </div><p>${esc(p.excerpt)}…</p></div>`).join('')}</details>`);
  }

  if(t.caveats && t.caveats.length){
    out.push(`<p class="disc">${t.caveats.map(esc).join(' ')}</p>`);
  }
  $('#out').innerHTML = out.join('');
  wireEvidenceChecklist();
  // render() just rebuilt #advocate-add-block from scratch (hidden by
  // default in the template), so the current advocate-mode visibility
  // state has to be re-applied every time, not just on toggle/boot.
  if(typeof applyAdvocateModeUI === 'function') applyAdvocateModeUI();
}

// -- Feature 2: deadline tracking + push reminders -----------------------
// The case itself (deadline, category, plan) never leaves this device --
// see push_store.py for the one narrow exception: if you allow
// notifications, the server remembers a push address and a send time so it
// can wake your browser later, and nothing else. Permission is only ever
// requested from trackCurrentDeadline() below, i.e. an explicit click on
// "Track this deadline" -- never on page load.

const SAVED_CASES_KEY = 'recourse_saved_cases_v1';

function loadSavedCases(){
  try{ return JSON.parse(localStorage.getItem(SAVED_CASES_KEY) || '[]'); }catch(e){ return []; }
}
function writeSavedCases(list){
  try{ localStorage.setItem(SAVED_CASES_KEY, JSON.stringify(list)); }catch(e){}
}

function urlBase64ToUint8Array(base64String){
  const padding = '='.repeat((4 - base64String.length % 4) % 4);
  const base64 = (base64String + padding).replace(/-/g, '+').replace(/_/g, '/');
  const raw = atob(base64);
  const arr = new Uint8Array(raw.length);
  for(let i=0;i<raw.length;i++) arr[i] = raw.charCodeAt(i);
  return arr;
}

async function ensurePushSubscription(){
  if(!('serviceWorker' in navigator) || !('PushManager' in window)) return {ok:false, reason:'unsupported'};
  if(typeof Notification === 'undefined') return {ok:false, reason:'unsupported'};
  if(Notification.permission === 'denied') return {ok:false, reason:'denied'};
  try{
    const reg = await navigator.serviceWorker.ready;
    let sub = await reg.pushManager.getSubscription();
    if(!sub){
      const perm = await Notification.requestPermission();
      if(perm !== 'granted') return {ok:false, reason:'denied'};
      const {publicKey} = await fetchJSON('/api/push/public-key');
      sub = await reg.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: urlBase64ToUint8Array(publicKey),
      });
    }
    return {ok:true, subscription: sub.toJSON()};
  }catch(e){
    return {ok:false, reason:'error'};
  }
}

// 30/14/3/1 days out, 9am local, per ROADMAP.md's Feature 2 spec. Anything
// already past by the time this runs is skipped, not scheduled in the past.
function reminderSchedule(deadlineISO){
  const deadline = new Date(deadlineISO + 'T09:00:00');
  const points = [
    [30, '30 days left to file your appeal'],
    [14, '14 days left to file your appeal'],
    [3, '3 days left to file your appeal'],
    [1, '1 day left to file your appeal'],
  ];
  const now = new Date();
  const out = [];
  for(const [daysBefore, title] of points){
    const sendAt = new Date(deadline.getTime() - daysBefore * 86400000);
    if(sendAt > now){
      out.push({sendAt: sendAt.toISOString(), title,
        body: 'Open Recourse to see what to do next.'});
    }
  }
  return out;
}

function daysLeftFor(deadlineISO){
  const deadline = new Date(deadlineISO + 'T00:00:00');
  const today = new Date(); today.setHours(0,0,0,0);
  return Math.round((deadline - today) / 86400000);
}

// -- P2-2: status pipeline --------------------------------------------------
// Shared by both Saved Cases (Feature 2, one patient's own deadline) and
// the Advocate Caseload (Feature 5, someone tracking several people's
// appeals) -- one implementation, not two to keep in sync, same reasoning
// as ERISA_RIGHTS being shared between the letter and the checklist.
//
// A real appeal moves through six stages. For each one, this states what
// the *plan* (or, at the external stage, the reviewer) is legally
// required to do next, and by when -- not legal advice, and not a
// replacement for the actual letter, which always controls. Sourcing,
// plainly, so this can be checked and corrected if the law changes:
//   - Internal appeal filing window: ERISA claims procedure regulation,
//     29 CFR 2560.503-1(h)(2)(i) -- plans must allow "not less than 180
//     days" to file. A floor, not a ceiling -- a plan can allow more,
//     never less, and the letter itself may state a longer window.
//   - Plan's internal appeal decision window: 29 CFR 2560.503-1(i) --
//     72 hours for urgent care, 30 days for other pre-service claims, up
//     to 60 days for post-service (already-received-care) claims. This
//     app doesn't currently ask pre- vs. post-service, so the non-urgent
//     figure is shown as "30 days (up to 60 for care already received)"
//     rather than picking one and hiding the other case.
//   - External review filing window: already computed by Check itself
//     (state_data.py's deadline_from(), per-state where verified,
//     federal floor elsewhere) -- not re-derived here, just reused via
//     the case's own tracked .deadline.
//   - External reviewer's decision window: the federal external review
//     regulation, 45 CFR 147.136(d) -- 45 days standard, 72 hours
//     expedited. States running their own process must be at least this
//     protective, so this is a floor here too -- the same "federal floor
//     estimate" disclosure the deadline map already uses for unverified
//     states, applied to a new kind of estimate.
// P3-5: labels translate via stageLabel() below (tr('stage_label_' + key)),
// not this array directly -- STAGES is also used for its keys/ordering in
// several places that don't care about display text, so the array itself
// stays the plain English source of truth and only the one render site
// (stageBlockHTML) looks up the translated label.
const STAGES = [
  {key: 'denied', label: 'Denied'},
  {key: 'internal_filed', label: 'Internal appeal filed'},
  {key: 'internal_decided', label: 'Internal decision received'},
  {key: 'external_filed', label: 'External review filed'},
  {key: 'external_decided', label: 'External decision received'},
  {key: 'resolved', label: 'Resolved'},
];
function stageLabel(key){
  return tr('stage_label_' + key) ?? (STAGES.find(s => s.key === key) || {}).label ?? key;
}

function addDaysISO(iso, days){
  const d = new Date(iso + 'T00:00:00');
  d.setDate(d.getDate() + days);
  return d.toISOString().slice(0, 10);
}

// What's owed at the CURRENT stage, and by when -- returns null once
// there's nothing further to wait on (external_decided, resolved), or
// when the case has no dated entry for the current stage yet (nothing to
// count forward from).
function stageObligation(entry){
  const stage = entry.stage || 'denied';
  const stageDate = (entry.stageDates && entry.stageDates[stage]) || entry.createdAt?.slice(0, 10);
  if(!stageDate) return null;
  const urgent = !!entry.isUrgent;

  if(stage === 'denied'){
    return {
      text: "File your internal appeal (unless your plan doesn't require "
        + 'one, or this is urgent and you can go straight to external review).',
      deadline: addDaysISO(stageDate, 180),
      note: 'Federal floor: at least 180 days to file (ERISA, 29 CFR '
        + '2560.503-1(h)(2)(i)). Your letter may allow more, it never allows less.',
    };
  }
  if(stage === 'internal_filed'){
    return {
      text: urgent
        ? 'Your plan must decide an urgent appeal within 72 hours.'
        : 'Your plan must decide within 30 days (up to 60 if your care was already received, not pre-authorization).',
      deadline: urgent ? null : addDaysISO(stageDate, 30),
      deadlineHoursNote: urgent ? '72 hours from filing' : null,
      note: 'Federal claims-procedure timeframes (29 CFR 2560.503-1). '
        + 'Your denial letter or plan documents control if they state a shorter window.',
    };
  }
  if(stage === 'internal_decided'){
    return {
      text: 'If upheld, file for external review. Check already calculated '
        + 'that filing deadline for you. See your tracked deadline above.',
      deadline: null,
      note: null,
    };
  }
  if(stage === 'external_filed'){
    return {
      text: urgent
        ? 'The external reviewer must decide an expedited case within 72 hours.'
        : 'The external reviewer must decide within 45 days.',
      deadline: urgent ? null : addDaysISO(stageDate, 45),
      deadlineHoursNote: urgent ? '72 hours from filing' : null,
      note: 'Federal external review floor (45 CFR 147.136(d)). Some '
        + "states run a faster process. The reviewer's acknowledgment "
        + 'letter states the exact deadline that applies to you.',
    };
  }
  return null; // external_decided, resolved: nothing further owed
}

function stageIsOverdue(entry){
  const ob = stageObligation(entry);
  if(!ob || !ob.deadline) return false;
  return daysLeftFor(ob.deadline) < 0;
}

function advanceStage(entry, outcome){
  const idx = STAGES.findIndex(s => s.key === (entry.stage || 'denied'));
  if(idx < 0 || idx >= STAGES.length - 1) return entry;
  const nextStage = STAGES[idx + 1].key;
  return {
    ...entry,
    stage: nextStage,
    stageDates: {...(entry.stageDates || {}), [nextStage]: new Date().toISOString().slice(0, 10)},
    // outcome is only ever set on the transition into 'resolved' -- see
    // the two-button prompt in stageBlockHTML() below, which is the only
    // caller that passes it.
    ...(outcome ? {outcome} : {}),
  };
}

// Shared HTML for one case's stage strip: current stage name, the
// obligation/deadline for that stage (if any), and an overdue banner.
// class="case" callers already wrap this in their own card -- this only
// returns the inner stage block, appended into that card.
// P2-9: "track them... integrated into the status pipeline, not bolted
// alongside it." The three documents themselves are generated and shown
// in Build tab (requestDocumentsHTML()), but WHO's been asked WHAT and
// WHEN belongs with the case's own stage tracking -- the same card, not
// a separate list -- since that's what "integrated" actually means here.
const REQUEST_TYPES = [
  {key: 'erisa', label: 'ERISA records request', to: 'your plan'},
  {key: 'medical_records', label: 'Medical records request', to: 'your provider'},
  {key: 'lmn', label: 'Letter of medical necessity', to: 'your prescriber'},
];
// Same translate-at-render-site pattern as stageLabel() above -- the
// array's own .label/.to stay plain English source of truth.
function requestTypeLabel(key){ return tr('request_type_label_' + key); }
function requestTypeTo(key){ return tr('request_type_to_' + key); }
// Not a legal deadline (unlike stageObligation()'s figures, which are all
// cited to a specific regulation) -- just a practical nudge. Roadmap's
// own example ("It's been 11 days. Follow up?") is the calibration.
const REQUEST_FOLLOWUP_DAYS = 10;

function requestBlockHTML(entry){
  const requests = entry.requests || {};
  const rows = REQUEST_TYPES.map(rt => {
    const r = requests[rt.key] || {};
    if(!r.sentDate){
      return `<div class="request-row">
        <span>${esc(requestTypeLabel(rt.key))}</span>
        <button type="button" class="ghost" onclick="markRequestSent('${esc(entry.id)}', '${entry._store}', '${rt.key}')">${esc(tr('request_mark_sent')(requestTypeTo(rt.key)))}</button>
      </div>`;
    }
    const days = daysLeftFor(r.sentDate) * -1; // days SINCE, not until
    const due = days >= REQUEST_FOLLOWUP_DAYS;
    return `<div class="request-row">
      <span>${esc(requestTypeLabel(rt.key))}, ${esc(tr('request_sent_on')(r.sentDate))}${due ? ` (${esc(tr('request_days_ago_followup')(days))})` : ''}</span>
    </div>`;
  }).join('');
  return `<div class="requests-block" style="margin-top:10px">
    <p class="hint" style="font-weight:600;margin-bottom:4px">${esc(tr('request_sent_header'))}</p>
    ${rows}
  </div>`;
}

function markRequestSent(id, store, requestKey){
  const today = new Date().toISOString().slice(0, 10);
  const update = c => c.id !== id ? c : {
    ...c,
    requests: {...(c.requests || {}), [requestKey]: {sentDate: today}},
  };
  if(store === 'saved'){
    writeSavedCases(loadSavedCases().map(update));
    renderSavedCases();
  }else{
    writeCaseload(loadCaseload().map(update));
    renderCaseloadView();
  }
}

function stageBlockHTML(entry){
  const stage = entry.stage || 'denied';
  const ob = stageObligation(entry);
  const overdue = stageIsOverdue(entry);
  const idx = STAGES.findIndex(s => s.key === stage);
  const isLast = idx === STAGES.length - 1;
  let html = `<p class="hint" style="margin-top:8px"><b>${esc(tr('stage_label_prefix'))}</b> ${esc(stageLabel(stage))}</p>`;
  // P3-5, disclosed gap: ob.text/ob.note (stageObligation() above) cite
  // specific federal regulations (29 CFR 2560.503-1, 45 CFR 147.136(d))
  // and exact deadline math -- the same category of legally-precise,
  // dynamically-generated content as the triage/odds explanation
  // sentences and state-contact notes already flagged as separate,
  // not-yet-started work in ROADMAP.md's P3-5 section. Translating those
  // sentences carelessly in the same pass as UI labels risked exactly
  // the kind of error this project has repeatedly treated as a real-harm
  // risk, not a cosmetic one -- so only the chrome AROUND them (labels,
  // buttons) is translated here; ob.text/ob.note render in English in
  // both languages until that dedicated pass happens.
  if(ob){
    html += `<p class="hint">${esc(ob.text)}</p>`;
    if(ob.deadline){
      html += `<p class="hint">${esc(tr('stage_expected_by'))} <b>${esc(ob.deadline)}</b>${overdue ? ', ' : ''}${
        overdue ? `<b>${esc(tr('stage_overdue'))}</b>` : ''}.</p>`;
    }else if(ob.deadlineHoursNote){
      html += `<p class="hint">${esc(tr('stage_expected_within')(ob.deadlineHoursNote))}.</p>`;
    }
    if(ob.note) html += `<p class="hint" style="font-size:12.5px">${esc(ob.note)}</p>`;
  }
  if(overdue){
    html += `<div class="err" role="status">${esc(tr('stage_overdue_warning')(
      stage === 'external_filed' ? tr('stage_reviewer') : tr('stage_plan')))}</div>`;
  }
  const nextKey = (STAGES[idx + 1] || {}).key;
  if(nextKey === 'resolved'){
    // The transition into 'resolved' is the one place an outcome needs
    // capturing -- two explicit buttons instead of one generic "advance"
    // button, so the win/lose fact is recorded in the same click that
    // closes the case out, not a separate step someone can skip.
    html += `<p style="margin-top:8px;display:flex;gap:8px;flex-wrap:wrap">
      <button type="button" class="ghost" onclick="advanceCaseStage('${esc(entry.id)}', '${entry._store}', 'won')">${esc(tr('stage_mark_won'))}</button>
      <button type="button" class="ghost" onclick="advanceCaseStage('${esc(entry.id)}', '${entry._store}', 'lost')">${esc(tr('stage_mark_lost'))}</button>
    </p>`;
  }else if(!isLast){
    html += `<p style="margin-top:8px"><button type="button" class="ghost" `
      + `onclick="advanceCaseStage('${esc(entry.id)}', '${entry._store}')">`
      + `${esc(tr('stage_mark_as')(stageLabel((STAGES[idx + 1] || {}).key || '')))}</button></p>`;
  }
  html += requestBlockHTML(entry);
  return html;
}

async function trackCurrentDeadline(){
  if(!lastDeadlineInfo || lastDeadlineInfo.days_left === null || lastDeadlineInfo.days_left === undefined) return;
  const btn = $('#track-deadline-btn');
  if(btn) btn.disabled = true;

  const today = new Date().toISOString().slice(0, 10);
  const entry = {
    id: 'c' + Date.now().toString(36) + Math.random().toString(36).slice(2, 7),
    createdAt: new Date().toISOString(),
    deadline: lastDeadlineInfo.deadline,
    category: (lastCaseLabel && lastCaseLabel.category) || '',
    plan: (lastCaseLabel && lastCaseLabel.plan) || '',
    state: (lastCaseLabel && lastCaseLabel.state) || '',
    // Raw option values (not the display text above) -- kept only so a
    // resolved case can prefill Community's report form with values its
    // <select>s actually recognize. See startOutcomeReportFromCase().
    categoryValue: (lastAssessBody && lastAssessBody.treatment_category) || '',
    stateValue: (lastAssessBody && lastAssessBody.state) || '',
    planValue: (lastAssessBody && lastAssessBody.plan_type) || '',
    reminderIds: [],
    pushStatus: 'none', // 'none' | 'active' | 'declined' | 'unsupported'
    outcome: null, // set when advanced to 'resolved'
    isUrgent: !!(lastAssessBody && lastAssessBody.is_urgent),
    stage: 'denied',
    stageDates: {denied: today},
  };
  writeSavedCases([...loadSavedCases(), entry]);
  renderSavedCases();

  const schedule = reminderSchedule(lastDeadlineInfo.deadline);
  if(schedule.length){
    const sub = await ensurePushSubscription();
    if(sub.ok){
      try{
        const data = await fetchJSON('/api/push/subscribe', {method:'POST',
          headers:{'Content-Type':'application/json'},
          body: JSON.stringify({subscription: sub.subscription, reminders: schedule})});
        entry.reminderIds = data.ids || [];
        entry.subscription = sub.subscription; // reused by the Settings "send test" action
        entry.pushStatus = 'active';
      }catch(e){
        entry.pushStatus = 'declined';
      }
    }else{
      entry.pushStatus = sub.reason === 'unsupported' ? 'unsupported' : 'declined';
    }
  }
  writeSavedCases(loadSavedCases().map(c => c.id === entry.id ? entry : c));
  renderSavedCases();
  if(btn){ btn.disabled = false; btn.textContent = tr('track_deadline_on'); }
}

async function deleteSavedCase(id){
  if(!confirm(tr('saved_case_delete_confirm'))) return;
  const cases = loadSavedCases();
  const found = cases.find(c => c.id === id);
  writeSavedCases(cases.filter(c => c.id !== id));
  renderSavedCases();
  if(found && found.reminderIds && found.reminderIds.length){
    try{
      await fetchJSON('/api/push/cancel', {method:'POST',
        headers:{'Content-Type':'application/json'},
        body: JSON.stringify({ids: found.reminderIds})});
    }catch(e){}
  }
}

function renderSavedCases(){
  const host = $('#saved-cases');
  if(!host) return;
  const cases = loadSavedCases();
  if(!cases.length){ host.innerHTML = ''; host.classList.add('hidden'); return; }
  host.classList.remove('hidden');
  const rows = cases.slice()
    .sort((a, b) => daysLeftFor(a.deadline) - daysLeftFor(b.deadline))
    .map(c => {
      const n = daysLeftFor(c.deadline);
      const label = [c.category, c.plan].filter(Boolean).join(' · ') || tr('saved_case_untitled');
      const left = n < 0 ? tr('saved_case_past_due')
        : n === 1 ? tr('saved_case_one_day') : tr('saved_case_days_left')(n);
      const k = (n < 0 || n <= 14) ? 'crit' : (n <= 45 ? 'soon' : '');
      const pushNote = c.pushStatus === 'active' ? tr('saved_case_reminders_on')
        : c.pushStatus === 'unsupported' ? tr('push_unsupported')
        : c.pushStatus === 'declined' ? tr('push_permission_denied') : '';
      return `<div class="case saved-case">
        <div class="saved-case-row">
          <div>
            <div class="saved-case-label">${esc(label)}</div>
            <div class="saved-case-days ${k}">${esc(left)}</div>
          </div>
          <button type="button" class="ghost" onclick="deleteSavedCase('${c.id}')">${esc(tr('saved_case_delete'))}</button>
        </div>
        ${pushNote ? `<p class="hint">${esc(pushNote)}</p>` : ''}
        ${stageBlockHTML({...c, _store: 'saved'})}
        ${(c.stage || 'denied') === 'resolved' ? `<p style="margin-top:8px">
          <button type="button" class="ghost" onclick="startOutcomeReportFromCase('${esc(c.id)}', 'saved')">
            Report this outcome to Community</button></p>` : ''}
      </div>`;
    }).join('');
  host.innerHTML = `<h2 class="subhead">${esc(tr('saved_cases_h2'))}</h2>${rows}`;
}

// -- Feature 5: Advocate mode caseload -------------------------------------
// A deliberately separate store from Feature 2's saved-cases -- a single
// patient tracking their own one or two deadlines is a different concept
// from an advocate tracking several other people's, and mixing them would
// make both views confusing. Same local-only storage discipline either
// way; see Settings' Privacy section for exactly what that means here.

const ADVOCATE_STORAGE_KEY = 'recourse_advocate_caseload_v1';

// P2-2: migrates any pre-existing entry from the old 3-value status
// (open/filed/resolved) to the new 6-stage pipeline, in place, on every
// read -- no separate migration step to remember to run, and it's a
// no-op once every entry already has a stage. No real users yet (this
// hasn't shipped publicly), so a lossy-but-reasonable mapping is fine:
// 'open' -> denied, 'filed' -> external_filed (closest meaning to the
// old generic "filed"), 'resolved' -> resolved.
function migrateCaseloadEntry(c){
  if(c.stage) return c;
  const stage = c.status === 'resolved' ? 'resolved'
    : c.status === 'filed' ? 'external_filed' : 'denied';
  return {...c, stage, stageDates: {[stage]: (c.createdAt || '').slice(0, 10)}};
}
function loadCaseload(){
  try{
    const raw = JSON.parse(localStorage.getItem(ADVOCATE_STORAGE_KEY) || '[]');
    return raw.map(migrateCaseloadEntry);
  }catch(e){ return []; }
}
function writeCaseload(list){
  try{ localStorage.setItem(ADVOCATE_STORAGE_KEY, JSON.stringify(list)); }catch(e){}
}

function renderAdvocateBanner(){
  const el = $('#advocate-banner-text');
  if(!el) return;
  const n = loadCaseload().length;
  el.textContent = tr('advocate_banner_text')(n);
}

// Deliberately reuses whatever the Check tab just assessed (lastDeadlineInfo
// / lastCaseLabel) rather than a second intake form -- one set of triage
// logic, not two to keep in sync. Adding a client means running their
// actual denial through Check first, same as anyone else would.
function addToCaseload(){
  const labelInput = $('#advocate-client-label');
  const status = $('#advocate-add-status');
  const label = (labelInput.value || '').trim();
  if(!label){ status.textContent = 'Add a client label first.'; return; }
  if(!lastDeadlineInfo){ status.textContent = 'Run an assessment first.'; return; }
  const today = new Date().toISOString().slice(0, 10);
  const entry = {
    id: 'a' + Date.now().toString(36) + Math.random().toString(36).slice(2, 7),
    createdAt: new Date().toISOString(),
    clientLabel: label,
    category: (lastCaseLabel && lastCaseLabel.category) || '',
    plan: (lastCaseLabel && lastCaseLabel.plan) || '',
    state: (lastCaseLabel && lastCaseLabel.state) || '',
    // Raw option values, kept alongside the display text above for the
    // same reason as Saved Cases -- see startOutcomeReportFromCase().
    categoryValue: (lastAssessBody && lastAssessBody.treatment_category) || '',
    stateValue: (lastAssessBody && lastAssessBody.state) || '',
    planValue: (lastAssessBody && lastAssessBody.plan_type) || '',
    deadline: lastDeadlineInfo.deadline,
    outcome: null, // set when advanced to 'resolved' via the caseload UI
    isUrgent: !!(lastAssessBody && lastAssessBody.is_urgent),
    stage: 'denied',
    stageDates: {denied: today},
  };
  writeCaseload([...loadCaseload(), entry]);
  labelInput.value = '';
  status.textContent = `Added ${label} to your caseload.`;
  renderAdvocateBanner();
}

// Shared by both Saved Cases and the Advocate Caseload -- looks up the
// right store by name, advances that one case, persists, and re-renders
// whichever view is showing it.
function advanceCaseStage(id, store, outcome){
  if(store === 'saved'){
    writeSavedCases(loadSavedCases().map(c => c.id === id ? advanceStage(c, outcome) : c));
    renderSavedCases();
  }else{
    writeCaseload(loadCaseload().map(c => c.id === id ? advanceStage(c, outcome) : c));
    renderCaseloadView();
    renderAdvocateBanner();
  }
}

function removeFromCaseload(id){
  if(!confirm('Remove this case from your caseload? This only affects what\'s saved on this device.')) return;
  writeCaseload(loadCaseload().filter(c => c.id !== id));
  renderCaseloadView();
  renderAdvocateBanner();
}

function caseloadStats(cases){
  const open = cases.filter(c => (c.stage || 'denied') !== 'resolved');
  const bands = {crit: 0, soon: 0, normal: 0};
  open.forEach(c => {
    const n = daysLeftFor(c.deadline);
    if(n < 0 || n <= 14) bands.crit++;
    else if(n <= 45) bands.soon++;
    else bands.normal++;
  });
  return {
    total: cases.length, open: open.length,
    resolved: cases.filter(c => (c.stage || 'denied') === 'resolved').length,
    overdue: cases.filter(stageIsOverdue).length,
    bands,
  };
}

let caseloadSort = 'urgency';
$('#caseload-sort-urgency')?.addEventListener('click', () => setCaseloadSort('urgency'));
$('#caseload-sort-label')?.addEventListener('click', () => setCaseloadSort('label'));
$('#caseload-sort-category')?.addEventListener('click', () => setCaseloadSort('category'));

function setCaseloadSort(sort){
  caseloadSort = sort;
  ['urgency', 'label', 'category'].forEach(s =>
    $('#caseload-sort-' + s)?.setAttribute('aria-pressed', String(s === sort)));
  renderCaseloadView();
}

function renderCaseloadView(){
  const cases = loadCaseload();
  const stats = caseloadStats(cases);
  const statsHost = $('#caseload-stats');
  if(statsHost) statsHost.innerHTML = `
    <div><b>${stats.total}</b><span>${esc(tr('caseload_stat_total')(stats.total))}</span></div>
    <div><b>${stats.open}</b><span>${esc(tr('caseload_stat_open'))}</span></div>
    <div><b>${stats.bands.crit}</b><span>${esc(tr('caseload_stat_urgent'))}</span></div>
    <div><b>${stats.overdue}</b><span>${esc(tr('caseload_stat_overdue')(stats.overdue))}</span></div>`;

  const sorted = cases.slice().sort((a, b) => {
    if(caseloadSort === 'label') return a.clientLabel.localeCompare(b.clientLabel);
    if(caseloadSort === 'category') return (a.category || '').localeCompare(b.category || '');
    return daysLeftFor(a.deadline) - daysLeftFor(b.deadline);
  });

  const list = $('#caseload-list');
  if(!list) return;
  // The product owner, live testing: "its unclear how caseload works and how it can be
  // used." Root cause: the only path that ever populates a caseload (the
  // "Add to caseload" button on a Check result) is itself hidden unless
  // Advocate mode is on (see applyAdvocateModeUI()) -- so anyone who lands
  // here with it off saw an empty list telling them to click a button that
  // doesn't exist for them, with no explanation why. Show the actual next
  // step instead of the generic empty-state in that specific case.
  if(!sorted.length && !ADVOCATE_MODE){
    list.innerHTML = `<p class="hint">${esc(tr('caseload_advocate_off'))}</p>`;
    return;
  }
  if(!sorted.length){
    list.innerHTML = `<p class="hint">${esc(tr('caseload_empty'))}</p>`;
    return;
  }
  list.innerHTML = sorted.map(c => {
    const n = daysLeftFor(c.deadline);
    const left = n < 0 ? tr('saved_case_past_due')
      : n === 1 ? tr('saved_case_one_day') : tr('saved_case_days_left')(n);
    const k = (n < 0 || n <= 14) ? 'crit' : (n <= 45 ? 'soon' : '');
    const meta = [c.category, c.state].filter(Boolean).join(' · ');
    return `<div class="case saved-case">
      <div class="saved-case-row">
        <div>
          <div class="saved-case-label">${esc(c.clientLabel)}</div>
          ${meta ? `<div class="hint">${esc(meta)}</div>` : ''}
          <div class="saved-case-days ${k}">${esc(left)}</div>
        </div>
        <button type="button" class="ghost" onclick="removeFromCaseload('${c.id}')">Remove</button>
      </div>
      ${stageBlockHTML({...c, _store: 'advocate'})}
      ${(c.stage || 'denied') === 'resolved' ? `<p style="margin-top:8px">
        <button type="button" class="ghost" onclick="startOutcomeReportFromCase('${esc(c.id)}', 'advocate')">
          Report this outcome to Community</button></p>` : ''}
    </div>`;
  }).join('');
}

// -- Feature 3: community outcome reports ---------------------------------
// No existing patient community organizes around the fight with the
// insurer instead of the diagnosis -- this does. Structured fields
// (category/plan/state/outcome/days/sections) publish immediately; the one
// free-text field is held for review -- see community_store.py for
// exactly what that means and why. The whole tab stays in "coming soon"
// mode, enforced by the server not just this script, until real community
// guidelines are published.

const COMMUNITY_TOKEN_KEY = 'recourse_community_token_v1';
function communityToken(){
  let t = safeLocalGet(COMMUNITY_TOKEN_KEY);
  if(!t){
    t = 'u' + Date.now().toString(36) + Math.random().toString(36).slice(2, 10);
    try{ localStorage.setItem(COMMUNITY_TOKEN_KEY, t); }catch(e){}
  }
  return t;
}

let COMMUNITY_INITED = false;

async function initCommunity(){
  if(COMMUNITY_INITED) return;
  COMMUNITY_INITED = true;

  const catSel = $('#cr-category'), filterSel = $('#cr-filter-category');
  (META.categories || []).forEach(k=>{
    for(const sel of [catSel, filterSel]){
      const o = document.createElement('option');
      o.value = k.value; o.textContent = k.label;
      sel.appendChild(o);
    }
  });
  const stateSel = $('#cr-state');
  (META.states || []).forEach(s=>{
    const o = document.createElement('option');
    o.value = s.code; o.textContent = s.name;
    stateSel.appendChild(o);
  });

  try{
    const {sections} = await fetchJSON('/api/community/sections');
    $('#cr-sections').innerHTML = sections.map(s => `
      <label class="check" style="font-weight:400;margin-bottom:6px">
        <input type="checkbox" value="${esc(s.id)}" class="cr-section-box"> ${esc(s.title)}
      </label>`).join('');
  }catch(e){}

  const {published} = await fetchJSON('/api/community/guidelines-status');
  if(!published){
    $('#community-gate').innerHTML = `<div class="case">
      <p><b>${esc(tr('community_coming_soon'))}</b></p>
      <p class="hint">${esc(tr('community_gate_hint'))}</p></div>`;
    return;
  }
  $('#community-gate').innerHTML = '';
  $('#community-live').classList.remove('hidden');
  await loadCommunityReports();
}

$('#community-new-btn')?.addEventListener('click', ()=>{
  $('#community-form').classList.toggle('hidden');
});

// P2-2: the status pipeline's "feeds directly into outcome reporting"
// requirement. A resolved case already has everything Community's report
// form asks for -- category, state, plan type, and win/lose -- so this
// jumps straight to Community, opens the form, and prefills all of it.
// The free-text field and the age-gate checkbox are deliberately left for
// the person to fill in themselves: the free text is meant to be in their
// own words, and the age confirmation has to be an active choice, not
// something a case record can answer for them.
function startOutcomeReportFromCase(id, store){
  const cases = store === 'saved' ? loadSavedCases() : loadCaseload();
  const entry = cases.find(c => c.id === id);
  if(!entry) return;
  location.hash = '#community';
  showView('community');
  if($('#community-gate') && !$('#community-gate').classList.contains('hidden')
     && $('#community-gate').innerHTML.trim()){
    return; // guidelines not published yet -- nothing to prefill into
  }
  $('#community-form').classList.remove('hidden');
  if($('#cr-category')) $('#cr-category').value = entry.categoryValue || '';
  if($('#cr-state')) $('#cr-state').value = entry.stateValue || '';
  if($('#cr-plan')) $('#cr-plan').value = entry.planValue || '';
  if($('#cr-outcome') && entry.outcome) $('#cr-outcome').value = entry.outcome;
  scrollTo($('#community-form'), {block: 'start'});
  $('#cr-freetext')?.focus({preventScroll: true});
}

$('#community-form')?.addEventListener('submit', async ev=>{
  ev.preventDefault();
  const status = $('#community-submit-status');
  status.textContent = '';
  const sections = [...document.querySelectorAll('.cr-section-box:checked')].map(b => b.value);
  const body = {
    category: $('#cr-category').value,
    plan_type: $('#cr-plan').value || null,
    state: $('#cr-state').value || null,
    outcome: $('#cr-outcome').value,
    days_to_resolution: $('#cr-days').value ? Number($('#cr-days').value) : null,
    evidence_sections: sections,
    free_text: $('#cr-freetext').value || '',
    age_confirmed: $('#cr-age-gate').checked,
    owner_token: communityToken(),
  };
  if(!body.category || !body.outcome){
    status.textContent = 'Choose a type of care and an outcome.';
    return;
  }
  // COPPA: no posting under 13. Checked here for a fast, clear message,
  // and again server-side in add_report() -- the client check alone is
  // trivial to bypass, so it can't be the only enforcement.
  if(!body.age_confirmed){
    status.textContent = 'Please confirm you are 13 or older to post.';
    return;
  }
  try{
    const saved = await fetchJSON('/api/community/report', {method:'POST',
      headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)});
    rememberMyCommunityReport(saved.id);
    $('#community-form').reset();
    $('#community-form').classList.add('hidden');
    status.textContent = '';
    await loadCommunityReports();
  }catch(e){
    status.textContent = friendlyFetchError(e);
  }
});

// Backs the guidelines' "you can delete anything you've posted at any
// time" -- there are no accounts, so the only way this browser can later
// prove which posts are its own is remembering the ids locally.
const MY_COMMUNITY_REPORTS_KEY = 'recourse_my_community_reports_v1';
function myCommunityReportIds(){
  try{ return JSON.parse(localStorage.getItem(MY_COMMUNITY_REPORTS_KEY) || '[]'); }catch(e){ return []; }
}
function rememberMyCommunityReport(id){
  if(!id) return;
  const ids = myCommunityReportIds();
  if(!ids.includes(id)){
    ids.push(id);
    try{ localStorage.setItem(MY_COMMUNITY_REPORTS_KEY, JSON.stringify(ids)); }catch(e){}
  }
}
async function deleteMyCommunityReport(id, btn){
  if(!confirm('Delete this post? This cannot be undone.')) return;
  btn.disabled = true;
  try{
    await fetchJSON(`/api/community/report/${id}/delete-own`, {method:'POST',
      headers:{'Content-Type':'application/json'},
      body: JSON.stringify({token: communityToken()})});
    const ids = myCommunityReportIds().filter(x => x !== id);
    try{ localStorage.setItem(MY_COMMUNITY_REPORTS_KEY, JSON.stringify(ids)); }catch(e){}
    await loadCommunityReports();
  }catch(e){
    btn.disabled = false;
  }
}

$('#cr-filter-category')?.addEventListener('change', () => loadCommunityReports());

async function loadCommunityReports(){
  const category = $('#cr-filter-category').value || '';
  const qs = category ? `?category=${encodeURIComponent(category)}` : '';
  let reports, agg;
  try{
    [{reports}, agg] = await Promise.all([
      fetchJSON('/api/community/reports' + qs),
      fetchJSON('/api/community/aggregate' + qs),
    ]);
  }catch(e){
    $('#community-aggregate').textContent = '';
    $('#community-list').innerHTML = `<p class="hint err" role="alert">${esc(friendlyFetchError(e))}
      <button type="button" class="ghost" onclick="loadCommunityReports()" style="margin-left:6px">${esc(tr('result_try_again'))}</button></p>`;
    return;
  }

  $('#community-aggregate').textContent = agg.small_sample
    ? tr('community_agg_small')(agg.total_reports)
    : tr('community_agg_full')(agg.total_reports, pct(agg.overturn_rate));

  const outcomeLabel = {won: tr('community_outcome_won_tag'), lost: tr('community_outcome_lost_tag'),
                         waiting: tr('community_outcome_waiting_tag')};
  const mine = myCommunityReportIds();
  $('#community-list').innerHTML = reports.length ? reports.map(r => `
    <div class="case">
      <div class="case-head">
        <span class="tag ${r.outcome==='won'?'t-won':(r.outcome==='lost'?'t-lost':'')}">${esc(outcomeLabel[r.outcome] || r.outcome)}</span>
        <span>${esc(r.category)}</span>
        ${r.state ? `<span>&middot; ${esc(r.state)}</span>` : ''}
        ${r.days_to_resolution != null ? `<span>&middot; ${r.days_to_resolution} ${esc(tr('result_days'))}</span>` : ''}
      </div>
      ${r.free_text ? `<p>${esc(r.free_text)}</p>` : ''}
      <p style="margin-top:8px;display:flex;gap:8px;flex-wrap:wrap">
        <button type="button" class="ghost" style="padding:6px 12px;min-height:44px;font-size:12.5px"
          onclick="flagCommunityReport('${r.id}', this)">${esc(tr('community_report_btn'))}</button>
        ${mine.includes(r.id) ? `<button type="button" class="ghost" style="padding:6px 12px;min-height:44px;font-size:12.5px"
          onclick="deleteMyCommunityReport('${r.id}', this)">${esc(tr('community_delete_post'))}</button>` : ''}
      </p>
    </div>`).join('') : `<p class="hint">${esc(category ? tr('community_no_reports_cat') : tr('community_no_reports'))}</p>`;
}

async function flagCommunityReport(id, btn){
  btn.disabled = true;
  try{
    await fetchJSON(`/api/community/report/${id}/flag`, {method:'POST',
      headers:{'Content-Type':'application/json'},
      body: JSON.stringify({token: communityToken()})});
    btn.textContent = 'Reported';
    await loadCommunityReports();
  }catch(e){
    btn.disabled = false;
  }
}

// -- Appeal Builder (its own tab, reachable without redoing the triage
// flow) ----------------------------------------------------------------
// Core finding this whole feature is built on: appeals lose on documentation
// gaps, not medical merit -- true across every category studied
// independently. So instead of handing over a static letter, confirm what
// you actually have, get told exactly how to get what you don't, and watch
// the letter build itself from the real answer. The checklist, letter and
// your answers live in memory AND are saved to this device (localStorage)
// so switching tabs, or refreshing the page, never loses your work -- see
// the Privacy note in Settings, which says exactly that.

// v2 storage key: the shape changed from one flat checklist to ten
// sections with per-section state, so a bump keeps an old v1 save from
// ever being loaded into a renderer that no longer understands its shape.
const APPEAL_STORAGE_KEY = 'recourse_appeal_progress_v2';
let currentSections = null;   // the ten sections from /api/assess's appeal_sections
let currentLetter = '';       // last letter text
let currentErisaLetter = '';  // P2-9: standalone request to the plan
let currentMedRecordsLetter = ''; // P2-9: standalone request to the provider
let personalStatement = '';   // section 9, free text, included verbatim
let evidenceState = {};       // {sectionId: {itemIndex: 'yes'|'no'|'unsure'}}

function saveAppealProgress(){
  if(!currentSections || !lastAssessBody) return;
  try{
    localStorage.setItem(APPEAL_STORAGE_KEY, JSON.stringify({
      body: lastAssessBody, sections: currentSections, letter: currentLetter,
      erisaLetter: currentErisaLetter, medRecordsLetter: currentMedRecordsLetter,
      evidenceState, personalStatement,
    }));
  }catch(e){ /* storage full or blocked -- progress just won't survive a refresh this time */ }
}

function restoreAppealProgress(){
  let saved = null;
  try{ saved = JSON.parse(localStorage.getItem(APPEAL_STORAGE_KEY) || 'null'); }catch(e){}
  if(!saved || !saved.sections) return;
  lastAssessBody = saved.body;
  currentSections = saved.sections;
  currentLetter = saved.letter || '';
  currentErisaLetter = saved.erisaLetter || '';
  currentMedRecordsLetter = saved.medRecordsLetter || '';
  evidenceState = saved.evidenceState || {};
  personalStatement = saved.personalStatement || '';
  renderBuildTab();
}

function clearAppealProgress(){
  if(!confirm(tr('build_clear_confirm'))) return;
  try{ localStorage.removeItem(APPEAL_STORAGE_KEY); }catch(e){}
  currentSections = null;
  currentLetter = '';
  evidenceState = {};
  personalStatement = '';
  renderBuildTab();
}

// P2-3: "export a case as a file, and import it back" -- cross-device sync
// without accounts. The exported file is exactly what's already in
// localStorage under APPEAL_STORAGE_KEY (the same object
// saveAppealProgress() writes and restoreAppealProgress() reads), wrapped
// in a small envelope so an unrelated JSON file, or a case file from a
// future incompatible storage version, is rejected with a clear message
// instead of silently corrupting whatever's already on this device.
const CASE_FILE_KIND = 'recourse_appeal_progress';

function exportCaseFile(){
  let saved = null;
  try{ saved = localStorage.getItem(APPEAL_STORAGE_KEY); }catch(e){}
  if(!saved) return;
  const envelope = {app: 'recourse', kind: CASE_FILE_KIND,
    exported_at: new Date().toISOString(), data: JSON.parse(saved)};
  const blob = new Blob([JSON.stringify(envelope, null, 2)], {type: 'application/json'});
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = 'recourse-case-' + new Date().toISOString().slice(0, 10) + '.json';
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

// Import only appears on Build's empty state (see #build-empty) -- the
// whole point is loading a case onto a device that doesn't have one yet.
// Overwriting an existing in-progress case from a second file is a real
// but separate feature (needs its own confirm-before-overwrite step) and
// isn't built here.
async function handleCaseFileImport(f){
  const statusEl = $('#case-file-status');
  try{
    const envelope = JSON.parse(await f.text());
    if(envelope.app !== 'recourse' || envelope.kind !== CASE_FILE_KIND ||
       !envelope.data || !envelope.data.sections){
      statusEl.textContent = "That doesn't look like a Recourse case file, nothing was changed.";
      return;
    }
    localStorage.setItem(APPEAL_STORAGE_KEY, JSON.stringify(envelope.data));
    statusEl.textContent = '';
    restoreAppealProgress();
  }catch(e){
    statusEl.textContent = "Couldn't read that file, nothing was changed.";
  }
}

$('#case-file-input').addEventListener('change', async ()=>{
  const f = $('#case-file-input').files[0];
  if(!f) return;
  await handleCaseFileImport(f);
  $('#case-file-input').value = '';
});

function overallCompleteness(){
  let have = 0, total = 0;
  (currentSections || []).filter(s => s.kind === 'checklist').forEach(s => {
    const state = evidenceState[s.id] || {};
    have += Object.values(state).filter(v => v === 'yes').length;
    total += (s.items || []).length;
  });
  return {have, total};
}

// P2-8: section 1 is the confirm-your-reasons step until reasons have
// actually been confirmed (lastAssessBody.reasons non-empty) -- once
// confirmed, section 1 renders normally (server-side sections() already
// lists them as recorded checklist items). extractedReasonCandidates
// comes from whichever letter-reading path ran (paste/PDF via the
// server's extract_denial_reasons(), or OCR via the client-side mirror);
// [] means no letter was provided at all, which is exactly when the
// roadmap's manual-entry path is the only option shown.
let extractedReasonCandidates = [];

function reasonConfirmationHTML(section){
  const rows = extractedReasonCandidates.map((r, i) => `
    <div class="reason-draft-row" data-category="${esc(r.category || '')}">
      <label class="check" style="align-items:flex-start">
        <input type="checkbox" class="reason-draft-include" checked>
        <textarea class="reason-draft-text" rows="2" aria-label="${esc(tr('reason_confirm_aria_n')(i+1))}">${esc(r.text)}</textarea>
      </label>
    </div>`).join('');
  const manualRows = `<div id="reason-draft-manual"></div>`;
  const intro = extractedReasonCandidates.length
    ? tr('reason_confirm_found')(extractedReasonCandidates.length)
    : tr('reason_confirm_none');
  return `<details class="section" id="section-${section.id}" open>
    <summary><h2 class="subhead">${section.number}. ${esc(section.title)}</h2>${CHEV}</summary>
    <p class="hint">${esc(intro)}</p>
    <div id="reason-draft-list">${rows}</div>
    ${manualRows}
    <p style="margin-top:8px"><button type="button" class="ghost" onclick="addManualReasonRow()">${esc(tr('reason_confirm_add'))}</button></p>
    <p style="margin-top:14px;display:flex;gap:8px;flex-wrap:wrap">
      <button type="button" onclick="confirmReasonsFromUI()">${esc(tr('reason_confirm_build'))}</button>
      <button type="button" class="ghost" onclick="skipReasonConfirmation()">${esc(tr('reason_confirm_skip'))}</button>
    </p>
  </details>`;
}

function addManualReasonRow(){
  const host = $('#reason-draft-manual');
  if(!host) return;
  const row = document.createElement('div');
  row.className = 'reason-draft-row';
  row.dataset.category = '';
  row.innerHTML = `<label class="check" style="align-items:flex-start">
    <input type="checkbox" class="reason-draft-include" checked>
    <textarea class="reason-draft-text" rows="2" aria-label="${esc(tr('reason_confirm_aria_additional'))}" placeholder="${esc(tr('reason_confirm_placeholder'))}"></textarea>
  </label>`;
  host.appendChild(row);
  row.querySelector('textarea').focus();
}

function readReasonDraftFromUI(){
  return [...document.querySelectorAll('.reason-draft-row')]
    .filter(row => row.querySelector('.reason-draft-include').checked)
    .map(row => ({
      text: row.querySelector('.reason-draft-text').value.trim(),
      category: row.dataset.category || null,
    }))
    .filter(r => r.text);
}

async function confirmReasonsFromUI(){
  const reasons = readReasonDraftFromUI();
  if(!reasons.length){
    skipReasonConfirmation();
    return;
  }
  await rebuildWithReasons(reasons);
}

async function skipReasonConfirmation(){
  await rebuildWithReasons([]);
}

// The one function that actually changes which sections exist (not just
// the letter text) -- separate from regenerateLetter()'s debounced
// live-update, which only ever touches currentLetter since evidence-
// checkbox changes never change section shape. Confirming reasons does.
async function rebuildWithReasons(reasons){
  if(!lastAssessBody) return;
  const body = {...lastAssessBody, reasons, lang: currentLang};
  try{
    const d = await fetchJSON('/api/assess', {method:'POST',
      headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
    lastAssessBody = body;
    if(d.appeal_sections) currentSections = d.appeal_sections;
    if(d.letter) currentLetter = d.letter;
    if(d.erisa_request_letter) currentErisaLetter = d.erisa_request_letter;
    if(d.medical_records_request_letter) currentMedRecordsLetter = d.medical_records_request_letter;
    saveAppealProgress();
    renderBuildTab();
  }catch(e){
    const host = $('#reason-draft-list');
    if(host) host.insertAdjacentHTML('afterend',
      `<p class="hint err" role="alert">${esc(friendlyFetchError(e))}</p>`);
  }
}

function openReasonEditor(){
  extractedReasonCandidates = (lastAssessBody && lastAssessBody.reasons) || [];
  lastAssessBody = {...lastAssessBody, reasons: []};
  renderBuildTab();
}

// A real race caught while testing: the letter-reading handlers are
// async (a server round trip for paste/PDF, on-device OCR time for
// photos), so extractedReasonCandidates can still be populating after
// someone has already reached Build tab and is looking at the
// confirmation step with whatever candidates existed at that moment
// (possibly none yet). If that step is still open AND still empty --
// nothing typed, nothing unchecked -- refresh it so the now-available
// candidates actually show up. Deliberately does NOT refresh once the
// person has started interacting with it: re-rendering from
// extractedReasonCandidates at that point would silently discard
// whatever they'd already edited or added by hand.
function refreshReasonDraftIfOpen(){
  const list = document.getElementById('reason-draft-list');
  if(list && list.children.length === 0 &&
     (!document.getElementById('reason-draft-manual') ||
      document.getElementById('reason-draft-manual').children.length === 0)){
    renderBuildTab();
  }
}

function sectionHTML(section){
  if(section.id === 'denial_itself' &&
     !(lastAssessBody && lastAssessBody.reasons && lastAssessBody.reasons.length)){
    return reasonConfirmationHTML(section);
  }

  const state = evidenceState[section.id] || (evidenceState[section.id] = {});

  if(section.kind === 'rebuttal'){
    const blocks = (section.rebuttals || []).map((r, i) => {
      const rateLine = r.overturn_rate != null
        ? `<p class="hint"><b>${pct(r.overturn_rate)}</b> ${esc(tr('rebuttal_rate_line')(r.matched_case_count))}</p>`
        : r.small_sample
          ? `<p class="hint">${esc(tr('rebuttal_small_sample')(r.matched_case_count))}</p>`
          : '';
      const ex = (r.overturned_examples || [])[0];
      const exampleHTML = ex
        ? `<div class="case"><div class="case-head"><span class="tag t-won">${esc(tr('tag_overturned'))}</span>
            <span>${esc(ex.state)} ${ex.year ?? ''}</span></div>
            <p>${esc(ex.excerpt)}…</p></div>`
        : `<p class="hint">${esc(tr('rebuttal_no_example'))}</p>`;
      return `<div class="case" style="margin-bottom:14px">
        <p><b>${esc(tr('rebuttal_reason_n')(i + 1))}</b> "${esc(r.text)}"</p>
        ${rateLine}
        ${exampleHTML}
      </div>`;
    }).join('');
    return `<details class="section" id="section-${section.id}" open>
      <summary><h2 class="subhead">${section.number}. ${esc(section.title)}</h2>${CHEV}</summary>
      <p class="hint">${esc(section.intro)}</p>
      ${blocks}
      <button type="button" class="ghost" onclick="openReasonEditor()" style="margin-top:4px">${esc(tr('rebuttal_edit_reasons'))}</button>
    </details>`;
  }

  if(section.kind === 'citations'){
    const body = (section.citations && section.citations.length)
      ? `<div class="citation-list">${section.citations.map(c => `
          <div class="case"><div class="case-head"><span class="tag t-won">${esc(tr('tag_overturned'))}</span>
          <span>${esc(c.state)} ${c.year ?? ''}</span><span>·</span><span>${esc(c.category)}</span></div>
          <p>${esc(c.excerpt)}…</p></div>`).join('')}</div>`
      : `<p class="hint">${esc(tr('build_no_citations'))}</p>`;
    return `<details class="section" id="section-${section.id}">
      <summary><h2 class="subhead">${section.number}. ${esc(section.title)}</h2>${CHEV}</summary>
      <p class="hint">${esc(section.intro)}</p>${body}</details>`;
  }

  if(section.kind === 'statement'){
    return `<details class="section" id="section-${section.id}">
      <summary><h2 class="subhead">${section.number}. ${esc(section.title)}</h2>${CHEV}</summary>
      <p class="hint">${esc(section.intro)}</p>
      <textarea id="personal-statement-input" aria-label="${esc(section.title)}"
        maxlength="__MAX_PERSONAL_STATEMENT_CHARS__"
        placeholder="${esc(tr('build_statement_placeholder'))}">${esc(personalStatement)}</textarea>
      <p class="hint">${esc(tr('build_statement_note'))}</p></details>`;
  }

  // 'checklist' -- sections 1, 2, 3, 4, 5, 6, 7, 10
  const items = section.items || [], howto = section.howto || [];
  const have = Object.values(state).filter(v => v === 'yes').length;
  const rows = items.map((item, i) => {
    const val = state[i];
    return `
    <div class="evidence-item">
      <div class="evidence-item-text">${esc(item)}</div>
      <div class="evidence-tri" role="group"
        aria-label="${esc(tr('build_yes'))} / ${esc(tr('build_no'))} / ${esc(tr('build_unsure'))}">
        <button type="button" data-section="${section.id}" data-i="${i}" data-val="yes" aria-pressed="${val==='yes'}">${esc(tr('build_yes'))}</button>
        <button type="button" data-section="${section.id}" data-i="${i}" data-val="no" aria-pressed="${val==='no'}">${esc(tr('build_no'))}</button>
        <button type="button" data-section="${section.id}" data-i="${i}" data-val="unsure" aria-pressed="${val==='unsure'}">${esc(tr('build_unsure'))}</button>
      </div>
      <p class="hint evidence-howto ${val==='yes' ? 'hidden' : ''}" id="howto-${section.id}-${i}">${esc(howto[i] || '')}</p>
    </div>`;
  }).join('');
  const printBtn = section.printable
    ? `<button type="button" class="ghost" onclick="printSection('${section.id}')" style="margin-top:10px">${esc(tr('build_print'))}</button>`
    : '';

  return `<details class="section" id="section-${section.id}" ${section.number === 1 ? 'open' : ''}>
    <summary><h2 class="subhead">${section.number}. ${esc(section.title)}</h2>${CHEV}</summary>
    <p class="hint">${esc(section.intro)}</p>
    <p class="section-complete" id="section-complete-${section.id}">${esc(tr('build_section_complete')(have, items.length))}</p>
    <div id="section-items-${section.id}">${rows}</div>
    ${printBtn}
  </details>`;
}

function buildTabHTML(){
  const {have, total} = overallCompleteness();
  return `
    <div class="completeness">
      <div class="bar"><i id="completeness-bar" style="width:${(total ? have/total*100 : 0).toFixed(1)}%"></i></div>
      <div class="completeness-label" id="completeness-label">${esc(tr('build_overall_complete')(have, total))}</div>
    </div>
    ${currentSections.map(sectionHTML).join('')}
    <hr class="rule">
    <h2 class="subhead">${esc(tr('build_letter_h3'))}</h2>
    <p class="hint" id="letter-hint">${esc(tr('build_letter_hint'))}</p>
    <pre class="letter" id="ltr">${esc(currentLetter)}</pre>
    <button class="ghost" onclick="copyLetter()">${esc(tr('build_copy'))}</button>
    <button class="ghost" onclick="printFullPacket()" style="margin-left:8px">${esc(tr('build_print_packet'))}</button>
    <button class="ghost" onclick="exportCaseFile()" style="margin-left:8px">${esc(tr('build_export'))}</button>
    <button class="ghost" onclick="clearAppealProgress()" style="margin-left:8px">${esc(tr('build_clear'))}</button>
    ${requestDocumentsHTML()}`;
}

// P2-9: "generate the requests, don't just recommend them" -- two more
// real, sendable documents, addressed differently (plan vs. provider),
// each printable/shareable on its own. Tracking who's been asked what,
// and when, lives with the case's own stage tracking (stageBlockHTML(),
// P2-2) rather than a separate list here -- see rebuildWithReasons()'s
// docs and PROJECT-LOG.md for why that split is the actual integration
// point, not just a UI convenience.
function requestDocumentsHTML(){
  if(!currentErisaLetter && !currentMedRecordsLetter) return '';
  return `
    <hr class="rule">
    <h2 class="subhead">${esc(tr('reqdocs_h2'))}</h2>
    <p class="hint">${esc(tr('reqdocs_intro'))}</p>

    <details class="section">
      <summary><h2 class="subhead" style="display:inline">${esc(tr('reqdocs_erisa_h2'))}</h2>${CHEV}</summary>
      <p class="hint">${esc(tr('reqdocs_erisa_hint'))}</p>
      <pre class="letter" id="erisa-ltr">${esc(currentErisaLetter)}</pre>
      <button class="ghost" onclick="copyRequestLetter('erisa-ltr', this)">${esc(tr('reqdocs_copy'))}</button>
    </details>

    <details class="section">
      <summary><h2 class="subhead" style="display:inline">${esc(tr('reqdocs_medrec_h2'))}</h2>${CHEV}</summary>
      <p class="hint">${esc(tr('reqdocs_medrec_hint'))}</p>
      <pre class="letter" id="medrec-ltr">${esc(currentMedRecordsLetter)}</pre>
      <button class="ghost" onclick="copyRequestLetter('medrec-ltr', this)">${esc(tr('reqdocs_copy'))}</button>
    </details>`;
}

function copyRequestLetter(elId, btn){
  navigator.clipboard.writeText($('#' + elId).textContent);
  const orig = btn.textContent;
  btn.textContent = tr('build_copied');
  setTimeout(()=>{btn.textContent = orig}, 1800);
}

function renderBuildTab(){
  const empty = $('#build-empty'), content = $('#build-content');
  if(!currentSections){
    empty.classList.remove('hidden');
    content.classList.add('hidden');
    content.innerHTML = '';
    return;
  }
  empty.classList.add('hidden');
  content.classList.remove('hidden');
  content.innerHTML = buildTabHTML();
  wireEvidenceChecklist();
  wirePersonalStatement();
}

function wireEvidenceChecklist(){
  document.querySelectorAll('.evidence-tri button').forEach(btn => {
    btn.addEventListener('click', () => {
      track('BuildStarted');
      const sectionId = btn.dataset.section, i = Number(btn.dataset.i), val = btn.dataset.val;
      if(!evidenceState[sectionId]) evidenceState[sectionId] = {};
      evidenceState[sectionId][i] = val;
      document.querySelectorAll(`.evidence-tri button[data-section="${sectionId}"][data-i="${i}"]`).forEach(b =>
        b.setAttribute('aria-pressed', String(b.dataset.val === val)));
      const howtoEl = $('#howto-' + sectionId + '-' + i);
      if(howtoEl) howtoEl.classList.toggle('hidden', val === 'yes');
      updateCompleteness(sectionId);
      regenerateLetter();
      saveAppealProgress();
    });
  });
}

function wirePersonalStatement(){
  const ta = $('#personal-statement-input');
  if(!ta) return;
  let debounce = null;
  ta.addEventListener('input', () => {
    personalStatement = ta.value;
    clearTimeout(debounce);
    debounce = setTimeout(() => { regenerateLetter(); saveAppealProgress(); }, 500);
  });
}

function updateCompleteness(sectionId){
  const section = (currentSections || []).find(s => s.id === sectionId);
  if(section){
    const state = evidenceState[sectionId] || {};
    const have = Object.values(state).filter(v => v === 'yes').length;
    const label = $('#section-complete-' + sectionId);
    if(label) label.textContent = tr('build_section_complete')(have, (section.items || []).length);
  }
  const overall = overallCompleteness();
  const bar = $('#completeness-bar'), oLabel = $('#completeness-label');
  if(bar) bar.style.width = (overall.total ? overall.have / overall.total * 100 : 0).toFixed(1) + '%';
  if(oLabel) oLabel.textContent = tr('build_overall_complete')(overall.have, overall.total);
}

let letterDebounce2 = null;
async function regenerateLetter(){
  if(!lastAssessBody) return;
  clearTimeout(letterDebounce2);
  letterDebounce2 = setTimeout(async () => {
    const have = {};
    for(const [sectionId, state] of Object.entries(evidenceState)){
      have[sectionId] = Object.keys(state).filter(i => state[i] === 'yes').map(Number);
    }
    const body = {...lastAssessBody, have, personal_statement: personalStatement, lang: currentLang};
    try{
      const d = await fetchJSON('/api/assess', {method:'POST',
        headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
      if(d.letter){
        currentLetter = d.letter;
        if($('#ltr')) $('#ltr').textContent = d.letter;
        saveAppealProgress();
      }
    }catch(e){ /* the letter just won't update this round; nothing destructive */ }
  }, 300);
}

function copyLetter(){
  track('LetterCopied');
  navigator.clipboard.writeText($('#ltr').textContent);
  event.target.textContent = tr('build_copied');
  setTimeout(()=>{event.target.textContent = tr('build_copy')}, 1800);
}

// Section 3's "produces a printable prescriber-facing checklist" -- a
// dedicated off-screen area gets populated with just that section's items
// and the browser's own print dialog opens on it (see #print-area's CSS).
function printSection(sectionId){
  const section = (currentSections || []).find(s => s.id === sectionId);
  if(!section) return;
  let area = $('#print-area');
  if(!area){
    area = document.createElement('div');
    area.id = 'print-area';
    document.body.appendChild(area);
  }
  // P2-9: when reasons are confirmed, the prescriber-facing printout leads
  // with the plan's own words, not just the generic checklist -- the
  // doctor's office sees exactly what to write against.
  const reasonsHTML = (section.stated_reasons && section.stated_reasons.length)
    ? `<p><b>${esc(tr('print_stated_reasons')(section.stated_reasons.length))}</b></p>
       <ul>${section.stated_reasons.map(r => `<li>"${esc(r)}"</li>`).join('')}</ul>`
    : '';
  area.innerHTML = `<h2>${esc(section.title)}</h2><p>${esc(section.intro)}</p>
    ${reasonsHTML}
    <ul>${(section.items || []).map(i => `<li>${esc(i)}</li>`).join('')}</ul>`;
  window.print();
}

// P2-3: "single-click PDF of the complete packet" -- every modern browser's
// print dialog already offers Save as PDF, so this doesn't need a PDF
// library of its own. Same #print-area mechanism as printSection() above,
// populated with the actual letter instead of one section's checklist.
// The packet is the letter itself (what actually gets mailed/faxed/handed
// to a doctor), in a <pre> so its own line breaks print exactly as shown
// on screen -- not the how-to-document-it guidance text, which is for the
// user's own reference and was never meant to leave the app.
function printFullPacket(){
  if(!currentLetter) return;
  track('LetterPrinted');
  let area = $('#print-area');
  if(!area){
    area = document.createElement('div');
    area.id = 'print-area';
    document.body.appendChild(area);
  }
  const category = (lastCaseLabel && lastCaseLabel.category) || '';
  area.innerHTML = `<h2>Appeal${category ? ', ' + esc(category) : ''}</h2>
    <pre style="white-space:pre-wrap;font:inherit">${esc(currentLetter)}</pre>`;
  window.print();
}

restoreAppealProgress();
renderSavedCases();
boot();
</script></body></html>"""


def render_state_table() -> str:
    """An HTML table of deadlines for all 56 jurisdictions, built server-side
    from state_data.py -- the same source of truth the deadline calculator
    itself uses, so the Know Your Rights tab can never show a number that
    disagrees with what Check a Denial actually calculates."""
    import html as _html

    rows = []
    for st in sorted(state_data.STATES.values(), key=lambda s: s.name):
        window = f"{st.deadline_months} months" + ("" if st.verified else " (federal floor)")
        process = "Runs its own review" if st.process == "state" else "Federal process"
        verified = "Verified" if st.verified else "Estimate"
        warn = " ⚠" if st.warning else ""
        rows.append(
            f"<tr><td>{_html.escape(st.name)}{warn}</td><td>{process}</td>"
            f"<td>{window}</td><td>{verified}</td></tr>"
        )
    return (
        '<table class="state-table"><thead><tr><th>State</th><th>Process</th>'
        "<th>Filing window</th><th>Confidence</th></tr></thead><tbody>"
        + "".join(rows) + "</tbody></table>"
    )


def render_worked_example() -> str:
    """P2-1: the value-before-effort fix. A real, computed example -- not
    invented numbers -- so a first-time visitor sees what this tool
    actually produces within seconds of landing, before typing anything.
    Uses the same deadline math (state_data.deadline_from) and the same
    real category odds (engine().categories()) the actual Check flow
    uses, so it can never show a number the real product wouldn't. Baked
    into the page server-side, not fetched by JS, so it's present on the
    very first paint -- no dependency on /api/meta finishing first."""
    import html as _html

    top = engine().categories()[0]  # sorted by -n already; the most common category
    ny = state_data.get_state("NY")
    sample_denied = date.today() - timedelta(days=20)
    sample_deadline = ny.deadline_from(sample_denied)
    days_left = (sample_deadline - date.today()).days

    return f"""<div class="case" id="worked-example">
      <div class="case-head"><span class="tag t-won">Real example, not a demo</span></div>
      <p style="margin:0 0 14px;font-size:14.5px;color:var(--body)">A person denied
      {_html.escape(top['label'].lower())} coverage in New York 20 days ago would see
      this immediately:</p>
      <div class="worked-example-row">
        <div>
          <div class="worked-example-num">{days_left} days</div>
          <div class="hint" style="margin-top:4px">left to file</div>
        </div>
        <div>
          <div class="worked-example-num good">{round(top['rate'] * 100)}%</div>
          <div class="hint" style="margin-top:4px">of {top['n']:,} {_html.escape(top['label'].lower())}
          cases like it were overturned</div>
        </div>
      </div>
      <p style="margin:14px 0 0"><button type="button" class="ghost"
        id="worked-example-cta" onclick="scrollToCheckForm()" style="padding:11px 18px;
        border:1px solid var(--border);border-radius:9px;
        color:var(--body);min-height:44px;line-height:22px">Check your own denial &darr;</button></p>
    </div>"""


_ANALYTICS_ID_RE = re.compile(r"^[A-Za-z0-9-]{8,64}$")
_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def analytics_config() -> tuple[str, bool]:
    """(app_id, test_mode) for TelemetryDeck. Empty app_id means analytics is
    off entirely: no signals sent, and the privacy copy about them is hidden."""
    app_id = os.environ.get("TELEMETRYDECK_APP_ID", "").strip()
    if not _ANALYTICS_ID_RE.match(app_id):
        return "", False
    test = os.environ.get("TELEMETRYDECK_TEST_MODE", "").strip().lower() in ("1", "true", "yes")
    return app_id, test


def contact_email_parts() -> tuple[str, str]:
    """The About page's contact address as (user, domain), so it can be
    assembled in the browser instead of sitting in the markup for scrapers.

    There is deliberately NO default address. Nobody's personal email is in
    this code. With RECOURSE_CONTACT_EMAIL unset (or not a plain address) this
    returns ("", "") and the whole Contact block on the About page is hidden,
    the same way the analytics copy is hidden until analytics is configured."""
    raw = os.environ.get("RECOURSE_CONTACT_EMAIL", "").strip()
    if not _EMAIL_RE.match(raw):
        return "", ""
    user, domain = raw.rsplit("@", 1)
    return user, domain


def render_page() -> str:
    """PAGE with server-side content injected: the phrase-cue list (so the
    client-side OCR path can match denial reasons without ever sending the
    extracted text anywhere, and without a second hand-maintained copy
    drifting out of sync with detect_denial_language()), and the state
    deadline table (so Know Your Rights can never disagree with what Check
    a Denial actually calculates).

    No Spanish content is injected here. ROADMAP.md's standing rule:
    scaffold the translation layer now, produce actual Spanish strings
    last, after every other feature is built -- see the `tr()` wrapper in
    PAGE's <script> and I18N.en. There is deliberately no I18N.es yet."""
    analytics_id, analytics_test = analytics_config()
    contact_user, contact_domain = contact_email_parts()
    return (
        PAGE.replace("__ANALYTICS_APP_ID__", json.dumps(analytics_id))
            .replace("__ANALYTICS_TEST_MODE__", "true" if analytics_test else "false")
            .replace("__ANALYTICS_HIDDEN__", "" if analytics_id else "hidden")
            .replace("__CONTACT_HIDDEN__", "" if contact_user else "hidden")
            .replace("__CONTACT_USER__", contact_user)
            .replace("__CONTACT_DOMAIN__", contact_domain)
            .replace("__DENIAL_PHRASE_CUES_JSON__", json.dumps(DENIAL_PHRASE_CUES))
            .replace("__DENIAL_CATEGORY_CUES_JSON__", json.dumps(DENIAL_CATEGORY_CUES))
            .replace("__MAX_LETTER_CHARS__", str(MAX_LETTER_CHARS))
            .replace("__MAX_DESCRIPTION_CHARS__", str(MAX_DESCRIPTION_CHARS))
            .replace("__MAX_PERSONAL_STATEMENT_CHARS__", str(MAX_PERSONAL_STATEMENT_CHARS))
            .replace("__MAX_EXTRACTED_REASONS__", str(MAX_EXTRACTED_REASONS))
            .replace("__STATE_DEADLINE_TABLE__", render_state_table())
            .replace("__FERP_OUTAGE_NOTICE__", state_data.FERP_OUTAGE_NOTICE)
            .replace("__WORKED_EXAMPLE__", render_worked_example())
    )


@app.get("/", response_class=HTMLResponse)
def home():
    return render_page()


if __name__ == "__main__":
    import uvicorn

    print("Warming engine (loads the 103,586-case index)...")
    engine()
    print("Ready. http://localhost:8000")
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 8000)),
                log_level="warning")
