"""A scripted stand-in for ollama.Client so loop logic is tested offline.

Responses are real ollama types, so attribute access behaves as in production.
"""
from typing import Any

from ollama import ChatResponse, Message


def call(name: str, args: Any) -> Message.ToolCall:
    return Message.ToolCall(function=Message.ToolCall.Function(name=name, arguments=args))


def response(content: str = "", calls: list[Message.ToolCall] | None = None,
             done_reason: str = "stop") -> ChatResponse:
    return ChatResponse(
        model="fake", done=True, done_reason=done_reason,
        prompt_eval_count=10, eval_count=5,
        message=Message(role="assistant", content=content, tool_calls=calls or None),
    )


class FakeClient:
    def __init__(self, responses: list[ChatResponse]):
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def chat(self, **kwargs: Any) -> ChatResponse:
        # copy messages: the agent keeps appending to the same list
        self.calls.append({**kwargs, "messages": list(kwargs.get("messages") or [])})
        return self._responses.pop(0)
