<p align="center">
  <img src="docs/banner.png" alt="Building mini local AI Model: ask your Excel and CSV data questions in plain English" width="100%">
</p>

<h1 align="center">Building mini local AI Model</h1>

<p align="center">
  <b>A private AI data analyst that runs 100% on your own PC.</b><br>
  Ask questions about your Excel &amp; CSV files in plain English. A local LLM writes the SQL,
  DuckDB runs it read-only, and you get a clear answer with the table and the query.<br>
  No cloud, no API keys, no data leaving your machine.
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white">
  <img alt="Ollama" src="https://img.shields.io/badge/LLM-Ollama%20%C2%B7%20qwen2.5--coder%3A7b-000000">
  <img alt="DuckDB" src="https://img.shields.io/badge/SQL-DuckDB-FFF000?logo=duckdb&logoColor=black">
  <img alt="Streamlit" src="https://img.shields.io/badge/UI-Streamlit-FF4B4B?logo=streamlit&logoColor=white">
  <img alt="Offline" src="https://img.shields.io/badge/Runs-100%25%20offline-2ea44f">
  <img alt="License" src="https://img.shields.io/badge/License-MIT-blue">
</p>

<p align="center">
  <a href="docs/demo.mp4"><img src="docs/thumbnail.png" alt="Watch the 60-second demo" width="640"></a><br>
  <a href="docs/demo.mp4">▶ Watch the 60-second demo</a>
</p>

---

## Why

Business data usually lives in dozens of spreadsheets. Getting a simple answer like
*"which customers have overdue invoices?"* means filters, VLOOKUPs and pivot tables, and
sending the files to a cloud AI is often not allowed.

This project turns a folder of spreadsheets into a chat assistant that **never leaves your
computer**. It's built in plain Python (no LangChain), with every step commented, so it
works as a learning project and as a base for real client work.

## Features

- **Plain-English questions → SQL → answer.** Shows the plain answer, the result table and the SQL it ran.
- **Fully offline.** The model runs locally through [Ollama](https://ollama.com). Streamlit telemetry is off, and the app only listens on `localhost`.
- **Any number of Excel/CSV files.** Every file (and every sheet) in `data/` becomes its own table, with clean column names.
- **Automatic join detection.** It finds how tables link (for example `orders.customer_id → customers.id`) by looking at the data, and tells the model.
- **Self-correcting.** When a query fails, the error and the real column names go back to the model, which retries up to 3 times.
- **Knows what it can't answer.** If the data has no information for a question, it says so plainly instead of making something up.
- **Finds names and values.** Words from your question are looked up in the data (*"info about Gul"* → `customers.company`), so the model never guesses that a name is missing.
- **Follow-ups and typos.** *"what is the last order"* → *"who placed it?"* works, and so does *"howmany custmers in oregon"*.
- **Live data.** Edit, add or replace a file and the next question uses the new data. If there are several dated exports of one tab, only the newest is used.
- **Safe by design.** Only a single `SELECT` can run, on a **read-only** database with file access turned off.
- **Fast on a laptop GPU.** Keeps the model warm, reuses the cached prompt, streams answers and skips the LLM for one-row results. Typical answers take about 3–4 s on a 6 GB laptop GPU (RTX 3050).

## How it works

```mermaid
flowchart LR
    Q([Your question]) --> A[agent.py]
    D[(data/*.xlsx, *.csv)] -->|load once, auto-reload on change| DB[(DuckDB<br/>read-only)]
    DB -->|tables, columns, value ranges,<br/>detected joins| A
    A -->|schema + question| LLM[[Ollama<br/>qwen2.5-coder:7b]]
    LLM -->|SQL| G{SQL guard<br/>single SELECT?}
    G -->|run| DB
    DB -->|error| A
    A -.->|error + real column names<br/>up to 3 retries| LLM
    DB -->|result| R[Answer + table + SQL<br/>in Streamlit chat]
```

1. **Load:** `database.py` reads every Excel/CSV file into DuckDB, cleans the column names
   (`Credit limit $` → `credit_limit_usd`), fixes types (ISO-text dates become real dates,
   and hand-typed `yes`/`correct` in a TRUE/FALSE column becomes TRUE), and detects links between tables.
2. **Describe:** it writes a compact description of every table (types, allowed values,
   min/max, join keys) that fits comfortably in a 7B model's context.
3. **Generate:** `agent.py` sends the description and your question (plus the last few
   questions and results, for follow-ups) to the local model, which replies with SQL.
4. **Guard & run:** the SQL must be a single `SELECT`. It runs on a read-only connection
   with external file access disabled.
5. **Fix:** if DuckDB returns an error, the model gets the error and the real column names
   and tries again.
6. **Answer:** small results get an instant answer. Larger ones are summarized by the model and
   streamed to the chat UI (`app.py`).

## Quick start (Windows)

**You need:** Python 3.11+ ([python.org](https://www.python.org/downloads/), tick *"Add python.exe to PATH"*)
and [Ollama](https://ollama.com/download). A GPU with 6 GB+ VRAM is recommended, but it also runs on CPU, just slower.

```powershell
# 1. Get the model (one time, ~4.7 GB)
ollama pull qwen2.5-coder:7b

# 2. Get the code
git clone https://github.com/harunalakel/building-mini-local-ai-model.git
cd building-mini-local-ai-model
```

3. Double-click **`setup.bat`** (creates `.venv` and installs the libraries).
4. Double-click **`run.bat`**. Your browser opens at <http://localhost:8501>.

After the one-time install, everything works without internet.

<details>
<summary><b>macOS / Linux</b></summary>

```bash
ollama pull qwen2.5-coder:7b
git clone https://github.com/harunalakel/building-mini-local-ai-model.git
cd building-mini-local-ai-model
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```
</details>

<details>
<summary><b>Terminal only (no browser)</b></summary>

```bash
python ask_cli.py "Which customers have overdue invoices?"
python ask_cli.py            # interactive mode
```
</details>

## Sample data

`data/` ships with a small **fictional** food-distribution dataset (all companies, people
and numbers are made up): 8 tables covering customers, contacts, suppliers, products, orders,
order lines, invoices and routes. Re-create it at any time:

```bash
python scripts/make_sample_data.py
```

### Example questions

| Question | What it does |
|---|---|
| How many customers do we have in each state? | Simple `GROUP BY` → WA 8, ID 6, OR 6 |
| What is the last order we received? | Returns SO-5240 from Copper Kettle Market, with the customer name joined in |
| …and who are their contacts? | Follow-up that reuses the previous result |
| Top 5 customers by total invoiced amount | `invoices` ⨝ `customers`, then sum and sort |
| Which customers have overdue invoices, and how much do they owe? | Filter, join and sum the outstanding balance |
| Which products are below their reorder point? | Compares two columns: Yellow Onions, Russet Potatoes, All-Purpose Flour |
| What is our best-selling product? | `order_lines` ⨝ `products` → Sourdough Loaf |
| How many orders were cancelled per route? | Joins orders to routes and counts by status |
| What is the weather tomorrow? | Says the data has no weather information, instead of guessing |

## Use your own data

Drop your `.xlsx` / `.csv` exports into `data/` (and remove the sample files). That's it.

- One table per file, or one per sheet for multi-sheet workbooks. A date at the end of a file name and a
  prefix shared by all files are stripped (`acme-orders-2026-12-18.xlsx` → `orders`).
- Links are detected automatically. Check them in the sidebar under *"What the model sees"*,
  or add your own in `config.py`:
  ```python
  RELATIONSHIPS = ["orders.customer_account = customers.account_no"]
  ```
- Your own data files are git-ignored (`data/*` except `data/sample-*`), so they never end up in a commit.

## Configuration

Everything is in [`config.py`](config.py):

| Setting | Default | What it does |
|---|---|---|
| `MODEL_NAME` | `qwen2.5-coder:7b` | Any Ollama model. `qwen2.5-coder:3b` is faster, and `14b` is more accurate |
| `MAX_RETRIES` | `3` | How many times a failed query is fixed |
| `CONTEXT_SIZE` | `8192` | Model context. Fits about 10–15 tables |
| `KEEP_ALIVE` | `1h` | How long the model stays loaded in memory |
| `TEMPLATE_MAX_ROWS` | `1` | Results up to this size get an instant answer without a second LLM call |
| `HISTORY_TURNS` | `3` | Earlier questions remembered for follow-ups |

## Project structure

```
├── app.py                  # Streamlit chat UI (warm-up, streaming, auto-reload)
├── agent.py                # The agent loop: question → SQL → run → fix → answer
├── database.py             # Load files → DuckDB, type fixes, join detection, SQL guard
├── llm.py                  # Minimal Ollama client (requests only, streaming, keep-alive)
├── config.py               # All settings in one place
├── ask_cli.py              # Same agent in the terminal
├── scripts/make_sample_data.py
├── data/                   # Your Excel/CSV files (fictional samples included)
├── setup.bat / run.bat     # One-click Windows setup and start
└── .streamlit/config.toml  # Offline: no telemetry, localhost only
```

## Tech stack

**Python 3.11+** · **Ollama** (local LLM runtime) · **Qwen2.5-Coder 7B** (text-to-SQL) ·
**DuckDB** (in-process SQL engine) · **pandas / openpyxl** (Excel & CSV loading) ·
**Streamlit** (chat UI) · **requests** (Ollama HTTP API). No LangChain, no cloud services.

## Security notes

- The database is opened with `read_only=True` and `enable_external_access=False`, so queries can't change
  data or read other files on your PC.
- A SQL guard allows only one `SELECT`/`WITH` statement and blocks keywords like `COPY`, `ATTACH` and `PRAGMA`,
  plus file-reading functions.
- The Streamlit server binds to `localhost` only, and usage statistics are disabled.

## License

[MIT](LICENSE). Free to use, modify and build on.
