"""
Ask questions in the terminal, without the web page. Handy for testing.

    python ask_cli.py                      (interactive, type 'exit' to quit)
    python ask_cli.py "How many customers per state?"
"""

import sys
import time

import llm
from agent import SQLAgent


def print_result(agent, result, start):
    print("\nSQL:\n" + (result.sql or "(none)"))
    if result.table is not None:
        print("\nResult:")
        print(result.table.head(20).to_string(index=False))
    print("\nAnswer: ", end="", flush=True)
    for piece in agent.stream_answer(result):  # words appear as they're written
        print(piece, end="", flush=True)
    print(f"\n(tries: {len(result.attempts)}, {time.time() - start:.1f} s)\n")


def main():
    problem = llm.check_ollama()
    if problem:
        print(problem)
        return

    agent = SQLAgent()
    print("Loading the model ...")
    agent.warm_up()

    if len(sys.argv) > 1:  # question given on the command line
        start = time.time()
        print_result(agent, agent.ask(" ".join(sys.argv[1:])), start)
        return

    while True:
        question = input("Question> ").strip()
        if question.lower() in ("exit", "quit", ""):
            break
        start = time.time()
        print_result(agent, agent.ask(question), start)


if __name__ == "__main__":
    main()
