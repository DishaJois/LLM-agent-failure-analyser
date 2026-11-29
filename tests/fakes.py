"""A scripted stand-in for genai.Client so loop logic is tested offline.

Responses are real google.genai types, so .function_calls etc. behave as in production.
"""
from typing import Any

from google.genai import types


def text(t: str) -> types.Part:
    return types.Part(text=t)


def tool_use(name: str, args: dict[str, Any], id_: str = "call_1") -> types.Part:
    return types.Part(function_call=types.FunctionCall(name=name, args=args, id=id_))


def response(parts: list[types.Part], finish: str = "STOP") -> types.GenerateContentResponse:
    return types.GenerateContentResponse(
        candidates=[types.Candidate(content=types.Content(role="model", parts=parts),
                                    finish_reason=finish)],
        usage_metadata=types.GenerateContentResponseUsageMetadata(total_token_count=15),
        model_version="fake-model-001",
    )


class FakeClient:
    def __init__(self, responses: list[types.GenerateContentResponse]):
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []
        self.models = self

    def generate_content(self, **kwargs: Any) -> types.GenerateContentResponse:
        # copy contents: the agent keeps appending to the same list
        self.calls.append({**kwargs, "contents": list(kwargs.get("contents") or [])}
                          if isinstance(kwargs.get("contents"), list) else kwargs)
        return self._responses.pop(0)
