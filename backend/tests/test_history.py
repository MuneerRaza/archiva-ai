from typing import Any

from pydantic_ai.messages import ModelRequest, ModelResponse, ToolCallPart, ToolReturnPart

from app.models.agent import MessageRole
from app.services.agent.core import _build_message_history


def row(role: MessageRole, **kw: Any) -> dict[str, Any]:
    base = {"role": role, "content": None, "tool_name": None, "tool_args": None,
            "tool_result": None, "tool_call_id": None}
    return base | kw


def _pairs(history: list) -> list[tuple[str, str]]:
    """(call tool_name+args, result content) for every call, via ids."""
    out = []
    for i, msg in enumerate(history):
        if isinstance(msg, ModelResponse) and isinstance(msg.parts[0], ToolCallPart):
            returns = {p.tool_call_id: p for p in history[i + 1].parts if isinstance(p, ToolReturnPart)}
            for call in msg.parts:
                out.append((f"{call.tool_name}:{call.args}", returns[call.tool_call_id].content))
    return out


def test_parallel_calls_pair_by_id() -> None:
    rows = [
        row(MessageRole.USER, content="compare"),
        row(MessageRole.TOOL_CALL, tool_name="read", tool_args={"id": "a"}, tool_call_id="c1"),
        row(MessageRole.TOOL_CALL, tool_name="read", tool_args={"id": "b"}, tool_call_id="c2"),
        row(MessageRole.TOOL_RESULT, tool_name="read", tool_result={"output": "B"}, tool_call_id="c2"),
        row(MessageRole.TOOL_RESULT, tool_name="read", tool_result={"output": "A"}, tool_call_id="c1"),
        row(MessageRole.ASSISTANT, content="done"),
    ]
    h = _build_message_history(rows)
    assert _pairs(h) == [("read:{'id': 'a'}", '{"output": "A"}'), ("read:{'id': 'b'}", '{"output": "B"}')]
    assert isinstance(h[-1], ModelResponse)


def test_legacy_rows_without_ids_pair_by_name() -> None:
    rows = [
        row(MessageRole.USER, content="q"),
        row(MessageRole.TOOL_CALL, tool_name="search", tool_args='{"q": "x"}'),
        row(MessageRole.TOOL_CALL, tool_name="read", tool_args={"id": "a"}),
        row(MessageRole.TOOL_RESULT, tool_name="search", tool_result={"output": "S"}),
        row(MessageRole.TOOL_RESULT, tool_name="read", tool_result='{"output": "R"}'),
    ]
    assert _pairs(_build_message_history(rows)) == [
        ("search:{'q': 'x'}", '{"output": "S"}'),
        ("read:{'id': 'a'}", '{"output": "R"}'),
    ]


def test_every_call_gets_a_result() -> None:
    rows = [
        row(MessageRole.USER, content="q"),
        row(MessageRole.TOOL_CALL, tool_name="read", tool_args={}, tool_call_id="c1"),
        row(MessageRole.TOOL_RESULT, tool_name="other", tool_result={"x": 1}, tool_call_id="zz"),
    ]
    h = _build_message_history(rows)
    assert _pairs(h) == [("read:{}", "(no result recorded)")]


def test_history_starts_with_user_turn() -> None:
    rows = [
        row(MessageRole.TOOL_RESULT, tool_name="read", tool_result={"x": 1}),
        row(MessageRole.ASSISTANT, content="tail of an old turn"),
        row(MessageRole.USER, content="hi"),
        row(MessageRole.ASSISTANT, content="hello"),
    ]
    h = _build_message_history(rows)
    assert isinstance(h[0], ModelRequest)
    assert len(h) == 2
