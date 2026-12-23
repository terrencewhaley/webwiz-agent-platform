"""A fake Claude client for tests: scripted responses, no network, no cost."""

from types import SimpleNamespace


def text_block(text: str):
    return SimpleNamespace(type="text", text=text)


def thinking_block():
    return SimpleNamespace(type="thinking", thinking="")  # no .text, like the real thing


def tool_use_block(id: str, name: str, input: dict):
    return SimpleNamespace(type="tool_use", id=id, name=name, input=input)


def make_response(blocks, *, stop_reason="end_turn", input_tokens=200, output_tokens=40):
    return SimpleNamespace(
        content=blocks,
        stop_reason=stop_reason,
        usage=SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens),
    )


class FakeMessages:
    """`responses` is one response or a list used in order. An Exception is raised."""

    def __init__(self, responses):
        self.responses = list(responses) if isinstance(responses, list) else [responses]
        self.calls: list[dict] = []

    async def create(self, **kwargs):
        # Snapshot the message list as it is NOW. The real SDK serializes at call time;
        # keeping a live reference would let later appends rewrite recorded history.
        if "messages" in kwargs:
            kwargs = {**kwargs, "messages": list(kwargs["messages"])}
        self.calls.append(kwargs)
        item = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if isinstance(item, Exception):
            raise item
        return item


class FakeClient:
    def __init__(self, responses):
        self.messages = FakeMessages(responses)
