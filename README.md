# Agent Failure Analyzer

Most agent demos show success. This project measures **failure**: a tool-using LLM agent
(calculator, web search, Python executor) is run on 60 tasks with known answers, every
step is logged, each failure is labeled automatically (rules + an LLM judge), and a
Streamlit dashboard shows where and why the agent fails. The top failure types are then
fixed in a v2 agent and the improvement is measured on the same frozen task set.

## Architecture

```
tasks.json (60 tasks, answers computed by scripts/build_tasks.py)
   |
runner.py  -->  agent.py (Ollama model + 3 tools, VERSIONS v1 / v2)  -->  results/runs_<v>.jsonl
                                                                        |
                                                  classify.py (rules first, then LLM judge)
                                                                        |
                                                                results/labeled_<v>.jsonl
                                                                        |
                                     dashboard.py (Streamlit)   summarize.py (results table)
                                                                        |
                                               judge_check.py (human vs judge agreement)
```

| File | Role |
| --- | --- |
| `config.py` | Models, effort, step/token limits (the only place model names live) |
| `tools.py` | `calculator` (AST evaluator, no `eval`), `web_search` (ddgs, cached), `run_python` (subprocess, 10 s timeout, temp dir); v1 and v2 tool schemas |
| `llm.py` | Small Ollama helpers: client, tool-schema conversion, token counts, retryable errors |
| `agent.py` | Manual Ollama tool-calling loop (every step logged), tool errors returned to the model as `ERROR: ...` tool messages; `VERSIONS` dict |
| `checker.py` | Numeric (tolerance 0.01 or relative 1e-9; exact for big integers) and contains matching |
| `runner.py` | Runs all tasks, retry with backoff, `--limit`, `--ids`, `--repeat` |
| `classify.py` | Rules (`step_limit`, `success`, `no_tool`) then judge for the rest |
| `judge_check.py` | Exports a blind labeling sheet, computes agreement and Cohen's kappa |
| `summarize.py` | Prints the v1 vs v2 table from the labeled files |
| `dashboard.py` | Metrics, failure chart, success by category, trace viewer, compare mode |

## Quick start

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
ollama pull llama3.2:3b           # once; Ollama must be running (ollama serve)
pytest                            # offline: no model calls

python runner.py v1 --limit 5     # quick smoke test
python runner.py v1               # full run (60 tasks)
python classify.py v1
streamlit run dashboard.py
```

Everything runs locally on [Ollama](https://ollama.com): free, no API key, nothing leaves
your machine (except the agent's own web searches). Defaults: agent and judge are both
`llama3.2:3b`. A small agent is deliberate: it fails more, which gives more to analyze.
The judge should ideally be stronger than the agent; if your machine can run it, set
`JUDGE_MODEL=qwen2.5:7b` (after `ollama pull qwen2.5:7b`) in `.env`. Either way, the
judge-validation step below tells you how far to trust it. Runs use temperature 0 and a
fixed seed so repeats are close to deterministic; repeats still matter if you change that.
On a laptop CPU expect tens of seconds per task, so a full 60-task run takes a while.

## Failure taxonomy

| Label | Meaning | Detected by |
| --- | --- | --- |
| success | Final answer matches expected | Checker |
| step_limit | Agent hit the max step count (loop or dithering) | Rule |
| no_tool | Answered without a tool when the task needed one (guessing) | Rule |
| wrong_tool | Used a tool that does not fit the task | LLM judge |
| bad_args | Right tool, malformed or wrong arguments | LLM judge |
| ignored_output | Tool returned the needed info, agent misread or ignored it | LLM judge |
| reasoning_error | Tools were fine, logic or final step was wrong | LLM judge |
| other | Anything else (incl. API errors, judge parse errors) | LLM judge / rule |

Rules run first because they are free and exact; the judge only sees what they can't classify.

## Task set

60 tasks: math (15), python (10), factual_search (15), multi_step (10), no_tool_needed (10).
Every math, python and derived answer is computed in `scripts/build_tasks.py`. Facts are
stable (no prices, officeholders or versions). Includes adversarial items: an
increase-then-decrease percentage that tempts "240", 18-19 digit products, letter counting.
`tasks.json` is frozen between v1 and v2.

## v2 changes (`VERSIONS['v2']` in agent.py)

| Failure | Fix |
| --- | --- |
| no_tool | System rule: never do arithmetic in your head; calculator for arithmetic, run_python for counting/loops |
| bad_args | Tool descriptions with example calls and format rules; argument validation returning helpful errors (`%` for percent, commas, missing `print`) |
| wrong_tool | Descriptions say when to use and when *not* to use each tool |
| ignored_output | Quote the tool output the answer is based on |
| step_limit | Agent is told its step budget and to give a best answer instead of retrying |
| reasoning_error | Final check of the answer against the question; `FINAL ANSWER:` line |

These were written from the guide's typical fixes **before** seeing v1 results. After the
v1 run, re-check them against the actual top failure labels and adjust.

## Results

> Not run yet. Fill this from `python summarize.py v1 v2` — do not invent numbers.

```bash
python runner.py v1 --repeat 3
python runner.py v2 --repeat 3
for v in v1_r1 v1_r2 v1_r3 v2_r1 v2_r2 v2_r3; do python classify.py $v; done
python summarize.py v1 v2
```

| Metric | v1 | v2 |
| --- | --- | --- |
| Success rate | – | – |
| no_tool failures | – | – |
| bad_args failures | – | – |
| step_limit failures | – | – |
| Avg tokens per task | – | – |
| Avg latency (s) | – | – |

## Judge validation

```bash
python judge_check.py export v1 --n 25   # fill human_label in results/judge_check.csv, blind
python judge_check.py score
```

Agreement: – · Cohen's kappa: – (if agreement is below ~70%, add one example per label to
`JUDGE_PROMPT` and re-run).

## Limitations

- Small task set (60); category-level rates have wide error bars.
- One search source (DuckDuckGo via `ddgs`); cached results freeze whatever it returned first.
- LLM-judge bias; validated against one human labeler only.
- `run_python` is **not a sandbox** — it runs code on your machine in a temp folder with a
  timeout. Never run untrusted prompts through it; use Docker for anything public.
- The numeric checker accepts any matching number in the answer region (lenient); use
  `is_correct(..., last_only=True)` if you see false positives.

## Future work

- Compare agent models and effort levels on the same tasks; ablate each tool.
- Cluster failure traces by embedding to discover categories not in the taxonomy.
- Have the judge propose a prompt fix per failure cluster.
- Deploy the dashboard on Streamlit Community Cloud.
