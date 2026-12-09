"""Agentic English-to-SQL assistant for the library database.

The agent is given tools, not a fixed prompt template. It decides on its own when to look
at the schema, writes SQL, reads the results or errors, fixes its query if needed, and
finishes by calling `final_answer` with a plain-English answer and the SQL it relied on.

Two model options (set LLM_PROVIDER in .env):
    ollama  - free local model, no API key (default when no ANTHROPIC_API_KEY is set)
    claude  - Claude through the Anthropic API (needs ANTHROPIC_API_KEY)

Run from the command line:
    python agent.py "Which books are overdue right now?"
"""

import json
import os
import sys
from dataclasses import dataclass, field
from datetime import date

from dotenv import load_dotenv

import db

load_dotenv()

MODEL = os.environ.get("CLAUDE_MODEL", "claude-sonnet-5-5")


def provider() -> str:
    """Which model backend to use: LLM_PROVIDER if set, else Claude when a key exists, else Ollama."""
    p = os.environ.get("LLM_PROVIDER", "").strip().lower()
    if p in ("claude", "ollama"):
        return p
    return "claude" if os.environ.get("ANTHROPIC_API_KEY") else "ollama"


def model_name() -> str:
    if provider() == "claude":
        return MODEL
    from ollama_client import DEFAULT_MODEL
    return DEFAULT_MODEL


def make_client():
    if provider() == "claude":
        import anthropic
        return anthropic.Anthropic()
    from ollama_client import OllamaClient
    return OllamaClient()
MAX_STEPS = 10

TOOLS = [
    {
        "name": "list_tables",
        "description": "List all tables in the library database.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "describe_table",
        "description": ("Show a table's columns, primary and foreign keys, row count, three sample "
                        "rows, and the allowed values of short text columns such as genre or "
                        "membership_type. Use this before writing SQL against a table."),
        "input_schema": {
            "type": "object",
            "properties": {"table": {"type": "string", "description": "Exact table name"}},
            "required": ["table"],
        },
    },
    {
        "name": "run_sql",
        "description": ("Run one read-only SQLite query (SELECT or WITH) and get back the columns "
                        "and up to 200 rows. Errors are returned as text so you can fix the query "
                        "and try again."),
        "input_schema": {
            "type": "object",
            "properties": {
                "sql": {"type": "string", "description": "A single SQLite SELECT/WITH statement"},
                "purpose": {"type": "string", "description": "One short line on what this query checks"},
            },
            "required": ["sql"],
        },
    },
    {
        "name": "final_answer",
        "description": "Finish. Give the user's answer in plain English and the SQL that produced it.",
        "input_schema": {
            "type": "object",
            "properties": {
                "answer": {"type": "string", "description": "Clear answer in plain English, citing the key numbers"},
                "sql": {"type": "string", "description": "The final SQL query the answer is based on"},
            },
            "required": ["answer", "sql"],
        },
    },
]


def system_prompt(today: str) -> str:
    return f"""You are a data analyst for a public library. You answer questions about the
library's books, members, and loans by querying its SQLite database.

Today's date is {today}. Use the literal date '{today}' for anything relative to today
(overdue, this year, last 30 days) instead of date('now').

How to work:
1. If you have not seen the schema yet, call list_tables and describe_table first.
2. Write a query with run_sql. Read the result. If it errors or looks wrong (empty when it
   should not be, duplicate rows, a join that inflates counts), fix it and run it again.
3. When you are confident, call final_answer.

Domain rules:
- A loan is still checked out when return_date IS NULL.
- A loan is overdue when return_date IS NULL AND due_date < '{today}'.
- A loan was returned late when return_date > due_date.
- Dates are stored as ISO text (YYYY-MM-DD), so use date(), strftime(), and julianday().
- Show people as first_name || ' ' || last_name, and include titles rather than only IDs.

If the question cannot be answered from this data, say so in final_answer and explain what
is missing. Never invent numbers. Keep the answer short and specific."""


@dataclass
class Step:
    kind: str          # "tool_call" | "tool_result" | "thinking"
    tool: str = ""
    detail: str = ""


@dataclass
class AgentResult:
    question: str
    answer: str = ""
    sql: str = ""
    columns: list = field(default_factory=list)
    rows: list = field(default_factory=list)
    steps: list = field(default_factory=list)
    error: str = ""


def _run_tool(name: str, args: dict) -> str:
    try:
        if name == "list_tables":
            return json.dumps(db.list_tables())
        if name == "describe_table":
            return json.dumps(db.describe_table(args["table"]), default=str)
        if name == "run_sql":
            res = db.run_query(args["sql"])
            return json.dumps(res, default=str)
        return f"Unknown tool {name}"
    except Exception as e:  # errors go back to the model so it can recover
        return f"ERROR: {type(e).__name__}: {e}"


def ask(question: str, today: str | None = None, client=None, on_step=None) -> AgentResult:
    """Run the agent loop for one question."""
    today = today or date.today().isoformat()
    client = client or make_client()
    last_ok_sql = ""
    result = AgentResult(question=question)
    messages = [{"role": "user", "content": question}]

    def log(step: Step):
        result.steps.append(step)
        if on_step:
            on_step(step)

    for _ in range(MAX_STEPS):
        resp = client.messages.create(
            model=MODEL,
            max_tokens=2048,
            system=system_prompt(today),
            tools=TOOLS,
            messages=messages,
        )
        messages.append({"role": "assistant", "content": resp.content})

        tool_results = []
        for block in resp.content:
            if block.type == "text" and block.text.strip():
                log(Step("thinking", detail=block.text.strip()))
            if block.type != "tool_use":
                continue

            if block.name == "final_answer":
                result.answer = block.input.get("answer", "")
                result.sql = block.input.get("sql", "")
                log(Step("tool_call", "final_answer", result.answer))
                if result.sql:
                    try:
                        data = db.run_query(result.sql)
                        result.columns, result.rows = data["columns"], data["rows"]
                    except Exception as e:
                        result.error = f"Final SQL failed: {e}"
                return result

            detail = block.input.get("sql") or block.input.get("table") or ""
            log(Step("tool_call", block.name, detail))
            output = _run_tool(block.name, block.input)
            if block.name == "run_sql" and not output.startswith("ERROR"):
                last_ok_sql = block.input.get("sql", "")
            log(Step("tool_result", block.name, output[:1500]))
            tool_results.append({"type": "tool_result", "tool_use_id": block.id, "content": output})

        if not tool_results:
            # Model answered in plain text without calling final_answer.
            text = " ".join(b.text for b in resp.content if b.type == "text").strip()
            result.answer = text or "The agent stopped without an answer."
            if last_ok_sql:  # small local models often skip final_answer; show the last good query
                result.sql = last_ok_sql
                data = db.run_query(last_ok_sql)
                result.columns, result.rows = data["columns"], data["rows"]
            return result
        messages.append({"role": "user", "content": tool_results})

    result.error = f"Stopped after {MAX_STEPS} steps without a final answer."
    return result


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print('Usage: python agent.py "your question"')
        sys.exit(1)
    q = " ".join(sys.argv[1:])

    def show(step: Step):
        if step.kind == "tool_call":
            print(f"\n-> {step.tool}: {step.detail}")
        elif step.kind == "tool_result":
            print(f"   {step.detail[:300]}")

    r = ask(q, on_step=show)
    print("\n" + "=" * 60)
    print("ANSWER:", r.answer)
    print("SQL:", r.sql)
    if r.error:
        print("ERROR:", r.error)
