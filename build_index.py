"""
RECOURSE - Build the search index as portable component files.

WHY THIS EXISTS
---------------
The first attempt saved the whole search index as one 143 MB pickle file, then
a slimmer 62 MB one. Both were written directly into the OneDrive-synced
folder, and the write died partway through without raising an error. The file
looked fine in a directory listing and then blew up on load:

    ValueError: EOF: reading array data, expected 262144 bytes got 89332

Two lessons, both now permanent:
  1. Build to fast local disk (/tmp), verify, THEN copy to the synced folder.
  2. Don't ship one giant pickle. Save small components in standard formats.

WHAT IT SAVES (into ./index/)
  vocabulary.json   the TF-IDF vocabulary and IDF weights
  matrix.npz        the document-term matrix (scipy sparse, standard format)
  meta.parquet      one row per case: state, year, category, outcome
                     (category columns are `category` dtype, not `object`)
  snippets.db       SQLite: row position -> the ~700-char excerpt text,
                     looked up on disk for the handful of rows a given
                     request actually returns, instead of keeping all
                     103,586 excerpts in memory (2026-09-09, see
                     RecourseEngine._snippets_for())

Loading these and computing similarity by hand is a few lines, avoids pickle
version fragility, and each piece can be inspected on its own.

Because TF-IDF vectors are L2-normalised, cosine similarity is just a dot
product, so we don't need sklearn's NearestNeighbors at serve time at all.
"""

from __future__ import annotations

import gc
import json
import os
import re
import shutil
import sqlite3
import warnings

warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
import scipy.sparse as sp

HERE = os.path.dirname(os.path.abspath(__file__))
# Build from the HARMONISED file so that the category labels in the index match
# the ones the form and the model use. Building from the raw file meant the
# retrieval category filter could never match anything.
SRC = os.path.join(HERE, "unified_harmonised.parquet")
STAGE = "/tmp/recourse_index_build"
DEST = os.path.join(HERE, "index")

VERDICT = re.compile(
    r"\b(overturn\w*|upheld|uphold\w*|revers\w*|denial (is|was|should)|"
    r"determination is|medically necessary for the treatment of (this|the) patient)\b",
    re.I,
)
SENT = re.compile(r"(?<=[.!?])\s+")


def scrub(t):
    if not isinstance(t, str) or not t.strip():
        return ""
    return " ".join(s for s in SENT.split(t) if s.strip() and not VERDICT.search(s)).strip()


# Keep only the N highest-weighted terms in each document.
#
# A typical reviewer write-up produces ~175 nonzero TF-IDF terms, and the long
# tail contributes almost nothing to similarity while dominating file size.
# Measured trade-off on this corpus:
#
#     full (175 avg)   99 MB   83.6% neighbour agreement
#     top 80           46 MB   79.6%
#     top 50           29 MB   78.8%
#     top 30           18 MB   76.8%
#
# 80 is the sweet spot: it drops under GitHub's 50 MB warning threshold and
# roughly halves the memory the running app needs, for 4 points of quality.
TOP_TERMS_PER_DOC = 80


def prune_rows(X, k):
    """Keep the k largest values in each row, then re-normalise to unit length."""
    X = X.tocsr()
    data, indices, indptr = [], [], [0]
    for r in range(X.shape[0]):
        a, b = X.indptr[r], X.indptr[r + 1]
        seg = X.data[a:b]
        sel = np.argpartition(-seg, k)[:k] if len(seg) > k else np.arange(len(seg))
        vals, cols = seg[sel], X.indices[a:b][sel]
        norm = np.sqrt((vals ** 2).sum())
        if norm > 0:
            vals = vals / norm            # keep cosine == dot product
        data.append(vals)
        indices.append(cols)
        indptr.append(indptr[-1] + len(sel))
    return sp.csr_matrix((np.concatenate(data).astype(np.float32),
                          np.concatenate(indices).astype(np.int32),
                          np.array(indptr)), shape=X.shape)


def main():
    os.makedirs(STAGE, exist_ok=True)

    print("Loading source...")
    df = pd.read_parquet(SRC, columns=["state", "year", "treatment_cat", "diagnosis_cat",
                                       "denial_reason", "coverage_type", "overturned",
                                       "clean_text"])
    before = df["clean_text"].fillna("").str.contains(VERDICT).mean()
    df["text"] = df["clean_text"].map(scrub)
    after = df["text"].fillna("").str.contains(VERDICT).mean()
    print(f"  verdict language {before:.1%} -> {after:.2%}")
    if after > 0.001:
        raise SystemExit("ABORT: scrub failed")

    df = df[df["text"].str.split().str.len().fillna(0) >= 25].drop(columns=["clean_text"])
    df = df.reset_index(drop=True)
    print(f"  {len(df):,} cases")

    from sklearn.feature_extraction.text import TfidfVectorizer

    print("Vectorising...")
    vec = TfidfVectorizer(ngram_range=(1, 2), min_df=40, max_features=30000,
                          stop_words="english", sublinear_tf=True, dtype=np.float32)
    M = vec.fit_transform(df["text"]).astype(np.float32)
    M = sp.csr_matrix(M)
    print(f"  {M.shape[0]:,} x {M.shape[1]:,}  nnz={M.nnz:,}  ({M.data.nbytes/1e6:.0f} MB)")

    before = M.nnz
    M = prune_rows(M, TOP_TERMS_PER_DOC)
    print(f"  pruned to top {TOP_TERMS_PER_DOC} terms/doc: "
          f"nnz {before:,} -> {M.nnz:,} ({M.nnz/before:.0%})")

    # --- save components to fast local disk -------------------------------
    print("Writing to staging...")
    vocab = {t: int(i) for t, i in vec.vocabulary_.items()}
    with open(os.path.join(STAGE, "vocabulary.json"), "w") as f:
        json.dump({"vocabulary": vocab,
                   "idf": [float(x) for x in vec.idf_],
                   "sublinear_tf": True}, f)
    sp.save_npz(os.path.join(STAGE, "matrix.npz"), M, compressed=True)

    # 2026-09-09: the excerpt text used to live inline in meta.parquet as a
    # plain `object` column -- 88 MB of this frame's 120 MB in memory
    # (df.memory_usage(deep=True)), even though a request only ever
    # displays ~5 of these 103,586 excerpts. It now goes into snippets.db
    # (SQLite, row position -> text), read from disk on demand by
    # RecourseEngine._snippets_for() for just the handful of rows a given
    # request actually returns -- see that method's own comment. The five
    # low-cardinality text columns below stay in meta.parquet but as
    # `category` dtype (2 to 1,383 unique values each, nowhere near
    # 103,586 rows) instead of `object`, since pandas then stores each
    # value once against small per-row integer codes rather than
    # repeating the string on every row.
    df["snippet"] = df["text"].str.slice(0, 700)
    db_path = os.path.join(STAGE, "snippets.db")
    if os.path.exists(db_path):
        os.remove(db_path)
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE snippets (row_id INTEGER PRIMARY KEY, text TEXT NOT NULL)")
    conn.executemany("INSERT INTO snippets (row_id, text) VALUES (?, ?)",
                      enumerate(df["snippet"].astype(str)))
    conn.commit()
    conn.execute("VACUUM")
    conn.close()

    category_cols = ["state", "treatment_cat", "diagnosis_cat", "denial_reason", "coverage_type"]
    meta = df[category_cols + ["year", "overturned"]].copy()
    for c in category_cols:
        meta[c] = meta[c].astype("category")
    meta.to_parquet(os.path.join(STAGE, "meta.parquet"), index=False,
                    compression="zstd")

    del df
    gc.collect()

    # --- verify the staged files actually load ----------------------------
    print("Verifying staged files...")
    M2 = sp.load_npz(os.path.join(STAGE, "matrix.npz"))
    meta2 = pd.read_parquet(os.path.join(STAGE, "meta.parquet"))
    with open(os.path.join(STAGE, "vocabulary.json")) as f:
        v2 = json.load(f)
    assert M2.shape[0] == len(meta2) == M.shape[0], "row count mismatch"
    assert len(v2["idf"]) == M2.shape[1], "vocab size mismatch"
    conn2 = sqlite3.connect(db_path)
    snippet_count = conn2.execute("SELECT COUNT(*) FROM snippets").fetchone()[0]
    conn2.close()
    assert snippet_count == M.shape[0], "snippets.db row count mismatch"
    print(f"  OK  matrix {M2.shape}  meta {meta2.shape}  "
          f"snippets {snippet_count:,}  vocab {len(v2['vocabulary']):,}")

    # quick retrieval quality check using plain dot products
    yv = meta2["overturned"].values
    rng = np.random.default_rng(0)
    idx = rng.choice(M2.shape[0], 250, replace=False)
    agree = []
    for s in range(0, len(idx), 25):
        chunk = idx[s:s + 25]
        sims = (M2[chunk] @ M2.T).toarray()
        for j, row in enumerate(sims):
            row[chunk[j]] = -1                       # exclude self
            top = np.argpartition(-row, 10)[:10]
            agree.append(round(yv[top].mean()) == yv[chunk[j]])
        del sims
        gc.collect()
    print(f"  neighbour-vote agreement: {np.mean(agree):.1%}")

    # --- copy into the synced folder, then verify again -------------------
    print("Copying to workspace...")
    os.makedirs(DEST, exist_ok=True)
    for name in ("vocabulary.json", "matrix.npz", "meta.parquet", "snippets.db"):
        src, dst = os.path.join(STAGE, name), os.path.join(DEST, name)
        shutil.copyfile(src, dst)
        a, b = os.path.getsize(src), os.path.getsize(dst)
        status = "OK" if a == b else "SIZE MISMATCH"
        print(f"  {name:<18} {b/1e6:>7.1f} MB  {status}")
        if a != b:
            raise SystemExit(f"ABORT: {name} did not copy cleanly")

    sp.load_npz(os.path.join(DEST, "matrix.npz"))
    pd.read_parquet(os.path.join(DEST, "meta.parquet"))
    total = sum(os.path.getsize(os.path.join(DEST, n))
                for n in ("vocabulary.json", "matrix.npz", "meta.parquet", "snippets.db"))
    print(f"\nDone. Total index size: {total/1e6:.1f} MB (was 143 MB as one pickle)")


if __name__ == "__main__":
    main()
