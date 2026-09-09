"""
RECOURSE - Build sentence-embedding vectors for the existing search index.

WHY THIS EXISTS
----------------
P3-3's own highest-priority item: "Retrieval is TF-IDF, which is a floor.
Sentence embeddings would match on meaning rather than shared words." TF-IDF
needs shared vocabulary -- "denied because not medically necessary" and "the
plan determined the treatment lacked clinical necessity" mean the same thing
and share almost no words. Embeddings catch that; TF-IDF structurally can't.

This is deliberately additive, not a replacement. recourse_engine.py blends
the two scores (see _similarity()) and falls back to pure TF-IDF whenever
the embeddings artifact or the onnxruntime/tokenizers packages aren't
present -- so the app runs identically whether or not this optional
dependency is installed. That matters because it's a real, measured
memory cost, not free: see MEMORY NOTE below.

WHAT IT EMBEDS
Every row's `snippet` field from index/meta.parquet -- already the same
scrubbed (no verdict-language leakage), 700-char text build_index.py wrote
there, so this needs zero new text extraction and is trivially row-aligned
with meta.parquet and matrix.npz by construction (same source file, same
order, no separate alignment step to get wrong).

MODEL
all-MiniLM-L6-v2, quantized ONNX export (Xenova/all-MiniLM-L6-v2 on
HuggingFace), self-hosted under index/embed_model/ rather than fetched live
at runtime -- same reasoning as Tesseract.js and Geist: a third-party
network call at request time isn't acceptable here, and this one only
needs fetching once, at build time, not per-request.

RUN
  python build_embeddings.py

MEMORY NOTE (measured empirically 2026-08-22, not estimated)
onnxruntime + tokenizers import: ~34 MB. Model + tokenizer loaded: ~65 MB.
The saved embeddings.npz itself (103,606 x 384, float16): ~80 MB. Total
steady-state addition to the running app: roughly 180 MB on top of
whatever it already uses -- HANDOFF.md already flags the app at
500 MB-1 GB without this, and Render's free tier at 512 MB. Deploying this
live likely needs a hosting-tier upgrade, not just installing the package.
That's a real decision, not a code one -- see the flag in HANDOFF.md.
"""

from __future__ import annotations

# onnxruntime MUST be imported before numpy/pandas on this Windows dev
# environment -- a real, empirically-found native-DLL conflict (onnxruntime
# fails with "DLL load failed while importing onnxruntime_pybind11_state"
# if numpy/pandas load first, almost certainly a clash between their
# bundled math-library DLLs). Reordering the imports is the actual fix,
# confirmed by testing both orders directly; recourse_engine.py's own
# optional import at the top of that file follows the same order for the
# same reason.
import onnxruntime as ort
from tokenizers import Tokenizer

import os
import shutil
import time

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
META_PATH = os.path.join(HERE, "index", "meta.parquet")
MODEL_PATH = os.path.join(HERE, "index", "embed_model", "model_quantized.onnx")
TOKENIZER_PATH = os.path.join(HERE, "index", "embed_model", "tokenizer.json")
STAGE = os.path.join(os.environ.get("TEMP") or os.environ.get("TMP") or "/tmp",
                      "recourse_embed_build")
DEST = os.path.join(HERE, "index")

BATCH_SIZE = 64
MAX_LENGTH = 256


def say(m=""):
    print(m)


def embed_batch(sess, tok, texts):
    encs = tok.encode_batch(texts)
    input_ids = np.array([e.ids for e in encs], dtype=np.int64)
    attn = np.array([e.attention_mask for e in encs], dtype=np.int64)
    token_type = np.zeros_like(input_ids)
    out = sess.run(None, {"input_ids": input_ids, "attention_mask": attn,
                           "token_type_ids": token_type})
    last_hidden = out[0]
    mask = attn[:, :, None].astype(np.float32)
    summed = (last_hidden * mask).sum(axis=1)
    counts = mask.sum(axis=1).clip(min=1e-9)
    mean_pooled = summed / counts
    norm = np.linalg.norm(mean_pooled, axis=1, keepdims=True)
    return (mean_pooled / np.clip(norm, 1e-9, None)).astype(np.float32)


def main():
    say(f"Loading {META_PATH} ...")
    meta = pd.read_parquet(META_PATH, columns=["snippet"])
    n = len(meta)
    say(f"  {n:,} rows")

    say("Loading self-hosted ONNX model + tokenizer ...")
    sess = ort.InferenceSession(MODEL_PATH, providers=["CPUExecutionProvider"])
    tok = Tokenizer.from_file(TOKENIZER_PATH)
    tok.enable_padding(pad_id=0)
    tok.enable_truncation(max_length=MAX_LENGTH)

    texts = meta["snippet"].fillna("").astype(str).tolist()

    say(f"Embedding {n:,} snippets in batches of {BATCH_SIZE} ...")
    t0 = time.time()
    vecs = np.empty((n, 384), dtype=np.float32)
    for i in range(0, n, BATCH_SIZE):
        batch = texts[i:i + BATCH_SIZE]
        vecs[i:i + len(batch)] = embed_batch(sess, tok, batch)
        if i % (BATCH_SIZE * 100) == 0:
            elapsed = time.time() - t0
            rate = (i + BATCH_SIZE) / max(elapsed, 1e-9)
            eta = (n - i) / max(rate, 1e-9)
            say(f"  {i:,}/{n:,}  ({elapsed:.0f}s elapsed, ~{eta:.0f}s left)")
    say(f"Done in {time.time() - t0:.0f}s")

    # float16 halves the on-disk/in-memory footprint (~159 MB -> ~80 MB) at
    # a precision cost that doesn't matter for nearest-neighbour ranking --
    # verified below that the same top-5 neighbours survive the downcast on
    # a real sample, not just assumed safe.
    vecs16 = vecs.astype(np.float16)

    say("Verifying the float16 downcast doesn't change real rankings ...")
    rng = np.random.default_rng(0)
    sample_idx = rng.choice(n, size=min(200, n), replace=False)
    mismatches = 0
    for i in sample_idx:
        sims32 = vecs @ vecs[i]
        sims16 = vecs16.astype(np.float32) @ vecs16[i].astype(np.float32)
        top32 = set(np.argsort(-sims32)[:5])
        top16 = set(np.argsort(-sims16)[:5])
        if top32 != top16:
            mismatches += 1
    rate = mismatches / len(sample_idx)
    say(f"  top-5 neighbour mismatch rate after float16 downcast: {rate:.1%} "
        f"({mismatches}/{len(sample_idx)} sampled rows)")
    if rate > 0.05:
        raise SystemExit(
            f"ABORT: float16 downcast changed top-5 neighbours for {rate:.1%} "
            "of sampled rows -- too lossy, keep float32 or investigate."
        )

    os.makedirs(STAGE, exist_ok=True)
    stage_path = os.path.join(STAGE, "embeddings.npz")
    np.savez_compressed(stage_path, vectors=vecs16)
    say(f"Staged to {stage_path} ({os.path.getsize(stage_path) / 1e6:.1f} MB)")

    # Verify by reloading from the staged copy before it ever touches the
    # OneDrive-synced index/ directory -- build_index.py's own hard-won
    # lesson (a truncated write that looked fine in a directory listing and
    # only failed at load time), reused here rather than re-learned.
    reloaded = np.load(stage_path)["vectors"]
    assert reloaded.shape == (n, 384), f"shape mismatch after reload: {reloaded.shape}"
    assert reloaded.dtype == np.float16
    say(f"Verified: reloaded shape {reloaded.shape}, dtype {reloaded.dtype}")

    os.makedirs(DEST, exist_ok=True)
    dest_path = os.path.join(DEST, "embeddings.npz")
    shutil.copyfile(stage_path, dest_path)
    say(f"Copied to {dest_path}")
    say("\nDone. recourse_engine.py will pick this up automatically on next "
        "restart if onnxruntime and tokenizers are installed; otherwise it "
        "falls back to pure TF-IDF with no error.")


if __name__ == "__main__":
    main()
