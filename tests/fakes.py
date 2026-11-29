"""A scripted stand-in for anthropic.Anthropic so loop logic is tested offline."""
from types import SimpleNamespace as NS
from typing import Any


def text(t: str) -> NS:
    return NS(type="text", text=t)


def tool_use(name: str, args: dict[str, Any], id_: str = "tu_1") -> NS:
    return NS(type="tool_use", name=name, input=args, id=id_)


def response(content: list[NS], stop_reason: str = "end_turn") -> NS:
    return NS(content=content, stop_reason=stop_reason,
              usage=NS(input_tokens=10, output_tokens=5))


class FakeClient:
    def __init__(self, responses: list[NS]):
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []
        self.messages = self

    def create(self, **kwargs: Any) -> NS:
        self.calls.append(kwargs)
        return self._responses.pop(0)
