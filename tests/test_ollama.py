"""Tests for the Ollama adapter with a scripted fake Ollama server (no Ollama install needed)."""

import sys
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent import ask  # noqa: E402
from ollama_client import OllamaClient  # noqa: E402

SQL = "SELECT COUNT(*) AS checked_out FROM Loans WHERE return_date IS NULL"


def call(name, **args):
    return NS(function=NS(name=name, arguments=args))


class FakeOllama:
    """Returns scripted replies and records what the adapter sent."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.sent = []

    def __call__(self, model, messages, tools, options):
        self.sent.append({"model": model, "messages": messages, "tools": tools})
        content, calls = self.replies.pop(0)
        return NS(message=NS(content=content, tool_calls=calls))


def test_agent_runs_on_ollama_tool_calls():
    fake = FakeOllama([
        ("", [call("describe_table", table="Loans")]),
        ("", [call("run_sql", sql=SQL)]),
        ("", [call("final_answer", answer="90 books are checked out.", sql=SQL)]),
    ])
    r = ask("How many books are checked out?", today="2026-12-07",
            client=OllamaClient(model="test", chat_fn=fake))

    assert r.answer == "90 books are checked out."
    assert r.columns == ["checked_out"] and r.rows[0][0] > 0
    # Tools were sent in Ollama's function format, and tool results came back as role=tool.
    assert fake.sent[0]["tools"][0]["type"] == "function"
    assert fake.sent[0]["messages"][0]["role"] == "system"
    last = fake.sent[-1]["messages"]
    assert any(m["role"] == "tool" and m["tool_name"] == "run_sql" for m in last)


def test_tool_call_written_as_json_text_is_understood():
    fake = FakeOllama([
        ('{"name": "run_sql", "arguments": {"sql": "' + SQL + '"}}', None),
        ('{"name": "final_answer", "arguments": {"answer": "90 out.", "sql": "' + SQL + '"}}', None),
    ])
    r = ask("checked out?", client=OllamaClient(model="test", chat_fn=fake))
    assert r.answer == "90 out." and r.rows


def test_plain_text_answer_falls_back_to_last_good_sql():
    fake = FakeOllama([
        ("", [call("run_sql", sql=SQL)]),
        ("There are 90 books checked out right now.", None),  # model skipped final_answer
    ])
    r = ask("checked out?", client=OllamaClient(model="test", chat_fn=fake))
    assert "90" in r.answer
    assert r.sql == SQL and r.columns == ["checked_out"]
