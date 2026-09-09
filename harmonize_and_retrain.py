"""
RECOURSE - Harmonise the two states, retrain, recompute category stats.

WHY THIS EXISTS
---------------
Three bugs found while testing the engine end to end, all the same underlying
problem: California and New York describe the same things with different
words, and comparing across them silently produces nonsense.

BUG 1 - the apples-to-oranges comparison.
  The model trains on 2019 onward, because the overturn rate drifted from
  about 33% in 2005 to 72% in 2025. But the category base rates shown next to
  the prediction were computed over ALL years, 2001-2026.

  So for an autism case the tool said: "53% chance, which is below the typical
  69% for this category." Both numbers were right and the sentence was wrong.
  California autism cases from 2019 onward are actually overturned 54.9% of
  the time. The model was fine; the comparison was lying.

  A judge who spotted that would reasonably conclude the whole thing is
  unreliable. Category stats are now computed on the same window as the model.

BUG 2 - age ranges don't match.
  California writes "0 to 10", "11 to 20". New York writes "0-9", "10-19".
  The model treated these as unrelated categories, so it learned age effects
  twice, separately, from half the data each time.

BUG 3 - treatment categories don't match.
  California says "Pharmacy". New York says "[Pharmacy/ Prescription Drugs]".
  Same for imaging, mental health, DME, surgery and others. 23,000 inpatient
  cases sat in a category the California half could never match.

Also: the app form collects plan types like "employer_fully_insured", which is
vocabulary the model has never seen. Mapped here to the values it trained on.

OUTPUT
  unified_harmonised.parquet   cleaned, both states speaking one language
  appeal_model.joblib          retrained
  evidence_checklists.json     rebuilt with BOTH all-time and 2019+ rates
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
SRC = os.path.join(HERE, "unified_appeals.parquet")
OUT = os.path.join(HERE, "unified_harmonised.parquet")
MODEL_OUT = os.path.join(HERE, "appeal_model.joblib")
CHECKLIST_OUT = os.path.join(HERE, "evidence_checklists.json")

LOG = []


def say(m=""):
    print(m)
    LOG.append(str(m))


# ---------------------------------------------------------------------------
# Age: one scheme for both states
# ---------------------------------------------------------------------------

AGE_MAP = {
    "0 to 10": "0-10", "0-9": "0-10",
    "11 to 20": "11-20", "10-19": "11-20",
    "21 to 30": "21-30", "20-29": "21-30",
    "31 to 40": "31-40", "30-39": "31-40",
    "41 to 50": "41-50", "40-49": "41-50",
    "51 to 64": "51-64", "50-59": "51-64",
    "65+": "65+", "60-69": "65+", "70-79": "65+", "80-89": "65+", "90+": "65+",
}

SEX_MAP = {
    "Female": "Female", "Male": "Male",
    "Other": "Other", "Not Designated/Other": "Other", "X": "Other",
}

# ---------------------------------------------------------------------------
# Treatment categories: California label <-> New York label
# ---------------------------------------------------------------------------

CANON_TREATMENT = [
    ("Inpatient hospital",      [r"inpatient hospital", r"acute med svc inpt"]),
    ("Prescription drugs",      [r"^pharmacy$", r"pharmacy/ prescription", r"chemo drugs",
                                 r"drug ad oth oral"]),
    ("Home health & long-term", [r"home health", r"mltc", r"long term care",
                                 r"rehab/svcs snf"]),
    ("Diagnostic imaging",      [r"diag imag", r"radiology", r"^mri$", r"radio proc"]),
    ("Dental & orthodontic",    [r"dent", r"orthodont"]),
    ("Mental health",           [r"mental health", r"behavioral", r"psych"]),
    ("Substance use treatment", [r"substance abuse", r"alcohol drug"]),
    ("Autism services",         [r"autism"]),
    ("Surgery",                 [r"surgical services", r"gen surg", r"^surgery$",
                                 r"neurosurgery", r"ortho.*proc", r"cardio-vasc",
                                 r"ear-nose", r"ob-gyn", r"urology", r"ophthalmolog"]),
    ("Durable medical equip.",  [r"^dme", r"durable med"]),
    ("Pain management",         [r"pain management"]),
    ("Cancer care",             [r"cancer care", r"radiation therapy"]),
    ("Rehabilitation (outpt)",  [r"rehab/ svc - outpt", r"rehab.*outpatient"]),
    ("Reconstructive/plastic",  [r"reconstr", r"plast"]),
    ("Emergency & urgent care", [r"emergency", r"urg care"]),
    ("Vision",                  [r"vision"]),
    ("Chiropractic & alt.",     [r"chiropractic", r"alternative"]),
]


def canon_treatment(v):
    s = str(v).lower().strip()
    for label, pats in CANON_TREATMENT:
        if any(re.search(p, s) for p in pats):
            return label
    return "Other"


# ---------------------------------------------------------------------------
# Plan type: what the app form collects -> what the model trained on
# ---------------------------------------------------------------------------

PLAN_TO_COVERAGE = {
    "medicaid": "Medicaid",
    "chip": "Chip",
    "mltc": "Managed Long Term Care",
    "medicare_advantage": "Medicare",
    "marketplace": "Essential Plan",
    "employer_self_funded": "Self-Funded",
    "employer_fully_insured": "Ppo",
    "hmo": "Hmo",
    "ppo": "Ppo",
    "epo": "Epo",
    "unknown": "Unknown",
}


def main():
    say("Loading...")
    df = pd.read_parquet(SRC)
    say(f"  {len(df):,} cases")

    say()
    say("HARMONISING")
    say(f"  age ranges:  {df.age_range.nunique()} distinct -> ", )
    df["age_range"] = df["age_range"].map(lambda x: AGE_MAP.get(str(x).strip(), "Unknown"))
    say(f"               {df.age_range.nunique()} distinct  {sorted(df.age_range.unique())}")

    df["sex"] = df["sex"].map(lambda x: SEX_MAP.get(str(x).strip(), "Unknown"))
    say(f"  sex:         {sorted(df.sex.unique())}")

    before_cats = df.treatment_cat.nunique()
    df["treatment_raw"] = df["treatment_cat"]
    df["treatment_cat"] = df["treatment_cat"].map(canon_treatment)
    say(f"  treatments:  {before_cats} distinct -> {df.treatment_cat.nunique()} canonical")

    df["coverage_type"] = df["coverage_type"].fillna("Unknown").astype(str).str.strip()

    say()
    say("  cross-state coverage check (categories now present in BOTH states):")
    xt = pd.crosstab(df.treatment_cat, df.state)
    both = xt[(xt.get("CA", 0) > 0) & (xt.get("NY", 0) > 0)]
    for cat, r in both.sort_values("CA", ascending=False).head(12).iterrows():
        say(f"    {cat:<26} CA {int(r.get('CA',0)):>6,}   NY {int(r.get('NY',0)):>6,}")
    say(f"  {len(both)} of {df.treatment_cat.nunique()} categories now span both states "
        f"(was 0 before harmonisation)")

    df.to_parquet(OUT, index=False)
    say(f"\nSaved {os.path.basename(OUT)}")

    # ---------------- retrain -------------------------------------------
    say()
    say("RETRAINING (2019+)")
    from sklearn.model_selection import train_test_split
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.preprocessing import OrdinalEncoder
    from sklearn.compose import ColumnTransformer
    from sklearn.pipeline import Pipeline
    from sklearn.calibration import CalibratedClassifierCV
    from sklearn.metrics import roc_auc_score, brier_score_loss

    FEATS = ["state", "diagnosis_cat", "treatment_cat", "denial_reason",
             "coverage_type", "insurer", "age_range", "sex", "year", "expedited"]

    recent = df[df.year >= 2019].copy()
    X = recent[FEATS].astype(str)
    y = recent["overturned"].astype(int)
    say(f"  {len(recent):,} cases, overturn {y.mean():.1%}")

    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=.25, random_state=42, stratify=y)
    gb = Pipeline([
        ("enc", ColumnTransformer([("ord", OrdinalEncoder(handle_unknown="use_encoded_value",
                                                          unknown_value=-1), FEATS)])),
        ("clf", HistGradientBoostingClassifier(max_iter=400, learning_rate=.06,
                                               max_leaf_nodes=63, random_state=42)),
    ])
    cal = CalibratedClassifierCV(gb, method="isotonic", cv=4).fit(Xtr, ytr)
    p = cal.predict_proba(Xte)[:, 1]

    say(f"  AUC   {roc_auc_score(yte, p):.3f}   (was 0.732 before harmonisation)")
    say(f"  Brier {brier_score_loss(yte, p):.4f}  vs {brier_score_loss(yte, np.full(len(yte), ytr.mean())):.4f} baseline")
    say("  calibration:")
    cal_df = pd.DataFrame({"p": p, "y": yte.values,
                           "b": pd.cut(p, [0, .2, .3, .4, .5, .6, .7, .8, 1.0],
                                       include_lowest=True)})
    for b, g in cal_df.groupby("b", observed=True):
        if len(g) >= 50:
            say(f"    says {str(b):<12} -> actually {g['y'].mean():>6.1%}   n={len(g):,}")
    say(f"  range {p.min():.1%} to {p.max():.1%}")

    import joblib
    joblib.dump(cal, MODEL_OUT)
    say(f"  saved {os.path.basename(MODEL_OUT)}")

    # ---------------- rebuild checklists with BOTH windows ---------------
    say()
    say("REBUILDING CHECKLISTS (all-time and 2019+ rates side by side)")
    with open(CHECKLIST_OUT, encoding="utf-8") as f:
        old = json.load(f)

    # remap the old per-category signal terms onto canonical categories
    signals = {}
    for raw, v in old["categories"].items():
        canon = canon_treatment(raw)
        cur = signals.setdefault(canon, {"won": [], "lost": [], "n": 0})
        if v["n_cases"] > cur["n"]:                     # keep the biggest source
            cur["won"] = v["signals_when_won"]
            cur["lost"] = v["signals_when_lost"]
            cur["n"] = v["n_cases"]

    from recourse_evidence import CURATED, GENERIC, curated_for

    cats = {}
    for cat in sorted(df.treatment_cat.unique()):
        sub = df[df.treatment_cat == cat]
        sub_recent = recent[recent.treatment_cat == cat]
        if len(sub) < 300:
            continue
        key, block = curated_for(cat)
        cats[cat] = {
            "category": cat,
            "guidance_key": key,
            "label": block["label"] if key != "generic" else cat,
            "n_cases": int(len(sub)),
            "n_recent": int(len(sub_recent)),
            "overturn_rate": round(float(sub.overturned.mean()), 4),
            "overturn_rate_recent": (round(float(sub_recent.overturned.mean()), 4)
                                     if len(sub_recent) >= 60 else None),
            "document_this": block["do"] + GENERIC["do"][:1],
            "watch_out_for": block["watch"] + GENERIC["watch"],
            "signals_when_won": signals.get(cat, {}).get("won", []),
            "signals_when_lost": signals.get(cat, {}).get("lost", []),
        }
        rr = cats[cat]["overturn_rate_recent"]
        say(f"  {cat:<26} n={len(sub):>6,}  all-time {sub.overturned.mean():>5.0%}"
            f"   2019+ {('%5.0f%%' % (rr*100)) if rr else '   n/a'}   ({len(sub_recent):,})")

    payload = {
        "generated_from": {
            "total_cases": int(len(df)),
            "states": sorted(df.state.unique().tolist()),
            "year_min": int(df.year.min()),
            "year_max": int(df.year.max()),
            "overall_overturn_rate": round(float(df.overturned.mean()), 4),
            "overall_overturn_rate_recent": round(float(recent.overturned.mean()), 4),
            "model_trained_from_year": 2019,
        },
        "plan_to_coverage": PLAN_TO_COVERAGE,
        "generic": GENERIC,
        "categories": cats,
    }
    with open(CHECKLIST_OUT, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    say(f"\n  saved {len(cats)} checklists")

    with open(os.path.join(HERE, "harmonise_report.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(LOG))


if __name__ == "__main__":
    main()
