"""
The agent: question -> SQL -> run -> (fix if it failed) -> plain-language answer.

The whole "agent loop" is in ask() below. Read it top to bottom.
"""

import re
from datetime import date
from dataclasses import dataclass, field

import pandas as pd

import config
import database
import llm


# ----------------------------------------------------------------------------
# Prompts (the instructions we give the model)
# ----------------------------------------------------------------------------

SQL_SYSTEM_PROMPT = """You are an expert data analyst who writes DuckDB SQL.
You answer questions about the database described below by writing ONE SQL query.

DATABASE
{schema}

IMPORTANT: this database contains ONLY the tables and columns listed above.
Anything not listed (for example orders, sales, invoices, products, dates,
deliveries) does NOT exist. Never invent a table or column name.

The user may type quickly, with spelling mistakes or missing spaces
(e.g. "howmany custmers in texas"). Work out what they most likely mean.

COLUMN NAMES: a table's own key is often just "id" (customers.id,
products.id). OTHER tables point to it with names like customer_id or
product_id. So customers has NO customer_id column: use customers.id, and
join with ON o.customer_id = c.id. Lines marked "-> links to" show every join.

RULES
- First decide: can the question be answered with the columns above?
  If NOT, do not write SQL. Reply with exactly:
  CANNOT_ANSWER: <one short sentence saying what information is missing>
  Use CANNOT_ANSWER only when NO table or column fits the question (e.g.
  the data has no employees at all). A short or vague question is NOT a
  reason: make the most sensible guess instead.
- You only see a few example values, never all rows. NEVER decide that a
  name or value doesn't exist: always write a query and let it find out.
  "info about X" -> SELECT * from the matching table WHERE the name column
  ILIKE '%X%'. If "VALUES FOUND IN THE DATA" is shown, use those columns.
- Compare text case-insensitively: use ILIKE (e.g. status ILIKE 'active'),
  because values may be typed in different case.
- Follow-up questions: if the question says "this", "that", "it", "they",
  "those", "who", "same" etc., it refers to the EARLIER CONVERSATION shown
  with the question. Reuse its tables, filters and the rows it found
  (e.g. the order number) to answer.
- "What/which/who" questions about records (the last order, the biggest
  invoice, a top customer ...): return the identifying columns too, such as
  the record's number and the customer/supplier/product name, not just a
  date or amount. JOIN other tables to get names when needed.
- Write exactly one SELECT query (a WITH ... SELECT is fine). Never change data.
- Use only the tables and columns listed above.
- To combine tables, JOIN them using the links under "HOW TABLES LINK".
  Give each table a short alias (c, o, ...) and prefix every column with it.
- For partial matches on names (company, city, address, product), use
  ILIKE '%word%'.
- Money columns are in US dollars.
- Give columns in the result clear names with AS, e.g. COUNT(*) AS customers.
- Add ORDER BY when it makes the result easier to read, and LIMIT for "top N".
- Loose questions are normal. Pick sensible defaults instead of refusing:
  * "summary" / "overview" of a period -> ONE row with the key numbers, e.g.
    number of orders, total revenue (SUM of the order total), number of
    customers who ordered, plus invoices/payments if those tables exist.
  * "sales" / "revenue" -> SUM of the money column of orders or invoices.
  * "items sold" -> SUM of a quantity column if one exists. If there is no
    quantity column, count orders instead and name it AS orders, not items.
  * "when something happened" (orders received, sales) -> use the
    created_at / order date column, not a delivery or due date.
- Name result columns for what they really contain.
- Dates: "today", "yesterday", "this week", "last month" are relative to
  TODAY (given with the question). If the data ends before that period, use
  the most recent day/period that has data instead, and include that date in
  the result (e.g. AS day) so the user sees which day it is.
- Otherwise reply with only the SQL inside a ```sql code block, nothing else.
"""

FIX_PROMPT = """That query failed with this error:

{error}
{hint}
The data DOES have what you need; the query just used a wrong name or wrong
syntax. Read the error (DuckDB often suggests the right column under
"Candidate bindings") and write a corrected query using only the listed
columns. Reply with only the SQL inside a ```sql code block."""

NOT_TOO_VAGUE = """Don't ask for more details. Loose questions are normal: choose
the most useful, sensible interpretation (see the RULES, e.g. a "summary" is
one row of key numbers) and write that SQL inside a ```sql code block."""

DONT_GIVE_UP = """Don't give up: that error was only a mistake in the query.
Write the corrected SQL inside a ```sql code block."""

# For the answer and failure messages we keep the SAME system prompt (with the
# table description) and put the new task in the user message. Ollama then
# reuses the already-read description instead of reading it again: faster.
ANSWER_TASK = """ANSWER MODE: do NOT write SQL this time.
{prompt}

Result for the new question:
{table}

Explain this result to a business user in plain language, in one to three
short sentences. Use only the numbers and names in the result, and mention the
key ones (e.g. the order number and customer name). Do not mention SQL or
tables. If the result is empty, say that nothing matched."""

FAILURE_TASK = """ANSWER MODE: do NOT write SQL this time.
The user asked: {question}
It could not be answered. These errors happened:
{errors}

Explain in one or two short, friendly sentences why, without technical words
(no SQL, no error messages). If the data simply doesn't contain the needed
information, say what it does contain instead. Suggest one question they
could ask instead that this data CAN answer."""


# ----------------------------------------------------------------------------
# The result of one question
# ----------------------------------------------------------------------------

@dataclass
class AgentResult:
    question: str
    answer: str = ""
    sql: str | None = None            # the SQL that worked (or the last one tried)
    table: pd.DataFrame | None = None  # the query result
    attempts: list[dict] = field(default_factory=list)  # every try, for debugging
    ok: bool = False
    # When the model should still write the answer, these are the messages
    # to send it (see stream_answer). None = answer is already complete.
    answer_messages: list[dict] | None = None


# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------

def extract_sql(reply: str) -> str:
    """Pull the SQL out of the model's reply.

    The model is asked for a ```sql ... ``` block, but small models sometimes
    forget, so we fall back to the whole reply.
    """
    match = re.search(r"```(?:sql)?\s*(.*?)```", reply, re.DOTALL | re.IGNORECASE)
    sql = match.group(1) if match else reply
    return sql.strip()


def is_repeated_missing_column(attempts: list[dict]) -> bool:
    """True if the last two tries failed with the same "not found" error,
    e.g. both looked for a column "order_date" that doesn't exist."""
    if len(attempts) < 2:
        return False
    last, before = attempts[-1]["error"] or "", attempts[-2]["error"] or ""
    found = re.search(r'"([^"]+)" not found', last)
    return bool(found) and f'"{found.group(1)}" not found' in before


VAGUE_WORDS = ("vague", "unclear", "specify", "more detail", "more context",
               "ambiguous", "not clear", "clarify", "which information", "what information")


def is_vague_refusal(reply: str) -> bool:
    """True if the model refused only because it found the question vague."""
    text = reply.lower()
    return any(word in text for word in VAGUE_WORDS)


def is_empty_result(df: pd.DataFrame) -> bool:
    """No rows, or one row where everything is empty/zero (e.g. SUM of
    nothing = None, COUNT of nothing = 0)."""
    if df.empty:
        return True
    if len(df) == 1:
        return all(pd.isna(v) or (pd.api.types.is_number(v) and v == 0)
                   for v in df.iloc[0])
    return False


def nice_value(value) -> str:
    """Format one value for a sentence: no microseconds, 2 decimals."""
    if isinstance(value, pd.Timestamp):
        return value.strftime("%Y-%m-%d %H:%M") if (value.hour or value.minute) else value.strftime("%Y-%m-%d")
    if isinstance(value, float):
        return f"{value:,.2f}"
    return str(value)


def template_answer(df: pd.DataFrame) -> str:
    """An instant answer for small results, without asking the model."""
    if df.empty:
        return "Nothing matched that question."
    if len(df) == 1 and len(df.columns) == 1:
        return f"**{nice_value(df.iloc[0, 0])}**"
    if len(df) == 1:
        row = df.iloc[0]
        return " · ".join(f"**{col.replace('_', ' ').capitalize()}:** {nice_value(row[col])}"
                          for col in df.columns)
    return f"Found {len(df)} rows:"


def table_as_text(df: pd.DataFrame) -> str:
    """Turn a result table into text the model can read."""
    if df.empty:
        return "(no rows)"
    text = df.head(config.MAX_ROWS_FOR_ANSWER).to_string(index=False)
    if len(df) > config.MAX_ROWS_FOR_ANSWER:
        text += f"\n... ({len(df)} rows in total, first {config.MAX_ROWS_FOR_ANSWER} shown)"
    return text


# ----------------------------------------------------------------------------
# The agent
# ----------------------------------------------------------------------------

class SQLAgent:
    def __init__(self):
        # Open the database once and describe it once; both are reused.
        self.con = database.connect_read_only()
        self.schema = database.describe_schema(self.con)
        # Built ONCE and never changed, so it is exactly the same text in
        # every call and Ollama can reuse its cache of it.
        self.system_prompt = SQL_SYSTEM_PROMPT.format(schema=self.schema)
        # Short summary of the data, shown when a question can't be answered.
        self.data_dates = self.describe_data_dates()
        tables = database.list_tables(self.con)
        if len(tables) == 1:
            cols = [c for c, _ in database.list_columns(self.con, tables[0])]
            self.data_summary = "The data only has these columns: " + ", ".join(cols) + "."
        else:
            self.data_summary = "The data has these tables: " + ", ".join(tables) + "."
        # Earlier questions and the SQL that answered them (for follow-ups).
        # Each item: (question, sql, first rows of the result as text)
        self.history: list[tuple[str, str, str]] = []

    def ask(self, question: str) -> AgentResult:
        result = AgentResult(question=question)

        # Step 1: build the conversation for the model.
        messages = [{"role": "system", "content": self.system_prompt}]
        # Earlier questions go INSIDE the new message, with their SQL and
        # result, so the model can resolve "this", "who gave it" etc.
        # (Small models follow this better than a long chat history.)
        recent = self.history[-config.HISTORY_TURNS:] if config.HISTORY_TURNS > 0 else []
        if recent:
            earlier = "\n\n".join(
                f"Question: {q}\nSQL: {old_sql}\nResult:\n{preview}"
                for q, old_sql, preview in recent)
            prompt = (f"EARLIER CONVERSATION (oldest first):\n{earlier}\n\n"
                      f"NEW QUESTION: {question}")
        else:
            prompt = question

        # Words of the question that appear as VALUES in the data (e.g. a
        # customer name). Added to the question, not the system prompt, so
        # the cached table description stays the same.
        # Today's date and how far the data goes, for "yesterday", "this
        # week" etc. (in the question, so the cached system prompt stays the same)
        prompt += f"\n\nTODAY: {date.today().isoformat()}\nLATEST DATA:\n{self.data_dates}"

        hits = database.find_values(self.con, question)
        if hits:
            prompt += "\n\nVALUES FOUND IN THE DATA:\n" + "\n".join(f"- {h}" for h in hits)
        messages.append({"role": "user", "content": prompt})

        # Step 2: ask for SQL, run it, and on error send the error back.
        # 1 first try + MAX_RETRIES fixes.
        for attempt in range(1 + config.MAX_RETRIES):
            reply = llm.chat(messages, max_tokens=config.MAX_SQL_TOKENS)

            if "CANNOT_ANSWER" in reply and attempt > 0:
                # CANNOT_ANSWER is only allowed on the first try (the model's
                # check whether the data has the information at all). After
                # a query error, it must fix the query instead.
                result.attempts.append({"sql": None, "error": "gave up after an error"})
                messages.append({"role": "assistant", "content": reply})
                messages.append({"role": "user", "content": DONT_GIVE_UP})
                continue

            if "CANNOT_ANSWER" in reply and attempt == 0 and is_vague_refusal(reply):
                # Refused because the question is "vague"? That's not allowed:
                # pick sensible defaults instead (see the RULES).
                result.attempts.append({"sql": None, "error": "refused as too vague"})
                messages.append({"role": "assistant", "content": reply})
                messages.append({"role": "user", "content": NOT_TOO_VAGUE})
                continue

            if "CANNOT_ANSWER" in reply and hits:
                # The model refused, but words of the question DO appear in
                # the data, so a query can answer it. Insist once.
                result.attempts.append({"sql": None, "error": "refused although values exist"})
                messages.append({"role": "assistant", "content": reply})
                messages.append({"role": "user", "content":
                    "The words are in the data (see VALUES FOUND IN THE DATA). "
                    "Write the SQL that finds them, inside a ```sql code block."})
                continue

            if "CANNOT_ANSWER" in reply:
                reason = reply.split("CANNOT_ANSWER", 1)[1].lstrip(": ").strip()
                result.answer = (
                    f"I can't answer that from this data. {reason}\n\n"
                    f"{self.data_summary}"
                )
                result.attempts.append({"sql": None, "error": "CANNOT_ANSWER"})
                return result

            sql = extract_sql(reply)
            result.sql = sql
            try:
                table = database.run_select(self.con, sql)
            except Exception as error:  # SQL error or blocked query
                result.attempts.append({"sql": sql, "error": str(error)})
                # Same "column not found" error twice in a row? The model is
                # looking for something that isn't in the data, so stop
                # retrying instead of wasting time.
                if is_repeated_missing_column(result.attempts):
                    break
                # Show the model its own query and the error, then loop again.
                messages.append({"role": "assistant", "content": reply})
                messages.append({"role": "user",
                                 "content": FIX_PROMPT.format(
                                     error=error, hint=self.columns_hint(sql))})
                continue

            # It worked!
            result.attempts.append({"sql": sql, "error": None})
            result.table = table
            result.ok = True
            break

        if not result.ok:
            # Don't show raw database errors to the user. Ask the model to
            # explain the problem in plain language. (The technical errors are
            # still visible in the "failed attempts" box in the app.)
            result.answer = self.explain_failure(question, result.attempts)
            return result

        # Step 3: remember this question for follow-ups.
        preview = result.table.head(5).to_string(index=False) if not result.table.empty else "(no rows)"
        self.history.append((question, result.sql, preview))

        # Step 4: the plain-language answer.
        # Small results (e.g. one row) get an instant ready-made answer.
        # Bigger ones are explained by the model; the app streams that text
        # with stream_answer() so words appear right away.
        if is_empty_result(result.table):
            # Explain instead of showing "None" / "0".
            result.answer = ("Nothing matched, so the result is empty (0). If you asked "
                             "about a period, it may have no records yet. The newest data is:\n"
                             + self.data_dates)
        elif len(result.table) <= config.TEMPLATE_MAX_ROWS:
            result.answer = template_answer(result.table)
        else:
            result.answer_messages = [
                {"role": "system", "content": self.system_prompt},
                {"role": "user", "content": ANSWER_TASK.format(
                    prompt=prompt, table=table_as_text(result.table))},
            ]
        return result

    def stream_answer(self, result: AgentResult):
        """Yield the model's answer piece by piece (for results that need one).
        The full text is also saved in result.answer when done."""
        if result.answer_messages is None:
            yield result.answer
            return
        pieces = []
        for piece in llm.chat_stream(result.answer_messages,
                                     max_tokens=config.MAX_ANSWER_TOKENS):
            pieces.append(piece)
            yield piece
        result.answer = "".join(pieces).strip()
        result.answer_messages = None

    def describe_data_dates(self) -> str:
        """For each table, its newest date: "orders.created_at up to 2026-12-16".
        Helps the model (and the user) when a period has no data yet."""
        lines = []
        for table in database.list_tables(self.con):
            best = None
            for col, col_type in database.list_columns(self.con, table):
                # Skip future-looking dates (due, expiry, expected ...).
                if any(w in col for w in ("due", "expir", "expected", "planned")):
                    continue
                if col_type.startswith(("DATE", "TIMESTAMP")):
                    newest = self.con.execute(f'SELECT MAX("{col}") FROM "{table}"').fetchone()[0]
                    # prefer "created"/"order" dates; else the newest one
                    score = (("created" in col or "order" in col), str(newest))
                    if newest is not None and (best is None or score > best[0]):
                        best = (score, col, newest)
            if best:
                lines.append(f"- {table}.{best[1]} up to {str(best[2])[:10]}")
        return "\n".join(lines) or "- (no date columns)"

    def columns_hint(self, sql: str) -> str:
        """List the real columns of the tables a failed query used, so the
        model can pick the right name instead of guessing again."""
        words = set(re.findall(r"[a-z_]+", sql.lower()))
        lines = []
        for table in database.list_tables(self.con):
            if table in words:
                cols = [c for c, _ in database.list_columns(self.con, table)]
                lines.append(f"Columns of {table}: {', '.join(cols)}")
        return ("\n" + "\n".join(lines) + "\n") if lines else ""

    def warm_up(self):
        """Load the model and pre-read the table description (see llm.warm_up)."""
        llm.warm_up(self.system_prompt)

    def explain_failure(self, question: str, attempts: list[dict]) -> str:
        errors = "\n".join(f"- {a['error']}" for a in attempts if a["error"])
        try:
            return llm.chat([
                {"role": "system", "content": self.system_prompt},
                {"role": "user", "content":
                    FAILURE_TASK.format(question=question, errors=errors)},
            ], max_tokens=config.MAX_ANSWER_TOKENS).strip()
        except Exception:
            return ("Sorry, I couldn't answer that from this data. "
                    "Try rephrasing, or check the columns under "
                    "\"What the model sees\" in the sidebar.")

    def clear_history(self):
        self.history.clear()
