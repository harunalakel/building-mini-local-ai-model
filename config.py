"""
All the settings for the agent live here, so you only have to change one file.
"""

from pathlib import Path

# Folder this file is in (the project folder)
PROJECT_DIR = Path(__file__).parent

# --- Data -------------------------------------------------------------------
# Put your files in this folder. Every .xlsx and .csv file is loaded, and
# every sheet of an Excel file becomes its own table in DuckDB.
DATA_DIR = PROJECT_DIR / "data"

# The DuckDB database file built from those files (created automatically,
# and rebuilt whenever a file in DATA_DIR is added, changed or removed).
DUCKDB_FILE = PROJECT_DIR / "database.duckdb"

# How tables are linked, if the automatic detection misses one.
# Write one line per link, "table.column = other_table.column", for example:
#   RELATIONSHIPS = ["orders.customer_account = customers.account_no"]
RELATIONSHIPS: list[str] = []

# --- Model (Ollama) -----------------------------------------------------------
# Ollama runs on your own PC. This is its default address.
OLLAMA_URL = "http://localhost:11434"

# The model you pulled with:  ollama pull qwen2.5-coder:7b
MODEL_NAME = "qwen2.5-coder:7b"

# 0 = always pick the most likely answer. Good for SQL, which must be exact.
TEMPERATURE = 0

# How long Ollama keeps the model in memory after the last question.
# "1h" = one hour, "-1" = forever (until Ollama closes). Reloading takes
# several seconds, so keep this long while you're using the app.
KEEP_ALIVE = "1h"

# How long to wait for the model (seconds). The first question is slower
# because Ollama has to load the model into memory.
REQUEST_TIMEOUT = 180

# --- Agent behaviour ----------------------------------------------------------
# How many times the model may try to fix a SQL query that failed.
MAX_RETRIES = 3

# Text columns with this many different values or fewer get all their values
# listed in the prompt (for example tier: Bronze, Silver, Gold). This helps
# the model write WHERE filters with the exact spelling. Other columns get
# one example value. Lower it if you have many tables and answers get worse.
MAX_DISTINCT_VALUES = 12

# How much text the model can read at once (in tokens). Ollama's default is
# small, and a long table description would be cut off silently. 8192 fits
# about 10-15 tables and still runs on a 6 GB graphics card.
CONTEXT_SIZE = 8192

# Most rows shown in a result table / sent back to the model for the answer.
MAX_RESULT_ROWS = 200
MAX_ROWS_FOR_ANSWER = 30

# Speed: results with this many rows or fewer get an instant, ready-made
# answer instead of a sentence written by the model (one model call fewer).
# Set to -1 to always let the model write the answer.
TEMPLATE_MAX_ROWS = 1

# Speed: most tokens the model may write for a SQL query / an answer.
MAX_SQL_TOKENS = 400
MAX_ANSWER_TOKENS = 200

# How many earlier questions the model remembers, so follow-ups like
# "and what about Oklahoma?" work. Set to 0 to turn memory off.
HISTORY_TURNS = 3
