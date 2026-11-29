"""Thin helpers around the local Ollama server, shared by agent.py and classify.py."""
from functools import lru_cache
from typing import Any

import ollama

from config import OLLAMA_HOST


@lru_cache(maxsize=1)
def get_client() -> ollama.Client:
    return ollama.Client(host=OLLAMA_HOST)


def is_retryable(e: Exception) -> bool:
    """Server busy / transient errors are worth retrying; a missing model is not."""
    if isinstance(e, ollama.ResponseError):
        return e.status_code in (429, 500, 502, 503)
    return isinstance(e, (ConnectionError, TimeoutError))


def to_ollama_tools(schemas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Our tool schemas ({name, description, input_schema}) -> Ollama/OpenAI tool format."""
    return [{"type": "function",
             "function": {"name": s["name"], "description": s["description"],
                          "parameters": s["input_schema"]}}
            for s in schemas]


def total_tokens(resp: ollama.ChatResponse) -> int:
    return int(resp.prompt_eval_count or 0) + int(resp.eval_count or 0)
