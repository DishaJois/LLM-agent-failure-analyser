"""Validate the LLM judge against human labels (guide section 9.1).

  python judge_check.py export v1 v2 v3 [--n 30]  -> results/judge_check.csv + judge_check_traces.md
  python judge_check.py score [--annotator claude] -> agreement + Cohen's kappa

Only failures the JUDGE labeled are exported (rule labels are exact and not in question).
Identical traces of the same task from different versions are kept once.
The sheet and the trace file do NOT show the judge label, so you label blind; the judge
labels live in results/judge_check_key.csv and are joined only at scoring time.
"""
import argparse
import glob
import json
import os

import pandas as pd
from sklearn.metrics import cohen_kappa_score

from classify import JUDGE_LABELS
from config import RESULTS_DIR

SHEET = os.path.join(RESULTS_DIR, "judge_check.csv")
KEY = os.path.join(RESULTS_DIR, "judge_check_key.csv")
TRACES = os.path.join(RESULTS_DIR, "judge_check_traces.md")
# reference labels written by Claude (an LLM, not a human): kept apart from the human sheet
CLAUDE = os.path.join(RESULTS_DIR, "judge_check_claude.csv")
# evidence prefixes written by rules or errors, not by the judge
NOT_JUDGE = ("tool call written", "judge error", "judge returned", "API error")

LABEL_HELP = """\
| Label | Use when |
| --- | --- |
| wrong_tool | used a tool that does not fit the task (web_search for arithmetic, calculator for counting) |
| bad_args | right tool, but malformed or wrong arguments (wrong numbers, bad query, buggy code, missing print) |
| ignored_output | a tool returned the needed info but the agent misread, ignored or contradicted it |
| reasoning_error | tool use was fine, but the logic, formula, setup or final step was wrong |
| other | none of the above (refused, empty answer, expected answer looks wrong) |
"""


def judged_failures(names: list[str]) -> pd.DataFrame:
    frames = []
    for name in names:
        df = pd.read_json(os.path.join(RESULTS_DIR, f"labeled_{name}.jsonl"), lines=True)
        frames.append(df.assign(version=name))
    df = pd.concat(frames, ignore_index=True)
    df = df[df.label.isin(JUDGE_LABELS) & ~df.evidence.astype(str).str.startswith(NOT_JUDGE)]
    df = df.assign(trace_key=df.task_id + "|" + df.steps.apply(json.dumps))
    return df.drop_duplicates("trace_key").drop(columns="trace_key")


def render_step(s: dict) -> str:
    if s.get("type") == "tool":
        flag = " **(error)**" if s.get("error") else ""
        args = json.dumps(s.get("args", {}), ensure_ascii=False)
        return (f"- step {s['step']} · tool `{s['tool']}`{flag}\n"
                f"  - args: `{args[:400]}`\n  - output: `{str(s.get('output', ''))[:400]}`")
    text = str(s.get("text", "")).replace("\n", " ")
    return f"- step {s['step']} · {s.get('type')}: {text[:600]}"


def write_traces(sample: pd.DataFrame) -> None:
    parts = ["# Judge check: label each case blind\n",
             "Read each case, decide the label yourself, and type it in the `human_label` "
             "column of `results/judge_check.csv` (same case number). Allowed labels:\n",
             LABEL_HELP]
    for _, r in sample.iterrows():
        parts.append(f"\n## Case {r.case} · {r.task_id} ({r.category})\n")
        parts.append(f"**Question:** {r.question}  \n**Expected:** `{r.expected}` "
                     f"(tool the task designer expected: `{r.expected_tool}`)\n")
        parts.append("\n".join(render_step(s) for s in r.steps))
        parts.append(f"\n\n**Final answer:** {str(r.final_answer)[:800]}\n")
    with open(TRACES, "w", encoding="utf-8") as f:
        f.write("\n".join(parts))


def already_labeled() -> bool:
    if not os.path.exists(SHEET):
        return False
    filled = pd.read_csv(SHEET, encoding="utf-8-sig", dtype={"human_label": "string"}).human_label.fillna("").astype(str).str.strip()
    return bool((filled != "").any())


def export(names: list[str], n: int, seed: int = 0, force: bool = False) -> None:
    if already_labeled() and not force:
        raise SystemExit(f"{SHEET} already has human labels. Use --force to overwrite.")
    pool = judged_failures(names)
    sample = pool.sample(min(n, len(pool)), random_state=seed).reset_index(drop=True)
    sample.insert(0, "case", range(1, len(sample) + 1))
    sample[["case", "run_id", "version", "task_id", "question", "expected"]].assign(
        final_answer=sample.final_answer.astype(str).str[:300], human_label=""
    ).to_csv(SHEET, index=False, encoding="utf-8-sig")  # BOM so Excel shows unicode
    sample[["case", "run_id", "label"]].rename(columns={"label": "judge_label"}).to_csv(
        KEY, index=False)
    write_traces(sample)
    print(f"{len(pool)} judged failures available, exported {len(sample)}.")
    print(f"Read {TRACES}, fill human_label in {SHEET}.")
    print("Allowed labels:", ", ".join(JUDGE_LABELS))


def reference_labels(annotator: str) -> pd.DataFrame:
    """run_id + ref_label from the human sheet, or from Claude's separate label file."""
    if annotator == "human":
        df = pd.read_csv(SHEET, encoding="utf-8-sig", dtype={"human_label": "string"})
        col = "human_label"
    else:
        df = pd.read_csv(CLAUDE, encoding="utf-8-sig", dtype={"claude_label": "string"})
        col = "claude_label"
    # fillna first: pandas 3 keeps empty cells as missing even after astype(str)
    ref = df[col].fillna("").astype(str).str.strip().str.lower()
    return pd.DataFrame({"run_id": df.run_id, "case": df.case, "ref_label": ref})


def current_judge_labels() -> pd.DataFrame:
    """The judge's labels as they are NOW in results/labeled_*.jsonl (after any re-judge).
    judge_check_key.csv keeps the labels from export time (judge j1)."""
    rows = []
    for path in glob.glob(os.path.join(RESULTS_DIR, "labeled_*.jsonl")):
        with open(path, encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                rows.append({"run_id": r["run_id"], "judge_label": r["label"],
                             "judge_version": r.get("judge_version", "j1")})
    return pd.DataFrame(rows).drop_duplicates("run_id")


def score(annotator: str = "human", snapshot: bool = False) -> None:
    judge = (pd.read_csv(KEY)[["run_id", "judge_label"]].assign(judge_version="j1 (key)")
             if snapshot else current_judge_labels())
    df = reference_labels(annotator).merge(judge, on="run_id")
    df = df[df.ref_label != ""]
    bad = sorted(set(df.ref_label) - set(JUDGE_LABELS))
    if bad:
        raise SystemExit(f"Unknown {annotator} labels {bad}. Allowed: {', '.join(JUDGE_LABELS)}")
    if df.empty:
        print(f"No {annotator} labels filled in yet.")
        return
    versions = ", ".join(sorted(df.judge_version.astype(str).unique()))
    print(f"Reference annotator: {annotator}   judge prompt: {versions}   n = {len(df)}")
    print("Agreement:", round((df.ref_label == df.judge_label).mean(), 3))
    print("Cohen kappa:", round(cohen_kappa_score(df.ref_label, df.judge_label), 3))
    print(pd.crosstab(df.ref_label, df.judge_label, rownames=[annotator], colnames=["judge"]))
    off = df[df.ref_label != df.judge_label].sort_values("case")
    print("Disagreements (case: reference vs judge):",
          ", ".join(f"{c}: {r} vs {j}" for c, r, j in zip(off.case, off.ref_label,
                                                          off.judge_label)))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("names", nargs="+", help="labeled_<name>.jsonl files to pool, e.g. v1 v2 v3")
    e.add_argument("--n", type=int, default=30)
    e.add_argument("--force", action="store_true", help="overwrite a sheet with labels")
    s = sub.add_parser("score")
    s.add_argument("--annotator", choices=["human", "claude"], default="human",
                   help="whose labels to compare the judge against")
    s.add_argument("--snapshot", action="store_true",
                   help="use the judge labels saved at export time instead of the current ones")
    a = p.parse_args()
    if a.cmd == "export":
        export(a.names, a.n, force=a.force)
    else:
        score(a.annotator, a.snapshot)
