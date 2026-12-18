"""
Everything about the data: loading your files into DuckDB, describing the
tables (and how they link together) for the model, and running SQL safely.
"""

import json
import re
import warnings

import duckdb
import pandas as pd

import config


# ----------------------------------------------------------------------------
# 1. Loading the files in the data folder
# ----------------------------------------------------------------------------

def clean_name(name: str) -> str:
    """Turn a column, sheet or file name into a simple SQL-friendly name.

    "Credit limit $" -> "credit_limit_usd"
    "Account #"      -> "account_no"
    "Terms (days)"   -> "terms_days"

    Simple names mean the model does not have to remember "double quotes"
    around names with spaces, which avoids a lot of SQL errors.
    """
    name = str(name).strip().lower()
    name = name.replace("$", " usd ").replace("#", " no ").replace("%", " pct ")
    # Turkish/accented letters -> plain letters (ş -> s, é -> e, ...)
    name = name.translate(str.maketrans("çğıöşüâéèêàáíóú", "cgiosuaeeeaaiou"))
    name = re.sub(r"[^a-z0-9]+", "_", name)  # anything else becomes _
    name = name.strip("_") or "col"
    if name[0].isdigit():  # SQL names can't start with a digit
        name = "c_" + name
    return name


def unique_names(names: list[str]) -> list[str]:
    """Make names unique by adding _2, _3 ... to repeats."""
    seen: dict[str, int] = {}
    result = []
    for n in names:
        seen[n] = seen.get(n, 0) + 1
        result.append(n if seen[n] == 1 else f"{n}_{seen[n]}")
    return result


def find_data_files() -> list:
    """All .xlsx and .csv files in the data folder (Excel's ~$ lock files skipped)."""
    files = [
        f for f in sorted(config.DATA_DIR.iterdir())
        if f.suffix.lower() in (".xlsx", ".xlsm", ".csv")
        and not f.name.startswith("~$")
    ]
    if not files:
        raise FileNotFoundError(f"No .xlsx or .csv files found in {config.DATA_DIR}")
    return files


DATE_AT_END = re.compile(r"[-_ ]*(\d{4}-\d{2}-\d{2})$")


def newest_exports(files) -> list:
    """If the same tab was exported more than once, keep only the newest.

    acme-orders-2026-12-18.xlsx and acme-orders-2026-12-20.xlsx
    -> only acme-orders-2026-12-20.xlsx is loaded.
    Newest = latest date in the name; files without a date: last modified.
    """
    newest: dict[str, object] = {}
    for f in files:
        match = DATE_AT_END.search(f.stem)
        tab = DATE_AT_END.sub("", f.stem).lower()
        rank = ((match.group(1) if match else ""), f.stat().st_mtime)
        if tab not in newest or rank > newest[tab][0]:
            newest[tab] = (rank, f)
    keep = {f for _, f in newest.values()}
    for f in files:
        if f not in keep:
            print(f"  skipping {f.name} (a newer export of the same tab exists)")
    return [f for f in files if f in keep]


def read_file(path) -> dict[str, pd.DataFrame]:
    """Read one file. Returns {sheet name: table}. A CSV has one 'sheet'."""
    if path.suffix.lower() == ".csv":
        try:
            # DuckDB's CSV reader detects separators and dates automatically.
            return {"csv": duckdb.read_csv(str(path)).df()}
        except Exception:
            # Fallback for unusual files (other text encodings, etc.)
            return {"csv": pd.read_csv(path, sep=None, engine="python",
                                       encoding="utf-8-sig", encoding_errors="replace")}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # hide harmless Excel style warnings
        return pd.read_excel(path, sheet_name=None)  # None = ALL sheets


def file_base_names(files) -> list[str]:
    """A clean base name for each file, used to name its tables.

    "acme-orders-2026-12-18.xlsx" -> "acme_orders"
    If ALL files start with the same word ("acme-orders", "acme-customers"),
    that word is dropped: "orders", "customers". Short names are easier for
    the model.
    """
    # Drop a date at the end of export file names: "-2026-12-18"
    bases = [clean_name(DATE_AT_END.sub("", f.stem)) for f in files]
    first_words = {b.split("_", 1)[0] for b in bases}
    if len(bases) >= 2 and len(first_words) == 1 and all("_" in b for b in bases):
        bases = [b.split("_", 1)[1] for b in bases]
    return bases


def table_name_for(base: str, sheet_name: str, sheet_count: int) -> str:
    """Pick a table name for one sheet.

    a file with one sheet                        -> the file's base name
    a workbook with sheets "Orders", "Lines"     -> "orders", "lines"
    """
    generic_sheet = re.fullmatch(r"(sheet|sayfa|csv)\d*", clean_name(sheet_name))
    if sheet_count == 1:
        return base
    if generic_sheet:
        return f"{base}_{clean_name(sheet_name)}"
    return clean_name(sheet_name)


ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ISO_DATETIME = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}")


# Words people type into TRUE/FALSE columns by hand (English and Turkish).
TRUE_WORDS = {"true", "yes", "y", "1", "correct", "dogru", "doğru", "evet", "x"}
FALSE_WORDS = {"false", "no", "n", "0", "incorrect", "wrong", "yanlis", "yanlış", "hayir", "hayır"}


def fix_mixed_column(series: pd.Series, name: str) -> pd.Series:
    """Repair a column where most values have one type but a few rows were
    typed by hand differently, e.g. TRUE/FALSE plus one "correct", or numbers
    plus one "n/a". Otherwise the whole column would become text and
    comparisons like tax_exempt = TRUE or zip > 70000 would break."""
    values = series.dropna()
    if series.dtype != object or values.empty:
        return series
    is_bool = values.map(lambda v: isinstance(v, bool))
    is_num = values.map(lambda v: isinstance(v, (int, float)) and not isinstance(v, bool))

    if is_bool.mean() >= 0.8:  # mostly TRUE/FALSE
        def to_bool(v):
            if isinstance(v, bool) or pd.isna(v):
                return v
            word = str(v).strip().lower()
            return True if word in TRUE_WORDS else False if word in FALSE_WORDS else None
        fixed = series.map(to_bool)
        print(f"    note: column {name}: text values turned into TRUE/FALSE")
        return fixed.astype("boolean")

    if is_num.mean() >= 0.8:  # mostly numbers
        fixed = pd.to_numeric(series, errors="coerce")
        lost = int(fixed.isna().sum() - series.isna().sum())
        if lost:
            print(f"    note: column {name}: {lost} non-number value(s) left empty")
        return fixed
    return series


def fix_column_types(df: pd.DataFrame) -> pd.DataFrame:
    """Give columns the right type, so the model can sort and calculate.

    - Text like '2026-10-26' becomes a real DATE, and
      '2026-10-26T08:30:00+00:00' a real TIMESTAMP (so "latest order",
      "orders last week" etc. work).
    - Numbers like 1.0, 2.0 with empty cells become whole numbers again
      (Excel exports turn ID columns with blanks into decimals).
    """
    for col in df.columns:
        values = df[col].dropna()
        if values.empty:
            continue
        df[col] = fix_mixed_column(df[col], col)
        values = df[col].dropna()
        if df[col].dtype == object or str(df[col].dtype) in ("str", "string"):
            text = values.astype(str)
            if text.str.match(ISO_DATE).all():
                df[col] = pd.to_datetime(df[col], errors="coerce", format="ISO8601").dt.date
            elif text.str.match(ISO_DATETIME).all():
                df[col] = pd.to_datetime(df[col], errors="coerce", utc=True, format="ISO8601").dt.tz_localize(None)
        elif pd.api.types.is_float_dtype(df[col]) and (values % 1 == 0).all():
            df[col] = df[col].astype("Int64")
    return df


def files_fingerprint(files) -> str:
    """A short text that changes whenever a file is added, changed or removed."""
    return json.dumps([[f.name, f.stat().st_mtime, f.stat().st_size] for f in files])


def build_database() -> None:
    """Load every file in the data folder into DuckDB, one table per sheet.

    Only runs when something in the data folder changed since last time,
    so the app normally starts fast.
    """
    files = find_data_files()
    db_file = config.DUCKDB_FILE
    stamp_file = db_file.with_suffix(".files.json")  # remembers what was loaded

    fingerprint = files_fingerprint(files)
    if db_file.exists() and stamp_file.exists() and stamp_file.read_text() == fingerprint:
        return  # database is up to date, nothing to do

    print(f"Building {db_file.name} from the files in {config.DATA_DIR.name}/ ...")
    files = newest_exports(files)

    # Read everything first, then decide the table names.
    tables: list[tuple[str, pd.DataFrame, str]] = []  # (name, data, source)
    for path, base in zip(files, file_base_names(files)):
        sheets = read_file(path)
        for sheet_name, df in sheets.items():
            df = df.dropna(how="all").dropna(axis=1, how="all")  # skip empty rows/cols
            if df.empty:
                continue
            df.columns = unique_names([clean_name(c) for c in df.columns])
            df = fix_column_types(df)
            name = table_name_for(base, sheet_name, len(sheets))
            source = path.name + ("" if len(sheets) == 1 else f" [{sheet_name}]")
            tables.append((name, df, source))

    names = unique_names([t[0] for t in tables])

    if db_file.exists():
        try:
            db_file.unlink()
        except PermissionError:
            raise PermissionError(
                f"{db_file.name} is still in use by another copy of the app. "
                "Close all app windows and start run.bat again.")
    con = duckdb.connect(str(db_file))  # write mode, only used here
    try:
        for name, (_, df, source) in zip(names, tables):
            con.register("df_view", df)
            con.execute(f'CREATE TABLE "{name}" AS SELECT * FROM df_view')
            con.unregister("df_view")
            print(f"  {source} -> table {name}: {len(df)} rows, {len(df.columns)} columns")
    finally:
        con.close()
    stamp_file.write_text(fingerprint)


def connect_read_only() -> duckdb.DuckDBPyConnection:
    """Open the database so that nothing can be changed.

    read_only=True               -> no INSERT / UPDATE / DELETE / DROP ...
    enable_external_access=False -> SQL can't read other files on your PC
    """
    build_database()
    return duckdb.connect(
        str(config.DUCKDB_FILE),
        read_only=True,
        config={"enable_external_access": False},
    )


# ----------------------------------------------------------------------------
# 2. Describing the data for the model
# ----------------------------------------------------------------------------

def list_tables(con) -> list[str]:
    return [row[0] for row in con.execute("SHOW TABLES").fetchall()]


def list_columns(con, table: str) -> list[tuple[str, str]]:
    """[(column name, type), ...] for one table."""
    return [(row[0], row[1]) for row in con.execute(f'DESCRIBE "{table}"').fetchall()]


def is_text(col_type: str) -> bool:
    return col_type == "VARCHAR"


def is_whole_number(col_type: str) -> bool:
    return col_type in ("BIGINT", "INTEGER", "SMALLINT", "TINYINT", "HUGEINT")


def describe_column(con, table: str, col: str, col_type: str) -> str:
    """One short line per column, e.g.
         tier VARCHAR: 'Bronze' | 'Gold' | 'Silver'
         credit_limit_usd BIGINT, 5000 to 150000
         company VARCHAR, e.g. 'Arbuckle Smokehouse Inc.'
    Short lines keep the prompt small enough for a 7B model.
    """
    q = f'"{col}"'
    if is_text(col_type):
        values = con.execute(
            f'SELECT DISTINCT {q} FROM "{table}" WHERE {q} IS NOT NULL '
            f"ORDER BY 1 LIMIT {config.MAX_DISTINCT_VALUES + 1}"
        ).fetchall()
        values = [v[0] for v in values]
        if 0 < len(values) <= config.MAX_DISTINCT_VALUES and sum(map(len, values)) < 300:
            return f"  {col} {col_type}: " + " | ".join(repr(v) for v in values)
        if values:
            return f"  {col} {col_type}, e.g. {values[0][:40]!r}"
        return f"  {col} {col_type}"
    if col_type == "BOOLEAN":
        return f"  {col} BOOLEAN"
    # Numbers and dates: show the range (smallest to largest)
    low, high = con.execute(f'SELECT MIN({q}), MAX({q}) FROM "{table}"').fetchone()
    if low is None:
        return f"  {col} {col_type}"
    return f"  {col} {col_type}, {low} to {high}"


def find_relationships(con) -> list[str]:
    """Guess how tables link together, by looking at the data.

    A column is a "key" if every row has a different value (like
    customers.account_no). If a column in another table only contains values
    from that key (like orders.customer_account), the two are linked, and the
    model can JOIN them.
    """
    tables = list_tables(con)
    columns = {t: list_columns(con, t) for t in tables}
    rows = {t: con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables}

    # Step 1: find key columns (unique, never empty).
    keys = []
    for t in tables:
        for col, col_type in columns[t]:
            if not (is_text(col_type) or is_whole_number(col_type)) or rows[t] < 2:
                continue
            distinct, non_null = con.execute(
                f'SELECT COUNT(DISTINCT "{col}"), COUNT("{col}") FROM "{t}"').fetchone()
            if distinct == non_null == rows[t]:
                keys.append((t, col, col_type))

    # Step 2: for each key, find columns in OTHER tables whose values all
    # appear in that key.
    best: dict[tuple[str, str], tuple[int, str]] = {}  # (table, key_table) -> (score, link)
    for key_table, key_col, key_type in keys:
        for t in tables:
            if t == key_table:
                continue
            for col, col_type in columns[t]:
                if is_text(key_type) != is_text(col_type):
                    continue
                if not (is_text(col_type) or is_whole_number(col_type)):
                    continue
                # Whole numbers like 1, 2, 3 match by accident (quantities,
                # days...), so for numbers the names must also look related:
                # orders.customer_id -> customers.id
                if is_whole_number(col_type) and not names_look_related(
                        col, key_col, key_table):
                    continue
                distinct, matching = con.execute(f'''
                    SELECT COUNT(DISTINCT "{col}"),
                           COUNT(DISTINCT "{col}") FILTER (WHERE "{col}" IN
                               (SELECT "{key_col}" FROM "{key_table}"))
                    FROM "{t}"''').fetchone()
                enough_values = distinct >= 3 or names_look_related(col, key_col, key_table)
                if not (distinct and enough_values and matching / distinct >= 0.9):
                    continue
                # Several columns can match (customer_id, company_name ...).
                # Keep only the best link per pair of tables, so the prompt
                # stays short: names that look related and ID-like keys win.
                score = 2 * names_look_related(col, key_col, key_table)
                score += bool(set(key_col.split("_")) & GENERIC_WORDS)
                pair = tuple(sorted((t, key_table)))
                if pair not in best or score > best[pair][0]:
                    best[pair] = (score, f"{t}.{col} = {key_table}.{key_col}")

    links = [link for _, link in best.values()]

    # Links you wrote yourself in config.py
    links += [r for r in config.RELATIONSHIPS if r not in links]
    return links


GENERIC_WORDS = {"id", "no", "nr", "num", "number", "code", "key", "ref"}


def names_look_related(col: str, key_col: str, key_table: str) -> bool:
    """True if two column names share a meaningful word, e.g.
    customer_id ~ customers.id, or account_no ~ account_no."""
    words = set(col.split("_"))
    key_words = set(key_col.split("_")) | {key_table, key_table.rstrip("s")}
    return bool((words & key_words) - GENERIC_WORDS)


def describe_schema(con: duckdb.DuckDBPyConnection) -> str:
    """Write a compact text description of every table and how they link.

    This text goes into the model's prompt, so the model knows what
    tables and columns exist and how to JOIN them.
    """
    links = find_relationships(con)

    # Mark link columns right where the model reads them, e.g.
    #   customer_id BIGINT -> customers.id
    #   id BIGINT [key of customers]
    # (Small models often miss a separate list, so it's in both places.)
    notes: dict[tuple[str, str], str] = {}
    for link in links:
        left, right = [side.strip() for side in link.split("=")]
        lt, lc = left.split(".", 1)
        rt, rc = right.split(".", 1)
        notes[(lt, lc)] = f"  -> links to {rt}.{rc}"
        notes.setdefault((rt, rc), f"  [key of {rt}]")

    parts = []
    for table in list_tables(con):
        row_count = con.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
        parts.append(f"TABLE {table} ({row_count} rows)")
        for col, col_type in list_columns(con, table):
            line = describe_column(con, table, col, col_type)
            parts.append(line + notes.get((table, col), ""))
        parts.append("")

    if links:
        parts.append("HOW TABLES LINK (use these in JOIN ... ON):")
        parts += [f"  {link}" for link in links]
    return "\n".join(parts)


# Common words that are not worth searching for in the data.
STOP_WORDS = set("""
a an the and or of in on at to for from by with about is are was were be been
can could you your me my our we us i it its this that these those there here
what which who whom whose when where how many much give show tell list find
get all any some one two info information details detail called named name
please want need know see last first top per each every total number count
than more less most least between into over under than then also just only
""".split())


def find_values(con, question: str, max_hits: int = 6) -> list[str]:
    """Look for words of the question inside the DATA (not the column names).

    "info about gul" -> ["'gul' found in customers.company (e.g. 'Gul')"]

    The model only sees a few example values, so it can't know that a
    customer called Gul exists. These hits are added to the question so it
    writes the right WHERE filter instead of saying "not found".
    """
    tables = list_tables(con)
    names = set(tables) | {t.rstrip("s") for t in tables}
    for t in tables:
        names |= {c for c, _ in list_columns(con, t)}

    words = [w for w in re.findall(r"[^\W\d_][\w-]{2,}", question.lower())
             if w not in STOP_WORDS and w not in names]
    all_hits = []
    for word in dict.fromkeys(words):  # each word once, in order
        exact, partial = [], []
        for t in tables:
            for col, col_type in list_columns(con, t):
                if not is_text(col_type):
                    continue
                row = con.execute(
                    f'SELECT "{col}" FROM "{t}" WHERE "{col}" ILIKE ? '
                    f'ORDER BY lower("{col}") = ? DESC LIMIT 1',
                    [f"%{word}%", word]).fetchone()
                if row:
                    hit = f"'{word}' found in {t}.{col} (e.g. {row[0][:40]!r})"
                    # Whole-value matches ("Gul") are listed before partial
                    # ones ("Gulf Coast ...").
                    (exact if row[0].strip().lower() == word else partial).append(hit)
        all_hits += (exact + partial)[:3]  # at most 3 per word
    return all_hits[:max_hits]


def data_changed() -> bool:
    """True if files in the data folder were added, changed or removed since
    the database was built (used by the app to reload automatically)."""
    stamp_file = config.DUCKDB_FILE.with_suffix(".files.json")
    try:
        return stamp_file.read_text() != files_fingerprint(find_data_files())
    except FileNotFoundError:
        return True


# ----------------------------------------------------------------------------
# 3. Running SQL safely
# ----------------------------------------------------------------------------

# Words that should never appear in a question-answering query. The read-only
# connection already blocks changes; this check gives a clear error message
# and is a second layer of safety.
BLOCKED_WORDS = [
    "insert", "update", "delete", "drop", "create", "alter", "truncate",
    "attach", "detach", "copy", "export", "import", "install", "load",
    "pragma", "call", "set", "reset", "checkpoint", "vacuum", "grant",
]


class UnsafeSQLError(Exception):
    """Raised when the model's SQL is not a plain SELECT."""


def check_sql_is_safe(sql: str) -> str:
    """Make sure the SQL is ONE read-only SELECT statement.

    Returns the cleaned SQL, or raises UnsafeSQLError with a reason.
    """
    sql = sql.strip().rstrip(";").strip()
    if not sql:
        raise UnsafeSQLError("The SQL is empty.")

    # Remove text inside quotes before checking, so a value like
    # 'Delete Street' doesn't trigger the check by mistake.
    without_strings = re.sub(r"'(?:[^']|'')*'", "''", sql)
    without_strings = re.sub(r'"(?:[^"]|"")*"', '""', without_strings)

    if ";" in without_strings:
        raise UnsafeSQLError("Only one SQL statement is allowed.")

    first_word = without_strings.split(None, 1)[0].lower()
    if first_word not in ("select", "with"):
        raise UnsafeSQLError("Only SELECT queries are allowed.")

    words = set(re.findall(r"[a-z_]+", without_strings.lower()))
    bad = [w for w in BLOCKED_WORDS if w in words]
    # Functions that read files, like read_csv('...') or glob('...')
    bad += [w for w in words if w.startswith("read_") or w == "glob"]
    if bad:
        raise UnsafeSQLError(f"The query uses a blocked keyword: {bad[0].upper()}")

    return sql


def run_select(con: duckdb.DuckDBPyConnection, sql: str) -> pd.DataFrame:
    """Check the SQL, run it, and return the result as a table (DataFrame).

    Any problem raises an exception whose message is sent back to the
    model so it can fix its query.
    """
    safe_sql = check_sql_is_safe(sql)
    result = con.execute(safe_sql)
    rows = result.fetchmany(config.MAX_RESULT_ROWS)  # never load huge results
    columns = [d[0] for d in result.description]
    return pd.DataFrame(rows, columns=columns)
