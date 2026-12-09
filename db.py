"""Read-only database access used by the agent's tools."""

import re
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "library.db"
MAX_ROWS = 200

_ALLOWED_START = re.compile(r"^\s*(SELECT|WITH)\b", re.IGNORECASE)
_BLOCKED = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE|ATTACH|DETACH|PRAGMA|VACUUM|REINDEX)\b",
    re.IGNORECASE,
)


class UnsafeQueryError(ValueError):
    pass


def connect() -> sqlite3.Connection:
    """Open the database in read-only mode so nothing the agent writes can change data."""
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    con.execute("PRAGMA query_only = ON")
    return con


def check_sql(sql: str) -> str:
    """Allow only a single SELECT/WITH statement."""
    cleaned = sql.strip().rstrip(";").strip()
    if not _ALLOWED_START.match(cleaned):
        raise UnsafeQueryError("Only SELECT or WITH queries are allowed.")
    if ";" in cleaned:
        raise UnsafeQueryError("Only one statement per query is allowed.")
    if _BLOCKED.search(cleaned):
        raise UnsafeQueryError("Query contains a keyword that could modify the database.")
    return cleaned


def run_query(sql: str, max_rows: int = MAX_ROWS) -> dict:
    """Run a checked query and return columns, rows, and whether output was cut off."""
    cleaned = check_sql(sql)
    con = connect()
    try:
        cur = con.execute(cleaned)
        columns = [d[0] for d in cur.description] if cur.description else []
        rows = cur.fetchmany(max_rows + 1)
    finally:
        con.close()
    truncated = len(rows) > max_rows
    return {"columns": columns, "rows": [list(r) for r in rows[:max_rows]], "truncated": truncated}


def list_tables() -> list[str]:
    con = connect()
    try:
        return [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    finally:
        con.close()


def describe_table(table: str) -> dict:
    """Columns, foreign keys, row count, sample rows, and distinct values for short text columns."""
    if table not in list_tables():
        raise ValueError(f"Unknown table '{table}'. Available: {', '.join(list_tables())}")
    con = connect()
    try:
        cols = [{"name": r[1], "type": r[2], "not_null": bool(r[3]), "primary_key": bool(r[5])}
                for r in con.execute(f'PRAGMA table_info("{table}")')]
        fks = [{"column": r[3], "references": f"{r[2]}({r[4]})"}
               for r in con.execute(f'PRAGMA foreign_key_list("{table}")')]
        count = con.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
        sample = [list(r) for r in con.execute(f'SELECT * FROM "{table}" LIMIT 3')]
        categories = {}
        for c in cols:
            if c["type"].upper() == "TEXT":
                vals = [r[0] for r in con.execute(
                    f'SELECT DISTINCT "{c["name"]}" FROM "{table}" LIMIT 21')]
                if len(vals) <= 20:
                    categories[c["name"]] = vals
    finally:
        con.close()
    return {"table": table, "columns": cols, "foreign_keys": fks, "row_count": count,
            "sample_rows": sample, "category_values": categories}
