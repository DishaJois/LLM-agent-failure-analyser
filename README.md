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

After reading every v1 failure trace, v2 also got fixes aimed at what actually failed:

| Observed in v1 | Fix in v2 |
| --- | --- |
| Tool call written as JSON text instead of a real call (t019, t047, t049) | Detect it, run it (or explain that the JSON is malformed), remind the model to call tools properly |
| Percent not converted: `17.5 * 2840` for 17.5% (t001, t004) | Validator compares the expression with the percentages in the question |
| `^` used for powers (t015) | Validator error: use `**` |
| Facts guessed or estimated instead of searched (t048 averaged 1904 and 1950; t050 said 2016) | Prompt rule: always search specific facts, never estimate them |

## Results

Single run per version, local `llama3.2:3b` (Q4_K_M) on CPU, temperature 0, seed 42,
same 60 tasks and same search cache. From `python summarize.py v1 v2`:

| Metric | v1 | v2 |
| --- | --- | --- |
| Success rate | **76.7%** (46/60) | **73.3%** (44/60) |
| bad_args failures | 3 | 2 |
| wrong_tool failures | 3 | 8 |
| reasoning_error failures | 8 | 6 |
| no_tool failures | 0 | 0 |
| step_limit failures | 0 | 0 |
| Tool calls that raised an error | 14 / 57 | 9 / 60 |
| Avg tokens per task | 568 | 1580 |
| Avg latency (s) | 25.8 | 31.8 |

Success by category (v1 → v2): factual_search 15 → 15, no_tool_needed 10 → 9,
math 11 → 11, python 6 → 5, multi_step 4 → 4.

Failure labels come from a 3B judge that has **not been validated yet** (see below); the
success rate does not depend on the judge.

### Findings

1. **v2 did not improve the success rate.** It fixed 7 tasks (t001, t004, t015, t018,
   t020, t045, t048) and broke 9 (t007, t011, t014, t016, t021, t024, t041, t042, t052).
   With 7 vs 9 discordant tasks the difference is not significant (exact McNemar p = 0.80).
2. **The targeted fixes worked on their targets.** Both percent errors, the `^` error and
   the averaged-year guess were fixed, and tool errors fell from 14 to 9.
3. **The longer prompt likely caused the regressions.** v2 sends about 3x the tokens, and
   most new failures are the 3B model losing the tool-call format rather than reasoning
   badly: JSON tool calls written after prose (t014, t041, t042, t049), Python-style
   `run_python(code=...)` text (t019, t052), announcing a tool call and then stopping
   (t047, t050), an invented argument (`round` on the calculator, t011), and chat-template
   text leaking into the answer (t007). The text-call recovery only catches replies that
   *start* with `{`, so most of these slipped past it.
4. **One rule backfired.** t021 summed the digits of the right answer, which matches the v2
   prompt's mention of "digit sums" (likely, not proven).
5. **The checker needed one fix.** v1 originally counted "Spiders have eight legs" as a
   failure; number words up to twenty are now accepted (applies to both versions).

Next step (not done yet): test the fixes separately, as the guide advises (change one
thing at a time). The validator and text-call recovery only act on errors and look safe,
so the prompt is the likely cause of the regressions.

Repeat runs (`--repeat 3`) are not done yet. At temperature 0 with a fixed seed, repeats
mostly measure stability rather than sampling spread.

```bash
python runner.py v1 --repeat 3
python runner.py v2 --repeat 3
for v in v1_r1 v1_r2 v1_r3 v2_r1 v2_r2 v2_r3; do python classify.py $v; done
python summarize.py v1 v2
```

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
