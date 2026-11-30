# Demo guide

A 5-minute live demo of the Agent Failure Analyzer, plus a 2-minute version for a recorded
video. Everything runs locally; no internet is needed except for live web-search questions.

## Before the audience arrives (5 minutes)

1. Make sure Ollama is running (the llama icon in the system tray, or run `ollama serve`).
2. Open a terminal in the project folder and start the dashboard:

   ```bash
   .venv\Scripts\activate
   streamlit run dashboard.py
   ```

3. In the browser tab that opens (http://localhost:8501), choose **Live demo** in the sidebar
   and click **Warm up the model**. The first load takes up to a minute; after that, runs are fast.
4. Do one practice run of task **t004** with **v1** and **v3**, so the model stays loaded.
5. Close other heavy programs. The model needs about 3 GB of free memory.

## The live demo (about 5 minutes)

### 1. The problem (30 s)
"Agent demos usually show success. I built a system that measures **why** an LLM agent fails.
A small model runs on this laptop, calls tools (calculator, Python, web search), and every
failure is logged and labeled automatically."

### 2. Live run: watch it fail, then watch the fix (90 s)
- **Live demo** mode, task **t004 · What is 37.5% of 1640?** (expected 615), versions **v1** and
  **v3**, judge box ticked. Click **Run**.
- While v1 runs: "This is the baseline agent with a one-line prompt."
  - It calls `calculator("37.5 * 1640")` and gets **61,500**, 100 times too big. It forgot to
    turn the percent into 0.375.
  - The verdict is **Wrong**, and the judge labels the failure.
- While v3 runs: "v3 has the *same* prompt, plus guards that only act when something goes wrong."
  - The **argument validator** rejects `37.5 * 1640` and tells the model to divide by 100.
  - The model converts the percent and answers **615**: **Correct**.
- If there is time, run **t047** (letters in the surname of the first author × 6, expected 42).
  - v1 writes its tool call as JSON *text*, so nothing runs.
  - v3's guard recovers the call and the code runs. v3 takes about a minute here.

### 3. The dashboard: where failures come from (60 s)
- Switch to **Single version**, results file **v1**.
  - Metric cards: 77% success, 14 tool errors.
  - **Failure types** chart: most failures are malformed tool input (`bad_args`), not guessing.
- **Trace viewer**: pick **t048** (digit sum of the first FIFA World Cup year).
  - The agent never searched. It *estimated* the year by averaging 1904 and 1950.

### 4. Compare: what actually helped (45 s)
- Switch to **Compare**: baseline **v1**, candidate **v3**.
  - Success went from 77% to 80%. **Per-task changes** lists six tasks:
    - **t004 and t047** went from a failure to `success`, and none went the other way.
    - The other four (t001, t006, t019, t049) are still wrong; only their failure *label* changed.
      t006 made the identical calculator call in both versions but got a different label, so
      the judge is not consistent. That leads into the next point.
- "v2, with a long rule-heavy prompt, fixed 7 tasks but broke 9. More instructions confused the
  small model. The guards helped because they only act on errors."

### 5. Can we trust the labels? (45 s)
- "Failure labels come from an LLM judge, so I checked the judge."
  - On 27 cases it agreed with reference labels only 44%, or 52% after improving its prompt
    (Cohen's kappa 0.22 and 0.31).
  - Lesson: **validate your judge** before trusting automatic labels.

### 6. Close (15 s)
"Free, local, reproducible, 58 tests. The next step is teaching the agent to retry the tool
after a guard fires, instead of answering from memory."

## If something goes wrong

| Problem | What to do |
| --- | --- |
| A live run is slow or gives a different answer | Say "LLMs are not fully deterministic", then show the recorded run: **Single version** → results **v1** (and **v3**) → Trace viewer → **t004** |
| "Is Ollama running?" error | Start Ollama, then click **Warm up the model** again |
| Web search fails | Use t004 and t047; they do not need the internet |
| The page restarts while a run is going | That happens if you click another control during a run. Wait for runs to finish before clicking |

## 2-minute video version

Record the screen with the Xbox Game Bar (**Win + Alt + R** to start and stop) or OBS.

1. **0:00–0:15**: the problem: agents fail and nobody sees why.
2. **0:15–0:45**: Live demo of **t004**: v1 says 61,500, v3's guard fixes it to 615.
3. **0:45–1:30**: dashboard. Failure types chart, then the t048 trace (the averaged year).
4. **1:30–2:00**: Compare v1 vs v3 (fixed 2, broke 0); judge agreement 44% → 52%; the lesson.

Tip: run t004 once before recording, so the model is warm and the run takes about a minute.

## Questions you may be asked

- **Why a small 3B model?** It is free, private, runs on a laptop, and fails often, which is
  what a failure analyzer needs.
- **Is 80% vs 77% significant?** No (McNemar p = 0.5 with 2 fixes). But on the 52 tasks where
  no guard fired, nothing changed, so the 2 fixes are clearly caused by the guards.
- **Why is the judge so weak?** It is the same 3B model as the agent. The literature recommends
  a judge stronger than the agent; that is the next improvement.
- **Is the Python tool safe?** It runs with a timeout in a temporary folder, but it is not a
  sandbox, so it is only used on the project's own tasks.
