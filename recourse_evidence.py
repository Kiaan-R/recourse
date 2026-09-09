"""
RECOURSE - Evidence checklists + a deployable retrieval index.

WHAT THIS FILE DOES, IN PLAIN LANGUAGE
--------------------------------------
Two jobs.

JOB 1: turn the "what wins" analysis into something a human can act on.

In week 2 we found that within each treatment category, certain phrases show
up far more in appeals that won than in appeals that lost. Raw output looked
like this:

    tomosynthesis  28.9    melanoma  -15.5
    dense          16.1    lack      -11.5

That's a research result, not a product. Nobody reading a denial letter at
11pm wants a table of n-grams and z-scores. So this file converts those
patterns into plain statements like:

    "Document that you have dense breast tissue. In 5,992 imaging cases,
     reviewers who overturned denials repeatedly cited breast density as the
     reason 3D mammography was warranted."

JOB 2: shrink the search index so the app can actually be hosted.

The week 2 index is 143 MB, which is too big for a free tier. We rebuild it
smaller (fewer terms, truncated display text, only the columns the app needs)
and check that retrieval quality survives the diet.

RUN
  python3 recourse_evidence.py
"""

from __future__ import annotations

import gc
import json
import os
import re
import warnings

warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
SCRUBBED = os.path.join(HERE, "unified_appeals_scrubbed.parquet")
FALLBACK = os.path.join(HERE, "unified_appeals.parquet")
OUT_JSON = os.path.join(HERE, "evidence_checklists.json")
OUT_INDEX = os.path.join(HERE, "recourse_index.joblib")

LOG = []


def say(m=""):
    print(m)
    LOG.append(str(m))


# ---------------------------------------------------------------------------
# Terms that are statistically strong but useless to a human
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Verdict scrubbing. Do NOT trust an upstream file to have done this.
#
# The reviewer write-ups end with sentences that state the outcome outright
# ("The health plan's determination is upheld."). If those survive into this
# analysis, the "what wins" output degenerates into discovering that cases
# which won contain the word "overturned", which is both useless and
# embarrassing. An earlier run of this file did exactly that because it
# silently loaded an unscrubbed file. Now we scrub here, every time, and
# abort loudly if it fails.
# ---------------------------------------------------------------------------

VERDICT = re.compile(
    r"\b(overturn\w*|upheld|uphold\w*|revers\w*|denial (is|was|should)|"
    r"determination is|medically necessary for the treatment of (this|the) patient)\b",
    re.I,
)
SENT_SPLIT = re.compile(r"(?<=[.!?])\s+")


def scrub(text):
    """Drop any sentence that states or implies the verdict."""
    if not isinstance(text, str) or not text.strip():
        return ""
    return " ".join(s for s in SENT_SPLIT.split(text)
                    if s.strip() and not VERDICT.search(s)).strip()


JUNK = {
    "does", "did", "doe", "does support", "provided does", "patient does",
    "does meet", "clearly", "additional", "provided", "make", "lead", "problem",
    "patients", "supports", "support", "independent", "acted", "plan acted",
    "acted reasonably", "clearly demonstrated", "90", "weeks", "body", "high",
    "close", "required", "continued", "treatment", "reportedly", "solely",
    "needed", "untreated", "benefits", "detection", "digital", "dimensional",
}


def is_useful(term: str) -> bool:
    t = term.strip().lower()
    if t in JUNK or len(t) < 3:
        return False
    if t.isdigit():
        return False
    return True


# ---------------------------------------------------------------------------
# Log-odds with informative Dirichlet prior (Monroe, Colaresi & Quinn 2008)
# ---------------------------------------------------------------------------


def distinguishing(texts_a, texts_b, top=14, min_df=15):
    from sklearn.feature_extraction.text import CountVectorizer

    vec = CountVectorizer(ngram_range=(1, 2), min_df=min_df, max_features=12000,
                          stop_words="english", dtype=np.int32)
    both = list(texts_a) + list(texts_b)
    if len(both) < 60:
        return [], []
    X = vec.fit_transform(both)
    na = len(texts_a)
    ya = np.asarray(X[:na].sum(axis=0)).ravel().astype(float)
    yb = np.asarray(X[na:].sum(axis=0)).ravel().astype(float)
    alpha = ya + yb
    a0, sa, sb = alpha.sum(), ya.sum(), yb.sum()
    with np.errstate(divide="ignore", invalid="ignore"):
        delta = (np.log((ya + alpha) / (sa + a0 - ya - alpha))
                 - np.log((yb + alpha) / (sb + a0 - yb - alpha)))
        z = delta / np.sqrt(1.0 / (ya + alpha) + 1.0 / (yb + alpha))
    terms = np.array(vec.get_feature_names_out())
    order = np.argsort(z)
    wins = [(t, float(s)) for t, s in zip(terms[order[::-1]], z[order[::-1]]) if is_useful(t)][:top]
    loses = [(t, float(s)) for t, s in zip(terms[order], z[order]) if is_useful(t)][:top]
    del X, vec
    gc.collect()
    return wins, loses


# ---------------------------------------------------------------------------
# Hand-written guidance. Machine finds the pattern; a human explains it.
# This is the layer that makes it a product instead of a research output.
# ---------------------------------------------------------------------------

CURATED = {
    "inpatient": {
        "match": ["inpatient hospital", "acute med svc inpt"],
        "label": "Inpatient hospital admission",
        "do": [
            "Document why a lower level of care would not have been safe. This is the "
            "single hinge in these cases.",
            "If withdrawal, detoxification, or active monitoring was involved, make sure "
            "it is explicit in the record. These are the strongest winning factors.",
            "Get your physician to state, in writing, the specific risk that required "
            "admission rather than observation.",
        ],
        "watch": [
            "The phrase 'hemodynamically stable' in your chart is the most common reason "
            "these denials are upheld. If you were stable but still needed admission, "
            "your doctor needs to explain why.",
            "'Could have been managed at a lower level of care' and 'observation status' "
            "are the standard upheld rationales. Address them head-on.",
        ],
    },
    "pharmacy": {
        "match": ["pharmacy", "prescription drugs"],
        "label": "Prescription drugs",
        "do": [
            "State the exact dose, the duration of treatment, and the documented "
            "response. Specificity is what wins here.",
            "Document every alternative you tried, when, for how long, and why it "
            "failed or was not tolerated.",
            "If this is a continuation of therapy that is working, say so and attach "
            "the evidence of benefit.",
        ],
        "watch": [
            "Formulary and 'preferred alternative' denials are among the hardest to "
            "overturn. You need documented failure or contraindication of the "
            "preferred drug, not a preference.",
            "Pain and opioid-related denials are overturned far less often than other "
            "drug categories. Expect a harder fight and document more.",
        ],
    },
    "home_health": {
        "match": ["home health", "mltc", "long term care", "rehab/svcs snf"],
        "label": "Home health and long-term care",
        "do": [
            "Document that the care needs are unscheduled and unpredictable. This is "
            "the strongest single winning factor in this category.",
            "Describe what an informal caregiver (a family member) is currently "
            "covering, and what happens in the gaps.",
            "List specific assistance tasks and how often each is needed, rather than "
            "describing the condition in general terms.",
        ],
        "watch": [
            "These denials are overturned around four times out of five when someone "
            "appeals. If you have been denied, the odds are strongly with you.",
            "The upheld cases turn on the reviewer concluding the plan 'acted "
            "reasonably' on the record it had. That usually means documentation was "
            "thin, not that the need was absent.",
        ],
    },
    "autism": {
        "match": ["autism"],
        "label": "Autism services and ABA",
        "do": [
            "Attach session data and progress reports showing skill acquisition, not "
            "just a diagnosis.",
            "If services were reduced or stopped before, document the regression that "
            "followed. This is powerful evidence.",
            "Tie the requested hours to specific goals rather than requesting a number "
            "of hours in the abstract.",
        ],
        "watch": [
            "'No problem behaviors' is a common stated reason. Counter it by showing "
            "skill deficits and the function of current supports, not just behavior.",
            "This is one of the most frequently overturned categories in the data.",
        ],
    },
    "imaging": {
        "match": ["diag imag", "imaging", "radiology", "mri"],
        "label": "Diagnostic imaging",
        "do": [
            "If breast imaging: document breast density explicitly. Dense tissue is the "
            "most consistent winning factor for 3D mammography (tomosynthesis).",
            "Document what a prior, cheaper imaging study failed to resolve.",
            "Have the ordering physician state what clinical decision the result will "
            "change.",
        ],
        "watch": [
            "Newer genomic and advanced-panel tests are upheld far more often than "
            "conventional imaging. Expect a harder fight.",
        ],
    },
    "dental": {
        "match": ["dent", "orthodont"],
        "label": "Dental and orthodontic",
        "do": [
            "If a handicapping malocclusion index score (such as the HLD index) applies, "
            "include it. Cases citing the index perform notably better.",
            "Document functional impairment and what happens if the condition goes "
            "untreated, not appearance.",
        ],
        "watch": [
            "Soft tissue and gingival findings alone are commonly upheld as insufficient.",
        ],
    },
    "mental_health": {
        "match": ["mental health", "behavioral", "psych"],
        "label": "Mental health",
        "do": [
            "Document risk factors and why the requested level of care is the least "
            "restrictive safe option.",
            "Include prior treatment history and what happened at lower levels of care.",
        ],
        "watch": [
            "Denials often argue the patient is 'stable enough' for outpatient. Address "
            "the specific risks that make that unsafe.",
        ],
    },
    "cancer_care": {
        "match": ["cancer", "oncology", "chemo"],
        "label": "Cancer care",
        "do": [
            "Name the exact regimen or procedure, the diagnosis and stage, and why it's "
            "appropriate now.",
            "Attach pathology, staging, and any genomic or biomarker results that "
            "support the treatment choice.",
        ],
        "watch": [
            "Cite a national guideline (such as NCCN) if one supports the requested "
            "treatment for this diagnosis and stage.",
        ],
    },
    "chiropractic": {
        "match": ["chiropractic", "acupuncture", "alt. med", "alternative med"],
        "label": "Chiropractic and alternative therapies",
        "do": [
            "Document measurable functional progress from sessions, not just "
            "attendance.",
            "Tie continued visits to specific functional goals rather than general "
            "wellness.",
        ],
        "watch": [
            "Denials for these categories often cite a lack of objective functional "
            "improvement. Address that directly.",
        ],
    },
    "dme": {
        "match": ["durable medical equip", "dme"],
        "label": "Durable medical equipment",
        "do": [
            "Get a written order naming the exact item and the functional need it "
            "addresses.",
            "Document why a less costly alternative wouldn't meet your needs.",
        ],
        "watch": [
            "'Not medically necessary' for DME often really means the plan wants proof "
            "a cheaper option was ruled out. Address that directly.",
        ],
    },
    "emergency_urgent": {
        "match": ["emergency", "urgent care"],
        "label": "Emergency and urgent care",
        "do": [
            "Document symptoms as they presented at arrival, before any diagnosis was "
            "known.",
            "Address the 'prudent layperson' standard: why a reasonable person would "
            "have believed this was an emergency.",
        ],
        "watch": [
            "A denial based on the final diagnosis being non-emergent misapplies the "
            "legal standard, which looks at presenting symptoms, not the outcome.",
        ],
    },
    "pain_management": {
        "match": ["pain manag"],
        "label": "Pain management",
        "do": [
            "Document functional impact -- what the pain prevents -- not just a pain "
            "score.",
            "Record conservative treatments already tried and their outcomes.",
        ],
        "watch": [
            "Pain and opioid-adjacent denials are overturned less often than other "
            "categories. Expect a harder fight and document more.",
        ],
    },
    "reconstructive_plastic": {
        "match": ["reconstruct", "plastic"],
        "label": "Reconstructive and plastic surgery",
        "do": [
            "Separate functional impairment from appearance explicitly in the record.",
            "Name the underlying diagnosis or injury that makes this reconstructive, "
            "not cosmetic.",
        ],
        "watch": [
            "'Cosmetic' denials are usually about missing documentation of function, "
            "not the procedure itself.",
        ],
    },
    "rehab_outpatient": {
        "match": ["rehab", "physical therapy", "occupational therapy", "speech therapy"],
        "label": "Outpatient rehabilitation",
        "do": [
            "Document measurable functional gains from sessions so far.",
            "Tie additional visits to specific, remaining functional goals.",
        ],
        "watch": [
            "'Plateaued' is a common upheld rationale. If gains have slowed but not "
            "stopped, document that explicitly.",
        ],
    },
    "substance_use": {
        "match": ["substance use", "detox", "residential treatment"],
        "label": "Substance use treatment",
        "do": [
            "Document withdrawal risk, relapse history, or why this level of care is "
            "the safe minimum.",
            "Include what was tried at a lower level of care and the outcome.",
        ],
        "watch": [
            "These denials are overturned more often than most categories in this "
            "data. If you've been denied, the odds favor appealing.",
        ],
    },
    "surgery": {
        "match": ["surgery", "surgical"],
        "label": "Surgery",
        "do": [
            "Name the exact procedure and diagnosis, and why non-surgical options "
            "have been exhausted or are inappropriate.",
            "Document conservative treatments already tried and their outcomes.",
        ],
        "watch": [
            "'Not medically necessary' surgical denials usually turn on missing proof "
            "that conservative options were tried first. Address that directly.",
        ],
    },
}

GENERIC = {
    "label": "General",
    "do": [
        "Ask your plan in writing for three things you are legally entitled to: the "
        "specific clinical rationale, the internal guideline or criteria they applied, "
        "and a statement of what additional information would get the claim approved. "
        "If they fail to provide these, that failure is itself grounds for overturning "
        "the denial, and almost nobody uses this.",
        "Get a letter of medical necessity that answers the plan's stated reason "
        "directly, point by point, rather than describing the condition generally.",
        "Attach objective evidence: test results, measurements, dates, durations. "
        "Across every category we analyzed, specificity is what separates the appeals "
        "that win.",
    ],
    "watch": [
        "The most common reason appeals fail is not that the treatment was wrong. It is "
        "that the record did not document it. Reviewers who upheld denials overwhelmingly "
        "wrote that the record 'does not show' or 'fails to demonstrate' something. Fix "
        "the documentation gap and you have fixed the appeal.",
    ],
}


def curated_for(category: str):
    c = (category or "").lower()
    for key, blk in CURATED.items():
        if any(m in c for m in blk["match"]):
            return key, blk
    return "generic", GENERIC


def main():
    path = SCRUBBED if os.path.exists(SCRUBBED) else FALLBACK
    say(f"Loading {os.path.basename(path)} ...")
    cols = ["state", "year", "treatment_cat", "diagnosis_cat", "denial_reason",
            "coverage_type", "insurer", "overturned"]
    textcol = "text" if path == SCRUBBED else "clean_text"
    df = pd.read_parquet(path, columns=cols + [textcol])
    df = df.rename(columns={textcol: "text"})

    before = df["text"].fillna("").str.contains(VERDICT).mean()
    df["text"] = df["text"].map(scrub)
    after = df["text"].fillna("").str.contains(VERDICT).mean()
    say(f"  verdict language: {before:.1%} before scrub -> {after:.2%} after")
    if after > 0.001:
        raise SystemExit(
            f"ABORT: {after:.2%} of texts still contain verdict language. "
            "Fix the scrubber before building anything on this."
        )

    df = df[df["text"].str.split().str.len().fillna(0) >= 25].copy()
    say(f"  {len(df):,} usable cases\n")

    # ---------------- Job 1: evidence checklists --------------------------
    say("=" * 70)
    say("BUILDING EVIDENCE CHECKLISTS")
    say("=" * 70)

    cats = (df.groupby("treatment_cat")["overturned"].agg(["mean", "count"])
            .query("count >= 500").sort_values("count", ascending=False))
    say(f"{len(cats)} categories with 500+ cases\n")

    checklists = {}
    for cat, row in cats.iterrows():
        sub = df[df.treatment_cat == cat]
        won, lost = sub[sub.overturned == 1]["text"], sub[sub.overturned == 0]["text"]
        if len(won) < 60 or len(lost) < 60:
            continue
        wins, loses = distinguishing(won, lost)
        key, block = curated_for(str(cat))
        checklists[str(cat)] = {
            "category": str(cat),
            "guidance_key": key,
            "label": block["label"],
            "n_cases": int(row["count"]),
            "overturn_rate": round(float(row["mean"]), 4),
            "document_this": block["do"] + GENERIC["do"][:1],
            "watch_out_for": block["watch"] + GENERIC["watch"],
            "signals_when_won": [{"term": t, "z": round(z, 1)} for t, z in wins[:10]],
            "signals_when_lost": [{"term": t, "z": round(z, 1)} for t, z in loses[:10]],
        }
        say(f"  {str(cat)[:44]:<46} n={int(row['count']):>6,}  "
            f"{row['mean']:>5.0%}  -> {block['label']}")
        del sub, won, lost
        gc.collect()

    payload = {
        "generated_from": {
            "total_cases": int(len(df)),
            "states": sorted(df.state.unique().tolist()),
            "year_min": int(df.year.min()),
            "year_max": int(df.year.max()),
            "overall_overturn_rate": round(float(df.overturned.mean()), 4),
        },
        "generic": GENERIC,
        "categories": checklists,
    }
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    say(f"\nSaved {len(checklists)} checklists -> {os.path.basename(OUT_JSON)} "
        f"({os.path.getsize(OUT_JSON)/1024:.0f} KB)")

    # ---------------- Job 2: deployable index -----------------------------
    say()
    say("=" * 70)
    say("BUILDING DEPLOYABLE RETRIEVAL INDEX")
    say("=" * 70)
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.neighbors import NearestNeighbors

    df["snippet"] = df["text"].str.slice(0, 700)
    tfidf = TfidfVectorizer(ngram_range=(1, 2), min_df=40, max_features=30000,
                            stop_words="english", sublinear_tf=True, dtype=np.float32)
    M = tfidf.fit_transform(df["text"])
    say(f"  matrix {M.shape[0]:,} x {M.shape[1]:,}  ({M.data.nbytes/1e6:.0f} MB)")
    nn = NearestNeighbors(n_neighbors=25, metric="cosine", algorithm="brute").fit(M)

    meta = df[["state", "year", "treatment_cat", "diagnosis_cat", "denial_reason",
               "coverage_type", "overturned", "snippet"]].reset_index(drop=True)

    # quality check after the diet
    yv = meta["overturned"].values
    samp = meta.sample(250, random_state=0)
    preds = []
    for s in range(0, len(samp), 25):
        Q = tfidf.transform(df["text"].iloc[samp.index[s:s + 25]])
        _, ix = nn.kneighbors(Q, n_neighbors=11)
        preds.append(yv[ix[:, 1:]].mean(axis=1))
        del Q, ix
        gc.collect()
    agree = float((np.concatenate(preds).round() == samp["overturned"].values).mean())
    say(f"  neighbour-vote agreement after slimming: {agree:.1%}  "
        f"(was 76.0% on the full index)")

    import joblib
    joblib.dump({"tfidf": tfidf, "nn": nn, "meta": meta}, OUT_INDEX, compress=3)
    say(f"  saved -> {os.path.basename(OUT_INDEX)} "
        f"({os.path.getsize(OUT_INDEX)/1e6:.0f} MB, was 143 MB)")

    with open(os.path.join(HERE, "recourse_evidence_report.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(LOG))
    say("\nSaved recourse_evidence_report.txt")


if __name__ == "__main__":
    main()
