"""Label every run: rules first (free, exact), LLM judge for the rest.

Usage: python classify.py v1 [--rejudge]   (reads results/runs_v1.jsonl)
       python classify.py v1_r2     (any runs_<name>.jsonl works)
Writes results/labeled_<name>.jsonl.
"""
import json
import os
import re
import sys
from typing import Any

import ollama

from checker import is_correct
from config import JUDGE_MAX_TOKENS, JUDGE_MODEL, NUM_CTX, RESULTS_DIR, SEED, TASKS_FILE
from agent import text_tool_call
from llm import get_client

JUDGE_LABELS = ["wrong_tool", "bad_args", "ignored_output", "reasoning_error", "other"]
ALL_LABELS = ["success", "step_limit", "no_tool"] + JUDGE_LABELS

JUDGE_PROMPT = """You are auditing an AI agent run that gave a WRONG final answer.
The agent had three tools: calculator (arithmetic), run_python (code), web_search (web snippets).
Pick exactly one label for the root cause:
- wrong_tool: used a tool that does not fit the task (e.g. web_search for arithmetic, calculator for counting primes)
- bad_args: right tool, but malformed or wrong arguments (e.g. wrong numbers in the expression, a bad query, code with a bug)
- ignored_output: a tool returned the needed info but the agent misread, ignored or contradicted it in its answer
- reasoning_error: tool use was fine, but the logic, setup or final step was wrong (e.g. wrong formula, wrong rounding, answered a different question)
- other: none of the above (e.g. refused, empty answer, the expected answer itself looks wrong)
Reply with JSON only, no markdown: {"label": "<one label>", "evidence": "<one sentence citing the trace>"}"""

JUDGE_SCHEMA = {
    "type": "object",
    "properties": {"label": {"type": "string", "enum": JUDGE_LABELS},
                   "evidence": {"type": "string"}},
    "required": ["label", "evidence"],
}


def parse_judge(text: str) -> tuple[str, str]:
    m = re.search(r"\{.*\}", text or "", re.DOTALL)
    if not m:
        return "other", "judge parse error"
    try:
        d = json.loads(m.group(0))
    except json.JSONDecodeError:
        return "other", "judge parse error"
    label = str(d.get("label", "")).strip()
    if label not in JUDGE_LABELS:
        return "other", f"judge returned unknown label {label!r}"
    return label, str(d.get("evidence", "")).strip()


def judge(task: dict[str, Any], run: dict[str, Any],
          client: ollama.Client | None = None) -> tuple[str, str]:
    msg = "\n".join([
        "Task: " + task["question"],
        "Expected answer: " + str(task["expected"]),
        "Tool the task designer expected: " + str(task.get("expected_tool")),
        "Agent final answer: " + run["final_answer"],
        "Trace: " + json.dumps(run["steps"], ensure_ascii=False, default=str)[:8000],
    ])
    try:
        r = (client or get_client()).chat(
            model=JUDGE_MODEL,
            messages=[{"role": "system", "content": JUDGE_PROMPT},
                      {"role": "user", "content": msg}],
            format=JUDGE_SCHEMA,  # constrained decoding: output must match the schema
            options={"num_predict": JUDGE_MAX_TOKENS, "num_ctx": NUM_CTX,
                     "temperature": 0, "seed": SEED},
        )
    except (ollama.ResponseError, ConnectionError) as e:
        return "other", f"judge error: {type(e).__name__}: {str(e)[:100]}"
    text = (r.message.content or "").strip()
    if not text:
        return "other", f"judge returned no text ({r.done_reason})"
    return parse_judge(text)


def label_run(task: dict[str, Any], run: dict[str, Any],
              client: ollama.Client | None = None,
              cached: tuple[str, str] | None = None) -> tuple[str, str]:
    tool_steps = [s for s in run["steps"] if s.get("type") == "tool"]
    if run["status"] == "api_error":
        return "other", "API error: " + run["steps"][0].get("text", "")[:200]
    if run["status"] == "step_limit":
        return "step_limit", f"hit the step limit after {len(tool_steps)} tool calls"
    if is_correct(task, run["final_answer"]):
        return "success", ""
    if text_tool_call(run["final_answer"]):
        # The model tried to use a tool but wrote the call as text: a malformed call.
        return "bad_args", "tool call written as JSON text instead of a real tool call"
    if task.get("expected_tool") and not tool_steps:
        return "no_tool", "answered without using any tool"
    return cached or judge(task, run, client)


def previous_judge_labels(path: str) -> dict[str, tuple[str, str]]:
    """Judge labels from an earlier pass, keyed by run_id (the judge is not fully
    repeatable, so re-labeling reuses them unless --rejudge is given)."""
    if not os.path.exists(path):
        return {}
    out = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r.get("label") in JUDGE_LABELS and not str(r.get("evidence", "")).startswith(
                    ("judge error", "judge returned", "tool call written")):
                out[r["run_id"]] = (r["label"], r["evidence"])
    return out


def classify(name: str, rejudge: bool = False) -> str:
    with open(TASKS_FILE, encoding="utf-8") as f:
        tasks = {t["id"]: t for t in json.load(f)}
    src = os.path.join(RESULTS_DIR, f"runs_{name}.jsonl")
    dst = os.path.join(RESULTS_DIR, f"labeled_{name}.jsonl")
    cached = {} if rejudge else previous_judge_labels(dst)
    rows = []
    with open(src, encoding="utf-8") as fin:
        for line in fin:
            if not line.strip():
                continue
            run = json.loads(line)
            t = tasks[run["task_id"]]
            label, evidence = label_run(t, run, cached=cached.get(run["run_id"]))
            run.update(label=label, evidence=evidence, category=t["category"],
                       question=t["question"], expected=t["expected"],
                       expected_tool=t.get("expected_tool"))
            rows.append(run)
            print(f"{run['task_id']:<6} {label:<16} {evidence[:90]}")
    with open(dst, "w", encoding="utf-8") as fout:  # written last: dst is also the cache
        for run in rows:
            fout.write(json.dumps(run, ensure_ascii=False) + "\n")
    print("wrote", dst)
    return dst


if __name__ == "__main__":
    classify(sys.argv[1], rejudge="--rejudge" in sys.argv[2:])
