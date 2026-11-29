"""Streamlit dashboard: streamlit run dashboard.py"""
import glob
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


files = sorted(glob.glob(os.path.join("results", "labeled_*.jsonl")))
if not files:
    st.info("No labeled results yet. Run `python runner.py v1` then `python classify.py v1`.")
    st.stop()

mode = st.sidebar.radio("Mode", ["Single version", "Compare"])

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
