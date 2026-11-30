"""Streamlit dashboard: streamlit run dashboard.py"""
import glob
import json
import os

import pandas as pd
import streamlit as st

from classify import ALL_LABELS

st.set_page_config(page_title="Agent Failure Analyzer", layout="wide")
st.title("Agent Failure Analyzer")


@st.cache_data
def load(path: str, mtime: float) -> pd.DataFrame:  # mtime busts the cache on rewrite
    df = pd.read_json(path, lines=True)
    df["n_steps"] = df.steps.apply(len)
    df["n_tool_calls"] = df.steps.apply(lambda s: sum(x.get("type") == "tool" for x in s))
    df["n_tool_errors"] = df.steps.apply(lambda s: sum(bool(x.get("error")) for x in s))
    df["ok"] = df.label == "success"
    return df


def name_of(path: str) -> str:
    return os.path.basename(path).removeprefix("labeled_").removesuffix(".jsonl")


def metrics(df: pd.DataFrame) -> None:
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Success rate", f"{df.ok.mean():.0%}", help=f"{df.ok.sum()} / {len(df)} runs")
    c2.metric("Avg tool calls", round(df.n_tool_calls.mean(), 2))
    c3.metric("Avg tokens", int(df.tokens.mean()))
    c4.metric("Avg latency (s)", round(df.latency_s.mean(), 1))
    c5.metric("Tool errors", int(df.n_tool_errors.sum()))


def label_counts(df: pd.DataFrame) -> pd.Series:
    fails = df[~df.ok].label.value_counts()
    return fails.reindex([l for l in ALL_LABELS if l != "success"], fill_value=0)


def render_step(box, s: dict) -> None:
    """Show one logged agent step (used live while running, and again after reruns)."""
    kind = s.get("type")
    if kind == "tool":
        status = "error" if s.get("error") else "ok"
        box.markdown(f"**Step {s['step'] + 1}: `{s['tool']}`** ({status})")
        box.code(json.dumps(s.get("args", {}), ensure_ascii=False), language="json")
        out = str(s.get("output", ""))
        box.code(out[:600] + ("..." if len(out) > 600 else ""), language=None)
        if s.get("from_text"):
            box.caption("Guard: the model wrote this tool call as text; the agent recovered it.")
        elif out.startswith("Invalid arguments"):
            box.caption("Guard: the argument validator rejected this call and told the model why.")
    elif kind == "nudge":
        box.warning(f"Guard: the model said it would use `{s.get('tool')}` but made no call. Nudged once.")
    elif kind == "thought":
        box.caption(f"Model: {s.get('text', '')[:400]}")
    elif kind == "final":
        box.markdown("**Final answer:**")
        box.info(s.get("text") or "(empty)")


def render_verdict(box, res: dict) -> None:
    run = res["run"]
    if res.get("correct") is True:
        box.success(f"Correct (expected {res['expected']})")
    elif res.get("correct") is False:
        box.error(f"Wrong (expected {res['expected']}). Label: {res['label']}")
        if res.get("evidence"):
            box.caption(f"Why: {res['evidence']}")
    box.caption(f"{len([s for s in run['steps'] if s.get('type') == 'tool'])} tool calls · "
                f"{run['tokens']} tokens · {run['latency_s']} s · status {run['status']}")


def live_page() -> None:
    from agent import VERSIONS, run_agent
    from checker import is_correct
    from classify import label_run
    from config import AGENT_MODEL
    from llm import get_client
    from runner import load_tasks

    st.subheader("Live demo")
    st.caption(f"Runs the agent now on the local model ({AGENT_MODEL}). Live runs are not saved to results/.")
    if st.sidebar.button("Warm up the model"):
        with st.spinner("Loading the model into memory (about 30-60 s the first time)..."):
            get_client().chat(model=AGENT_MODEL, messages=[{"role": "user", "content": "hi"}],
                              options={"num_predict": 1})
        st.sidebar.success("Model loaded")

    tasks = {t["id"]: t for t in load_tasks()}
    source = st.radio("Question", ["Task from the dataset", "My own question"], horizontal=True)
    if source == "Task from the dataset":
        tid = st.selectbox("Task", list(tasks), index=list(tasks).index("t004"),
                           format_func=lambda i: f"{i} · {tasks[i]['category']} · {tasks[i]['question']}")
        task = tasks[tid]
        st.markdown(f"**Expected answer:** `{task['expected']}` · expected tool: `{task['expected_tool']}`")
    else:
        q = st.text_input("Question", "What is 12.5% of 840?")
        task = {"id": "live", "question": q, "expected": None, "match": "contains", "expected_tool": None}
        st.caption("No expected answer, so the run is not scored. The Python tool runs code on this "
                   "machine: only ask your own questions.")
    versions = st.multiselect("Agent versions (run one after another)", list(VERSIONS), default=["v1", "v3"])
    use_judge = st.checkbox("Ask the LLM judge to label wrong answers (adds 10-30 s)", value=True)

    if st.button("Run", type="primary", disabled=not versions or not task["question"].strip()):
        st.session_state["live"] = {"question": task["question"], "results": {}}
        cols = st.columns(len(versions))
        for col, v in zip(cols, versions):
            col.markdown(f"### {v}")
            stat = col.status(f"{v} is running...", expanded=False)
            box = col.container(border=True)
            try:
                run = run_agent(task, v, on_step=lambda s, b=box: render_step(b, s))
                stat.update(label=f"{v} finished", state="complete")
            except Exception as e:  # noqa: BLE001 - show any model/server problem in the page
                stat.update(label=f"{v} failed", state="error")
                col.error(f"{type(e).__name__}: {e}. Is Ollama running (`ollama serve`)?")
                continue
            res = {"run": run, "expected": task.get("expected")}
            if task.get("expected") is not None:
                res["correct"] = is_correct(task, run["final_answer"])
                if not res["correct"]:
                    if use_judge:
                        with col.spinner("Judge is labeling the failure..."):
                            res["label"], res["evidence"] = label_run(task, run)
                    else:
                        res["label"], res["evidence"] = "not labeled", ""
            render_verdict(col, res)
            st.session_state["live"]["results"][v] = res
    elif st.session_state.get("live", {}).get("question") == task["question"]:
        res_all = st.session_state["live"]["results"]
        cols = st.columns(max(len(res_all), 1))
        for col, (v, res) in zip(cols, res_all.items()):
            col.markdown(f"### {v}")
            box = col.container(border=True)
            for s in res["run"]["steps"]:
                render_step(box, s)
            render_verdict(col, res)


mode = st.sidebar.radio("Mode", ["Single version", "Compare", "Live demo"])
if mode == "Live demo":
    live_page()
    st.stop()

files = sorted(glob.glob(os.path.join("results", "labeled_*.jsonl")))
if not files:
    st.info("No labeled results yet. Run `python runner.py v1` then `python classify.py v1`.")
    st.stop()

if mode == "Single version":
    choice = st.sidebar.selectbox("Results file", files, format_func=name_of)
    df = load(choice, os.path.getmtime(choice))
    cats = st.sidebar.multiselect("Categories", sorted(df.category.unique()))
    if cats:
        df = df[df.category.isin(cats)]
    metrics(df)

    left, right = st.columns(2)
    left.subheader("Failure types")
    left.bar_chart(label_counts(df), horizontal=True)
    right.subheader("Success rate by category")
    right.bar_chart(df.groupby("category").ok.mean())

    st.subheader("Failures by category x label")
    st.dataframe(pd.crosstab(df[~df.ok].category, df[~df.ok].label), width="stretch")

    st.subheader("Trace viewer")
    only_fail = st.checkbox("Failed runs only", value=True)
    pool = df[~df.ok] if only_fail else df
    if pool.empty:
        st.success("No runs to show.")
    else:
        opts = pool.run_id.tolist()
        fmt = dict(zip(pool.run_id, pool.task_id + " | " + pool.label + " | " + pool.question.str[:70]))
        rid = st.selectbox("Run", opts, format_func=lambda r: fmt[r])
        row = pool[pool.run_id == rid].iloc[0]
        st.markdown(f"**Question:** {row.question}")
        st.markdown(f"**Expected:** `{row.expected}` (tool: `{row.expected_tool}`)")
        st.markdown(f"**Label:** `{row.label}` - {row.evidence or '-'}")
        st.markdown(f"**Agent answer:**\n\n{row.final_answer or '_(empty)_'}")
        for s in row.steps:
            if s.get("type") == "tool":
                icon = "x" if s.get("error") else "ok"
                with st.expander(f"step {s['step']} - {s['tool']} [{icon}]", expanded=True):
                    st.json(s.get("args", {}))
                    st.code(s.get("output", ""), language=None)
            else:
                with st.expander(f"step {s['step']} - {s.get('type')}"):
                    st.write(s.get("text", ""))

else:
    fa = st.sidebar.selectbox("Baseline", files, index=0, format_func=name_of)
    fb = st.sidebar.selectbox("Candidate", files, index=len(files) - 1, format_func=name_of)
    da, db = load(fa, os.path.getmtime(fa)), load(fb, os.path.getmtime(fb))
    na, nb = name_of(fa), name_of(fb)
    if na == nb:  # same file on both sides: keep column names unique
        na, nb = f"A: {na}", f"B: {nb}"
    left, right = st.columns(2)
    with left:
        st.subheader(na)
        metrics(da)
    with right:
        st.subheader(nb)
        metrics(db)

    st.subheader("Failure counts")
    counts = pd.DataFrame({na: label_counts(da), nb: label_counts(db)})
    st.bar_chart(counts, stack=False)
    st.dataframe(counts.assign(delta=counts[nb] - counts[na]), width="stretch")

    st.subheader("Success rate by category")
    st.bar_chart(pd.DataFrame({na: da.groupby("category").ok.mean(),
                               nb: db.groupby("category").ok.mean()}), stack=False)

    st.subheader("Per-task changes")
    m = da[["task_id", "question", "label"]].merge(
        db[["task_id", "label"]], on="task_id", suffixes=(f" ({na})", f" ({nb})"))
    changed = m[m[f"label ({na})"] != m[f"label ({nb})"]]
    st.dataframe(changed, width="stretch", hide_index=True)
