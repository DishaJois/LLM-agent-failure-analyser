# Project: agent-failure-analyzer
Goal: a tool-using agent (local Ollama model) plus a pipeline that logs runs,
classifies failures, and shows them in a Streamlit dashboard.

## Rules
- Python 3.11+, type hints, small functions.
- Models and limits live in config.py only. Never hardcode model names elsewhere.
- Runs locally on Ollama; optional overrides come from .env via python-dotenv. Never commit .env.
- Every run is logged as one JSON line in results/runs_<version>.jsonl.
- Web search results are cached to results/cache_search.json so runs are reproducible.
- Write pytest tests for tools. Run tests after every change.
- Commit after each working stage with a clear message.
- tasks.json is frozen: do not edit it between v1 and v2.

## Commands
- Run agent on all tasks: python runner.py v1   (add --limit 10 while developing, --repeat 3 for final runs)
- Classify: python classify.py v1
- Judge validation sheet: python judge_check.py export v1 / python judge_check.py score
- Dashboard: streamlit run dashboard.py
- Tests: pytest
- Rebuild tasks.json (answers computed by script): python scripts/build_tasks.py
