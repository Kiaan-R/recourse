"""
Week 1: IMR dataset profiling and go/no-go analysis.

WHAT THIS DOES, IN PLAIN LANGUAGE:
This script opens the California insurance-appeals spreadsheet and answers
five questions before we write a single line of the actual product:

  1. How much data is there, and what's in it?
  2. What fraction of appeals get overturned? (the "base rate")
  3. Does the overturn rate change depending on the diagnosis, the treatment,
     or the type of denial? If it doesn't move at all, there is nothing to
     predict and the whole idea dies here.
  4. Is the reviewer's written explanation long enough to be useful for
     retrieving precedent?
  5. Can a simple model beat "just guess the base rate every time"?

Question 3 and question 5 ARE the go/no-go. Everything else is context.

HOW TO RUN:
  Put independent-medical-review-imr-determinations-trends.csv in this folder,
  then run this file. It prints a report and writes week1_report.txt.
"""

import os
import sys
import textwrap

try:
    import pandas as pd
    import numpy as np
except ImportError:
    sys.exit("Need pandas and numpy. Run: pip install pandas numpy scikit-learn")

HERE = os.path.dirname(os.path.abspath(__file__))

CANDIDATE_FILENAMES = [
    "independent-medical-review-imr-determinations-trends.csv",
    "independent-medical-review-imr-determinations-trend.csv",
    "imr.csv",
]

OUT_LINES = []


def say(msg=""):
    print(msg)
    OUT_LINES.append(str(msg))


def header(title):
    say()
    say("=" * 72)
    say(title.upper())
    say("=" * 72)


def find_csv():
    for name in CANDIDATE_FILENAMES:
        p = os.path.join(HERE, name)
        if os.path.exists(p):
            return p
    # fall back: any csv in this folder with "imr" or "medical-review" in the name
    for f in os.listdir(HERE):
        low = f.lower()
        if low.endswith(".csv") and ("imr" in low or "medical-review" in low):
            return os.path.join(HERE, f)
    return None


def pick_column(df, *keywords):
    """Find a column whose name contains all the given keywords (case-insensitive)."""
    for col in df.columns:
        norm = col.lower().replace("_", "").replace(" ", "")
        if all(k.replace("_", "").replace(" ", "") in norm for k in keywords):
            return col
    return None


def main():
    path = find_csv()
    if not path:
        sys.exit(
            "Could not find the IMR CSV in this folder.\n"
            "Download it from:\n"
            "https://data.chhs.ca.gov/dataset/independent-medical-review-imr-determinations-trend\n"
            "and save it here."
        )

    header("1. what's in the file")
    df = pd.read_csv(path, low_memory=False)
    say(f"File: {os.path.basename(path)}")
    say(f"Rows: {len(df):,}")
    say(f"Columns: {len(df.columns)}")
    say()
    say("Column inventory (name | non-null | unique | example):")
    for col in df.columns:
        s = df[col]
        ex = s.dropna().iloc[0] if s.notna().any() else ""
        ex = str(ex).replace("\n", " ")[:60]
        say(f"  {col:<28} | {s.notna().sum():>7,} | {s.nunique():>6,} | {ex}")

    # ---- locate the key columns -------------------------------------------
    col_det = pick_column(df, "determination") or pick_column(df, "outcome")
    col_year = pick_column(df, "year")
    col_diag = pick_column(df, "diagnosis", "category")
    col_treat = pick_column(df, "treatment", "category")
    col_type = pick_column(df, "type") if pick_column(df, "type") != col_det else None
    col_find = pick_column(df, "findings") or pick_column(df, "summary")
    col_age = pick_column(df, "age")
    col_sex = pick_column(df, "gender") or pick_column(df, "sex")

    say()
    say("Auto-detected key columns:")
    for label, c in [
        ("determination", col_det), ("year", col_year), ("diagnosis cat", col_diag),
        ("treatment cat", col_treat), ("review type", col_type),
        ("findings text", col_find), ("age", col_age), ("sex", col_sex),
    ]:
        say(f"  {label:<16} -> {c}")

    if not col_det:
        say()
        say("!! Could not auto-detect the determination/outcome column.")
        say("!! Look at the column inventory above and tell me which one it is.")
        return

    # ---- 2. base rate ------------------------------------------------------
    header("2. base rate: how often do patients win?")
    say("Raw determination values:")
    for val, n in df[col_det].value_counts(dropna=False).items():
        say(f"  {str(val)[:60]:<62} {n:>8,}  ({n/len(df):.1%})")

    det_norm = df[col_det].astype(str).str.lower()
    df["_overturned"] = np.where(
        det_norm.str.contains("overturn"), 1,
        np.where(det_norm.str.contains("uphold|upheld"), 0, np.nan)
    )
    labeled = df[df["_overturned"].notna()].copy()
    labeled["_overturned"] = labeled["_overturned"].astype(int)

    say()
    say(f"Rows with a clean overturned/upheld label: {len(labeled):,} of {len(df):,}")
    base = labeled["_overturned"].mean()
    say(f"BASE RATE (overall overturn rate): {base:.1%}")
    say()
    say(textwrap.fill(
        "This is the number to beat. If we always guessed this same number for "
        "every case, that would be our dumb baseline. The product is only worth "
        "building if the rate moves meaningfully depending on the case.", 72))

    # ---- 3. does the rate move? THE GO/NO-GO ------------------------------
    header("3. does the overturn rate actually move? (go/no-go)")
    spread_report = []
    for label, col in [("Review type", col_type), ("Diagnosis category", col_diag),
                       ("Treatment category", col_treat), ("Age range", col_age),
                       ("Sex", col_sex), ("Year", col_year)]:
        if not col:
            continue
        g = labeled.groupby(col)["_overturned"].agg(["mean", "count"])
        g = g[g["count"] >= 50].sort_values("mean", ascending=False)
        if g.empty:
            continue
        spread = g["mean"].max() - g["mean"].min()
        spread_report.append((label, spread))
        say()
        say(f"--- {label} (groups with 50+ cases) ---")
        say(f"    spread: {g['mean'].min():.1%} to {g['mean'].max():.1%}  "
            f"(range = {spread:.1%} points)")
        say("    highest overturn rates:")
        for idx, row in g.head(6).iterrows():
            say(f"      {str(idx)[:44]:<46} {row['mean']:.1%}  (n={int(row['count']):,})")
        say("    lowest overturn rates:")
        for idx, row in g.tail(4).iterrows():
            say(f"      {str(idx)[:44]:<46} {row['mean']:.1%}  (n={int(row['count']):,})")

    # ---- 4. is the findings text usable? ----------------------------------
    header("4. is the reviewer's written explanation usable for precedent?")
    if col_find:
        lens = df[col_find].astype(str).str.split().str.len()
        say(f"Word count of the findings field:")
        say(f"  median: {lens.median():.0f}")
        say(f"  25th / 75th percentile: {lens.quantile(.25):.0f} / {lens.quantile(.75):.0f}")
        say(f"  share under 20 words (likely useless): {(lens < 20).mean():.1%}")
        say()
        say("Example finding from an OVERTURNED case:")
        ov = labeled[labeled["_overturned"] == 1][col_find].dropna()
        if len(ov):
            say(textwrap.fill(str(ov.iloc[0])[:900], 72, initial_indent="  ",
                              subsequent_indent="  "))
    else:
        say("No findings/summary text column detected. This is a problem for the")
        say("precedent-retrieval half of the product. Check the column inventory.")

    # ---- 5. can a simple model beat the base rate? ------------------------
    header("5. can a simple model beat guessing the base rate?")
    try:
        from sklearn.model_selection import train_test_split
        from sklearn.linear_model import LogisticRegression
        from sklearn.preprocessing import OneHotEncoder
        from sklearn.compose import ColumnTransformer
        from sklearn.pipeline import Pipeline
        from sklearn.metrics import roc_auc_score, brier_score_loss
    except ImportError:
        say("scikit-learn not installed. Run: pip install scikit-learn")
        return

    feats = [c for c in [col_type, col_diag, col_treat, col_age, col_sex, col_year] if c]
    if len(feats) < 2:
        say("Not enough usable feature columns detected to fit a model.")
        return

    X = labeled[feats].astype(str)
    y = labeled["_overturned"]
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.25, random_state=42, stratify=y)

    pipe = Pipeline([
        ("enc", ColumnTransformer([("oh", OneHotEncoder(handle_unknown="ignore"), feats)])),
        ("clf", LogisticRegression(max_iter=2000)),
    ])
    pipe.fit(Xtr, ytr)
    p = pipe.predict_proba(Xte)[:, 1]

    auc = roc_auc_score(yte, p)
    brier = brier_score_loss(yte, p)
    brier_base = brier_score_loss(yte, np.full(len(yte), ytr.mean()))

    say(f"Features used: {feats}")
    say()
    say(f"AUC: {auc:.3f}")
    say("  (0.50 = coin flip / useless. 0.60 = weak but real. 0.70+ = solid.)")
    say(f"Brier score: {brier:.4f}   vs. base-rate-only baseline: {brier_base:.4f}")
    say("  (lower is better; this measures whether the probabilities are honest)")
    say()
    say("Predicted probability spread on held-out cases:")
    say(f"  min {p.min():.1%} | 25th {np.percentile(p,25):.1%} | median {np.median(p):.1%} "
        f"| 75th {np.percentile(p,75):.1%} | max {p.max():.1%}")

    # calibration check
    say()
    say("Calibration check (does a '70%' prediction actually win ~70% of the time?):")
    bins = pd.cut(p, [0, .2, .4, .6, .8, 1.0], include_lowest=True)
    cal = pd.DataFrame({"pred": p, "actual": yte.values, "bin": bins})
    for b, grp in cal.groupby("bin", observed=True):
        if len(grp) >= 20:
            say(f"  predicted {str(b):<14} -> actual {grp['actual'].mean():.1%}  (n={len(grp):,})")

    # ---- verdict -----------------------------------------------------------
    header("verdict")
    max_spread = max([s for _, s in spread_report], default=0)
    say(f"Base rate: {base:.1%}")
    say(f"Largest overturn-rate spread across any single variable: {max_spread:.0%} points")
    say(f"Model AUC: {auc:.3f}")
    say()
    if auc >= 0.62 and max_spread >= 0.15:
        say("GO. There is real, exploitable signal here. A patient's odds genuinely")
        say("depend on their case, which means a personalized probability is")
        say("meaningful rather than decorative. Proceed to week 2.")
    elif auc >= 0.56:
        say("CONDITIONAL GO. Signal is weak but present. Narrowing to a single")
        say("high-volume category, and adding the findings text as a feature,")
        say("should improve this. Do not ship a probability until it's better.")
    else:
        say("STOP AND RETHINK. Structured fields alone barely predict the outcome.")
        say("Either the value is entirely in precedent retrieval (still a product,")
        say("but a different pitch), or we pivot. Let's talk before building.")

    with open(os.path.join(HERE, "week1_report.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(OUT_LINES))
    say()
    say("Full report saved to week1_report.txt")


if __name__ == "__main__":
    main()
