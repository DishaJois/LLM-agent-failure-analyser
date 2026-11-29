"""Print the v1 vs v2 results table from labeled files (real numbers only).

Usage: python summarize.py v1 v2
Uses labeled_<v>.jsonl, or all labeled_<v>_r*.jsonl repeats if present (mean and range).
"""
import glob
import os
import sys

import pandas as pd

from config import RESULTS_DIR

ROWS = ["success_rate", "no_tool", "bad_args", "wrong_tool", "ignored_output",
        "reasoning_error", "step_limit", "other", "avg_tokens", "avg_latency_s"]


def stats(path: str) -> dict[str, float]:
    df = pd.read_json(path, lines=True)
    out = {"success_rate": (df.label == "success").mean() * 100,
           "avg_tokens": df.tokens.mean(), "avg_latency_s": df.latency_s.mean()}
    for lab in ROWS[1:8]:
        out[lab] = float((df.label == lab).sum())
    return out


def files_for(v: str) -> list[str]:
    reps = sorted(glob.glob(os.path.join(RESULTS_DIR, f"labeled_{v}_r*.jsonl")))
    return reps or [os.path.join(RESULTS_DIR, f"labeled_{v}.jsonl")]


def cell(vals: list[float], row: str) -> str:
    s = pd.Series(vals)
    f = (lambda x: f"{x:.1f}%") if row == "success_rate" else (lambda x: f"{x:.1f}")
    return f(s.mean()) if len(s) == 1 else f"{f(s.mean())} ({f(s.min())}-{f(s.max())})"


if __name__ == "__main__":
    versions = sys.argv[1:] or ["v1", "v2"]
    per = {v: [stats(p) for p in files_for(v)] for v in versions}
    print("| Metric | " + " | ".join(f"{v} (n={len(per[v])} runs)" for v in versions) + " |")
    print("|---|" + "---|" * len(versions))
    for r in ROWS:
        print(f"| {r} | " + " | ".join(cell([s[r] for s in per[v]], r) for v in versions) + " |")
