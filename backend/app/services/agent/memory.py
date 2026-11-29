"""Context management for the chat agent, the way Claude Code does it.

`ContextManager` is a pydantic-ai capability with two jobs:

1. Clear old tool results (every request). Results from before the last
   `KEEP_TURNS` user turns become a one-line stub. The model already used
   them, and can call the tool again. Cheap, and it keeps most chats small.
2. Compact when nearly full. When the last response used more than
   `COMPACT_AT` of the context window (or the provider says it overflowed),
   it asks for compaction, and `compact_history` replaces everything before
   the last `KEEP_TURNS` turns with a model-written summary (`CompactionPart`).

Both changes go into the persistent history, so the saved conversation shrinks
too, and the summary is written once, not on every request.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from typing import Any

from pydantic_ai import Agent, RunContext
from pydantic_ai.capabilities import AbstractCapability, CompactionRequest, CompactionResult
from pydantic_ai.messages import (
    CompactionPart,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
    post_compaction_window,
)
from pydantic_ai.models import ModelRequestContext
from pydantic_ai.usage import RequestUsage

from app.logging import get_logger

logger = get_logger(__name__)

KEEP_TURNS = 2
COMPACT_AT = 0.7
CLEARED = "[Older tool result cleared to save context. Call the tool again if you need it.]"

SUMMARY_INSTRUCTIONS = """\
Summarize this earlier part of a conversation between a user and Archiva, a document \
assistant, so the conversation can continue without it. Keep: what the user asked and wants, \
facts and numbers found (with their source file and page/line), file paths that matter, \
decisions, and open questions. Drop tool chatter and anything already resolved. Write plain \
notes, under 400 words.\
"""


def _user_turn_starts(messages: list[ModelMessage]) -> list[int]:
    return [
        i
        for i, m in enumerate(messages)
        if isinstance(m, ModelRequest) and any(isinstance(p, UserPromptPart) for p in m.parts)
    ]


def clear_old_tool_results(
    messages: list[ModelMessage], keep_turns: int = KEEP_TURNS
) -> list[ModelMessage]:
    starts = _user_turn_starts(messages)
    if len(starts) <= keep_turns:
        return messages
    cutoff = starts[-keep_turns]
    out: list[ModelMessage] = []
    for i, msg in enumerate(messages):
        if (
            i < cutoff
            and isinstance(msg, ModelRequest)
            and any(isinstance(p, ToolReturnPart) and p.content != CLEARED for p in msg.parts)
        ):
            parts = [
                dataclasses.replace(p, content=CLEARED) if isinstance(p, ToolReturnPart) else p
                for p in msg.parts
            ]
            msg = dataclasses.replace(msg, parts=parts)
        out.append(msg)
    return out


def _render(messages: list[ModelMessage]) -> str:
    """Plain-text transcript for the summarizer."""
    lines: list[str] = []
    for m in messages:
        for p in m.parts:
            if isinstance(p, UserPromptPart):
                lines.append(
                    f"USER: {p.content if isinstance(p.content, str) else '[non-text content]'}"
                )
            elif isinstance(p, CompactionPart) and p.content:
                lines.append(f"EARLIER SUMMARY: {p.content}")
            elif isinstance(p, TextPart) and isinstance(m, ModelResponse):
                lines.append(f"ASSISTANT: {p.content}")
            elif isinstance(p, ToolCallPart):
                lines.append(f"TOOL CALL {p.tool_name}: {p.args_as_json_str()[:300]}")
            elif isinstance(p, ToolReturnPart):
                lines.append(f"TOOL RESULT {p.tool_name}: {str(p.content)[:1500]}")
    return "\n".join(lines)


async def _summarize(model: Any, older: list[ModelMessage]) -> tuple[str, RequestUsage]:
    summarizer = Agent(model, instructions=SUMMARY_INSTRUCTIONS)
    result = await summarizer.run(_render(older))
    usage = result.usage
    return result.output, RequestUsage(
        input_tokens=usage.input_tokens, output_tokens=usage.output_tokens
    )


@dataclass
class ContextManager(AbstractCapability[Any]):
    keep_turns: int = KEEP_TURNS
    compact_at: float = COMPACT_AT

    async def before_model_request(
        self,
        ctx: RunContext[Any],
        request_context: ModelRequestContext,
    ) -> ModelRequestContext:
        cleared = clear_old_tool_results(list(request_context.messages), self.keep_turns)
        request_context.messages = cleared
        ctx.messages[:] = clear_old_tool_results(list(ctx.messages), self.keep_turns)
        used = ctx.context_window_used
        if used is not None and used > self.compact_at and self._still_full(ctx, cleared):
            ctx.request_compaction(reason="threshold")
        return request_context

    def _still_full(self, ctx: RunContext[Any], messages: list[ModelMessage]) -> bool:
        """`context_window_used` is measured at the last response, so right after a
        compaction it is stale. Confirm with a rough size estimate of what will be sent."""
        window = getattr(ctx.model, "context_window", None)
        if not window:
            return True
        chars = len(_render(post_compaction_window(messages)))
        return chars / 4 / window > self.compact_at * 0.8

    async def compact_history(
        self,
        ctx: RunContext[Any],
        request: CompactionRequest,
    ) -> CompactionResult | None:
        messages = request.messages
        starts = _user_turn_starts(messages)
        if len(starts) <= self.keep_turns:
            return None
        cutoff = starts[-self.keep_turns]
        older, kept = list(messages[:cutoff]), []
        # An earlier summary can be merged into a kept user message: fold it into
        # this summary, since the new part must be the latest CompactionPart.
        for msg in messages[cutoff:]:
            earlier = [p for p in msg.parts if isinstance(p, CompactionPart)]
            if earlier:
                older.append(ModelRequest(parts=earlier))
                msg = dataclasses.replace(
                    msg,
                    parts=[p for p in msg.parts if not isinstance(p, CompactionPart)],
                )
            kept.append(msg)
        try:
            summary, usage = await _summarize(request.conversation_request.model, older)
        except Exception as exc:  # never fail the user's request over a summary
            logger.warning("history_summary_failed", error=str(exc))
            return None
        logger.info(
            "history_compacted", reason=request.reason, summarized=len(older), kept=len(kept)
        )
        part = CompactionPart(content=summary)
        return CompactionResult(
            messages=[ModelRequest(parts=[part]), *kept],
            part=part,
            handler="archiva-summary",
            usage=usage,
        )
