"""Run the agent on every task and log one JSON line per run.

Usage: python runner.py v1 [--limit N] [--repeat K] [--ids t001,t002]
Writes results/runs_<version>.jsonl (with --repeat K > 1: runs_<version>_r<k>.jsonl).
"""
import argparse
import json
import os
import random
import time
from typing import Any, Callable

import ollama

from agent import VERSIONS, run_agent
from config import RESULTS_DIR, TASKS_FILE
from llm import is_retryable


def load_tasks(path: str = TASKS_FILE) -> list[dict[str, Any]]:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def with_backoff(fn: Callable[[], dict[str, Any]], retries: int = 5,
                 base_s: float = 2.0) -> dict[str, Any]:
    """Retry transient server errors; other errors raise at once."""
    for attempt in range(retries + 1):
        try:
            return fn()
        except (ollama.ResponseError, ConnectionError, TimeoutError) as e:
            if attempt == retries or not is_retryable(e):
                raise
            wait = base_s * 2 ** attempt + random.uniform(0, 1)
            print(f"  {type(e).__name__}, retrying in {wait:.1f}s")
            time.sleep(wait)
    raise RuntimeError("unreachable")


def error_record(task: dict[str, Any], version: str, e: Exception) -> dict[str, Any]:
    """A run that crashed (e.g. a 400) is logged, not dropped."""
    return {"run_id": f"error-{task['id']}-{int(time.time())}", "task_id": task["id"],
            "version": version, "status": "api_error", "final_answer": "",
            "steps": [{"step": 0, "type": "error", "text": f"{type(e).__name__}: {e}"}],
            "tokens": 0, "latency_s": 0.0}


def run_all(version: str, tasks: list[dict[str, Any]], out_path: str) -> None:
    os.makedirs(RESULTS_DIR, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        for n, t in enumerate(tasks, 1):
            try:
                run = with_backoff(lambda: run_agent(t, version))
            except ConnectionError as e:  # server down: every task would fail the same way
                raise SystemExit(f"Cannot reach Ollama ({e}). Is it running? Try: ollama serve")
            except ollama.ResponseError as e:
                if e.status_code == 404:
                    raise SystemExit(f"Model not found: {e.error}. Try: ollama pull <model>")
                run = error_record(t, version, e)
            f.write(json.dumps(run, ensure_ascii=False, default=str) + "\n")
            f.flush()
            print(f"[{n}/{len(tasks)}] {t['id']} {run['status']:<10} "
                  f"steps={len(run['steps'])} tokens={run['tokens']} {run['latency_s']}s")
    print("wrote", out_path)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("version", choices=sorted(VERSIONS))
    p.add_argument("--limit", type=int, default=0, help="only the first N tasks")
    p.add_argument("--ids", default="", help="comma-separated task ids")
    p.add_argument("--repeat", type=int, default=1, help="repeat runs (for mean/range)")
    a = p.parse_args()

    tasks = load_tasks()
    if a.ids:
        wanted = set(a.ids.split(","))
        tasks = [t for t in tasks if t["id"] in wanted]
    if a.limit:
        tasks = tasks[: a.limit]
    for k in range(1, a.repeat + 1):
        suffix = f"_r{k}" if a.repeat > 1 else ""
        run_all(a.version, tasks, os.path.join(RESULTS_DIR, f"runs_{a.version}{suffix}.jsonl"))


if __name__ == "__main__":
    main()
