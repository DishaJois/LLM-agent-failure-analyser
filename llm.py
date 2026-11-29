"""Thin helpers around the google-genai SDK, shared by agent.py and classify.py."""
from functools import lru_cache
from typing import Any

from google import genai
from google.genai import errors, types

import config  # noqa: F401 - loads .env before the client reads GEMINI_API_KEY


@lru_cache(maxsize=1)
def get_client() -> genai.Client:
    return genai.Client()


def is_retryable(e: Exception) -> bool:
    """Rate limits (429) and server errors (5xx) are worth retrying."""
    return isinstance(e, errors.APIError) and (e.code == 429 or (e.code or 0) >= 500)


def to_declarations(schemas: list[dict[str, Any]]) -> list[types.FunctionDeclaration]:
    """Our tool schemas ({name, description, input_schema}) -> Gemini declarations."""
    return [types.FunctionDeclaration(name=s["name"], description=s["description"],
                                      parameters_json_schema=s["input_schema"])
            for s in schemas]


def response_text(resp: types.GenerateContentResponse) -> str:
    """Visible text of the first candidate (thought summaries excluded)."""
    if not resp.candidates or not resp.candidates[0].content:
        return ""
    parts = resp.candidates[0].content.parts or []
    return "".join(p.text for p in parts if p.text and not p.thought).strip()


def finish_reason(resp: types.GenerateContentResponse) -> str:
    if resp.candidates and resp.candidates[0].finish_reason:
        return str(resp.candidates[0].finish_reason.value
                   if hasattr(resp.candidates[0].finish_reason, "value")
                   else resp.candidates[0].finish_reason)
    fb = resp.prompt_feedback
    return f"BLOCKED:{fb.block_reason}" if fb and fb.block_reason else "NO_CANDIDATES"


def total_tokens(resp: types.GenerateContentResponse) -> int:
    u = resp.usage_metadata
    return int(u.total_token_count or 0) if u else 0
