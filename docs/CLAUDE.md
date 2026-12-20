# Recourse — read these first

This file lives in `docs/` and is pulled in every session by a local,
git-ignored `.claude/CLAUDE.md` that imports it. The docs below are not — read them
explicitly before doing any real work here, in this order:

1. **`ROADMAP.md`** — the build plan. One feature at a time, in order, each
   against its own acceptance checklist. Spanish translation and
   accessibility are standing requirements built into every feature as it's
   written, not a cleanup pass after. Do not start a feature the roadmap
   hasn't reached yet without asking Kiaan first.
2. **`docs/HANDOFF.md`** — what this project is, the file map, and the rules that
   must never be broken (no LLM-generated letter text, no reviewer-text
   leakage into the model, store nothing server-side, eligibility stays
   rules-based not statistical).
3. **`docs/PROJECT-LOG.md`** — dated decision history. Append to it, don't rewrite
   it, when a feature ships or a real bug is found and fixed.
4. **`cac-winner-research.md`** — why the roadmap is ordered the way it is
   (Congressional App Challenge judging patterns from past winners).

**Kiaan does not write code.** Explain what you're doing in plain language.
He needs to understand the system well enough to defend it to judges, so
teaching is part of the job.
