# Library SQL Agent

An agentic AI assistant that answers plain-English questions about a public library's
database. You ask "Which books are overdue right now, and who has them?" and the agent looks
at the schema, writes SQL, runs it, checks the result, fixes its own mistakes, and replies in
English with the query and the result table.

**Database:** Public Library Book Lending & Membership System (SQLite)
**Model:** a free local model through Ollama (default), or Claude through the Anthropic API
**Front end:** Streamlit

## How it works

```
 User question
      │
      ▼
 ┌──────────────────────── Agent loop (agent.py, up to 10 steps) ────────────────────────┐
 │  Claude decides the next action and calls one of four tools:                          │
 │                                                                                       │
 │   list_tables ──► describe_table ──► run_sql ──► (error or odd result? rewrite SQL) ──┤
 │                                                                     │                 │
 │                                                                     ▼                 │
 │                                                               final_answer            │
 └───────────────────────────────────────────────────────────────────────────────────────┘
      │
      ▼
 English answer + final SQL + result table (+ bar chart when it fits)
```

What makes it agentic rather than a single prompt:

- **It chooses its own steps.** Nothing forces a fixed order. The model decides when it needs to
  look at a table, run a test query, or stop.
- **It sees real data before writing SQL.** `describe_table` returns column types, keys, sample rows,
  and the actual category values (genres, membership types), so the model doesn't guess at
  spellings like `'Sci-Fi'` vs `'Science Fiction'`.
- **It recovers from errors.** SQL errors go back to the model as tool results, and it rewrites
  the query. One of the tests checks this.
- **It finishes with a structured answer.** The `final_answer` tool returns the English answer and
  the SQL it relied on, and the app re-runs that SQL to show the table.

## Safety

The agent can only read. Three layers enforce that (`db.py`):

1. The database is opened in SQLite read-only mode (`mode=ro`) with `PRAGMA query_only = ON`.
2. Queries must start with `SELECT` or `WITH` and contain only one statement.
3. Write keywords (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `ATTACH`, `PRAGMA`, ...) are rejected.

Results are capped at 200 rows so a careless query can't flood the model's context.

## Database

| Table | Rows | Key columns |
|---|---|---|
| `Books` | 70 | book_id (PK), title, author, genre, publish_year, total_copies, available_copies |
| `Members` | 180 | member_id (PK), first_name, last_name, email, membership_type, join_date |
| `Loans` | ~1,070 | loan_id (PK), book_id (FK), member_id (FK), borrow_date, due_date, return_date |

`seed.py` generates two years of lending history with built-in patterns worth finding: children
borrow children's books, students lean toward technology and YA, seniors toward history and
biography, about 22% of loans come back late, and some loans are overdue right now.
`available_copies` always equals `total_copies` minus open loans.

## Setup

Requires Python 3.10+.

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt
cp .env.example .env                 # Windows: copy .env.example .env
```

### Option A: free local model (default)

1. Install Ollama from https://ollama.com and open it.
2. Download the model once (about 4.7 GB):
   ```bash
   ollama pull qwen2.5:7b
   ```
3. Start the app:
   ```bash
   python -m streamlit run app.py
   ```

No API key or account is needed, and your data never leaves your computer. If your Mac has 8 GB
of memory and the 7B model is slow, try `ollama pull llama3.2:3b` and set `OLLAMA_MODEL=llama3.2:3b`
in `.env`. Smaller models are faster but make more SQL mistakes.

### Option B: Claude through the Anthropic API (paid)

In `.env`, set `LLM_PROVIDER=claude` and paste your key into `ANTHROPIC_API_KEY`.
Change the model with `CLAUDE_MODEL` (defaults to `claude-sonnet-5-5`).

### Command-line version

```bash
python agent.py "What are the 5 most borrowed genres?"
```

The **Show SQL** switch in the sidebar picks the view. On (default) shows the SQL and every
step the agent took, which is useful for demos and checking work. Off shows only the answer
and results for library staff, with the SQL behind a "Show SQL" button.

### How the two models plug in

`agent.py` runs the same loop either way. `ollama_client.py` makes Ollama look like the
Anthropic client (same `messages.create` call, same tool-use blocks), so the agent code
doesn't change. Local models sometimes write a tool call as plain JSON text or skip
`final_answer`; the adapter and agent handle both.

## Example questions

- Which books are overdue right now, and who has them?
- What are the 5 most borrowed genres?
- Which member type borrows the most books per member?
- Which books have no copies available right now?
- What percentage of loans were returned late in 2026?
- Who are our top 10 most active members this year?
- How many new members joined each year?
- Which genres are most popular with students compared to seniors?

## Tests

```bash
python -m pytest -q
```

16 tests, no API key or Ollama needed. They cover blocked write queries, the row cap, data consistency,
and the agent loop driven by a scripted fake model (including recovering from a bad query and
stopping at the step limit), plus the Ollama adapter with a fake Ollama server.

## Files

```
schema.sql          table definitions
seed.py             builds library.db with sample data
db.py               read-only query layer and schema inspection
agent.py            the agent loop and tool definitions (also runs from the command line)
ollama_client.py    adapter for free local models through Ollama
app.py              Streamlit front end
tests/              pytest suite
```
