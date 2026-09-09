"""
RECOURSE - The engine. Everything the app needs, behind one object.

WHAT THIS FILE IS, IN PLAIN LANGUAGE
------------------------------------
`recourse_triage.py` decides what situation someone is in.
This file does everything after that:

  odds()        what are this person's real chances, and how does that
                compare to everyone else in their category
  precedents()  find real adjudicated cases that resemble theirs
  checklist()   what evidence has historically won cases like theirs
  draft()       assemble an appeal letter from all of the above

A DESIGN CHOICE WORTH DEFENDING
-------------------------------
The appeal letter is generated from a TEMPLATE, not from a language model.

That is deliberate, and if a judge asks why we didn't "just use AI," this is
the answer: a language model writing a medical-legal document for a sick
person can invent a citation, a statistic, or a clinical claim. The user
would then send that invention to their insurer under their own name. The
downside risk is real harm to someone already in trouble.

A template can only say what we put in it. Every number in the output traces
to a specific query over 103,606 real decisions. Nothing is invented. It is
less impressive-sounding and much more defensible, and for a health product
aimed at vulnerable people that is the correct trade.

An LLM is a reasonable v2 for polishing tone, with the factual claims still
pinned to retrieved data.
"""

from __future__ import annotations

# P3-3: sentence embeddings are an optional retrieval enhancement (see
# _similarity() below) -- onnxruntime/tokenizers may not be installed at
# all, which must not break the app; everything degrades to plain TF-IDF.
# The import itself MUST happen before numpy/pandas, not just be
# try/excepted somewhere later: on Windows (confirmed by testing both
# orders directly, not assumed) onnxruntime fails with "DLL load failed
# while importing onnxruntime_pybind11_state" if numpy/pandas have already
# loaded first, almost certainly a clash between their bundled native math
# libraries. build_embeddings.py's own imports follow the same order for
# the same reason.
try:
    import onnxruntime as _ort
    from tokenizers import Tokenizer as _Tokenizer
    _EMBEDDINGS_AVAILABLE = True
except ImportError:
    _EMBEDDINGS_AVAILABLE = False

import json
import os
import re
import sqlite3
from dataclasses import dataclass
from datetime import date
from typing import Optional

import numpy as np
import pandas as pd
import scipy.sparse as sp

from recourse_triage import Case, TriageResult, Route, triage, DISCLAIMER

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(HERE, "appeal_model.joblib")
INDEX_DIR = os.path.join(HERE, "index")
CHECKLIST_PATH = os.path.join(HERE, "evidence_checklists.json")

MODEL_FEATURES = ["state", "diagnosis_cat", "treatment_cat", "denial_reason",
                  "coverage_type", "insurer", "age_range", "sex", "year", "expedited"]

# The user picks a plain-English denial reason; the model was trained on the
# vocabulary the two states actually use.
DENIAL_TO_MODEL = {
    "medical_necessity": "Medical Necessity",
    "experimental": "Experimental/Investigational",
    "level_of_care": "Medical Necessity",
}

# Display labels for Appeal Builder Section 1 -- must match the wording of
# the #denial <select> options in recourse_app.py's Check form, since this
# echoes back the reason the user already picked there.
DENIAL_REASON_LABELS = {
    "medical_necessity": '"Not medically necessary" or "does not meet clinical criteria"',
    "level_of_care": '"Lower level of care" / inpatient vs. observation',
    "experimental": '"Experimental" or "investigational"',
    "not_covered_benefit": '"Not a covered benefit" / excluded by the plan',
}
# P3-5: same four labels the Check form's own dropdown shows, translated
# consistently in both places (see recourse_app.py's I18N.es
# check_denial_opt_* keys -- duplicated here on purpose since this is a
# different runtime, not a shared import, but kept wording-identical).
DENIAL_REASON_LABELS_ES = {
    "medical_necessity": '"No es médicamente necesario" o "no cumple los criterios clínicos"',
    "level_of_care": '"Nivel de atención más bajo" / hospitalización vs. observación',
    "experimental": '"Experimental" o "en investigación"',
    "not_covered_benefit": '"No es un beneficio cubierto" / excluido por el plan',
}

# The form collects plan types in our own words. The model trained on the
# states' words. Without this mapping every plan type was an unseen value and
# the model silently fell back to its "unknown" branch.
PLAN_TO_COVERAGE = {
    "medicaid": "Medicaid", "chip": "Chip", "mltc": "Managed Long Term Care",
    "medicare_advantage": "Medicare", "marketplace": "Essential Plan",
    "employer_self_funded": "Self-Funded", "employer_fully_insured": "Ppo",
    "hmo": "Hmo", "ppo": "Ppo", "epo": "Epo", "unknown": "Unknown",
}

# ---------------------------------------------------------------------------
# Letter voice.
#
# The checklist text is written TO THE USER ("Attach session data...", "Counter
# it by showing..."). Dropping that straight into an appeal letter produced
# something addressed to the insurer but written as advice to the patient,
# which reads as incoherent. These are the same points restated in the voice of
# someone writing to their plan.
# ---------------------------------------------------------------------------

LETTER_ARGUMENTS = {
    "inpatient": [
        "The denial asserts that care could have been delivered at a lower level. "
        "The enclosed records document the specific clinical risk that made "
        "admission necessary rather than observation.",
        "A finding that I was stable at a point in time does not address whether "
        "admission was appropriate at the time the decision to admit was made. The "
        "admitting clinician's judgment is documented in the enclosed records.",
    ],
    "pharmacy": [
        "The enclosed records document the dose, the duration of therapy, and the "
        "measured clinical response to this medication.",
        "The records also document each alternative that was tried, the duration of "
        "each trial, and the specific reason it failed or was not tolerated.",
    ],
    "home_health": [
        "The enclosed records document that the care needs at issue are unscheduled "
        "and unpredictable, and therefore cannot be met by a fixed or reduced "
        "schedule of services.",
        "The records identify the specific assistance tasks required, their "
        "frequency, and the extent to which an unpaid family caregiver is currently "
        "covering them.",
    ],
    "autism": [
        "The enclosed session data and progress reports document measurable skill "
        "acquisition attributable to the current level of service.",
        "The denial relies on an absence of problem behaviors. The clinical basis "
        "for these services is remediation of documented skill deficits, which the "
        "enclosed records address directly.",
    ],
    "imaging": [
        "The enclosed records document the specific clinical findings that make this "
        "imaging study necessary, including the results of prior studies and what "
        "they were unable to resolve.",
        "The ordering clinician has documented the clinical decision that the result "
        "of this study will determine.",
    ],
    "dental": [
        "The enclosed records document functional impairment and the clinical "
        "consequences of leaving this condition untreated.",
        "Where an applicable malocclusion severity index applies, the scored "
        "assessment is enclosed.",
    ],
    "mental_health": [
        "The enclosed records document the clinical risk factors that make the "
        "requested level of care the least restrictive safe option.",
        "The records document prior treatment history, including outcomes at lower "
        "levels of care.",
    ],
    "cancer_care": [
        "The enclosed pathology, staging, and biomarker records document the "
        "specific clinical basis for this treatment, and where applicable, the "
        "national guideline that supports it for this diagnosis and stage.",
        "The enclosed records address the specific clinical criteria cited in the "
        "denial, point by point.",
    ],
    "chiropractic": [
        "The enclosed session notes document measurable functional progress, not "
        "just attendance, and the written treatment plan ties continued care to "
        "specific functional goals.",
        "The enclosed records document conservative treatment already tried and "
        "its outcome.",
    ],
    "dme": [
        "The enclosed written order documents the specific functional need this "
        "equipment addresses, and why a less costly alternative would not meet it.",
        "The enclosed assessment documents how this equipment will be used.",
    ],
    "emergency_urgent": [
        "The enclosed triage note and vital signs document how I presented at "
        "arrival, before any diagnosis was known -- which is the relevant standard, "
        "not the diagnosis ultimately reached.",
        "A reasonable person in my position would have believed this was an "
        "emergency, which is the legal standard that applies here (the \"prudent "
        "layperson\" standard).",
    ],
    "pain_management": [
        "The enclosed records document the specific functional impact of this "
        "condition and the conservative treatments already tried and their "
        "outcomes.",
        "The enclosed records address the specific clinical criteria cited in the "
        "denial, point by point.",
    ],
    "reconstructive_plastic": [
        "The enclosed records document the functional impairment this procedure "
        "addresses, separate from appearance, and the underlying diagnosis or "
        "injury that makes this reconstructive rather than cosmetic.",
        "The enclosed records address the specific clinical criteria cited in the "
        "denial, point by point.",
    ],
    "rehab_outpatient": [
        "The enclosed progress notes document measurable functional gains from "
        "treatment so far, and the specific remaining goals that require "
        "continued care.",
        "The enclosed records document what I still cannot do safely without "
        "continued therapy.",
    ],
    "substance_use": [
        "The enclosed clinical assessment documents the withdrawal risk, relapse "
        "history, or other clinical basis establishing this level of care as the "
        "safe minimum.",
        "The enclosed records document what was tried at a lower level of care "
        "and the outcome.",
    ],
    "surgery": [
        "The enclosed records document that non-surgical options have been tried "
        "or are inappropriate, and the imaging or test results supporting the "
        "surgical indication.",
        "The enclosed records address the specific clinical criteria cited in the "
        "denial, point by point.",
    ],
    "generic": [
        "The enclosed records address the specific clinical criteria cited in the "
        "denial, point by point.",
        "Where the denial states that the record does not establish a particular "
        "finding, the enclosed documentation supplies it directly.",
    ],
}

LETTER_EVIDENCE = {
    "inpatient": ["Admission notes and the documented clinical rationale for admission",
                  "Vital signs, laboratory results and monitoring records",
                  "The treating clinician's letter of medical necessity"],
    "pharmacy": ["Prescriber's letter documenting dose, duration and clinical response",
                 "Records of prior therapies tried, with dates and outcomes",
                 "Documentation of any contraindication to the preferred alternative"],
    "home_health": ["Assessment documenting the frequency and unpredictability of care needs",
                    "An itemised list of required assistance tasks",
                    "A statement of the care currently provided by unpaid caregivers"],
    "autism": ["Session data and progress reports covering the current authorization period",
               "Documentation of regression during any prior reduction in services",
               "The treatment plan tying requested hours to specific measurable goals"],
    "imaging": ["Results of prior imaging and the clinical questions left unresolved",
                "The ordering clinician's statement of the decision the study will inform",
                "Relevant risk factors, including tissue density where applicable"],
    "dental": ["Clinical examination findings and imaging",
               "Any applicable malocclusion severity index score",
               "Documentation of functional impairment"],
    "mental_health": ["Clinical assessment documenting current risk",
                      "Treatment history including outcomes at lower levels of care",
                      "The treating clinician's letter of medical necessity"],
    "cancer_care": ["Oncologist's letter naming the specific regimen or procedure, your "
                    "diagnosis and stage, and why it's appropriate now",
                    "Pathology, staging, and any genomic or biomarker test results that "
                    "support the treatment choice",
                    "Documentation that a national treatment guideline (such as NCCN) "
                    "supports this treatment for your diagnosis and stage"],
    "chiropractic": ["Session notes showing measurable functional progress, not just "
                      "attendance",
                      "A written treatment plan tying continued visits to specific "
                      "functional goals",
                      "Records of medication or physical therapy tried first, and the "
                      "outcome"],
    "dme": ["Prescribing clinician's written order naming the exact equipment and the "
            "functional need it addresses",
            "Documentation that less costly alternatives were tried or ruled out, and why",
            "A home or functional assessment showing how the equipment will be used"],
    "emergency_urgent": ["Triage notes and vital signs from the time of arrival, before "
                         "any diagnosis was known",
                         "A description of your symptoms as they presented, in your own "
                         "words",
                         "Documentation addressing why a reasonable person would have "
                         "believed this was an emergency (the \"prudent layperson\" "
                         "standard)"],
    "pain_management": ["Documentation of functional impact -- what the pain prevents, "
                        "not just a pain score",
                        "Records of conservative treatments already tried (medication, "
                        "PT, prior injections) and their outcomes",
                        "The treating clinician's rationale for why this specific "
                        "treatment is appropriate now"],
    "reconstructive_plastic": ["Documentation of functional impairment the procedure "
                               "addresses, separate from appearance",
                               "Clinical photos or measurements documenting the condition, "
                               "if taken",
                               "The surgeon's statement naming the underlying diagnosis or "
                               "injury that makes this reconstructive, not cosmetic"],
    "rehab_outpatient": ["Progress notes showing measurable functional gains from "
                         "sessions so far",
                         "A written plan tying additional visits to specific, remaining "
                         "functional goals",
                         "Documentation of what you still can't do safely without "
                         "continued therapy"],
    "substance_use": ["Clinical assessment documenting withdrawal risk, relapse history, "
                      "or why this level of care is the safe minimum",
                      "Records of what was tried at a lower level of care and the "
                      "outcome, if applicable",
                      "The treatment team's written plan with specific, measurable goals "
                      "for this level of care"],
    "surgery": ["Surgeon's letter naming the specific procedure and diagnosis, and why "
                "non-surgical options have been exhausted or are inappropriate",
                "Documentation of conservative treatments already tried (medication, "
                "therapy, injections) and their outcomes",
                "Imaging or test results that support the surgical indication"],
    "generic": ["The treating clinician's letter of medical necessity addressing the "
                "denial rationale directly",
                "Relevant clinical records, test results and dates",
                "Documentation of prior treatments attempted and their outcomes"],
}

# Parallel to LETTER_EVIDENCE -- same keys, same item order. Practical
# guidance for getting each piece of evidence: who to call, what to ask for.
# Shown in the Appeal Builder for anything not confirmed "yes". Never appears
# in the letter itself -- the letter states what you have, not what you lack.
EVIDENCE_HOWTO = {
    "inpatient": [
        "Ask the hospital's medical records department for the admission note and "
        "the physician's stated reason for admission, by name, in writing.",
        "Request the full nursing and vitals flowsheet from admission through "
        "discharge; ask specifically for anything showing instability.",
        "Ask your admitting or treating physician's office for a letter of medical "
        "necessity that responds directly to the plan's stated reason.",
    ],
    "pharmacy": [
        "Ask your prescriber's office for a letter stating the dose, how long "
        "you've been on it, and how you responded.",
        "Ask your pharmacy or prescriber for your medication history: what else "
        "was tried, when, and why it didn't work or wasn't tolerated.",
        "If a preferred or generic alternative exists, ask your prescriber to "
        "document in writing why it isn't appropriate for you.",
    ],
    "home_health": [
        "Ask the agency or care manager who assessed you for the written "
        "assessment showing why care needs happen at unpredictable times.",
        "Write this yourself if no one else has: list each task (bathing, "
        "transfers, meals) and how often it's needed.",
        "Document, in your own words or a family member's, exactly what an "
        "unpaid caregiver currently covers and what happens when they can't.",
    ],
    "autism": [
        "Ask the ABA provider for session notes and progress data covering the "
        "current authorization period.",
        "If hours were ever reduced before, ask the provider to document what "
        "regression followed -- this is unusually persuasive evidence.",
        "Ask the treatment team for the current plan with hours tied to "
        "specific, measurable goals.",
    ],
    "imaging": [
        "Request prior imaging reports from the ordering facility, and ask your "
        "clinician to state in writing what question remains unanswered.",
        "Ask the ordering clinician for a short letter: what decision this "
        "imaging informs, and why it's needed now.",
        "Ask your clinician whether risk factors apply in your case (family "
        "history, density, prior findings) and to note them in writing.",
    ],
    "dental": [
        "Ask your dentist or orthodontist's office for the exam findings and any "
        "x-rays or imaging already on file.",
        "Ask whether a malocclusion severity index score was recorded, and "
        "request it by name.",
        "Ask your provider to document specific functional impairment (chewing, "
        "speech, pain) in writing.",
    ],
    "mental_health": [
        "Ask your treating clinician for a current clinical assessment "
        "documenting risk.",
        "Ask for your treatment history, including what was tried at lower "
        "levels of care and how it went.",
        "Ask your treating clinician's office for a letter of medical necessity "
        "that responds directly to the plan's stated reason.",
    ],
    "cancer_care": [
        "Ask your oncologist's office for a letter of medical necessity that names "
        "the exact drug, regimen, or procedure, your diagnosis and stage, and why "
        "it's indicated now.",
        "Request copies of your pathology report, staging workup, and any genomic "
        "or biomarker test results from your oncology practice's medical records "
        "department.",
        "Ask your oncologist whether a national guideline (like NCCN) supports "
        "this treatment for your specific diagnosis, and ask them to cite it in "
        "writing.",
    ],
    "chiropractic": [
        "Ask your provider for session notes showing measurable progress -- "
        "range of motion, strength, function -- since starting care, not just "
        "attendance.",
        "Ask your provider for a written treatment plan that ties continued "
        "visits to specific functional goals.",
        "Ask your primary care office for records of any medications or physical "
        "therapy you tried first, and how they went.",
    ],
    "dme": [
        "Ask your prescribing clinician for a detailed written order: the exact "
        "item, and the specific functional limitation it addresses.",
        "Ask your provider to document, in writing, why a less expensive or "
        "standard alternative wouldn't meet your needs.",
        "If a home health agency, PT, or OT evaluated you, request their "
        "assessment describing how you'll use the equipment day to day.",
    ],
    "emergency_urgent": [
        "Ask medical records for the triage note and your vital signs at "
        "arrival, which show how you presented before any workup.",
        "Write down, in your own words, what your symptoms felt like and why "
        "you believed it was an emergency at the time -- this matters more than "
        "the final diagnosis.",
        "Ask the treating facility whether their note references the \"prudent "
        "layperson\" standard; if not, your appeal should raise it directly.",
    ],
    "pain_management": [
        "Ask your pain specialist to document how pain affects specific daily "
        "functions (walking, working, sleeping), not just a 1-10 scale.",
        "Request records of physical therapy, medications, or prior procedures "
        "you've tried, with dates and results.",
        "Ask your clinician for a letter explaining why this specific treatment, "
        "not a more conservative option, is appropriate for you now.",
    ],
    "reconstructive_plastic": [
        "Ask your surgeon's office for a letter that explicitly separates "
        "functional impairment (pain, movement, breathing, infection risk) from "
        "appearance.",
        "Ask whether clinical photos or measurements were taken, and request "
        "copies for your appeal.",
        "If this follows an injury, mastectomy, or congenital condition, ask "
        "your surgeon to name that underlying diagnosis explicitly -- it's "
        "often what makes a procedure reconstructive rather than cosmetic "
        "under your plan's own definition.",
    ],
    "rehab_outpatient": [
        "Ask your physical, occupational, or speech therapist for progress "
        "notes showing objective gains since sessions began.",
        "Ask your therapist for a written plan showing which specific goals "
        "still aren't met and why more visits are needed to reach them.",
        "Ask your therapist to document, specifically, what you still can't do "
        "safely or independently without continued care.",
    ],
    "substance_use": [
        "Ask your treatment provider for a clinical assessment documenting "
        "withdrawal risk or relapse history that supports this level of care.",
        "If you've tried outpatient or a lower level of care before, ask for "
        "those records and what happened.",
        "Ask your treatment team for a written plan showing specific goals "
        "tied to this level of care, not just a general diagnosis.",
    ],
    "surgery": [
        "Ask your surgeon's office for a letter of medical necessity naming the "
        "exact procedure and diagnosis, and explaining why it's needed now.",
        "Request records of any non-surgical treatments you tried first (PT, "
        "medication, injections), with dates and outcomes.",
        "Ask your surgeon for copies of the imaging or test results that support "
        "the surgical indication.",
    ],
    "generic": [
        "Ask your treating clinician's office for a letter of medical necessity "
        "that responds directly to the plan's stated reason.",
        "Request your relevant clinical records and test results, with dates, "
        "from your provider's medical records department.",
        "Ask your provider to document, in writing, what was tried before and "
        "what happened.",
    ],
}

# ---------------------------------------------------------------------------
# Appeal Builder, sections 1 and 3-10 (section 2 is LETTER_EVIDENCE/
# EVIDENCE_HOWTO above). Per ROADMAP.md: a real appeal has ten distinct
# components, not one three-item checklist. Every string here is real,
# reasoned guidance -- who to call, what to ask for -- never a fabricated
# clinical fact. See RecourseEngine.sections() for how these get filtered
# by category and route and assembled into the Builder's response.
# ---------------------------------------------------------------------------

# Single source of truth for the three ERISA-guaranteed disclosures --
# reused by draft() (section 7's letter language) and by sections()
# (section 7's checklist) so the two can never drift apart.
# Phrased in neutral third person deliberately -- used unmodified both as a
# Section 7 checklist question ("Did the plan provide...") and inside the
# first-person appeal letter ("I am requesting...").
ERISA_RIGHTS = [
    "The specific clinical rationale for the denial, applied to the "
    "member's actual medical circumstances.",
    "A copy of the internal rule, guideline, protocol, or clinical criteria "
    "relied upon in making this determination.",
    "A description of any additional information that would be necessary "
    "to approve this claim, and why.",
]
ERISA_HOWTO = [
    "You're legally entitled to this in writing. Call the number on your "
    "denial letter and ask specifically for the clinical rationale applied "
    "to your case, in writing.",
    "Ask specifically for the name of the internal rule, guideline, or "
    "clinical criteria used, and a copy of it -- not just a summary.",
    "Ask specifically what additional information, if provided, would "
    "result in approval. If they can't answer this, that failure is itself "
    "worth noting in your appeal.",
]
ERISA_RIGHTS_ES = [
    "El razonamiento clínico específico de la negación, aplicado a las "
    "circunstancias médicas reales del afiliado.",
    "Una copia de la regla interna, guía, protocolo o criterio clínico en "
    "que se basó esta determinación.",
    "Una descripción de cualquier información adicional que sería "
    "necesaria para aprobar esta reclamación, y por qué.",
]
ERISA_HOWTO_ES = [
    "Tienes derecho legal a esto por escrito. Llama al número de tu carta "
    "de negación y pide específicamente el razonamiento clínico aplicado a "
    "tu caso, por escrito.",
    "Pide específicamente el nombre de la regla interna, guía o criterio "
    "clínico utilizado, y una copia de él -- no solo un resumen.",
    "Pregunta específicamente qué información adicional, de proporcionarse, "
    "resultaría en la aprobación. Si no pueden responder esto, esa omisión "
    "en sí misma vale la pena señalarla en tu apelación.",
]

# Section 3: a checklist for what a prescriber's letter of medical necessity
# should address, keyed by the specific reason the plan gave (denial_language
# -- a different axis than treatment category, since this is about answering
# the plan's stated rationale, not the clinical specialty). Framed as
# instructions to relay to the prescriber's office, not clinical claims
# Recourse is making itself.
PRESCRIBER_CHECKLIST = {
    "medical_necessity": [
        "States the specific clinical criteria the plan cited, and responds "
        "to each one directly -- not a general diagnosis summary.",
        "Documents the patient's specific findings, severity, and relevant "
        "history that support medical necessity now.",
        "Explains why the requested treatment, not a plan-preferred "
        "alternative, is appropriate for this patient.",
        "Is signed, dated, and includes the prescriber's contact "
        "information for follow-up.",
    ],
    "level_of_care": [
        "States explicitly why a lower level of care (observation, "
        "outpatient) would not have been safe for this patient.",
        "Documents the specific clinical instability, risk, or monitoring "
        "need that required this level of care.",
        "Addresses the denial's own wording (e.g. \"could have been "
        "managed at a lower level of care\") directly.",
        "Is signed, dated, and includes the prescriber's contact "
        "information for follow-up.",
    ],
    "experimental": [
        "States why this treatment is standard of care, not experimental, "
        "for this diagnosis -- citing a guideline if one exists.",
        "Documents FDA status or approved indication, if applicable.",
        "Explains why standard or already-covered alternatives are not "
        "appropriate for this patient specifically.",
        "Is signed, dated, and includes the prescriber's contact "
        "information for follow-up.",
    ],
    "not_covered_benefit": [
        "States why this service should be classified as covered under the "
        "plan's own terms, not the excluded category the plan applied.",
        "Documents the specific medical circumstance that distinguishes "
        "this from a routinely excluded service, if applicable.",
        "References the specific plan document section the denial cites, "
        "and explains why it doesn't apply here.",
        "Is signed, dated, and includes the prescriber's contact "
        "information for follow-up.",
    ],
    "generic": [
        "States the plan's specific stated reason for denial, and responds "
        "to it directly.",
        "Documents the patient's specific clinical findings and history "
        "relevant to this request.",
        "Explains why the requested treatment is appropriate for this "
        "patient now.",
        "Is signed, dated, and includes the prescriber's contact "
        "information for follow-up.",
    ],
}
_PRESCRIBER_SIGNED_DATED_ES = (
    "Está firmada, fechada, e incluye la información de contacto del "
    "médico para dar seguimiento."
)
PRESCRIBER_CHECKLIST_ES = {
    "medical_necessity": [
        "Indica los criterios clínicos específicos que citó el plan, y "
        "responde a cada uno directamente -- no un resumen general del "
        "diagnóstico.",
        "Documenta los hallazgos específicos del paciente, la gravedad y "
        "el historial relevante que respaldan la necesidad médica ahora.",
        "Explica por qué el tratamiento solicitado, y no una alternativa "
        "preferida por el plan, es apropiado para este paciente.",
        _PRESCRIBER_SIGNED_DATED_ES,
    ],
    "level_of_care": [
        "Indica explícitamente por qué un nivel de atención más bajo "
        "(observación, ambulatorio) no habría sido seguro para este "
        "paciente.",
        "Documenta la inestabilidad clínica específica, el riesgo o la "
        "necesidad de monitoreo que requirió este nivel de atención.",
        "Aborda directamente el lenguaje mismo de la negación (por "
        "ejemplo, \"podría haberse manejado en un nivel de atención más "
        "bajo\").",
        _PRESCRIBER_SIGNED_DATED_ES,
    ],
    "experimental": [
        "Indica por qué este tratamiento es el estándar de atención, no "
        "experimental, para este diagnóstico -- citando una guía si "
        "existe.",
        "Documenta el estatus ante la FDA o la indicación aprobada, si "
        "corresponde.",
        "Explica por qué las alternativas estándar o ya cubiertas no son "
        "apropiadas específicamente para este paciente.",
        _PRESCRIBER_SIGNED_DATED_ES,
    ],
    "not_covered_benefit": [
        "Indica por qué este servicio debería clasificarse como cubierto "
        "según los propios términos del plan, no la categoría excluida "
        "que aplicó el plan.",
        "Documenta la circunstancia médica específica que distingue esto "
        "de un servicio habitualmente excluido, si corresponde.",
        "Hace referencia a la sección específica del documento del plan "
        "que cita la negación, y explica por qué no aplica aquí.",
        _PRESCRIBER_SIGNED_DATED_ES,
    ],
    "generic": [
        "Indica el motivo específico declarado por el plan para la "
        "negación, y responde a él directamente.",
        "Documenta los hallazgos clínicos específicos del paciente y el "
        "historial relevante para esta solicitud.",
        "Explica por qué el tratamiento solicitado es apropiado para este "
        "paciente ahora.",
        _PRESCRIBER_SIGNED_DATED_ES,
    ],
}
PRESCRIBER_HOWTO = {
    "medical_necessity": [
        "Give your prescriber's office a copy of the denial letter and ask "
        "them to respond to the exact criteria it cites, point by point.",
        "Ask them to include specific findings (test results, severity, "
        "history), not a general restatement of the diagnosis.",
        "Ask them to explain, in writing, why the requested treatment "
        "specifically -- not an alternative the plan prefers -- is right "
        "for you.",
        "Confirm the letter is signed, dated, and lists a phone number or "
        "email for the plan to follow up.",
    ],
    "level_of_care": [
        "Ask your prescriber to state explicitly why observation or "
        "outpatient care would not have been safe for you.",
        "Ask them to document the specific instability, risk, or "
        "monitoring need that required this level of care.",
        "Show them the denial's exact wording and ask them to respond to "
        "it directly, not in general terms.",
        "Confirm the letter is signed, dated, and lists a phone number or "
        "email for the plan to follow up.",
    ],
    "experimental": [
        "Ask your prescriber whether a professional guideline supports this "
        "treatment for your diagnosis, and to cite it if so.",
        "Ask them to note the treatment's FDA status or approved "
        "indication, if relevant to your case.",
        "Ask them to explain why standard alternatives aren't appropriate "
        "for you specifically, not just that you'd prefer this one.",
        "Confirm the letter is signed, dated, and lists a phone number or "
        "email for the plan to follow up.",
    ],
    "not_covered_benefit": [
        "Ask your prescriber's office (or your plan) which specific plan "
        "document section the denial is based on.",
        "Ask your prescriber to document any medical circumstance that "
        "makes your situation different from the routine excluded case.",
        "Read the cited plan section yourself and note anything that "
        "doesn't seem to match your situation.",
        "Confirm the letter is signed, dated, and lists a phone number or "
        "email for the plan to follow up.",
    ],
    "generic": [
        "Give your prescriber's office a copy of the denial letter and ask "
        "them to respond to its stated reason directly.",
        "Ask them to include the specific findings relevant to this "
        "request.",
        "Ask them to explain why this treatment is appropriate for you "
        "now.",
        "Confirm the letter is signed, dated, and lists a phone number or "
        "email for the plan to follow up.",
    ],
}
_PRESCRIBER_CONFIRM_SIGNED_ES = (
    "Confirma que la carta esté firmada, fechada, e incluya un número de "
    "teléfono o correo electrónico para que el plan pueda dar seguimiento."
)
PRESCRIBER_HOWTO_ES = {
    "medical_necessity": [
        "Dale a la oficina de tu médico una copia de la carta de negación "
        "y pídeles que respondan a los criterios exactos que cita, punto "
        "por punto.",
        "Pídeles que incluyan hallazgos específicos (resultados de "
        "pruebas, gravedad, historial), no una repetición general del "
        "diagnóstico.",
        "Pídeles que expliquen, por escrito, por qué el tratamiento "
        "solicitado específicamente -- no una alternativa que prefiera el "
        "plan -- es el adecuado para ti.",
        _PRESCRIBER_CONFIRM_SIGNED_ES,
    ],
    "level_of_care": [
        "Pide a tu médico que indique explícitamente por qué la "
        "observación o la atención ambulatoria no habría sido segura "
        "para ti.",
        "Pídele que documente la inestabilidad específica, el riesgo o la "
        "necesidad de monitoreo que requirió este nivel de atención.",
        "Muéstrale el texto exacto de la negación y pídele que responda "
        "directamente, no en términos generales.",
        _PRESCRIBER_CONFIRM_SIGNED_ES,
    ],
    "experimental": [
        "Pregunta a tu médico si una guía profesional respalda este "
        "tratamiento para tu diagnóstico, y que la cite si es así.",
        "Pídele que anote el estatus ante la FDA del tratamiento o la "
        "indicación aprobada, si es relevante para tu caso.",
        "Pídele que explique por qué las alternativas estándar no son "
        "apropiadas específicamente para ti, no solo que prefieres esta.",
        _PRESCRIBER_CONFIRM_SIGNED_ES,
    ],
    "not_covered_benefit": [
        "Pregunta a la oficina de tu médico (o a tu plan) en qué sección "
        "específica del documento del plan se basa la negación.",
        "Pide a tu médico que documente cualquier circunstancia médica "
        "que haga que tu situación sea diferente del caso excluido "
        "habitual.",
        "Lee tú mismo/a la sección del plan citada y anota cualquier cosa "
        "que no parezca coincidir con tu situación.",
        _PRESCRIBER_CONFIRM_SIGNED_ES,
    ],
    "generic": [
        "Dale a la oficina de tu médico una copia de la carta de negación "
        "y pídeles que respondan directamente al motivo declarado.",
        "Pídeles que incluyan los hallazgos específicos relevantes para "
        "esta solicitud.",
        "Pídeles que expliquen por qué este tratamiento es apropiado para "
        "ti ahora.",
        _PRESCRIBER_CONFIRM_SIGNED_ES,
    ],
}

# Sections 4, 5, 6, 10: broadly applicable across categories (unlike section
# 2, the *kind* of guidance here doesn't fundamentally change by medical
# specialty). {cat} is filled in with the category label at render time.
TREATMENT_HISTORY_ITEMS = [
    "Records showing what was tried before this was requested, and for how long.",
    "Documentation of why the earlier treatment failed, wasn't tolerated, or wasn't appropriate.",
]
TREATMENT_HISTORY_HOWTO = [
    "Ask your provider's office for your treatment history: what was tried, "
    "starting when, and for how long, before this {cat} request.",
    "Ask your provider to state in writing, in their own words, why the "
    "earlier approach didn't work or wasn't safe for you.",
]
TREATMENT_HISTORY_ITEMS_ES = [
    "Registros que muestren qué se probó antes de solicitar esto, y por "
    "cuánto tiempo.",
    "Documentación de por qué el tratamiento anterior falló, no fue "
    "tolerado o no fue apropiado.",
]
TREATMENT_HISTORY_HOWTO_ES = [
    "Pide a la oficina de tu proveedor tu historial de tratamiento: qué "
    "se probó, desde cuándo y por cuánto tiempo, antes de esta solicitud "
    "de {cat}.",
    "Pide a tu proveedor que indique por escrito, en sus propias "
    "palabras, por qué el enfoque anterior no funcionó o no fue seguro "
    "para ti.",
]

FUNCTIONAL_IMPACT_ITEMS = [
    "A description of specific daily activities this condition prevents or limits.",
    "Your treating clinician's written observation of this functional limitation, if documented.",
]
FUNCTIONAL_IMPACT_HOWTO = [
    "Write down, in concrete terms, what you can't do because of this: "
    "walking a certain distance, working, sleeping, self-care. Specifics "
    "persuade; words like \"bad\" or \"severe\" alone don't.",
    "Ask your clinician whether they've noted functional limitations in "
    "your chart, and request that note specifically.",
]
FUNCTIONAL_IMPACT_ITEMS_ES = [
    "Una descripción de las actividades diarias específicas que esta "
    "condición impide o limita.",
    "La observación por escrito de tu médico tratante sobre esta "
    "limitación funcional, si está documentada.",
]
FUNCTIONAL_IMPACT_HOWTO_ES = [
    "Anota, en términos concretos, qué no puedes hacer debido a esto: "
    "caminar cierta distancia, trabajar, dormir, cuidarte a ti mismo/a. "
    "Los detalles concretos convencen; palabras como \"malo\" o \"severo\" "
    "por sí solas no.",
    "Pregunta a tu médico si ha anotado limitaciones funcionales en tu "
    "expediente, y solicita específicamente esa nota.",
]

CRITERIA_REBUTTAL_ITEMS = [
    "The specific internal guideline or criteria the plan says it applied (e.g. MCG, InterQual, or its own policy).",
    "A comparison showing where that guideline was misapplied to your specific situation, if you have one.",
]
CRITERIA_REBUTTAL_HOWTO = [
    "Your denial letter may not name it. Call your plan and ask "
    "specifically: \"What internal guideline or criteria did you use for "
    "this decision, and can I have a copy?\" You're entitled to this.",
    "Once you have the guideline, ask your clinician to review it against "
    "your actual chart and note, in writing, anywhere it doesn't match "
    "your circumstances.",
]
CRITERIA_REBUTTAL_ITEMS_ES = [
    "La guía interna o criterio específico que el plan dice que aplicó "
    "(por ejemplo, MCG, InterQual, o su propia política).",
    "Una comparación que muestre dónde se aplicó incorrectamente esa "
    "guía a tu situación específica, si tienes una.",
]
CRITERIA_REBUTTAL_HOWTO_ES = [
    "Es posible que tu carta de negación no lo nombre. Llama a tu plan y "
    "pregunta específicamente: \"¿Qué guía o criterio interno usaron para "
    "esta decisión, y puedo tener una copia?\" Tienes derecho a esto.",
    "Una vez que tengas la guía, pide a tu médico que la revise contra tu "
    "expediente real y anote, por escrito, cualquier parte que no "
    "coincida con tus circunstancias.",
]

SUBMISSION_ITEMS = [
    "Confirmation of exactly where to send this (the address or portal named on your denial letter).",
    "A plan to send it by a method that proves delivery, and to keep a copy of everything.",
]
SUBMISSION_HOWTO = [
    "Your denial letter should state where to send an appeal. If it's "
    "unclear, call the number on the letter and ask specifically for the "
    "appeals submission address or portal.",
    "Certified mail with return receipt, or your plan's portal with a "
    "confirmation screenshot, are both good proof. Keep a copy of the "
    "letter and everything you send with it.",
]
SUBMISSION_ITEMS_ES = [
    "Confirmación de exactamente dónde enviar esto (la dirección o "
    "portal indicado en tu carta de negación).",
    "Un plan para enviarlo por un método que compruebe la entrega, y "
    "para conservar una copia de todo.",
]
SUBMISSION_HOWTO_ES = [
    "Tu carta de negación debería indicar dónde enviar una apelación. Si "
    "no está claro, llama al número de la carta y pregunta "
    "específicamente por la dirección o portal de presentación de "
    "apelaciones.",
    "El correo certificado con acuse de recibo, o el portal de tu plan "
    "con una captura de pantalla de confirmación, son ambas buenas "
    "pruebas. Conserva una copia de la carta y todo lo que envíes con "
    "ella.",
]


@dataclass
class Odds:
    probability: float
    category_rate: Optional[float]
    category_n: Optional[int]
    overall_rate: float
    band: str                # "strong" | "favourable" | "even" | "difficult"
    plain: str
    comparison: str
    support_n: int = 0                 # how many real cases back this estimate
    confidence: str = "limited"        # strong | moderate | limited
    confidence_note: str = ""


def _band(p: float) -> str:
    if p >= 0.70:
        return "strong"
    if p >= 0.55:
        return "favourable"
    if p >= 0.40:
        return "even"
    return "difficult"


class RecourseEngine:
    def __init__(self, load_index: bool = True):
        import joblib

        self.model = joblib.load(MODEL_PATH)
        with open(CHECKLIST_PATH, encoding="utf-8") as f:
            self.checklists = json.load(f)
        self.corpus_meta = self.checklists["generated_from"]
        self._verified_insurer = None  # set below only if load_index succeeds

        # How many real cases sit behind any given estimate. See build_support.py:
        # a 20-point subgroup miss turned out to be a 135-case cell, where the
        # observed rate is itself uncertain. Rather than hide that, we show it.
        self.support = None
        sp_path = os.path.join(HERE, "support_table.json")
        if os.path.exists(sp_path):
            with open(sp_path, encoding="utf-8") as f:
                self.support = json.load(f)

        # Search index: three plain files rather than one big pickle. See
        # build_index.py for why (a 62 MB pickle silently truncated on write
        # and only failed at load time).
        self.index = False
        if load_index and os.path.exists(os.path.join(INDEX_DIR, "matrix.npz")):
            from sklearn.feature_extraction.text import CountVectorizer

            with open(os.path.join(INDEX_DIR, "vocabulary.json"), encoding="utf-8") as f:
                v = json.load(f)
            self._idf = np.asarray(v["idf"], dtype=np.float32)
            self._counter = CountVectorizer(vocabulary=v["vocabulary"],
                                            ngram_range=(1, 2),
                                            stop_words="english")
            self.M = sp.load_npz(os.path.join(INDEX_DIR, "matrix.npz")).tocsr()
            # 2026-09-09: meta.parquet used to carry the full ~700-char case
            # excerpt for all 103,586 rows inline (a pandas `object` column
            # of Python strings is 88 MB of the 120 MB this frame used to
            # take, measured directly with df.memory_usage(deep=True)) even
            # though at most ~5 of those excerpts are ever shown in a single
            # request. Split out by migrate_snippets_to_sqlite.py: the text
            # now lives on disk in snippets.db, looked up by row position
            # only for the handful of rows actually returned, and the five
            # low-cardinality text columns below (state/treatment_cat/
            # diagnosis_cat/denial_reason/coverage_type -- 2 to 1,383 unique
            # values each, never approaching 103,586) are `category` dtype
            # instead of `object`, which pandas stores as small integer
            # codes against a value table rather than repeating the string
            # per row. Net effect: meta.parquet itself went from 20 MB to
            # 0.3 MB. See build_index.py for the same split applied to any
            # future from-scratch rebuild.
            self.meta = pd.read_parquet(os.path.join(INDEX_DIR, "meta.parquet"))
            assert self.M.shape[0] == len(self.meta), "index/meta row mismatch"
            self._snippets_db_path = os.path.join(INDEX_DIR, "snippets.db")
            self.index = True

            # P3-3: index/meta.parquet (the trimmed frame above) never kept an
            # insurer column at all -- it was excluded when the search index
            # was built, before any insurer-level use was verified safe. Now
            # that Fidelis Care's merge specifically is (see explore_data()),
            # its stat is read directly from unified_harmonised.parquet
            # instead, columns-pruned to just the two needed so this doesn't
            # pull the full 230 MB file into memory on an already
            # memory-constrained deploy (see HANDOFF.md). Computed once here,
            # not on every /api/explore call, and never allowed to break
            # startup if the file's missing or reshaped.
            self._verified_insurer = None
            try:
                uh_path = os.path.join(HERE, "unified_harmonised.parquet")
                if os.path.exists(uh_path):
                    ins = pd.read_parquet(uh_path, columns=["insurer", "overturned"])
                    name = self.VERIFIED_INSURERS[0]
                    subset = ins[ins["insurer"] == name]
                    if len(subset):
                        self._verified_insurer = {
                            "name": name, "n": int(len(subset)),
                            "rate": round(float(subset["overturned"].mean()), 4)}
            except Exception:
                pass

            # P3-3: retrieval was TF-IDF-only, which needs shared vocabulary
            # to match anything -- "denied because not medically necessary"
            # and "the plan determined the treatment lacked clinical
            # necessity" mean the same thing and share almost no words.
            # Sentence embeddings catch that; TF-IDF structurally can't.
            # Additive, not a replacement (see _similarity()): a strict
            # enhancement that falls back to pure TF-IDF whenever the
            # embeddings artifact is missing, the optional onnxruntime/
            # tokenizers packages aren't installed, or anything about
            # loading them goes wrong -- retrieval must keep working either
            # way, this can never be the thing that breaks the app.
            self._embed_sess = None
            self._embed_tok = None
            self._embeddings = None
            if _EMBEDDINGS_AVAILABLE:
                try:
                    emb_path = os.path.join(INDEX_DIR, "embeddings.npz")
                    model_path = os.path.join(INDEX_DIR, "embed_model", "model_quantized.onnx")
                    tok_path = os.path.join(INDEX_DIR, "embed_model", "tokenizer.json")
                    if os.path.exists(emb_path) and os.path.exists(model_path) and os.path.exists(tok_path):
                        embeddings = np.load(emb_path)["vectors"].astype(np.float32)
                        assert embeddings.shape[0] == len(self.meta), \
                            "embeddings/meta row mismatch"
                        sess = _ort.InferenceSession(model_path, providers=["CPUExecutionProvider"])
                        tok = _Tokenizer.from_file(tok_path)
                        tok.enable_padding(pad_id=0)
                        tok.enable_truncation(max_length=256)
                        self._embeddings = embeddings
                        self._embed_sess = sess
                        self._embed_tok = tok
                except Exception:
                    self._embed_sess = None
                    self._embed_tok = None
                    self._embeddings = None

    # Blend weight for _similarity()'s embedding component. A reasonable
    # default, not tuned against a held-out relevance-labeled evaluation
    # set -- there isn't one for this corpus -- so it leans on TF-IDF (the
    # already-verified baseline) as the larger share, with embeddings as a
    # genuine but secondary signal for the paraphrase/synonym cases TF-IDF
    # misses outright.
    EMBEDDING_WEIGHT = 0.35

    def _embed_query(self, text: str):
        """The user's own free text, embedded on the fly with the same
        self-hosted model build_embeddings.py used for the corpus -- never
        a network call, same reasoning as every other on-device/self-hosted
        model in this app (Tesseract.js, Geist). Returns None (not a zero
        vector, which would silently distort every similarity score) if
        embeddings aren't loaded at all."""
        if self._embed_sess is None:
            return None
        enc = self._embed_tok.encode(text)
        input_ids = np.array([enc.ids], dtype=np.int64)
        attn = np.array([enc.attention_mask], dtype=np.int64)
        token_type = np.zeros_like(input_ids)
        out = self._embed_sess.run(
            None, {"input_ids": input_ids, "attention_mask": attn, "token_type_ids": token_type})
        last_hidden = out[0]
        mask = attn[:, :, None].astype(np.float32)
        summed = (last_hidden * mask).sum(axis=1)
        counts = mask.sum(axis=1).clip(min=1e-9)
        mean_pooled = summed / counts
        norm = np.linalg.norm(mean_pooled, axis=1, keepdims=True)
        return (mean_pooled / np.clip(norm, 1e-9, None))[0]

    def _similarity(self, description: str):
        """The one similarity computation precedents()/overturned_citations()
        both use -- TF-IDF cosine, blended with embedding cosine when
        available. Kept as a single shared method (like _vectorise() above
        it) so the two retrieval call sites can't drift into computing
        similarity two different ways."""
        q = self._vectorise(description)
        tfidf_sims = np.asarray((self.M @ q.T).todense()).ravel()
        if self._embed_sess is None or self._embeddings is None:
            return tfidf_sims
        try:
            qv = self._embed_query(description)
        except Exception:
            return tfidf_sims
        if qv is None:
            return tfidf_sims
        emb_sims = self._embeddings @ qv
        return (1 - self.EMBEDDING_WEIGHT) * tfidf_sims + self.EMBEDDING_WEIGHT * emb_sims

    def _vectorise(self, text: str):
        """Reproduce TfidfVectorizer(sublinear_tf=True, norm='l2') by hand.

        Doing it manually rather than unpickling a fitted vectoriser means the
        index doesn't break when scikit-learn changes versions.
        """
        counts = self._counter.transform([text]).astype(np.float32)
        counts.data = 1.0 + np.log(counts.data)          # sublinear term frequency
        counts = counts.multiply(self._idf).tocsr()      # inverse document frequency
        norm = np.sqrt(counts.multiply(counts).sum())    # L2 normalise
        if norm > 0:
            counts = counts / norm
        return sp.csr_matrix(counts, dtype=np.float32)

    # -- categories ---------------------------------------------------------

    def categories(self, lang: str = "en"):
        """Category list for the form, biggest first, with their base rates.
        lang: P3-5 -- the dropdown label only, the "value" a form submits
        back stays the English category key regardless (it's a lookup key
        into self.checklists, not display text)."""
        cats = self.checklists["categories"]
        rows = [{"value": k, "label": self._lang_pick(v, "label", "label_es", lang),
                 "n": v["n_cases"], "rate": v["overturn_rate"]} for k, v in cats.items()]
        return sorted(rows, key=lambda r: -r["n"])

    def other_subtypes(self, lang: str = "en"):
        """P3-3: the optional follow-up shown only when 'Other' is picked --
        see checklist()'s own note for why treatment_category still stays
        'Other' either way. lang: same value/label split as categories()."""
        subs = self.checklists.get("other_subtypes") or {}
        rows = [{"value": k, "label": self._lang_pick(v, "label", "label_es", lang),
                 "n": v["n_cases"], "rate": v["overturn_rate"]} for k, v in subs.items()]
        return sorted(rows, key=lambda r: -r["n"])

    # -- Explore tab ----------------------------------------------------------
    # Computed from self.meta, the same retrieval index already loaded in
    # memory for precedent matching -- no separate pipeline or file to keep
    # in sync. Deliberately excludes a general insurer-level or reviewer-org
    # breakdown: HANDOFF.md flags both as unverified (merged insurer name
    # variants; uncontrolled case-mix in the reviewer-org effect) and says
    # not to publish either until checked.
    #
    # One exception, added 2026-08-22: Fidelis Care's merge is specifically
    # verified (see ROADMAP.md's P3-3 item 2 -- "Fidelis Care" and "Fidelis
    # Care New York" are the same single DBA entity, sourced against NY
    # State's own open-data portal). Every other insurer, including
    # Healthfirst, stays unverified and excluded. This is a single named
    # exception, not a reopened general breakdown -- see VERIFIED_INSURERS.
    VERIFIED_INSURERS = ("Fidelis Care",)

    def explore_data(self):
        if not self.index:
            return {"by_year": [], "by_coverage": [], "by_state": [], "verified_insurer": None}
        df = self.meta

        by_year = (
            df.groupby("year")["overturned"]
              .agg(n="count", rate="mean")
              .reset_index()
              .sort_values("year")
        )
        by_coverage = (
            df.groupby("coverage_type")["overturned"]
              .agg(n="count", rate="mean")
              .reset_index()
              .sort_values("n", ascending=False)
        )
        by_state = (
            df.groupby("state")["overturned"]
              .agg(n="count", rate="mean")
              .reset_index()
              .sort_values("n", ascending=False)
        )

        def rows(frame, key):
            return [{"key": r[key], "n": int(r["n"]), "rate": round(float(r["rate"]), 4)}
                    for r in frame.to_dict("records")]

        return {
            "by_year": rows(by_year, "year"),
            "by_coverage": rows(by_coverage, "coverage_type"),
            "by_state": rows(by_state, "state"),
            "verified_insurer": self._verified_insurer,
        }

    def _checklist_for(self, category: Optional[str]):
        if category and category in self.checklists["categories"]:
            return self.checklists["categories"][category]
        return None

    # P3-3: "Other" (6,119 cases, no useful guidance) was a real dumping
    # ground -- these are its largest genuine sub-types, each verified with
    # its own document_this/watch_out_for (see evidence_checklists.json's
    # "other_subtypes" and its own generation comment for the method and
    # why only these 9 made the cut). "advanced_imaging" (9th, added
    # 2026-08-26) was originally missed: CA and NY wrote the exact same
    # treatment_sub value with different punctuation ("...Pet/ Mri/ Ct)"
    # vs "...Pet, Mri, Ct)"), so the first pass counted each variant
    # separately and both looked too thin -- the same bug class README's
    # harmonization section already documents for ages and treatment
    # labels. treatment_category stays "Other" for stats/model purposes
    # either way -- this only sharpens which checklist is shown, never
    # what the person's case counts as.
    def _other_subtype_for(self, subtype: Optional[str]):
        subs = self.checklists.get("other_subtypes") or {}
        if subtype and subtype in subs:
            return subs[subtype]
        return None

    # P3-5: Spanish guidance text. evidence_checklists.json carries a
    # parallel "_es" field next to each English one (label_es,
    # document_this_es, watch_out_for_es / do_es / watch_es) rather than a
    # nested {en:..., es:...} structure, so the many existing readers of
    # the plain English keys (this class's other methods, recourse_evidence.py,
    # the test suite) needed no changes -- only checklist() itself, the one
    # place a language choice actually matters, picks between them. Falls
    # back to English exactly like the frontend's own tr() does whenever a
    # Spanish variant is missing, rather than ever showing a blank field.
    @staticmethod
    def _lang_pick(d: dict, en_key: str, es_key: str, lang: str):
        if lang == "es" and d.get(es_key) is not None:
            return d[es_key]
        return d[en_key]

    def checklist(self, category: Optional[str], subtype: Optional[str] = None,
                  lang: str = "en"):
        if category == "Other":
            sub = self._other_subtype_for(subtype)
            if sub:
                return {"label": self._lang_pick(sub, "label", "label_es", lang),
                        "category": "Other",
                        "guidance_key": "generic",
                        "n_cases": sub["n_cases"], "n_recent": None,
                        "overturn_rate": sub["overturn_rate"], "overturn_rate_recent": None,
                        "document_this": self._lang_pick(sub, "document_this", "document_this_es", lang),
                        "watch_out_for": self._lang_pick(sub, "watch_out_for", "watch_out_for_es", lang),
                        "evidence_items": LETTER_EVIDENCE["generic"],
                        "evidence_howto": EVIDENCE_HOWTO["generic"]}
        c = self._checklist_for(category)
        if c:
            gk = c.get("guidance_key", "generic")
            return {"label": self._lang_pick(c, "label", "label_es", lang),
                    "category": c["category"],
                    "guidance_key": gk,
                    "n_cases": c["n_cases"], "n_recent": c.get("n_recent"),
                    "overturn_rate": c["overturn_rate"],
                    "overturn_rate_recent": c.get("overturn_rate_recent"),
                    "document_this": self._lang_pick(c, "document_this", "document_this_es", lang),
                    "watch_out_for": self._lang_pick(c, "watch_out_for", "watch_out_for_es", lang),
                    "evidence_items": LETTER_EVIDENCE.get(gk, LETTER_EVIDENCE["generic"]),
                    "evidence_howto": EVIDENCE_HOWTO.get(gk, EVIDENCE_HOWTO["generic"])}
        g = self.checklists["generic"]
        return {"label": self._lang_pick(g, "label", "label_es", lang),
                "category": None, "guidance_key": "generic",
                "n_cases": None, "n_recent": None,
                "overturn_rate": None, "overturn_rate_recent": None,
                "document_this": self._lang_pick(g, "do", "do_es", lang),
                "watch_out_for": self._lang_pick(g, "watch", "watch_es", lang),
                "evidence_items": LETTER_EVIDENCE["generic"],
                "evidence_howto": EVIDENCE_HOWTO["generic"]}

    # -- Appeal Builder: the ten sections ------------------------------------
    # ROADMAP.md: "a real appeal has ten distinct components... filtered by
    # relevance to category and route." Three kinds: 'checklist' (yes/no/
    # unsure items with per-item howto), 'citations' (read-only, section 8),
    # 'statement' (a free-text field, section 9). Only called for
    # appeal-eligible cases (same gate assess() already applies before
    # calling checklist()/draft()).

    # P3-5: section titles and intro sentences are translated inline below
    # (English/Spanish ternaries) rather than pulled from module-level _ES
    # constants like the longer checklist items -- most of them interpolate
    # a case-specific value (cat_label, a reason count, a citations flag),
    # so a static constant per language wouldn't have been reusable as-is.
    def sections(self, case: Case, description: str = "", reasons: Optional[list] = None,
                 lang: str = "en"):
        """reasons: P2-8's confirmed list of {"text": ..., "category": ...}
        -- the specific sentences the plan's letter used, extracted (or
        manually entered) and confirmed by the user. None or [] means the
        old, pre-P2-8 behavior: section 1 stays procedural and section 6
        stays the generic criteria checklist, gated on the single
        case.denial_language category same as before. When reasons are
        given, section 1 reflects what was actually confirmed and section
        6 becomes one real rebuttal block per reason -- matched cases,
        split by outcome, an overturn rate among that matched set (not
        the corpus-wide category rate, which can't tell two reasons
        apart).

        lang: P3-5, added 2026-08-27 per Kiaan's explicit request to
        translate "the build letter instructions, all 10 steps." Every
        title/intro/item/howto string in this method's output is
        Spanish when lang="es" and a translation exists; the one thing
        that never translates is stated_reasons/rebuttals' underlying
        case text (item["text"], citation excerpts) -- that's either the
        user's own words or a verbatim government-document quote, not
        this app's own copy, same reasoning as excluding the letter and
        the precedent excerpts from translation."""
        es = lang == "es"
        chk = self.checklist(case.treatment_category, case.treatment_subtype, lang=lang)
        gk = chk.get("guidance_key", "generic")
        cat_label = (chk.get("label") or ("esto" if es else "this")).lower()
        dl = case.denial_language if case.denial_language in DENIAL_REASON_LABELS else None
        dl_label = (DENIAL_REASON_LABELS_ES if es else DENIAL_REASON_LABELS).get(dl) if dl else None
        reasons = reasons or []
        out = []

        # 1. The denial itself
        if reasons:
            n = len(reasons)
            intro = (f"Tu plan dio {n} motivo{'s' if n != 1 else ''} declarado"
                     f"{'s' if n != 1 else ''}. Cada uno recibe su propia refutación "
                     f"en la Sección 6, construida a partir de casos reales donde un "
                     f"revisor abordó ese mismo razonamiento." if es else
                     f"Your plan gave {n} stated reason{'s' if n != 1 else ''}. Each "
                     f"one gets its own rebuttal in Section 6, built from real cases "
                     f"where a reviewer addressed that same rationale.")
            howto_item = ("Ya registrado desde tu carta de negación -- edítalo en la "
                          "Sección 6 si algo necesita corregirse." if es else
                          "Already recorded from your denial letter -- edit it in "
                          "Section 6 if anything needs correcting.")
            out.append({
                "id": "denial_itself", "number": 1,
                "title": "La negación en sí" if es else "The denial itself",
                "kind": "checklist", "intro": intro,
                "items": [r["text"] for r in reasons],
                "howto": [howto_item] * n,
            })
        else:
            if dl_label:
                intro = (f"Nos dijiste que el motivo declarado por el plan fue: "
                         f"{dl_label}." if es else
                         f"You told us the plan's stated reason was: {dl_label}.")
            else:
                intro = ("Todo lo de abajo responde al motivo que dio tu plan." if es
                          else "Everything below responds to the reason your plan gave.")
            out.append({
                "id": "denial_itself", "number": 1,
                "title": "La negación en sí" if es else "The denial itself",
                "kind": "checklist", "intro": intro,
                "items": [("El texto exacto que usó tu carta de negación para este "
                           "motivo") if es else
                          "The exact wording your denial letter used for this reason"],
                "howto": [("Vuelve a leer tu carta de negación y copia la(s) frase(s) "
                           "exacta(s) que usa. La redacción precisa importa -- tu "
                           "refutación debe responder directamente a sus palabras, no "
                           "a una paráfrasis.") if es else
                          "Reread your denial letter and copy the exact sentence(s) "
                          "it uses. Precise wording matters -- your rebuttal should "
                          "answer their words directly, not a paraphrase."],
            })

        # 2. Clinical documentation (existing per-category evidence)
        out.append({
            "id": "documentation", "number": 2,
            "title": "Documentación clínica" if es else "Clinical documentation",
            "kind": "checklist",
            "intro": (f"Lo que históricamente ha ganado casos de {cat_label} como "
                      f"el tuyo." if es else
                      f"What's historically won {cat_label} cases like yours."),
            "items": chk["evidence_items"], "howto": chk["evidence_howto"],
        })

        # 3. Letter of medical necessity -- the highest-leverage item,
        # printable so it can be handed straight to the prescriber's office.
        # P2-9: when reasons are confirmed, the prescriber sees the plan's
        # actual stated reasons alongside the checklist, so their letter
        # answers those specific words instead of describing the
        # condition generally -- the same shift P2-8 made for Section 6,
        # applied here to the one document a *different person* has to write.
        pk = dl or "generic"
        prescriber_checklist = PRESCRIBER_CHECKLIST_ES if es else PRESCRIBER_CHECKLIST
        prescriber_howto = PRESCRIBER_HOWTO_ES if es else PRESCRIBER_HOWTO
        if es:
            intro3 = ("El documento de mayor impacto en tu apelación. Dale a la "
                      "oficina de tu médico la versión imprimible de abajo -- ya "
                      "incluye los motivos exactos declarados por el plan, para que "
                      "su carta pueda responder directamente a esas palabras."
                      if reasons else
                      "El documento de mayor impacto en tu apelación. Compara esto "
                      "con la carta que te da la oficina de tu médico, o entrégales "
                      "la versión imprimible.")
        else:
            intro3 = ("The single highest-leverage document in your appeal. "
                      "Give your prescriber's office the printable version below "
                      "-- it already includes the plan's exact stated reasons, "
                      "so their letter can answer those words directly." if reasons else
                      "The single highest-leverage document in your appeal. "
                      "Check this against the letter your prescriber's office "
                      "gives you, or hand them the printable version.")
        out.append({
            "id": "prescriber_letter", "number": 3,
            "title": "Carta de necesidad médica" if es else "Letter of medical necessity",
            "kind": "checklist", "printable": True, "intro": intro3,
            "items": prescriber_checklist.get(pk, prescriber_checklist["generic"]),
            "howto": prescriber_howto.get(pk, prescriber_howto["generic"]),
            "stated_reasons": [r["text"] for r in reasons] if reasons else None,
        })

        # 4. Treatment history
        out.append({
            "id": "treatment_history", "number": 4,
            "title": "Historial de tratamiento" if es else "Treatment history",
            "kind": "checklist",
            "intro": ("Qué se probó antes, y por qué no funcionó. Nuestros datos "
                      "muestran que la especificidad aquí es decisiva." if es else
                      "What was tried before, and why it didn't work. Our data "
                      "shows specificity here is decisive."),
            "items": list(TREATMENT_HISTORY_ITEMS_ES if es else TREATMENT_HISTORY_ITEMS),
            "howto": [h.format(cat=cat_label) for h in
                      (TREATMENT_HISTORY_HOWTO_ES if es else TREATMENT_HISTORY_HOWTO)],
        })

        # 5. Functional impact
        out.append({
            "id": "functional_impact", "number": 5,
            "title": "Impacto funcional" if es else "Functional impact",
            "kind": "checklist",
            "intro": ("Qué te impide hacer esto realmente -- algo concreto, no "
                      "adjetivos." if es else
                      "What this actually prevents you from doing -- concrete, not adjectives."),
            "items": list(FUNCTIONAL_IMPACT_ITEMS_ES if es else FUNCTIONAL_IMPACT_ITEMS),
            "howto": list(FUNCTIONAL_IMPACT_HOWTO_ES if es else FUNCTIONAL_IMPACT_HOWTO),
        })

        # 6. Reason-by-reason rebuttal (P2-8) -- one real block per stated
        # reason, always shown when reasons exist, regardless of category,
        # per the roadmap's own "one rebuttal block per stated reason."
        # Falls back to the old generic criteria checklist when no reasons
        # were confirmed (this app's original, still-tested behavior),
        # which stays gated on denial_language the way it always was --
        # a flat coverage exclusion has no "criteria" to rebut, so it
        # never gets this section.
        if reasons:
            # A reason may already carry its rebuttal fields (assess()
            # computes them once and reuses the same enriched list for
            # both sections() and draft(), rather than paying for the
            # similarity search twice per reason).
            rebuttals = [
                r if "matched_case_count" in r
                else {**r, **self.reason_rebuttal(r["text"], case.treatment_category)}
                for r in reasons
            ]
            out.append({
                "id": "criteria_rebuttal", "number": 6,
                "title": "Refutación motivo por motivo" if es else "Reason-by-reason rebuttal",
                "kind": "rebuttal",
                "intro": ("Casos reales donde un revisor abordó el mismo razonamiento "
                          "que dio tu plan -- qué tiende a revocarlo, y qué no." if es else
                          "Real cases where a reviewer addressed the same reasoning "
                          "your plan gave -- what tends to overturn it, and what doesn't."),
                "rebuttals": rebuttals,
            })
        elif dl in (None, "medical_necessity", "level_of_care", "experimental"):
            out.append({
                "id": "criteria_rebuttal", "number": 6,
                "title": "Refutación de criterios" if es else "Criteria rebuttal",
                "kind": "checklist",
                "intro": ("La propia guía del plan (MCG, InterQual, política interna) "
                          "-- ¿la aplicaron correctamente en tu caso?" if es else
                          "The plan's own guideline (MCG, InterQual, internal policy) "
                          "-- did they apply it correctly to you?"),
                "items": list(CRITERIA_REBUTTAL_ITEMS_ES if es else CRITERIA_REBUTTAL_ITEMS),
                "howto": list(CRITERIA_REBUTTAL_HOWTO_ES if es else CRITERIA_REBUTTAL_HOWTO),
            })

        # 7. Procedural failures -- the ERISA three. Universal federal
        # disclosure right for any denied health plan appeal.
        out.append({
            "id": "procedural_erisa", "number": 7,
            "title": "Fallas de procedimiento" if es else "Procedural failures",
            "kind": "checklist",
            "intro": ("Tienes derecho legal a exigir tres cosas por escrito. Si el "
                      "plan no las proporcionó, esa omisión es en sí misma motivo de "
                      "apelación." if es else
                      "You are legally entitled to demand three things in writing. "
                      "If the plan didn't provide them, that failure is itself grounds for appeal."),
            "items": list(ERISA_RIGHTS_ES if es else ERISA_RIGHTS),
            "howto": list(ERISA_HOWTO_ES if es else ERISA_HOWTO),
        })

        # 8. Supporting evidence -- real citations from similar NY overturned
        # cases, not fabricated. Self-filtering: omitted if nothing matches.
        citations = self.overturned_citations(description, case.treatment_category, k=3)
        if es:
            intro8 = ("Extractos reales de casos de Nueva York como el tuyo que "
                      "fueron revocados -- lo que los revisores realmente citaron."
                      if citations else
                      "No se encontró ningún caso de Nueva York con resultado "
                      "revocado que coincida de cerca con esta descripción -- no se "
                      "muestra nada inventado en su lugar.")
        else:
            intro8 = ("Real excerpts from New York cases like yours that were "
                      "overturned -- what reviewers actually cited." if citations else
                      "No closely matching overturned New York case was found for "
                      "this description -- nothing fabricated shown in its place.")
        out.append({
            "id": "supporting_citations", "number": 8,
            "title": "Evidencia de respaldo" if es else "Supporting evidence",
            "kind": "citations", "intro": intro8, "citations": citations,
        })

        # 9. Personal statement -- the patient's own words, verbatim.
        out.append({
            "id": "personal_statement", "number": 9,
            "title": "Declaración personal" if es else "Personal statement",
            "kind": "statement",
            "intro": ("El único lugar donde va tu propia voz. Se incluye en tu "
                      "carta exactamente como la escribas -- nada aquí se reescribe "
                      "por ti." if es else
                      "The one place your own voice belongs. Included in your "
                      "letter exactly as you write it -- nothing here is rewritten for you."),
        })

        # 10. Submission mechanics
        out.append({
            "id": "submission", "number": 10,
            "title": "Mecánica de presentación" if es else "Submission mechanics",
            "kind": "checklist",
            "intro": "Adónde va, cómo, y qué conservar." if es else "Where it goes, how, and what to keep.",
            "items": list(SUBMISSION_ITEMS_ES if es else SUBMISSION_ITEMS),
            "howto": list(SUBMISSION_HOWTO_ES if es else SUBMISSION_HOWTO),
        })

        return out

    # -- odds ---------------------------------------------------------------

    def odds(self, case: Case) -> Odds:
        row = {
            "state": (case.state or "CA").upper(),
            "diagnosis_cat": case.diagnosis_category or "Unknown",
            "treatment_cat": case.treatment_category or "Unknown",
            "denial_reason": DENIAL_TO_MODEL.get(case.denial_language or "", "Medical Necessity"),
            "coverage_type": PLAN_TO_COVERAGE.get(case.plan_type or "unknown", "Unknown"),
            "insurer": case.insurer or "Unknown",
            "age_range": case.age_range or "Unknown",
            "sex": case.sex or "Unknown",
            "year": str(date.today().year),
            "expedited": "1" if case.is_urgent else "0",
        }
        X = pd.DataFrame([row])[MODEL_FEATURES].astype(str)
        p = float(self.model.predict_proba(X)[0, 1])

        c = self._checklist_for(case.treatment_category)
        # Compare like with like. The model is trained on 2019 onward, so the
        # category rate we show it against must also be 2019 onward. Using the
        # all-time rate here produced sentences that were flatly wrong.
        cat_rate = cat_n = None
        if c:
            cat_rate = c.get("overturn_rate_recent") or c["overturn_rate"]
            cat_n = c.get("n_recent") or c["n_cases"]
        overall = (self.corpus_meta.get("overall_overturn_rate_recent")
                   or self.corpus_meta["overall_overturn_rate"])

        band = _band(p)
        plain = {
            "strong": "The data is strongly on your side.",
            "favourable": "The odds favour you.",
            "even": "This is close to a coin flip, which is still very much worth filing.",
            "difficult": "This is a harder case than most. Worth filing, but go in prepared.",
        }[band]

        if cat_rate is not None:
            diff = p - cat_rate
            if abs(diff) < 0.04:
                comp = (f"That's about average for {c['label'].lower()} denials, which are "
                        f"overturned {cat_rate:.0%} of the time across {cat_n:,} cases.")
            elif diff > 0:
                comp = (f"That's better than the typical {c['label'].lower()} denial, which is "
                        f"overturned {cat_rate:.0%} of the time across {cat_n:,} cases.")
            else:
                comp = (f"That's below the typical {c['label'].lower()} denial, which is "
                        f"overturned {cat_rate:.0%} of the time across {cat_n:,} cases.")
        else:
            comp = (f"Across all {self.corpus_meta['total_cases']:,} decisions we studied, "
                    f"{overall:.0%} were overturned.")

        support_n, conf, note = self._support_for(case)
        return Odds(round(p, 3), cat_rate, cat_n, overall, band, plain, comp,
                    support_n, conf, note)

    def _support_for(self, case: Case):
        """How many real cases closely match this person's situation?"""
        if not self.support:
            return 0, "limited", ""
        st = (case.state or "").upper()
        cat = case.treatment_category
        age = case.age_range
        # P2-4 hardening: a category that isn't a real one we track (a
        # typo, or a client that hasn't validated its own input -- the
        # dropdown itself can't produce this, but the API doesn't require
        # going through the dropdown) must not silently fall through to
        # "overall" support with the whole corpus's n. That produced a
        # real bug found by testing: "Nonexistent Category XYZ" reported
        # 77,531 "closely matching" cases and moderate confidence, which
        # is backwards -- zero cases actually match an unrecognized
        # category. Treating it as if no category were given at all (the
        # exact same path a blank/omitted category already takes) is the
        # honest behavior, not a special case bolted on.
        if cat and not self._checklist_for(cat):
            cat = None
        n = 0
        if cat:
            if st and age:
                n = self.support["exact"].get(f"{st}|{cat}|{age}", [0, 0])[1]
            if not n and st:
                n = self.support["cat_state"].get(f"{st}|{cat}", [0, 0])[1]
            if not n:
                n = self.support["cat"].get(cat, [0, 0])[1]
        if not n:
            n = self.support["overall"][1]

        b = self.support["bands"]
        if n >= b["strong"]:
            conf = "strong"
            note = (f"Based on {n:,} closely matching decisions since 2019. "
                    f"That's a solid evidence base.")
        elif n >= b["moderate"]:
            conf = "moderate"
            note = (f"Based on {n:,} closely matching decisions since 2019. "
                    f"Treat this as a reasonable estimate, not a precise one.")
        else:
            conf = "limited"
            note = (f"Only {n:,} closely matching decisions since 2019, so this "
                    f"number is rough. Weigh the evidence guidance below more "
                    f"heavily than the percentage.")
        return int(n), conf, note

    # -- precedents ---------------------------------------------------------

    def _snippets_for(self, row_ids) -> dict:
        """Look up excerpt text for a small set of row positions from
        snippets.db on disk, instead of keeping all 103,586 excerpts
        resident in memory -- see the loader's own comment for why. Opens
        a fresh connection per call rather than storing one on self:
        sqlite3 connections aren't safe to share across the threads
        FastAPI's sync route handlers run requests in, and this is only
        ever a handful of rows (k<=5) per call, so the open/close
        overhead is negligible next to the memory this avoids keeping
        loaded permanently."""
        row_ids = [int(i) for i in row_ids]
        if not row_ids:
            return {}
        conn = sqlite3.connect(self._snippets_db_path)
        try:
            placeholders = ",".join("?" * len(row_ids))
            rows = conn.execute(
                f"SELECT row_id, text FROM snippets WHERE row_id IN ({placeholders})",
                row_ids,
            ).fetchall()
            return dict(rows)
        finally:
            conn.close()

    def precedents(self, description: str, category: Optional[str] = None, k: int = 5):
        if not self.index or not description or len(description.split()) < 4:
            return []
        # Vectors are L2-normalised, so a dot product IS cosine similarity.
        # _similarity() blends in embeddings when available -- see P3-3.
        sims = self._similarity(description)
        pool = min(120, len(sims))
        top = np.argpartition(-sims, pool - 1)[:pool]
        top = top[np.argsort(-sims[top])]
        hits = self.meta.iloc[top].copy()
        hits["similarity"] = sims[top]
        if category:
            same = hits[hits["treatment_cat"] == category]
            if len(same) >= max(3, k // 2):
                hits = same
        hits = hits.head(k)
        snippets = self._snippets_for(hits.index)
        return [
            {
                "state": r["state"],
                "year": int(r["year"]) if pd.notna(r["year"]) else None,
                "category": r["treatment_cat"],
                "outcome": "overturned" if r["overturned"] else "upheld",
                "similarity": round(float(r["similarity"]), 3),
                "excerpt": re.sub(r"\s+", " ", str(snippets.get(idx, "")))[:520].strip(),
            }
            for idx, r in hits.iterrows()
        ]

    def overturned_citations(self, description: str, category: Optional[str] = None, k: int = 3):
        """Appeal Builder Section 8: real excerpts from NY cases that were
        overturned, ranked by similarity to this description when one is
        given. Same retrieval mechanics as precedents(), filtered to
        state == NY and outcome == overturned *before* ranking, so nothing
        upheld or from another state is ever mixed in. Returns [] rather
        than a weaker substitute if nothing matches -- Section 8 is real
        data or nothing, never a fabricated citation."""
        if not self.index:
            return []
        mask = (self.meta["state"].values == "NY") & (self.meta["overturned"].values == True)
        if category:
            cat_mask = mask & (self.meta["treatment_cat"].values == category)
            if cat_mask.sum() >= min(k, 3):
                mask = cat_mask
        pos = np.nonzero(mask)[0]
        if len(pos) == 0:
            return []
        if description and len(description.split()) >= 4:
            sims_all = self._similarity(description)
            sims = sims_all[pos]
            order = np.argsort(-sims)[:k]
            chosen, sim_vals = pos[order], sims[order]
        else:
            chosen, sim_vals = pos[:k], [None] * min(k, len(pos))
        hits = self.meta.iloc[chosen]
        snippets = self._snippets_for(hits.index)
        return [
            {
                "state": r["state"],
                "year": int(r["year"]) if pd.notna(r["year"]) else None,
                "category": r["treatment_cat"],
                "similarity": round(float(sim), 3) if sim is not None else None,
                "excerpt": re.sub(r"\s+", " ", str(snippets.get(idx, "")))[:520].strip(),
            }
            for (idx, r), sim in zip(hits.iterrows(), sim_vals)
        ]

    # -- P2-8: rebut the denial, not the category ----------------------------
    # The corpus-wide category rate (checklist()'s overturn_rate) is the
    # same number for every reason in a letter, regardless of which
    # specific rationale a reason addresses -- not useful for telling two
    # stated reasons apart. This retrieves cases whose reviewer addressed
    # SIMILAR REASONING to one specific stated sentence (same mechanism as
    # precedents(), just called once per reason instead of once for the
    # whole free-text description), and reports a rate among that matched
    # set instead.
    MIN_REBUTTAL_SAMPLE = 8  # fewer matches than this: no numeric rate shown

    def reason_rebuttal(self, reason_text: str, category: Optional[str] = None, k: int = 20):
        """For one specific stated denial reason: real cases whose
        reviewer addressed similar reasoning, split by outcome, and an
        overturn rate among that matched set -- small-sample guarded, and
        [] rather than a fabricated example if nothing matches. Reuses
        precedents() entirely; this is what turns its output into a
        rebuttal-shaped summary."""
        matches = self.precedents(reason_text, category, k=k)
        n = len(matches)
        overturned = [m for m in matches if m["outcome"] == "overturned"]
        upheld = [m for m in matches if m["outcome"] == "upheld"]
        small = n < self.MIN_REBUTTAL_SAMPLE
        return {
            "matched_case_count": n,
            "overturn_rate": None if (small or n == 0) else round(len(overturned) / n, 4),
            "small_sample": small,
            "overturned_examples": overturned[:3],
            "upheld_examples": upheld[:2],
        }

    def enrich_reasons(self, reasons: list, category: Optional[str] = None):
        """Computes each reason's rebuttal once, so assess() can hand the
        same enriched list to both sections() and draft() without paying
        for the similarity search twice per reason."""
        return [{**r, **self.reason_rebuttal(r["text"], category)} for r in (reasons or [])]

    # -- the appeal letter --------------------------------------------------

    # Sections whose confirmed ("yes") items are real, attachable evidence
    # and so get folded into the letter's evidence list. Sections 1, 6, 7 and
    # 10 are procedural/tracking checklists for the user's own use, not
    # documents to enclose, so they're deliberately excluded here.
    EVIDENCE_SECTIONS = ("documentation", "treatment_history", "functional_impact")

    def draft(self, case: Case, description: str, tri: Optional[TriageResult] = None,
              odds: Optional[Odds] = None, precedents: Optional[list] = None,
              have: Optional[dict] = None, personal_statement: str = "",
              reasons: Optional[list] = None) -> str:
        """have: {section_id: [confirmed item indices]} from the Appeal
        Builder -- see RecourseEngine.sections() for section ids and their
        item lists. Only EVIDENCE_SECTIONS contribute to the letter's
        evidence list; a missing or empty section means nothing confirmed
        there yet, so nothing from it appears. The letter states what you
        have, never what you're missing -- gaps are surfaced in the Builder
        UI only. personal_statement is included verbatim if non-empty:
        this is the one place the patient's own unedited words go in.
        reasons: P2-8's confirmed stated-reason list, ideally already
        enriched via enrich_reasons() (draft() will enrich on demand if
        given raw {"text","category"} dicts, same tolerance as
        sections()). None or [] falls back to the original generic
        LETTER_ARGUMENTS structure -- degrading honestly rather than
        forcing a rebuttal shape onto a letter with nothing to rebut."""
        tri = tri or triage(case)
        chk = self.checklist(case.treatment_category, case.treatment_subtype)
        precedents = precedents if precedents is not None else []
        have = have or {}
        if reasons:
            reasons = [
                r if "matched_case_count" in r
                else {**r, **self.reason_rebuttal(r["text"], case.treatment_category)}
                for r in reasons
            ]

        if tri.route not in (Route.EXTERNAL_REVIEW, Route.NEEDS_INTERNAL_FIRST):
            return ("Based on your answers, an appeal letter is not the right next step. "
                    "See the guidance above for what to do instead.")

        internal = tri.route == Route.NEEDS_INTERNAL_FIRST
        kind = "Internal Appeal" if internal else "Request for External Review"

        won = [p for p in precedents if p["outcome"] == "overturned"]
        L = []
        A = L.append

        A(f"[Date: {date.today():%B %d, %Y}]")
        A("")
        A("[Your name]")
        A("[Address]")
        A("[Member ID]           [Claim or reference number]")
        A("")
        A("[Health plan name]")
        A("[Appeals department address from your denial letter]")
        A("")
        A(f"RE: {kind} -- denial of coverage")
        A("")
        A("To the Appeals Department,")
        A("")

        if case.is_urgent:
            A("REQUEST FOR EXPEDITED REVIEW. Delay in this decision would seriously "
              "jeopardize my health. I am requesting a decision within 72 hours as "
              "required for urgent cases.")
            A("")

        A("I am formally appealing your denial of coverage for the service described "
          "below. I am asking you to reverse this decision.")
        A("")
        A("WHAT WAS DENIED")
        A(description.strip() if description.strip() else "[Describe the service that was denied]")
        A("")
        A("WHY THIS DENIAL SHOULD BE REVERSED")
        A("")

        gk = chk.get("guidance_key", "generic")
        if reasons:
            # P2-8: point-by-point rebuttal, one block per stated reason,
            # in the order they were confirmed. Each block quotes the
            # plan's own words, then rebuts with a real matched case and
            # its outcome rate where one exists -- never a rate or a
            # citation that isn't backed by an actual matched case, same
            # anti-fabrication discipline as Section 8's citations below.
            for i, r in enumerate(reasons, 1):
                A(f"{i}. THE PLAN STATED: \"{r['text']}\"")
                A("")
                ex = (r.get("overturned_examples") or [None])[0]
                if ex:
                    rate_clause = (
                        f"In cases where a reviewer addressed this same reasoning, "
                        f"{r['overturn_rate']:.0%} of {r['matched_case_count']} were "
                        f"overturned. " if r.get("overturn_rate") is not None else "")
                    A(f"{rate_clause}For example, in a {ex['year']} {ex['state']} "
                      f"determination, the reviewer found:")
                    A("")
                    A(f'    "{ex["excerpt"][:300].rstrip()}..."')
                else:
                    A("No closely matching case where this specific reasoning was "
                      "overturned was found in the published record. This reason is "
                      "addressed using the general evidence and criteria arguments "
                      "below instead.")
                A("")
        else:
            for i, item in enumerate(LETTER_ARGUMENTS.get(gk, LETTER_ARGUMENTS["generic"]), 1):
                A(f"{i}. {item}")
                A("")

        section_items = {
            "documentation": LETTER_EVIDENCE.get(gk, LETTER_EVIDENCE["generic"]),
            "treatment_history": TREATMENT_HISTORY_ITEMS,
            "functional_impact": FUNCTIONAL_IMPACT_ITEMS,
        }
        included = []
        for sec_id in self.EVIDENCE_SECTIONS:
            items = section_items.get(sec_id, [])
            included += [items[i] for i in (have.get(sec_id) or []) if 0 <= i < len(items)]
        if included:
            A("EVIDENCE SUBMITTED WITH THIS APPEAL")
            A("")
            A("I am attaching documentation addressing each of the following. Please "
              "confirm in writing that each item was reviewed:")
            A("")
            for item in included:
                A(f"  - {item}")
            A("")

        if won:
            n = self.corpus_meta["total_cases"]
            A("REVIEW OF COMPARABLE DETERMINATIONS")
            A("")
            A(f"I have reviewed publicly available independent review determinations "
              f"({n:,} decisions published by the California Department of Managed "
              f"Health Care and the New York Department of Financial Services). In "
              f"comparable cases, independent reviewers overturned plan denials where "
              f"the record documented the clinical factors described above.")
            A("")
            ex = won[0]
            A(f"For example, in a {ex['year']} {ex['state']} determination involving "
              f"{str(ex['category']).strip('[]').lower()}, the reviewer found:")
            A("")
            A(f'    "{ex["excerpt"][:300].rstrip()}..."')
            A("")

        if personal_statement and personal_statement.strip():
            A("PATIENT STATEMENT")
            A("")
            A(personal_statement.strip())
            A("")

        A("INFORMATION I AM REQUESTING")
        A("")
        A("Under federal law I am entitled to the following, and I am requesting all "
          "three in writing:")
        A("")
        for i, item in enumerate(ERISA_RIGHTS, 1):
            A(f"  {i}. {item}")
        A("")
        A("If the plan does not provide these, I intend to raise that failure as an "
          "independent procedural ground in any further review.")
        A("")

        if not internal and tri.deadline:
            A(f"This request is submitted within the applicable filing period "
              f"(deadline: {tri.deadline:%B %d, %Y}).")
            A("")

        A("Please confirm receipt of this appeal in writing and advise me of the "
          "decision timeline.")
        A("")
        A("Sincerely,")
        A("")
        A("[Your signature]")
        A("[Your printed name]")
        A("")
        A("Enclosures: denial letter; letter of medical necessity; supporting clinical "
          "documentation")
        A("")
        A("-" * 68)
        A(DISCLAIMER)
        A("Review this letter and replace every bracketed field before sending. Have "
          "your treating clinician review the clinical statements.")

        return "\n".join(L)

    # -- P2-9: generate the requests, not just recommend them ---------------
    # The app used to just say "ask your plan for the clinical rationale"
    # and leave the actual asking to the user. These two are real, sendable
    # letters -- addressed differently (plan vs. provider), asking for
    # different things, generated the same way draft() is: real case
    # details filled in, nothing fabricated, the same disclaimer discipline.

    def draft_erisa_request(self, case: Case) -> str:
        """A standalone letter to the PLAN demanding the three ERISA-
        guaranteed disclosures (ERISA_RIGHTS -- the same single source of
        truth already used in draft()'s own request section and Section
        7's checklist). Deliberately separate from the main appeal letter:
        this is meant to go out on its own, often before the appeal
        itself is ready, since the answers it gets back are what the
        appeal should rebut."""
        L = []
        A = L.append
        A(f"[Date: {date.today():%B %d, %Y}]")
        A("")
        A("[Your name]")
        A("[Address]")
        A("[Member ID]           [Claim or reference number]")
        A("")
        A("[Health plan name]")
        A("[Appeals or member services department address from your denial letter]")
        A("")
        A("RE: Request for claim file information under ERISA")
        A("")
        A("To Whom It May Concern,")
        A("")
        A("I am requesting the following information regarding the denial of "
          "coverage described above, to which I am entitled under the "
          "Employee Retirement Income Security Act (ERISA) claims procedure "
          "regulation, 29 CFR 2560.503-1. Please provide all three of the "
          "following in writing:")
        A("")
        for i, item in enumerate(ERISA_RIGHTS, 1):
            A(f"  {i}. {item}")
        A("")
        A("Please respond within a reasonable time given my appeal deadline. "
          "If any of this information is not provided, I intend to raise "
          "that failure as an independent procedural ground in my appeal.")
        A("")
        A("Please confirm receipt of this request in writing.")
        A("")
        A("Sincerely,")
        A("")
        A("[Your signature]")
        A("[Your printed name]")
        A("")
        A("-" * 68)
        A(DISCLAIMER)
        A("Review this letter and replace every bracketed field before sending.")
        return "\n".join(L)

    def draft_medical_records_request(self, case: Case) -> str:
        """A standalone letter to the PROVIDER requesting the specific
        records this treatment category's appeals actually turn on --
        reuses checklist()'s own evidence_items (Section 2's single
        source of truth), reframed as a records request instead of a
        self-check ("Please provide: X" instead of "Do you have: X")."""
        chk = self.checklist(case.treatment_category, case.treatment_subtype)
        cat_label = (chk.get("label") or "this").lower()
        L = []
        A = L.append
        A(f"[Date: {date.today():%B %d, %Y}]")
        A("")
        A("[Your name]")
        A("[Date of birth]           [Patient ID, if different from you]")
        A("")
        A("[Provider or medical records department name]")
        A("[Provider address]")
        A("")
        A("RE: Request for medical records")
        A("")
        A("To the Medical Records Department,")
        A("")
        A(f"I am appealing a health plan denial related to {cat_label} and am "
          f"requesting copies of the following from my medical record, to "
          f"support that appeal:")
        A("")
        for item in chk["evidence_items"]:
            A(f"  - {item}")
        A("")
        A("Please provide these as soon as reasonably possible, since I am "
          "working against an appeal filing deadline. I understand I may be "
          "responsible for a reasonable copying fee.")
        A("")
        A("Sincerely,")
        A("")
        A("[Your signature]")
        A("[Your printed name]")
        A("[Contact phone or email]")
        A("")
        A("-" * 68)
        A(DISCLAIMER)
        A("Review this letter and replace every bracketed field before sending.")
        return "\n".join(L)

    # -- one call for the app ----------------------------------------------

    def assess(self, case: Case, description: str = "", k: int = 5,
               have: Optional[dict] = None, personal_statement: str = "",
               reasons: Optional[list] = None, lang: str = "en"):
        """reasons: P2-8's confirmed stated-reason list, raw
        {"text", "category"} dicts -- enriched with rebuttal data exactly
        once here, then reused for both appeal_sections and the letter.

        lang: P3-5. Affects ONLY out["checklist"] below -- the one piece
        of assess()'s response with a real Spanish translation
        (evidence_checklists.json's _es fields). appeal_sections and the
        letter still call checklist() themselves, internally, with the
        default lang="en" -- the generated letter is addressed to an
        English-speaking insurer and stays English regardless of the
        requester's own language, by Kiaan's explicit instruction. The
        triage/odds explanation sentences below (o.plain, o.comparison,
        t.explanation, etc.) are still English-only in every language --
        a real, disclosed gap, not an oversight: those are generated by
        recourse_triage.py/this file's own sentence-template functions,
        a separate and larger translation pass from the static evidence
        guidance text this parameter actually controls."""
        tri = triage(case)
        out = {"triage": tri.to_dict(), "corpus": self.corpus_meta}

        if tri.eligible_for_prediction:
            o = self.odds(case)
            out["odds"] = {
                "probability": o.probability, "band": o.band, "plain": o.plain,
                "comparison": o.comparison, "category_rate": o.category_rate,
                "category_n": o.category_n, "support_n": o.support_n,
                "confidence": o.confidence, "confidence_note": o.confidence_note,
            }
            out["checklist"] = self.checklist(case.treatment_category, case.treatment_subtype, lang=lang)
            out["precedents"] = self.precedents(description, case.treatment_category, k)
            enriched_reasons = self.enrich_reasons(reasons, case.treatment_category) if reasons else None
            out["appeal_sections"] = self.sections(case, description, reasons=enriched_reasons, lang=lang)
            out["letter"] = self.draft(case, description, tri, o, out["precedents"],
                                        have=have, personal_statement=personal_statement,
                                        reasons=enriched_reasons)
            # P2-9: generated once per assess() call alongside the main
            # letter -- cheap (string formatting, no corpus lookup beyond
            # what checklist() already did above).
            out["erisa_request_letter"] = self.draft_erisa_request(case)
            out["medical_records_request_letter"] = self.draft_medical_records_request(case)
        return out


if __name__ == "__main__":
    print("Loading engine...")
    eng = RecourseEngine()
    print(f"  corpus: {eng.corpus_meta}")
    print(f"  categories: {len(eng.categories())}")

    c = Case(plan_type="employer_fully_insured", state="CA",
             denial_language="medical_necessity", filed_internal_appeal=True,
             final_denial_date=date(2026, 7, 12),
             treatment_category="Autism services",
             diagnosis_category="Autism Spectrum", age_range="0-10", sex="Female")
    desc = ("My 4 year old was diagnosed with level 3 autism and has been receiving 40 "
            "hours per week of applied behavior analysis. The insurer denied continued "
            "ABA therapy saying she has no problem behaviors and can be supported at a "
            "lower intensity. We have progress reports and session data showing skill "
            "acquisition and regression when services stopped.")

    r = eng.assess(c, desc)
    print("\n--- TRIAGE ---")
    print(" ", r["triage"]["headline"])
    print("  deadline:", r["triage"]["deadline"], "| days left:", r["triage"]["days_left"])
    print("\n--- ODDS ---")
    print(f"  {r['odds']['probability']:.0%}  ({r['odds']['band']})")
    print(" ", r["odds"]["plain"])
    print(" ", r["odds"]["comparison"])
    print("\n--- PRECEDENTS ---")
    for p in r["precedents"]:
        print(f"  {p['state']} {p['year']} {p['outcome']:>10}  sim {p['similarity']}  "
              f"{p['excerpt'][:80]}...")
    print("\n--- LETTER (first 1800 chars) ---")
    print(r["letter"][:1800])
