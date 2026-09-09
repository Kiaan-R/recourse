"""
WEEK 2, STEP 1: Clean both datasets, merge them, and train an honest model.

PLAIN LANGUAGE OVERVIEW
-----------------------
Three jobs in this file:

  1. CLEAN. Both files have messy category names ("Healthfirst Inc." and
     "Healthfirst, Inc." are the same company typed two ways). We fix those
     so we don't report two different numbers for the same insurer.

  2. MERGE. California and New York use different column names for the same
     things. We translate both into one shared format so we can use all
     103,606 cases together.

  3. TRAIN, WITHOUT CHEATING. This is the important part. Read the next
     section carefully because it's the thing a judge will try to catch you on.

THE LEAKAGE PROBLEM (read this twice)
-------------------------------------
Every case has a long block of text written by the reviewer. That text is
tempting to use as a feature because it's rich and detailed. It is also
POISON for a prediction model, because it was written AFTER the decision and
literally contains the answer. California's text ends with sentences like
"Therefore, the Health Plan's denial should be overturned." New York's says
"That denial was reversed."

If you feed that to a model, you get 99% accuracy and a worthless product,
because a real user comes to you BEFORE any reviewer has written anything.
This mistake is called data leakage and it is the single most common way
student ML projects fall apart under questioning.

So we split the work in two:
  - PREDICTION uses only facts known before review: diagnosis, treatment,
    denial reason, plan type, insurer, age, sex, year.
  - The reviewer's text is used only for RETRIEVAL and for studying which
    arguments won, never as a prediction feature. And even there we strip
    the sentences that state the outcome.

HOW TO RUN
  python3 week2_build.py
"""

import os
import re
import sys
import warnings

warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
CA_PATH = os.path.join(HERE, "independent-medical-review-imr-determinations-trends.csv")
NY_PATH = os.path.join(HERE, "peasadata.xlsx")
OUT_PARQUET = os.path.join(HERE, "unified_appeals.parquet")
REPORT = []


def say(m=""):
    print(m)
    REPORT.append(str(m))


def head(t):
    say()
    say("=" * 74)
    say(t.upper())
    say("=" * 74)


# ----------------------------------------------------------------------------
# Text cleaning: remove the sentences that give away the outcome
# ----------------------------------------------------------------------------

CA_OUTCOME_SPLIT = re.compile(r"Final Result\s*:", re.I)
CA_LEADIN = re.compile(
    r"^\s*Findings\s*:\s*(The physician reviewer found that\s*)?", re.I
)
NY_OUTCOME_SENTENCES = re.compile(
    r"(That denial was (reversed|upheld|overturned)[^.]*\.)"
    r"|(The insurer'?s? denial (was|is) (reversed|upheld|overturned)[^.]*\.)"
    r"|(The (insurer|health plan) denied[^.]*\.\s*That denial[^.]*\.)",
    re.I,
)
NY_STRUCT = re.compile(
    r"^\s*Diagnosis\s*:\s*(?P<dx>.*?)\s*Treatment\s*:\s*(?P<tx>.*?)\s*(?=(The insurer|This patient|The patient|$))",
    re.I | re.S,
)


def clean_ca_text(t):
    """Keep only the clinical reasoning, drop the verdict and the credentials."""
    if not isinstance(t, str):
        return ""
    body = CA_OUTCOME_SPLIT.split(t)[0]
    body = CA_LEADIN.sub("", body)
    # kill any remaining explicit verdict language
    body = re.sub(
        r"Therefore,?\s+the (requested\s+)?[^.]*\b(is|are)\s+(not\s+)?medically necessary[^.]*\.",
        "",
        body,
        flags=re.I,
    )
    return body.strip()


def clean_ny_text(t):
    if not isinstance(t, str) or t.strip().lower() == "nan":
        return ""
    body = NY_OUTCOME_SENTENCES.sub("", t)
    body = re.sub(r"^\s*Diagnosis\s*:.*?Treatment\s*:.*?(?=\s[A-Z])", "", body, flags=re.S)
    return body.strip()


def leak_audit(series, label):
    """Count how many texts still contain outcome-revealing words."""
    pat = re.compile(r"\b(overturn(ed)?|upheld|reversed|denial should be)\b", re.I)
    hits = series.fillna("").str.contains(pat).mean()
    say(f"  leakage audit [{label}]: {hits:.2%} of cleaned texts still mention an outcome word")
    return hits


# ----------------------------------------------------------------------------
# Name normalisation
# ----------------------------------------------------------------------------


def norm_name(s):
    """Collapse whitespace/punctuation variants of the same organisation name."""
    if not isinstance(s, str):
        return s
    s = s.strip()
    s = re.sub(r"\s+", " ", s)
    s = s.replace("&", "and")
    s = re.sub(r"[.,]", "", s)
    s = re.sub(r"\b(inc|llc|corp|co|company|the)\b", "", s, flags=re.I)
    s = re.sub(r"\s+", " ", s).strip()
    return s.title()


INSURER_ALIASES = {
    "Healthfirst": "Healthfirst",
    "Healthfirst New York": "Healthfirst",
    "Fidelis Care": "Fidelis Care",
    "Fidelis Care New York": "Fidelis Care",
    "Anthem Bluecross Blue Shield": "Anthem BCBS",
    "Anthem Bluecross Blueshield Healthplus": "Anthem BCBS HealthPlus",
    "Empire Bluecross Blueshield Healthplus": "Empire BCBS HealthPlus",
    "Empire Healthchoice Assurance": "Empire HealthChoice",
}


def canon_insurer(s):
    n = norm_name(s)
    return INSURER_ALIASES.get(n, n)


def canon_cat(s):
    if not isinstance(s, str):
        return s
    s = re.sub(r"\s+", " ", s.strip())
    return s.title()


# ----------------------------------------------------------------------------
# Load + unify
# ----------------------------------------------------------------------------


def load_ca():
    say("Loading California...")
    df = pd.read_csv(CA_PATH, low_memory=False)
    det = df["Determination"].astype(str).str.lower()
    out = pd.DataFrame(
        {
            "state": "CA",
            "case_id": df["ReferenceID"],
            "year": pd.to_numeric(df["ReportYear"], errors="coerce"),
            "diagnosis_cat": df["DiagnosisCategory"].map(canon_cat),
            "diagnosis_sub": df["DiagnosisSubCategory"].map(canon_cat),
            "treatment_cat": df["TreatmentCategory"].map(canon_cat),
            "treatment_sub": df["TreatmentSubCategory"].map(canon_cat),
            "denial_reason": df["Type"].map(canon_cat),
            "coverage_type": np.nan,
            "insurer": np.nan,
            "reviewer_org": np.nan,
            "age_range": df["AgeRange"],
            "sex": df["PatientGender"],
            "expedited": (df["IMRType"].astype(str).str.lower() == "expedited").astype(int),
            "overturned": np.where(det.str.contains("overturn"), 1,
                                   np.where(det.str.contains("uphold|upheld"), 0, np.nan)),
            "partial": 0,
            "raw_text": df["Findings"],
            "references": np.nan,
        }
    )
    out["clean_text"] = out["raw_text"].map(clean_ca_text)
    return out


def load_ny():
    say("Loading New York...")
    df = pd.read_excel(NY_PATH)
    dec = df["Appeal Decision"].astype(str)
    summ = df[["Summary 1", "Summary 2", "Summary 3", "Summary 4"]].fillna("").astype(str)
    combined = summ.apply(lambda r: " ".join(x for x in r if x and x.lower() != "nan"), axis=1)
    refs = df[[c for c in df.columns if c.startswith("References")]].fillna("").astype(str)
    refs_joined = refs.apply(lambda r: " | ".join(x for x in r if x and x.lower() != "nan"), axis=1)

    out = pd.DataFrame(
        {
            "state": "NY",
            "case_id": df["Case Number"].astype(str),
            "year": pd.to_numeric(df["Decision Year"], errors="coerce"),
            "diagnosis_cat": df["Diagnosis"].map(canon_cat),
            "diagnosis_sub": df["Diagnosis"].map(canon_cat),
            "treatment_cat": df["Treatment"].map(canon_cat),
            "treatment_sub": df["Treatment"].map(canon_cat),
            "denial_reason": df["Denial Reason"].map(canon_cat),
            "coverage_type": df["Coverage Type"].map(canon_cat),
            "insurer": df["Health Plan"].map(canon_insurer),
            "reviewer_org": df["Agent"].map(norm_name),
            "age_range": df["Age Range"],
            "sex": df["Gender"],
            "expedited": 0,
            "overturned": dec.str.startswith("Overturned").astype(int),
            "partial": (dec == "Overturned in Part").astype(int),
            "raw_text": combined,
            "references": refs_joined,
        }
    )
    out["clean_text"] = out["raw_text"].map(clean_ny_text)
    return out


def main():
    for p in (CA_PATH, NY_PATH):
        if not os.path.exists(p):
            sys.exit(f"Missing file: {p}")

    head("1. load, clean, merge")
    ca = load_ca()
    ny = load_ny()
    df = pd.concat([ca, ny], ignore_index=True)
    df = df[df["overturned"].notna()].copy()
    df["overturned"] = df["overturned"].astype(int)

    say(f"California: {len(ca):,}   New York: {len(ny):,}   Combined: {len(df):,}")
    say(f"Year range: {int(df.year.min())} to {int(df.year.max())}")
    say(f"Overall overturn rate: {df.overturned.mean():.1%}")
    say()
    say("Insurer name cleanup (New York):")
    before = ny["insurer"].nunique()
    say(f"  distinct plan names after canonicalisation: {before}")
    top = df[df.state == "NY"].groupby("insurer")["overturned"].agg(["mean", "count"])
    top = top[top["count"] >= 1500].sort_values("mean", ascending=False)
    for i, r in top.iterrows():
        say(f"    {str(i)[:46]:<48} {r['mean']:>6.1%}  n={int(r['count']):,}")

    head("2. leakage control on the reviewer text")
    say("Before cleaning:")
    leak_audit(df["raw_text"].astype(str), "raw")
    say("After cleaning:")
    leak_audit(df["clean_text"].astype(str), "cleaned")
    say()
    say("Sample cleaned text (first 400 chars):")
    ex = df[df.state == "CA"]["clean_text"].iloc[1]
    say("  " + ex[:400].replace("\n", " "))
    say()
    say("NOTE: cleaned text is used for retrieval and language analysis ONLY.")
    say("It is never a prediction feature. See the module docstring.")

    df.to_parquet(OUT_PARQUET, index=False)
    say()
    say(f"Saved unified dataset -> {os.path.basename(OUT_PARQUET)}")

    head("3. prediction model (pre-decision features only)")
    from sklearn.model_selection import train_test_split
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import OrdinalEncoder, OneHotEncoder
    from sklearn.compose import ColumnTransformer
    from sklearn.pipeline import Pipeline
    from sklearn.calibration import CalibratedClassifierCV
    from sklearn.metrics import roc_auc_score, brier_score_loss

    FEATS = ["state", "diagnosis_cat", "treatment_cat", "denial_reason",
             "coverage_type", "insurer", "age_range", "sex", "year", "expedited"]

    say(f"Features (all knowable before review): {FEATS}")
    say("Excluded on purpose: reviewer_org (assigned after filing, and we don't")
    say("want the product implying a patient can shop for a reviewer).")

    # recency: train on 2019+ only, because the base rate has drifted hard
    recent = df[df.year >= 2019].copy()
    say()
    say(f"Restricting to 2019+ because of base-rate drift: {len(recent):,} cases "
        f"(overturn {recent.overturned.mean():.1%})")

    X = recent[FEATS].astype(str)
    y = recent["overturned"]
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=.25, random_state=42, stratify=y)

    results = {}

    # baseline: logistic regression on one-hot
    lr = Pipeline([
        ("enc", ColumnTransformer([("oh", OneHotEncoder(handle_unknown="ignore", min_frequency=20), FEATS)])),
        ("clf", LogisticRegression(max_iter=3000)),
    ]).fit(Xtr, ytr)
    p_lr = lr.predict_proba(Xte)[:, 1]
    results["logistic regression"] = (roc_auc_score(yte, p_lr), brier_score_loss(yte, p_lr))

    # gradient boosting on ordinal codes, then calibrated
    gb = Pipeline([
        ("enc", ColumnTransformer([("ord", OrdinalEncoder(handle_unknown="use_encoded_value",
                                                          unknown_value=-1), FEATS)])),
        ("clf", HistGradientBoostingClassifier(max_iter=400, learning_rate=.06,
                                               max_leaf_nodes=63, random_state=42)),
    ])
    cal = CalibratedClassifierCV(gb, method="isotonic", cv=4).fit(Xtr, ytr)
    p_gb = cal.predict_proba(Xte)[:, 1]
    results["gradient boosting (calibrated)"] = (roc_auc_score(yte, p_gb), brier_score_loss(yte, p_gb))

    base = np.full(len(yte), ytr.mean())
    say()
    say(f"{'model':<34}{'AUC':>8}{'Brier':>10}")
    say(f"{'base rate only':<34}{'0.500':>8}{brier_score_loss(yte, base):>10.4f}")
    for k, (a, b) in results.items():
        say(f"{k:<34}{a:>8.3f}{b:>10.4f}")

    say()
    say("Calibration of the chosen model (does 70% mean 70%?):")
    bins = pd.cut(p_gb, [0, .2, .3, .4, .5, .6, .7, .8, 1.0], include_lowest=True)
    cal_df = pd.DataFrame({"p": p_gb, "y": yte.values, "b": bins})
    for b, g in cal_df.groupby("b", observed=True):
        if len(g) >= 50:
            say(f"  says {str(b):<12} -> actually {g['y'].mean():>6.1%}   n={len(g):,}")

    say()
    say(f"Probability spread: {p_gb.min():.1%} (worst case) to {p_gb.max():.1%} (best case)")
    say(f"  10th pct {np.percentile(p_gb,10):.1%} | median {np.median(p_gb):.1%} | 90th pct {np.percentile(p_gb,90):.1%}")

    import joblib
    joblib.dump(cal, os.path.join(HERE, "appeal_model.joblib"))
    say()
    say("Saved model -> appeal_model.joblib")

    with open(os.path.join(HERE, "week2_report.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(REPORT))
    say("Saved report -> week2_report.txt")


if __name__ == "__main__":
    main()
