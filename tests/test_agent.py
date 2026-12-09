"""Tests that run without an API key: database safety and the agent loop with a scripted fake model.

    python -m pytest -q
"""

import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import db  # noqa: E402
from agent import ask  # noqa: E402


# ---------- database safety ----------

@pytest.mark.parametrize("sql", [
    "DELETE FROM Books",
    "DROP TABLE Loans",
    "UPDATE Books SET total_copies = 0",
    "SELECT 1; DROP TABLE Books",
    "INSERT INTO Members VALUES (1,'a','b','c','Adult','2020-01-01')",
    "PRAGMA table_info(Books)",
])
def test_blocks_writes(sql):
    with pytest.raises(db.UnsafeQueryError):
        db.run_query(sql)


def test_select_works():
    res = db.run_query("SELECT COUNT(*) AS n FROM Books")
    assert res["columns"] == ["n"] and res["rows"][0][0] > 0


def test_with_cte_works():
    res = db.run_query("WITH x AS (SELECT genre FROM Books) SELECT COUNT(DISTINCT genre) FROM x")
    assert res["rows"][0][0] > 5


def test_row_cap():
    res = db.run_query("SELECT * FROM Loans")
    assert len(res["rows"]) == db.MAX_ROWS and res["truncated"]


def test_describe_table_has_categories():
    info = db.describe_table("Members")
    assert set(info["category_values"]["membership_type"]) <= {"Adult", "Student", "Senior", "Child"}


def test_data_is_consistent():
    bad = db.run_query("""
        SELECT b.book_id FROM Books b
        LEFT JOIN Loans l ON l.book_id = b.book_id AND l.return_date IS NULL
        GROUP BY b.book_id
        HAVING b.available_copies != b.total_copies - COUNT(l.loan_id)""")
    assert bad["rows"] == []


# ---------- agent loop with a fake model ----------

def tool_use(id_, name, **inp):
    return NS(type="tool_use", id=id_, name=name, input=inp)


class FakeClient:
    """Plays back a fixed list of model turns and records what the agent sent."""

    def __init__(self, turns):
        self.turns = list(turns)
        self.calls = []
        self.messages = NS(create=self._create)

    def _create(self, **kw):
        self.calls.append(kw)
        return NS(content=self.turns.pop(0))


def test_agent_recovers_from_sql_error():
    good_sql = ("SELECT genre, COUNT(*) AS loans FROM Loans JOIN Books USING(book_id) "
                "GROUP BY genre ORDER BY loans DESC LIMIT 3")
    client = FakeClient([
        [tool_use("1", "describe_table", table="Loans")],
        [tool_use("2", "run_sql", sql="SELECT genre FROM Loans")],  # wrong: no genre column
        [tool_use("3", "run_sql", sql=good_sql)],
        [tool_use("4", "final_answer", answer="Fiction is the top genre.", sql=good_sql)],
    ])
    r = ask("Top 3 genres?", today="2026-12-01", client=client)

    assert r.answer == "Fiction is the top genre."
    assert r.columns == ["genre", "loans"] and len(r.rows) == 3
    # The SQL error was fed back to the model as a tool result.
    tool_results = [m["content"][0]["content"] for m in client.calls[-1]["messages"]
                    if m["role"] == "user" and isinstance(m["content"], list)]
    assert any(t.startswith("ERROR") for t in tool_results)
    assert "2026-12-01" in client.calls[0]["system"]


def test_agent_stops_after_max_steps():
    loop = [[tool_use(str(i), "list_tables")] for i in range(20)]
    r = ask("?", client=FakeClient(loop))
    assert "Stopped after" in r.error
