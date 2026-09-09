"""
WEEK 2, STEP 2: Precedent retrieval + "what actually wins" extraction.

PLAIN LANGUAGE OVERVIEW
-----------------------
Step 1 (week2_build.py) answered "what are this person's odds?"
This file answers the two questions that make the product worth using:

  1. "Show me real cases like mine and what the reviewer said."
     We build a search index over 103,606 reviewer write-ups. Someone
     describes their situation, we find the closest real adjudicated cases.

  2. "What kind of evidence actually wins in cases like mine?"
     This is the part nobody else has. Within a treatment category, we
     compare the language in cases that WON against cases that LOST, and
     surface the phrases that distinguish them. Those phrases are, in effect,
     the reviewers' unwritten checklist.

     The statistic used is the log-odds ratio with an informative Dirichlet
     prior (Monroe, Colaresi & Quinn 2008). In plain terms: a way of finding
     words that are genuinely characteristic of one group rather than just
     common everywhere. Using raw frequency instead would just return "the
     patient" over and over.

FIRST, A FIX
------------
The step-1 text scrubber missed a lot of New York cases. NY write-ups end
with verdict sentences like "The health plan's determination is upheld."
Leaving those in would poison both features above. We now scrub at the
SENTENCE level, which is blunt but safe.

HOW TO RUN
  python3 week2_retrieval.py
"""

import os
import re
import warnings

warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
PARQUET = os.path.join(HERE, "unified_appeals.parquet")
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
# Sentence-level scrub
# ----------------------------------------------------------------------------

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
    keep = [s for s in SENT_SPLIT.split(text) if s.strip() and not VERDICT.search(s)]
    return " ".join(keep).strip()


def audit(series, label):
    hit = series.fillna("").str.contains(VERDICT).mean()
    say(f"  {label:<26} {hit:>7.2%} of texts contain verdict language")
    return hit


# ----------------------------------------------------------------------------
# Log-odds with informative Dirichlet prior
# ----------------------------------------------------------------------------


def distinguishing_terms(texts_a, texts_b, top=12, min_df=15, ngram=(1, 2)):
    """Terms characteristic of group A vs group B."""
    from sklearn.feature_extraction.text import CountVectorizer

    vec = CountVectorizer(ngram_range=ngram, min_df=min_df, max_features=12000,
                          stop_words="english", dtype=np.int32)
    both = list(texts_a) + list(texts_b)
    if len(both) < 40:
        return [], []
    X = vec.fit_transform(both)
    na = len(texts_a)
    ya = np.asarray(X[:na].sum(axis=0)).ravel().astype(float)
    yb = np.asarray(X[na:].sum(axis=0)).ravel().astype(float)
    alpha = ya + yb                      # informative prior = overall corpus counts
    a0, na_, nb_ = alpha.sum(), ya.sum(), yb.sum()

    with np.errstate(divide="ignore", invalid="ignore"):
        la = np.log((ya + alpha) / (na_ + a0 - ya - alpha))
        lb = np.log((yb + alpha) / (nb_ + a0 - yb - alpha))
        delta = la - lb
        var = 1.0 / (ya + alpha) + 1.0 / (yb + alpha)
        z = delta / np.sqrt(var)

    terms = np.array(vec.get_feature_names_out())
    order = np.argsort(z)
    return list(zip(terms[order[::-1]][:top], z[order[::-1]][:top])), \
           list(zip(terms[order][:top], z[order][:top]))


def main():
    import gc

    cols = ["state", "case_id", "year", "diagnosis_cat", "treatment_cat",
            "denial_reason", "coverage_type", "insurer", "age_range", "sex",
            "expedited", "overturned", "clean_text"]
    df = pd.read_parquet(PARQUET, columns=cols)

    head("1. re-scrub the reviewer text (sentence level)")
    say("Before:")
    audit(df["clean_text"], "step-1 cleaned text")
    df["text"] = df["clean_text"].map(scrub)
    say("After:")
    audit(df["text"], "sentence-scrubbed text")
    df["n_words"] = df["text"].str.split().str.len().fillna(0)
    say()
    say(f"  median length after scrubbing: {df.n_words.median():.0f} words")
    say(f"  cases left with <25 usable words: {(df.n_words < 25).mean():.1%}")
    usable = df[df.n_words >= 25].drop(columns=["clean_text"]).copy()
    say(f"  usable corpus: {len(usable):,} of {len(df):,}")
    del df
    gc.collect()

    head("2. what actually wins, by category")
    say("For each big treatment category: phrases that distinguish WON cases")
    say("from LOST cases. Read the left column as 'reviewers responded to this'")
    say("and the right as 'this showed up when the appeal failed'.")

    cats = (usable.groupby("treatment_cat")["overturned"]
            .agg(["mean", "count"]).query("count >= 700")
            .sort_values("count", ascending=False).head(6))

    for cat, row in cats.iterrows():
        sub = usable[usable.treatment_cat == cat]
        won = sub[sub.overturned == 1]["text"]
        lost = sub[sub.overturned == 0]["text"]
        if len(won) < 60 or len(lost) < 60:
            continue
        top_win, top_lose = distinguishing_terms(won, lost, top=10)
        say()
        say(f"--- {cat}  ({int(row['count']):,} cases, {row['mean']:.0%} overturned) ---")
        say(f"  {'PRESENT WHEN THE PATIENT WON':<42}{'PRESENT WHEN THE PATIENT LOST'}")
        for (w, zw), (l, zl) in zip(top_win, top_lose):
            say(f"  {w[:36]:<38}{zw:>5.1f}   {l[:32]:<34}{zl:>6.1f}")
        del won, lost, sub
        gc.collect()

    head("3. precedent retrieval engine")
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.neighbors import NearestNeighbors

    say("Building TF-IDF index over the scrubbed corpus...")
    tfidf = TfidfVectorizer(ngram_range=(1, 2), min_df=20, max_features=50000,
                            stop_words="english", sublinear_tf=True,
                            dtype=np.float32)
    M = tfidf.fit_transform(usable["text"])
    say(f"  matrix: {M.shape[0]:,} cases x {M.shape[1]:,} terms "
        f"({M.data.nbytes/1e6:.0f} MB sparse)")
    nn = NearestNeighbors(n_neighbors=25, metric="cosine", algorithm="brute").fit(M)
    gc.collect()

    def find_precedents(query, k=5, treatment=None):
        q = tfidf.transform([query])
        dist, idx = nn.kneighbors(q, n_neighbors=min(60, M.shape[0]))
        hits = usable.iloc[idx[0]].copy()
        hits["similarity"] = 1 - dist[0]
        if treatment:
            f = hits[hits.treatment_cat.str.contains(treatment, case=False, na=False)]
            if len(f) >= k:
                hits = f
        return hits.head(k)

    demo = ("My 4 year old was diagnosed with level 3 autism and has been receiving "
            "40 hours per week of applied behavior analysis. The insurer denied "
            "continued ABA therapy saying she has no problem behaviors and can be "
            "supported at a lower intensity. We have progress reports and session "
            "data showing skill acquisition and regression when services stopped.")

    say()
    say("DEMO QUERY (the real r/Autism_Parenting case we read):")
    say("  " + demo[:150] + "...")
    res = find_precedents(demo, k=5)
    say()
    say(f"  Retrieved {len(res)} precedents. Outcome mix: "
        f"{res.overturned.sum()} won / {len(res) - res.overturned.sum()} lost")
    for i, (_, r) in enumerate(res.iterrows(), 1):
        say()
        say(f"  [{i}] {r.state} {int(r.year)} | {str(r.treatment_cat)[:34]} | "
            f"sim {r.similarity:.2f} | {'WON' if r.overturned else 'LOST'}")
        say(f"      {r.text[:230].strip()}...")

    head("4. sanity check: does retrieval carry outcome signal?")
    say("If neighbours of a WON case are mostly WON cases, the text encodes")
    say("something real about what wins. This is a validity check, not a")
    say("prediction feature.")
    samp = usable.sample(300, random_state=0)
    yv = usable["overturned"].values
    preds = []
    for s in range(0, len(samp), 25):                  # chunk to stay in memory
        Q = tfidf.transform(samp["text"].iloc[s:s + 25])
        _, ix = nn.kneighbors(Q, n_neighbors=11)
        preds.append(yv[ix[:, 1:]].mean(axis=1))       # drop self
        del Q, ix
        gc.collect()
    agree = (np.concatenate(preds).round() == samp["overturned"].values).mean()
    say()
    say(f"  neighbour-vote agreement with true outcome: {agree:.1%}")
    say(f"  (corpus base rate {usable.overturned.mean():.1%}, so chance is about "
        f"{max(usable.overturned.mean(), 1-usable.overturned.mean()):.1%})")

    import joblib
    joblib.dump({"tfidf": tfidf, "nn": nn}, os.path.join(HERE, "retrieval_index.joblib"))
    usable.to_parquet(os.path.join(HERE, "unified_appeals_scrubbed.parquet"), index=False)
    say()
    say("Saved retrieval_index.joblib and unified_appeals_scrubbed.parquet")

    with open(os.path.join(HERE, "week2_retrieval_report.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(REPORT))
    say("Saved week2_retrieval_report.txt")


if __name__ == "__main__":
    main()
