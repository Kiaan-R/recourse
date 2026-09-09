"""
RECOURSE - Precompute "how much evidence is behind this number?"

WHY
---
The subgroup test after retraining showed four of five scenarios landing within
8 points of the truth, and one 20 points off: New York mental health, ages
11-20. That cell has 135 cases. With n=135 the *observed* rate is itself
uncertain by roughly plus or minus 8 points, so part of that gap is noise in
the yardstick, not error in the model.

The wrong response is to keep tuning until the small cell matches. The right
response is to stop pretending every estimate is equally solid.

So we precompute, for each combination the app can be asked about, how many
real cases actually back it. The app then shows something like:

    65%   based on 4,906 closely matching decisions        (strong)
    78%   based on 135 closely matching decisions          (limited evidence)

Same model, honest framing. A judge asking "how do you handle uncertainty" gets
a real answer, and a user with a thin-evidence case isn't misled by a confident
looking number.

OUTPUT
  support_table.json  counts and observed rates at three levels of specificity
"""

from __future__ import annotations

import json
import os
import warnings

warnings.filterwarnings("ignore")

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "unified_harmonised.parquet")
OUT = os.path.join(HERE, "support_table.json")


def key(*parts):
    return "|".join(str(p) for p in parts)


def main():
    df = pd.read_parquet(SRC, columns=["state", "treatment_cat", "age_range",
                                       "coverage_type", "year", "overturned"])
    df = df[df.year >= 2019]
    print(f"{len(df):,} cases from 2019 onward")

    table = {"exact": {}, "cat_state": {}, "cat": {}}

    # most specific: state + category + age
    g = df.groupby(["state", "treatment_cat", "age_range"])["overturned"].agg(["mean", "count"])
    for (s, c, a), r in g.iterrows():
        table["exact"][key(s, c, a)] = [round(float(r["mean"]), 4), int(r["count"])]

    # fallback: state + category
    g = df.groupby(["state", "treatment_cat"])["overturned"].agg(["mean", "count"])
    for (s, c), r in g.iterrows():
        table["cat_state"][key(s, c)] = [round(float(r["mean"]), 4), int(r["count"])]

    # last resort: category only
    g = df.groupby("treatment_cat")["overturned"].agg(["mean", "count"])
    for c, r in g.iterrows():
        table["cat"][key(c)] = [round(float(r["mean"]), 4), int(r["count"])]

    table["overall"] = [round(float(df.overturned.mean()), 4), int(len(df))]
    # Thresholds for the wording the app shows.
    table["bands"] = {"strong": 500, "moderate": 150}

    with open(OUT, "w") as f:
        json.dump(table, f)
    print(f"exact cells: {len(table['exact']):,}")
    print(f"state+category cells: {len(table['cat_state']):,}")
    print(f"category cells: {len(table['cat']):,}")
    print(f"saved {os.path.basename(OUT)} ({os.path.getsize(OUT)/1024:.0f} KB)")

    thin = sum(1 for v in table["exact"].values() if v[1] < 150)
    print(f"\n{thin:,} of {len(table['exact']):,} exact cells have under 150 cases "
          f"and will be labelled as limited evidence")


if __name__ == "__main__":
    main()
