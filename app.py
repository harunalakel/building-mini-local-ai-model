"""
The chat web page. Start it with:   streamlit run app.py
"""

import time

import streamlit as st

import config
import database
import llm
from agent import SQLAgent

st.set_page_config(page_title="Customer Data Assistant", page_icon="💬", layout="wide")
st.title("💬 Ask questions about your customers")
st.caption(f"Runs 100% on your PC · model: {config.MODEL_NAME} · data folder: {config.DATA_DIR.name}")


# Create the agent ONCE and keep it while the app runs (st.cache_resource),
# so the Excel file isn't reloaded on every question.
@st.cache_resource
def get_agent() -> SQLAgent:
    return SQLAgent()


# --- Startup checks ----------------------------------------------------------
problem = llm.check_ollama()
if problem:
    st.error(problem)
    st.stop()

agent = get_agent()


# Load the model into the GPU and let it pre-read the table description as
# soon as the page opens, so your first question doesn't wait for that.
# (Runs once per app start, thanks to st.cache_resource.)
@st.cache_resource(show_spinner="Getting the model ready (only on first start)...")
def warm_up_model() -> bool:
    try:
        agent.warm_up()
    except Exception:
        pass  # not critical; the first question will just be slower
    return True


# If you edited or added a file in the data folder while the app was open,
# rebuild the database and start fresh, so the next question sees the change.
if database.data_changed():
    agent.con.close()          # release the old database file
    get_agent.clear()
    warm_up_model.clear()
    agent = get_agent()
    st.toast("Your data files changed, so the data was reloaded.")

warm_up_model()

# Example questions for the sidebar. If the orders/invoices exports are in
# the data folder, show questions that use them; otherwise customer-only ones.
tables = set(database.list_tables(agent.con))
if {"orders", "invoices", "customers"} <= tables:
    EXAMPLES = [
        "What is the last order we received?",
        "How many orders per status?",
        "Which customers have overdue invoices, and how much do they owe?",
        "Total order value per route in November 2026",
        "Top 5 customers by total invoiced amount",
        "Which products are below their reorder point?",
    ]
else:
    EXAMPLES = [
        "How many customers do we have in each state?",
        "Which 5 customers have the highest credit limit?",
        "What is the average credit limit by tier?",
        "List all Gold tier customers with their city and credit limit.",
        "How do customers place their orders? Count by ordering method.",
        "Which customers pay cash on delivery (0 days terms)?",
    ]

# --- Sidebar -----------------------------------------------------------------
with st.sidebar:
    st.header("Try a question")
    for example in EXAMPLES:
        if st.button(example, width="stretch"):
            st.session_state.pending_question = example

    st.divider()
    if st.button("🗑️ Clear chat", width="stretch"):
        st.session_state.messages = []
        agent.clear_history()
        st.rerun()

    with st.expander("What the model sees (schema)"):
        st.code(agent.schema, language="text")


# --- Chat history ------------------------------------------------------------
# Each message is a dict: {"role": "user"/"assistant", "content": text,
#                          "sql": ..., "table": ..., "attempts": ...}
if "messages" not in st.session_state:
    st.session_state.messages = []


def show_assistant_extras(msg: dict) -> None:
    """Show the result table, the SQL and any failed tries under an answer."""
    if msg.get("seconds"):
        st.caption(f"⏱ {msg['seconds']:.1f} s")
    if msg.get("table") is not None:
        st.dataframe(msg["table"], width="stretch", hide_index=True)
    if msg.get("sql"):
        with st.expander("Show SQL"):
            st.code(msg["sql"], language="sql")
    failed = [a for a in msg.get("attempts", []) if a["error"] and a["sql"]]
    if failed:
        with st.expander(f"{len(failed)} failed attempt(s) that were fixed automatically"):
            for a in failed:
                st.code(a["sql"], language="sql")
                st.caption(f"Error: {a['error']}")


for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        if msg["role"] == "assistant":
            show_assistant_extras(msg)


# --- New question ------------------------------------------------------------
question = st.chat_input("Ask about your data...")
if not question and "pending_question" in st.session_state:
    question = st.session_state.pop("pending_question")

if question:
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)

    with st.chat_message("assistant"):
        start = time.time()
        try:
            with st.spinner("Writing the query..."):
                result = agent.ask(question)
            # Stream the answer word by word (or show the instant answer).
            st.write_stream(agent.stream_answer(result))
            msg = {
                "role": "assistant",
                "content": result.answer,
                "sql": result.sql,
                "table": result.table,
                "attempts": result.attempts,
            }
        except llm.OllamaError as e:
            msg = {"role": "assistant", "content": f"⚠️ {e}"}
            st.markdown(msg["content"])
        except Exception as e:
            msg = {"role": "assistant", "content": f"⚠️ Something went wrong: {e}"}
            st.markdown(msg["content"])

        msg["seconds"] = time.time() - start
        show_assistant_extras(msg)
    st.session_state.messages.append(msg)
