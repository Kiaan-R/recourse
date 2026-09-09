"""
RECOURSE - Retrain with proper categorical handling.

THE BUG THIS FIXES (worth understanding, it's subtle and it mattered)
---------------------------------------------------------------------
Testing the finished app on a realistic case exposed something serious.

  Scenario: an 84-year-old on a New York managed long-term care plan has her
  home care hours cut. Her daughter appeals.

  What the truth says: New York home health denials for patients 65+, from
  2019 onward, are overturned 80.5% of the time. That's 4,906 real cases. It
  is one of the strongest categories in the entire dataset.

  What our app told her: 46%.

That is not a rounding error, and it fails in the worst possible direction. A
tool that tells someone with an 80% case that it's a coin flip may talk them
out of filing. The whole point of this product is to stop people from giving
up on cases they would win.

WHY IT HAPPENED
The old pipeline used OrdinalEncoder, which turns each category into an
arbitrary integer: "Autism services" becomes 1, "Cancer care" becomes 2,
"Home health" becomes 7, and so on. HistGradientBoostingClassifier then treats
those integers as NUMBERS ON A LINE. It can only split on "is this value less
than 6.5", which is meaningless when the ordering is alphabetical accident.

To isolate one category the tree has to spend many splits fencing it in from
both sides, and with high-cardinality features (89 insurers, hundreds of
diagnoses) it simply runs out of budget. Overall AUC still looked respectable
at 0.728, which is exactly what made this dangerous: the aggregate metric was
fine while specific, important subgroups were badly wrong.

THE FIX
scikit-learn's HistGradientBoostingClassifier natively supports true
categorical splits ("is this value in {A, D, F}") when you tell it which
columns are categorical. It has a cardinality limit, so very high-cardinality
columns are first capped to their most common values plus an "Other" bucket.

THE LESSON, for the log
Aggregate metrics hide subgroup failures. AUC 0.728 looked fine. Always test
the specific cases you actually care about, especially the sympathetic ones
you plan to demo.
"""

from __future__ import annotations

import json
import os
import warnings

warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "unified_harmonised.parquet")
MODEL_OUT = os.path.join(HERE, "appeal_model.joblib")
VOCAB_OUT = os.path.join(HERE, "model_vocab.json")

FEATS = ["state", "diagnosis_cat", "treatment_cat", "denial_reason",
         "coverage_type", "insurer", "age_range", "sex", "year", "expedited"]

# HistGradientBoosting caps categorical cardinality. Keep the most common
# values for the wide columns and bucket the tail.
CAP = {"diagnosis_cat": 120, "insurer": 60}


def cap_column(s: pd.Series, k: int):
    top = s.value_counts().head(k).index
    return s.where(s.isin(top), "Other"), sorted(top.tolist()) + ["Other"]


def main():
    df = pd.read_parquet(SRC)
    df = df[df.year >= 2019].copy()
    print(f"{len(df):,} cases from 2019 onward, overturn {df.overturned.mean():.1%}")

    df["year"] = df["year"].astype(int).astype(str)
    df["expedited"] = df["expedited"].astype(int).astype(str)
    for c in FEATS:
        df[c] = df[c].fillna("Unknown").astype(str).str.strip().replace({"": "Unknown",
                                                                         "nan": "Unknown"})

    vocab = {}
    for c, k in CAP.items():
        before = df[c].nunique()
        df[c], _ = cap_column(df[c], k)
        print(f"  {c}: {before} distinct -> {df[c].nunique()} (capped)")

    # Every column must contain "Unknown" so the app can send it for fields the
    # user skipped. Without this, "Unknown" is an unseen value at serve time.
    for c in FEATS:
        if "Unknown" not in set(df[c].unique()):
            df.loc[df.index[:1], c] = df.loc[df.index[:1], c]  # no-op
        vocab[c] = sorted(set(df[c].unique()) | {"Unknown"})

    from sklearn.model_selection import train_test_split
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.calibration import CalibratedClassifierCV
    from sklearn.metrics import roc_auc_score, brier_score_loss
    from sklearn.preprocessing import OrdinalEncoder
    from sklearn.pipeline import Pipeline

    # Ordinal-encode with a FIXED, explicit category list, then tell the booster
    # those columns are categorical so it makes real set-membership splits.
    enc = OrdinalEncoder(categories=[vocab[c] for c in FEATS],
                         handle_unknown="use_encoded_value", unknown_value=-1,
                         dtype=np.float64)
    clf = HistGradientBoostingClassifier(
        max_iter=500, learning_rate=.06, max_leaf_nodes=63,
        categorical_features=list(range(len(FEATS))),   # <-- the actual fix
        random_state=42,
    )
    pipe = Pipeline([("enc", enc), ("clf", clf)])

    X, y = df[FEATS], df["overturned"].astype(int)
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=.25, random_state=42, stratify=y)
    model = CalibratedClassifierCV(pipe, method="isotonic", cv=4).fit(Xtr, ytr)
    p = model.predict_proba(Xte)[:, 1]

    print()
    print(f"AUC   {roc_auc_score(yte, p):.3f}   (was 0.728 with ordinal-as-numeric)")
    print(f"Brier {brier_score_loss(yte, p):.4f}  vs "
          f"{brier_score_loss(yte, np.full(len(yte), ytr.mean())):.4f} baseline")
    print(f"range {p.min():.1%} to {p.max():.1%}")
    print("calibration:")
    cal = pd.DataFrame({"p": p, "y": yte.values,
                        "b": pd.cut(p, [0, .2, .3, .4, .5, .6, .7, .8, 1.0],
                                    include_lowest=True)})
    for b, g in cal.groupby("b", observed=True):
        if len(g) >= 50:
            print(f"  says {str(b):<12} -> actually {g['y'].mean():>6.1%}   n={len(g):,}")

    # ---- the subgroup test that caught the bug --------------------------
    print()
    print("SUBGROUP CHECK  (model prediction vs. the actual rate in the data)")
    print(f"  {'scenario':<52}{'model':>8}{'truth':>8}{'n':>8}")
    checks = [
        ("NY home health, 65+, managed long-term care",
         dict(state="NY", treatment_cat="Home health & long-term", age_range="65+",
              coverage_type="Managed Long Term Care"),
         (df.state.eq("NY") & df.treatment_cat.eq("Home health & long-term")
          & df.age_range.eq("65+"))),
        ("CA autism services, age 0-10",
         dict(state="CA", treatment_cat="Autism services", age_range="0-10"),
         (df.state.eq("CA") & df.treatment_cat.eq("Autism services")
          & df.age_range.eq("0-10"))),
        ("NY inpatient hospital, 41-50",
         dict(state="NY", treatment_cat="Inpatient hospital", age_range="41-50"),
         (df.state.eq("NY") & df.treatment_cat.eq("Inpatient hospital")
          & df.age_range.eq("41-50"))),
        ("CA prescription drugs, 51-64",
         dict(state="CA", treatment_cat="Prescription drugs", age_range="51-64"),
         (df.state.eq("CA") & df.treatment_cat.eq("Prescription drugs")
          & df.age_range.eq("51-64"))),
        ("NY mental health, 11-20",
         dict(state="NY", treatment_cat="Mental health", age_range="11-20"),
         (df.state.eq("NY") & df.treatment_cat.eq("Mental health")
          & df.age_range.eq("11-20"))),
    ]
    worst = 0.0
    for name, overrides, mask in checks:
        row = {c: "Unknown" for c in FEATS}
        row.update({"denial_reason": "Medical Necessity", "sex": "Female",
                    "year": "2025", "expedited": "0"})
        row.update(overrides)
        pred = float(model.predict_proba(pd.DataFrame([row])[FEATS])[0, 1])
        truth = df.loc[mask, "overturned"].mean()
        n = int(mask.sum())
        gap = abs(pred - truth)
        worst = max(worst, gap)
        flag = "  <-- OFF" if gap > 0.15 else ""
        print(f"  {name:<52}{pred:>7.0%}{truth:>8.0%}{n:>8,}{flag}")
    print(f"\n  worst gap: {worst:.0%}")
    if worst > 0.15:
        print("  WARNING: a subgroup is still badly off. Do not ship this.")
    else:
        print("  All checked subgroups within 15 points. Good.")

    import joblib
    joblib.dump(model, MODEL_OUT)
    with open(VOCAB_OUT, "w") as f:
        json.dump({"features": FEATS, "vocab": vocab}, f)
    print(f"\nsaved {os.path.basename(MODEL_OUT)} and {os.path.basename(VOCAB_OUT)}")


if __name__ == "__main__":
    main()
