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
| `dashboard.py` | Metrics, failure chart, success by category, trace viewer, compare mode, and a **Live demo** mode that runs a task now and streams each step (see [DEMO.md](DEMO.md)) |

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

For a presentation, follow [DEMO.md](DEMO.md): a 5-minute live demo script, a 2-minute video
version, a backup plan and likely questions.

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

## v2 and v3 changes (`VERSIONS` in agent.py)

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

**v3** changes one thing relative to v1: it keeps v1's short prompt and tool descriptions,
and adds only the guards (they act only when something has gone wrong):

- the v2 argument validator;
- text tool-call recovery anywhere in the reply, JSON or python-style (v2 only caught
  replies that *start* with `{`, and keeps that behavior so its results stay reproducible);
- one nudge when the reply says it will call a tool but does not.

## Results

Single run per version, local `llama3.2:3b` (Q4_K_M) on CPU, temperature 0, seed 42,
same 60 tasks and same search cache. From `python summarize.py v1 v2 v3`:

| Metric | v1 (baseline) | v2 (long prompt + guards) | v3 (v1 prompt + guards) |
| --- | --- | --- | --- |
| Success rate | 76.7% (46/60) | 73.3% (44/60) | **80.0% (48/60)** |
| bad_args failures | 7 | 10 | 4 |
| wrong_tool failures | 3 | 2 | 5 |
| reasoning_error failures | 4 | 4 | 3 |
| no_tool failures | 0 | 0 | 0 |
| step_limit failures | 0 | 0 | 0 |
| Tool calls that raised an error | 14 / 57 | 9 / 60 | 17 / 60 (incl. guard rejections) |
| Avg tokens per task | 568 | 1580 | 598 |
| Avg latency (s) | 25.8 | 31.8 | 19.5 |

| Category | v1 | v2 | v3 |
| --- | --- | --- | --- |
| factual_search (15) | 15 | 15 | 15 |
| math (15) | 11 | 11 | 12 |
| python (10) | 6 | 5 | 6 |
| multi_step (10) | 4 | 4 | 5 |
| no_tool_needed (10) | 10 | 9 | 10 |

Failure labels come from the 3B judge with prompt **j2**, which agrees with reference
labels on only 51.9% of cases (see Judge validation), so treat the label counts as rough.
The success rates do not depend on the judge. (With the original j1 prompt the counts were
bad_args 3 / 8 / 2, wrong_tool 3 / 3 / 5, reasoning_error 8 / 5 / 5.) Tool calls written as text are labeled
`bad_args` by a rule, for every version.

### Findings

1. **v2 did not help.** It fixed 7 tasks and broke 9 (exact McNemar p = 0.80). Its
   targeted fixes worked (both percent errors, the `^` error, the averaged-year guess),
   but its prompt is about 3x longer, and the 3B model then often lost the tool-call
   format. Its top failure is `bad_args` (10 with judge j2): JSON calls written after prose,
   `run_python(code=...)` as text, and an invented `round` argument.
2. **v3 isolates the guards, and they help without hurting.** v3 keeps v1's prompt and
   tool descriptions and adds only guards that act on errors: argument validation, text
   tool-call recovery anywhere in the reply, and one nudge when the model says it will
   call a tool and does not. Guards fired on 8 tasks. On the other 52, no task changed
   outcome (43 gave the identical answer). v3 fixed 2 tasks (t004 percent conversion,
   t047 recovered text call) and broke none. Two fixes is too few to be significant
   (p = 0.50), but the result points one way: the guards fixed v1 errors without
   causing new ones.
3. **The prompt, not the guards, caused v2's regressions.** v2 and v3 share the guards; the
   difference is the prompt. v3 also costs the same tokens as v1 and runs faster.
4. **The next bottleneck is recovering after an error.** In 6 of the 8 guarded tasks the
   error message was right, but the model then stopped using tools and answered from its
   head. t001 wrote "0.175 x 2840" correctly and then claimed 493.5; t015 fixed `^` in
   prose and guessed 10,944.92; t019 and t049 gave up after a malformed-JSON notice.
5. **Two bugs were found and fixed along the way.** The checker counted "Spiders have eight
   legs" as wrong (number words are now accepted; affects all versions). The v2/v3
   validator rejected `==` as an assignment; it fired once (v3 t021, which still
   succeeded) and is fixed after the runs, so re-running v3 may differ on that task.

Possible v4 (not built): make guard errors include a corrected call to retry (e.g.
`calculator("0.175 * 2840")`), so the model retries the tool instead of computing in
its head.

Repeat runs (`--repeat 3`) are not done yet. At temperature 0 with a fixed seed, repeats
mostly measure stability. 9 of v3's 52 unguarded tasks gave slightly different text from
v1 with the same verdict, so Ollama is not fully deterministic even at temperature 0.

```bash
python runner.py v1 --repeat 3
python runner.py v3 --repeat 3
for v in v1_r1 v1_r2 v1_r3 v3_r1 v3_r2 v3_r3; do python classify.py $v; done
python summarize.py v1 v3
```

## Judge validation

```bash
python judge_check.py export v1 v2 v3    # pools judge-labeled failures from all versions
# read results/judge_check_traces.md, fill human_label in results/judge_check.csv
python judge_check.py score
```

The export takes only failures the **judge** labeled (rule labels are exact), keeps one
copy of identical traces, and hides the judge's labels until scoring. The current sheet
has 27 cases (11 from v1, 8 from v2, 8 from v3). Before any human labels, the judge's own
mix is already skewed: 17 `reasoning_error`, 8 `wrong_tool`, 2 `bad_args`, and never
`ignored_output` or `other`.

### Agreement with reference labels from Claude (an LLM, not a human)

The 27 cases were labeled by Claude (Opus 5.5) from the traces in
`results/judge_check_traces.md`, with a one-line reason per case, in
`results/judge_check_claude.csv`. These are **not human labels**: they measure agreement
between the 3B judge and a much stronger model. Claude was also not fully blind, having
seen some judge labels earlier while building the project. Labeling rule: the first thing
that went wrong. Right approach but a wrongly encoded expression or code = `bad_args`;
wrong approach or formula = `reasoning_error`; a needed search skipped and the fact
guessed = `wrong_tool`; stopped without an answer = `other`.

```bash
python judge_check.py score --annotator claude
```

| Metric | Value |
| --- | --- |
| Cases | 27 |
| Agreement | **44.4%** |
| Cohen's kappa | **0.215** |

| Claude (rows) vs judge (columns) | bad_args | reasoning_error | wrong_tool |
| --- | --- | --- | --- |
| bad_args (10) | 2 | 6 | 2 |
| reasoning_error (9) | 0 | 8 | 1 |
| wrong_tool (5) | 0 | 3 | 2 |
| other (2) | 0 | 0 | 2 |
| ignored_output (1) | 0 | 0 | 1 |

Well below the ~70% bar, so the judge's failure labels should not be trusted yet:

- **The judge files bad tool inputs under reasoning.** 6 of 10 `bad_args` cases
  (unconverted percent, `^`, missing `print`, buggy code) were called `reasoning_error`.
  That hides the failure type the v2/v3 guards were built for.
- **It never uses `ignored_output` or `other`,** and calls "stopped without answering"
  `wrong_tool`.
- **When it says `reasoning_error`, it is usually right** (8 of 9 agree), but it says it
  far too often (17 of 27).

### Judge j2: checklist prompt + one example per label

`JUDGE_PROMPT_J2` in `classify.py` asks the judge to go through ordered yes/no questions and
stop at the first yes, gives one made-up worked example per label (none are tasks from
`tasks.json`), shows the trace as readable lines instead of raw JSON, and makes the judge
write the first mistake before it picks a label. j1 labels are kept in `results/judge_j1/`.

| Judge prompt | Agreement | Cohen's kappa | Label mix on the 27 cases |
| --- | --- | --- | --- |
| j1 (original) | 44.4% | 0.215 | 17 reasoning_error, 8 wrong_tool, 2 bad_args |
| j2 (checklist + examples) | **51.9%** | **0.310** | 10 reasoning_error, 9 bad_args, 8 wrong_tool |
| Reference (Claude) | – | – | 10 bad_args, 9 reasoning_error, 5 wrong_tool, 2 other, 1 ignored_output |

- **The gain is small and not significant.** j2 got 6 cases newly right and 4 previously
  right cases wrong (McNemar p = 0.75). It changed 11 of 27 labels.
- **It now finds `bad_args`** (5 of 10, up from 2) and `wrong_tool` (4 of 5, up from 2),
  but overcorrects: 4 `reasoning_error` cases became `bad_args`. Two of those are the
  wrong-conversion-direction case its own worked example labels `reasoning_error`.
- **It still never says `other` or `ignored_output`.**
- **Caveat:** the j2 checklist encodes the same rules used for the reference labels, so
  this is a favorable test. Fresh human labels are the real check.

Conclusion: prompting alone does not get a 3B judge near 70%. The next lever, as the
guide says, is a judge stronger than the agent (for example `JUDGE_MODEL=qwen2.5:7b`).

Human labels are still to do: fill `human_label` in `results/judge_check.csv` and run
`python judge_check.py score`. Re-score after any judge change with
`python judge_check.py score --annotator claude` (it reads the current labels).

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
