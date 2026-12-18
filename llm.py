"""
Talking to the local model through Ollama's HTTP API.

Ollama runs on your PC at http://localhost:11434, so nothing leaves your
computer. We use the plain `requests` library, no extra AI frameworks.

Speed tips used here:
- keep_alive keeps the model in GPU memory between questions, so it isn't
  reloaded every time (loading takes several seconds).
- Every request uses exactly the same options (num_ctx etc.). Changing them
  makes Ollama reload the model.
- Ollama remembers the start of the last prompt. When the next prompt starts
  with the same text (our long table description), it skips re-reading it.
"""

import json

import requests

import config


class OllamaError(Exception):
    """Raised when Ollama is not running or the model is missing."""


def _payload(messages: list[dict], stream: bool, max_tokens: int | None = None) -> dict:
    """The request body. Kept in one place so every call uses the same options."""
    options = {
        "temperature": config.TEMPERATURE,
        "num_ctx": config.CONTEXT_SIZE,  # room for the table description
    }
    if max_tokens is not None:
        options["num_predict"] = max_tokens  # stop after this many tokens
    return {
        "model": config.MODEL_NAME,
        "messages": messages,
        "stream": stream,
        "keep_alive": config.KEEP_ALIVE,  # keep the model loaded
        "options": options,
    }


def _post(payload: dict, stream: bool = False) -> requests.Response:
    try:
        response = requests.post(f"{config.OLLAMA_URL}/api/chat", json=payload,
                                 timeout=config.REQUEST_TIMEOUT, stream=stream)
    except requests.ConnectionError:
        raise OllamaError(
            "Can't reach Ollama. Is it running? Start the Ollama app, "
            "or run `ollama serve` in a terminal."
        )
    if response.status_code == 404:
        raise OllamaError(
            f"Model '{config.MODEL_NAME}' not found. "
            f"Run: ollama pull {config.MODEL_NAME}"
        )
    response.raise_for_status()
    return response


def chat(messages: list[dict], max_tokens: int | None = None) -> str:
    """Send a conversation to the model and return its whole reply as text.

    `messages` is a list like:
        [{"role": "system", "content": "You are ..."},
         {"role": "user",   "content": "How many customers?"}]
    """
    response = _post(_payload(messages, False, max_tokens))
    return response.json()["message"]["content"]


def chat_stream(messages: list[dict], max_tokens: int | None = None):
    """Like chat(), but gives the reply piece by piece as it is written,
    so the user sees text appear right away (use it in a for loop)."""
    response = _post(_payload(messages, True, max_tokens), stream=True)
    for line in response.iter_lines():
        if not line:
            continue
        chunk = json.loads(line)
        piece = chunk.get("message", {}).get("content", "")
        if piece:
            yield piece
        if chunk.get("done"):
            break


def warm_up(system_prompt: str) -> None:
    """Load the model and let it read the table description once, in advance.

    Asks for just 1 token, so it's quick. Afterwards the first real question
    is fast, because the model is loaded and the long description is cached.
    """
    chat([{"role": "system", "content": system_prompt},
          {"role": "user", "content": "Ready?"}], max_tokens=1)


def check_ollama() -> str | None:
    """Return None if Ollama is running and has our model, else a problem text."""
    try:
        r = requests.get(f"{config.OLLAMA_URL}/api/tags", timeout=5)
        r.raise_for_status()
    except requests.RequestException:
        return "Ollama is not running. Start the Ollama app (or run `ollama serve`)."

    installed = [m["name"] for m in r.json().get("models", [])]
    wanted = config.MODEL_NAME
    # "qwen2.5-coder:7b" may be listed exactly; a name with no tag means ":latest"
    if wanted not in installed and f"{wanted}:latest" not in installed:
        return f"Model '{wanted}' is not installed. Run: ollama pull {wanted}"
    return None
