"""Validate the LLM judge against human labels (guide section 9.1).

  python judge_check.py export v1 [--n 25]   -> results/judge_check.csv (fill human_label)
  python judge_check.py score                -> agreement + Cohen's kappa

The CSV shows the trace and answer, but NOT the judge label, so you label blind.
The judge labels live in results/judge_check_key.csv and are joined at scoring time.
"""
import argparse
import json
import os

import pandas as pd
from sklearn.metrics import cohen_kappa_score

from classify import JUDGE_LABELS
from config import RESULTS_DIR

SHEET = os.path.join(RESULTS_DIR, "judge_check.csv")
KEY = os.path.join(RESULTS_DIR, "judge_check_key.csv")


def export(name: str, n: int, seed: int = 0) -> None:
    df = pd.read_json(os.path.join(RESULTS_DIR, f"labeled_{name}.jsonl"), lines=True)
    judged = df[df.label.isin(JUDGE_LABELS)]
    sample = judged.sample(min(n, len(judged)), random_state=seed)
    sheet = pd.DataFrame({
        "run_id": sample.run_id, "question": sample.question, "expected": sample.expected,
        "final_answer": sample.final_answer.str[:500],
        "trace": sample.steps.apply(lambda s: json.dumps(s, ensure_ascii=False)[:3000]),
        "human_label": "",
    })
    sheet.to_csv(SHEET, index=False)
    sample[["run_id", "label"]].rename(columns={"label": "judge_label"}).to_csv(KEY, index=False)
    print(f"wrote {len(sheet)} rows to {SHEET}. Allowed labels: {', '.join(JUDGE_LABELS)}")


def score() -> None:
    df = pd.read_csv(SHEET).merge(pd.read_csv(KEY), on="run_id")
    df = df[df.human_label.notna() & (df.human_label.astype(str).str.strip() != "")]
    if df.empty:
        print("No human labels filled in yet.")
        return
    df["human_label"] = df.human_label.str.strip()
    print(f"n = {len(df)}")
    print("Agreement:", round((df.human_label == df.judge_label).mean(), 3))
    print("Cohen kappa:", round(cohen_kappa_score(df.human_label, df.judge_label), 3))
    print(pd.crosstab(df.human_label, df.judge_label))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("name")
    e.add_argument("--n", type=int, default=25)
    sub.add_parser("score")
    a = p.parse_args()
    export(a.name, a.n) if a.cmd == "export" else score()
