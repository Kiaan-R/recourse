"""
RECOURSE - Measure the actual retrieval-quality gain from sentence embeddings.

Kiaan's ask, verbatim: "Build the sentence-embedding version of retrieval
locally, measure it against the current TF-IDF on the same neighbour-agreement
test, and report the actual quality gain plus real memory and hosting cost.
Then I'll decide with numbers."

Reuses the exact methodology from week2_retrieval.py's "does retrieval carry
outcome signal?" check (see that file, ~line 213): take a sample of cases,
find each one's k nearest neighbours by similarity (excluding itself), take
the neighbours' mean outcome as a vote, round it, and check how often that
vote matches the case's own true outcome. Chance = always guessing the
majority class.

Runs against the actual production index (index/matrix.npz,
index/embeddings.npz -- the same files recourse_engine.py loads at startup),
not a separate rebuild, so the numbers describe what's actually shipped.

TF-IDF side: each sample case's own snippet is re-vectorised through
eng._vectorise() -- the exact same unpruned, full-vocabulary path a real
user's free-text query goes through in production (self.M's rows are
pruned to the top 80 terms/doc for storage; queries never are -- see
build_index.py). Re-using M's own stored row instead would test a
different, easier setup than what actually ships.

Embedding side: each sample case's stored embedding (index/embeddings.npz)
IS the embedding of that same snippet text -- build_embeddings.py embedded
meta.parquet's own snippet field. Re-running the tokenizer/ONNX model on
that identical text would produce the same vector, so the stored one is
reused directly rather than paying for 300 redundant inference calls.
"""
from __future__ import annotations

import numpy as np

from recourse_engine import RecourseEngine

SAMPLE_SIZE = 2000
K = 10
RANDOM_STATE = 0


def per_case_correctness(sims, y, sample_idx, k=K):
    """sims: (SAMPLE_SIZE, n) similarity matrix, row i = case sample_idx[i]
    against every case in the corpus. Self is excluded by index, not by
    rank, since the TF-IDF side is asymmetric (pruned corpus vs. unpruned
    query) and self isn't guaranteed to be the top match. Returns a
    per-sample boolean array so callers can compare methods case-by-case,
    not just on the aggregate rate."""
    correct = np.zeros(len(sample_idx), dtype=bool)
    for row, global_i in enumerate(sample_idx):
        s = sims[row].copy()
        s[global_i] = -1
        top = np.argpartition(-s, k)[:k]
        vote = round(y[top].mean())
        correct[row] = (vote == y[global_i])
    return correct


def main():
    print("Loading the production index (matrix.npz + embeddings.npz)...")
    eng = RecourseEngine(load_index=True)
    if not eng.index:
        raise SystemExit("No index/ found -- run build_index.py first.")
    if eng._embeddings is None:
        raise SystemExit(
            "Embeddings not loaded. pip install -r requirements-embeddings.txt "
            "and run build_embeddings.py first, then re-run this script.")

    y = eng.meta["overturned"].values.astype(np.float64)
    n = len(y)
    chance = max(y.mean(), 1 - y.mean())
    print(f"  {n:,} cases loaded, base rate {y.mean():.1%} (chance = {chance:.1%})")

    rng = np.random.RandomState(RANDOM_STATE)
    sample_idx = rng.choice(n, size=SAMPLE_SIZE, replace=False)
    snippets = eng.meta["snippet"].values

    print(f"Vectorising {SAMPLE_SIZE} sample queries through the real production "
          f"path (eng._vectorise, unpruned, same as a live free-text query)...")
    tfidf_sims = np.zeros((SAMPLE_SIZE, n), dtype=np.float32)
    for row, i in enumerate(sample_idx):
        q = eng._vectorise(str(snippets[i]))
        tfidf_sims[row] = np.asarray((eng.M @ q.T).todense()).ravel()

    print("Computing embedding similarities (reusing each sample's own stored "
          "embedding -- identical to re-embedding the same text)...")
    emb_sample = eng._embeddings[sample_idx].astype(np.float32)
    all_emb = eng._embeddings.astype(np.float32)
    emb_sims = emb_sample @ all_emb.T

    w = eng.EMBEDDING_WEIGHT
    blended_sims = (1 - w) * tfidf_sims + w * emb_sims

    print("Scoring neighbour-vote agreement for each method...")
    tfidf_correct = per_case_correctness(tfidf_sims, y, sample_idx)
    emb_correct = per_case_correctness(emb_sims, y, sample_idx)
    blended_correct = per_case_correctness(blended_sims, y, sample_idx)

    tfidf_agree = tfidf_correct.mean()
    emb_agree = emb_correct.mean()
    blended_agree = blended_correct.mean()

    print()
    print(f"  sample n={SAMPLE_SIZE}, k={K}, corpus n={n:,}, embedding weight={w}")
    print()
    print(f"  {'chance (majority class)':<42}{chance:>8.1%}")
    print(f"  {'TF-IDF only (production baseline)':<42}{tfidf_agree:>8.1%}")
    print(f"  {'embeddings only':<42}{emb_agree:>8.1%}")
    print(f"  {'blended, production weight=' + str(w):<42}{blended_agree:>8.1%}")
    print()
    print(f"  gain from adding embeddings (blended - TF-IDF): {blended_agree - tfidf_agree:+.1%}")

    # A 0.3-point gain on n=300 could easily be noise rather than a real
    # effect -- a paired McNemar-style breakdown (did adding embeddings
    # flip THIS case, not just move the aggregate rate) says whether the
    # blend is actually doing anything, not just shuffling which cases
    # land on the right side of a coin flip.
    flip_to_right = int(((~tfidf_correct) & blended_correct).sum())
    flip_to_wrong = int((tfidf_correct & (~blended_correct)).sum())
    unchanged = SAMPLE_SIZE - flip_to_right - flip_to_wrong
    print()
    print("  Paired comparison, TF-IDF-only vs. blended, case by case:")
    print(f"    embeddings flipped a case from wrong to right: {flip_to_right}")
    print(f"    embeddings flipped a case from right to wrong: {flip_to_wrong}")
    print(f"    unchanged either way:                          {unchanged}")
    if flip_to_right + flip_to_wrong > 0:
        # Exact two-sided binomial test against p=0.5 (standard McNemar setup).
        from math import comb
        m = flip_to_right + flip_to_wrong
        k_small = min(flip_to_right, flip_to_wrong)
        p_value = sum(comb(m, i) for i in range(k_small + 1)) * 2 / (2 ** m)
        p_value = min(p_value, 1.0)
        print(f"    McNemar exact test p-value: {p_value:.3f} "
              f"({'not' if p_value > 0.05 else ''} significant at 0.05)")


if __name__ == "__main__":
    main()
