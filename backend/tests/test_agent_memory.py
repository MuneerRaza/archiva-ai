from types import SimpleNamespace

from pydantic_ai.messages import (
    CompactionPart,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.test import TestModel

from app.services.agent import memory


def _turn(q: str, tool_out: str, answer: str) -> list:
    return [
        ModelRequest(parts=[UserPromptPart(content=q)]),
        ModelResponse(parts=[ToolCallPart(tool_name="read", args={"path": "/a"}, tool_call_id=q)]),
        ModelRequest(parts=[ToolReturnPart(tool_name="read", content=tool_out, tool_call_id=q)]),
        ModelResponse(parts=[TextPart(content=answer)]),
    ]


def _returns(messages: list) -> list[str]:
    return [p.content for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]


def test_clears_only_old_tool_results() -> None:
    history = (
        _turn("q1", "BIG OLD TEXT", "a1") + _turn("q2", "mid", "a2") + _turn("q3", "new", "a3")
    )
    out = memory.clear_old_tool_results(history, keep_turns=2)
    assert _returns(out) == [memory.CLEARED, "mid", "new"]
    assert _returns(history) == ["BIG OLD TEXT", "mid", "new"]  # input not mutated
    assert len(out) == len(history)


def test_short_history_untouched() -> None:
    history = _turn("q1", "x", "a1")
    assert memory.clear_old_tool_results(history) is history


async def test_compact_history_summarizes_older_turns() -> None:
    history = _turn("q1", "a", "a1") + _turn("q2", "b", "a2") + _turn("q3", "c", "a3")
    request = SimpleNamespace(
        messages=history,
        reason="threshold",
        conversation_request=SimpleNamespace(model=TestModel(custom_output_text="SUMMARY")),
    )
    result = await memory.ContextManager().compact_history(SimpleNamespace(), request)
    assert result is not None and result.part.content == "SUMMARY"
    assert result.messages[0].parts[0] is result.part
    assert result.messages[1:] == history[4:]  # last 2 turns kept as they were


async def test_second_compaction_folds_earlier_summary() -> None:
    """The earlier summary got merged into a kept user message: it must not stay there."""
    merged = ModelRequest(parts=[CompactionPart(content="OLD"), UserPromptPart(content="q2")])
    history = [
        merged,
        *_turn("q2", "b", "a2")[1:],
        *_turn("q3", "c", "a3"),
        *_turn("q4", "d", "a4"),
    ]
    request = SimpleNamespace(
        messages=history,
        reason="threshold",
        conversation_request=SimpleNamespace(model=TestModel(custom_output_text="NEW")),
    )
    result = await memory.ContextManager().compact_history(SimpleNamespace(), request)
    parts = [p for m in result.messages for p in m.parts if isinstance(p, CompactionPart)]
    assert parts == [result.part] and result.part.content == "NEW"


async def test_compact_history_skips_short_chats() -> None:
    request = SimpleNamespace(
        messages=_turn("q1", "a", "a1"),
        reason="threshold",
        conversation_request=SimpleNamespace(model=TestModel()),
    )
    assert await memory.ContextManager().compact_history(SimpleNamespace(), request) is None
