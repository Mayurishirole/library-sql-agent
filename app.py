"""Streamlit front end for the library SQL agent.

    streamlit run app.py
"""

import os
from datetime import date

import altair as alt
import pandas as pd
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

import db
from agent import ask, model_name, provider

st.set_page_config(page_title="Library SQL Agent", page_icon="📚", layout="wide")

EXAMPLES = [
    "Which books are overdue right now, and who has them?",
    "What are the 5 most borrowed genres?",
    "Which member type borrows the most books per member?",
    "Which books have no copies available right now?",
    "What percentage of loans were returned late in 2026?",
    "Who are our top 10 most active members this year?",
    "How many new members joined each year?",
    "Which authors have more than one book in the collection?",
]

with st.sidebar:
    st.header("📚 Library SQL Agent")
    st.caption("Ask a question in English. The agent explores the schema, writes SQL, checks the "
               "results, and answers in plain English.")
    st.caption(f"Model: **{model_name()}** ({'Anthropic API' if provider() == 'claude' else 'local, via Ollama'})")
    today = st.date_input("Treat today as", value=date.today()).isoformat()
    show_sql = st.toggle("Show SQL", value=True,
                         help="On: show the SQL and every step the agent took. "
                              "Off: show only the answer and results, with SQL behind a button.")
    st.subheader("Try one")
    for ex in EXAMPLES:
        if st.button(ex, width="stretch"):
            st.session_state.question = ex
    st.divider()
    st.subheader("Database")
    for t in db.list_tables():
        info = db.describe_table(t)
        with st.expander(f"{t} ({info['row_count']} rows)"):
            st.dataframe(pd.DataFrame(info["columns"])[["name", "type", "primary_key"]],
                         hide_index=True, width="stretch")

st.title("Ask the library database")

if provider() == "claude" and not os.environ.get("ANTHROPIC_API_KEY"):
    st.warning("Set ANTHROPIC_API_KEY in your .env file, or set LLM_PROVIDER=ollama to use a free local model.")

question = st.text_input("Your question", key="question",
                         placeholder="e.g. Which genres are most popular with students?")


def render_step(container, step):
    """Draw one agent step inside a container (live status box or the saved steps expander)."""
    if step.kind == "tool_call" and step.tool == "run_sql":
        container.code(step.detail, language="sql")
    elif step.kind == "tool_call" and step.tool != "final_answer":
        container.write(f"🔧 `{step.tool}` {step.detail}")
    elif step.kind == "tool_result" and step.detail.startswith("ERROR"):
        container.error(step.detail)
    elif step.kind == "thinking":
        container.write(f"💭 {step.detail}")


if st.button("Ask", type="primary") and question.strip():
    live = st.empty()
    with live.container():
        if show_sql:
            trace = st.status("Agent working...", expanded=True)
            on_step = lambda step: render_step(trace, step)
        else:
            st.info("Working on your answer...")
            on_step = None
        try:
            st.session_state.result = ask(question, today=today, on_step=on_step)
            st.session_state.error = None
        except Exception as e:
            st.session_state.result = None
            msg = f"{type(e).__name__}: {e}"
            if provider() == "ollama" and ("onnect" in msg or "not found" in msg):
                msg += (f"\n\nIs Ollama running? Open the Ollama app, then run "
                        f"`ollama pull {model_name()}` in Terminal.")
            st.session_state.error = msg
    live.empty()

if st.session_state.get("error"):
    st.error(st.session_state.error)

result = st.session_state.get("result")
if result:
    if show_sql:
        n_queries = sum(1 for s in result.steps if s.kind == "tool_call" and s.tool == "run_sql")
        with st.expander(f"Agent steps ({n_queries} quer{'y' if n_queries == 1 else 'ies'})"):
            for step in result.steps:
                render_step(st, step)

    st.subheader("Answer")
    st.caption(f"Question: {result.question}")
    st.write(result.answer)
    if result.error:
        st.error(result.error)

    if result.sql:
        if show_sql:
            st.subheader("SQL")
            st.code(result.sql, language="sql")
        else:
            with st.expander("Show SQL"):
                st.code(result.sql, language="sql")

    if result.columns:
        st.subheader("Result")
        df = pd.DataFrame(result.rows, columns=result.columns)
        st.dataframe(df, hide_index=True, width="stretch")
        numeric = df.select_dtypes("number").columns
        if len(df) > 1 and len(df.columns) == 2 and len(numeric) == 1 and df.columns[1] in numeric:
            label, value = df.columns
            st.altair_chart(
                alt.Chart(df).mark_bar().encode(
                    x=alt.X(f"{label}:N", sort=None, title=label),  # keep the SQL's ORDER BY
                    y=alt.Y(f"{value}:Q", title=value),
                    tooltip=[label, value],
                ),
                width="stretch",
            )
