"""The chat agent: one turn of conversation, streamed as SSE events.

Model memory is a pydantic-ai `Conversation` (exact messages, compaction
summaries, usage), saved on each assistant message. The next turn loads the
latest one, so there is no separate cache to drift out of sync, and
truncating a chat (edit and resend) rolls the model's memory back with it.

The `agent_messages` rows (user / tool_call / tool_result / assistant) are
what the UI shows.
"""

from __future__ import annotations

import dataclasses
import json
import uuid
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field

import asyncpg
from pydantic_ai import (
    Agent,
    AgentRunResultEvent,
    FunctionToolCallEvent,
    FunctionToolResultEvent,
    PartDeltaEvent,
    PartStartEvent,
    TextPart,
    TextPartDelta,
    ThinkingPart,
    ThinkingPartDelta,
)
from pydantic_ai.capabilities import RetryOnModelErrors
from pydantic_ai.conversation import Conversation, ConversationTypeAdapter
from pydantic_ai.exceptions import (
    ModelAuthenticationError,
    ModelConnectionError,
    ModelContextWindowExceededError,
    ModelRateLimitError,
    UsageLimitExceeded,
)
from pydantic_ai.messages import CompactionStartEvent, post_compaction_window
from pydantic_ai.usage import UsageLimits

from app.database import get_pool
from app.logging import get_logger
from app.models.agent import (
    ContextLocation,
    DoneEvent,
    ErrorEvent,
    MessageRole,
    SessionCreatedEvent,
    SSEEventType,
    StatusEvent,
    TextDeltaEvent,
    ThinkingDeltaEvent,
    ToolCallResultEvent,
    ToolCallStartEvent,
    TurnUsage,
)
from app.models.workspace import WorkspaceSettingsModel
from app.repositories.agent import AgentRepository
from app.repositories.ai_model import AIModelRepository
from app.services.agent.context import STABLE_INSTRUCTIONS, build_dynamic_context
from app.services.agent.memory import ContextManager
from app.services.agent.tools import ALL_TOOLS, AgentDeps
from app.services.ai.bridge import offline_reason
from app.services.ai.models import context_window, model_from_row, thinking_settings

logger = get_logger(__name__)

_TOOL_STATUS = {
    "ls": "Looking through folders…",
    "outline": "Checking the file…",
    "grep": "Searching documents…",
    "read": "Reading…",
    "query_table": "Querying the table…",
    "calculate": "Calculating…",
    "research": "Researching across files…",
}

LIMITS = UsageLimits(request_limit=30, tool_calls_limit=60)

agent = Agent(
    deps_type=AgentDeps,
    instructions=STABLE_INSTRUCTIONS,
    tools=ALL_TOOLS,
    capabilities=[ContextManager(), RetryOnModelErrors()],
    retries=3,
)


@dataclass
class SSEEvent:
    event: SSEEventType
    data: dict = field(default_factory=dict)


def _error(message: str) -> SSEEvent:
    return SSEEvent(SSEEventType.ERROR, ErrorEvent(message=message).model_dump())


async def run_agent(
    conn: asyncpg.Connection,
    workspace_id: uuid.UUID,
    user_id: str,
    user_message: str,
    session_id: uuid.UUID | None = None,
    context_location: ContextLocation | None = None,
    ws_row: asyncpg.Record | None = None,
) -> AsyncGenerator[SSEEvent, None]:
    repo = AgentRepository(conn)

    if ws_row is None:
        ws_row = await conn.fetchrow("SELECT * FROM workspaces WHERE id = $1", workspace_id)
    settings_raw = ws_row["settings"]
    if isinstance(settings_raw, str):
        settings_raw = json.loads(settings_raw)
    agent_settings = WorkspaceSettingsModel.model_validate(settings_raw).agent

    if not agent_settings.model_id:
        yield _error("No chat model is set. Add one in Settings > AI Models.")
        return
    try:
        model_row = await AIModelRepository(conn).get_for_workspace(
            uuid.UUID(agent_settings.model_id),
            workspace_id,
        )
    except ValueError:
        model_row = None
    if not model_row:
        yield _error(
            "The chat model in Settings no longer exists. Pick another in Settings > AI Models."
        )
        return

    # Session: create, or claim an existing one (one answer at a time per chat).
    is_new = session_id is None
    if is_new:
        ctx_dict = context_location.model_dump() if context_location else None
        session_id = (await repo.create_session(workspace_id, user_id, context_location=ctx_dict))[
            "id"
        ]
        await repo.claim_session(session_id, workspace_id)
    elif not await repo.claim_session(session_id, workspace_id):
        exists = await repo.get_session(session_id, workspace_id)
        yield _error(
            "This chat is still answering. Wait for it to finish." if exists else "Chat not found."
        )
        return

    try:
        stored = await repo.get_latest_conversation(session_id)
        conversation = ConversationTypeAdapter.validate_json(stored) if stored else None

        await repo.add_message(session_id, MessageRole.USER, content=user_message)
        title = None
        if is_new:
            title = _title(user_message)
            await repo.update_session_title(session_id, workspace_id, title)
        yield SSEEvent(
            SSEEventType.SESSION_CREATED,
            SessionCreatedEvent(
                session_id=str(session_id),
                title=title,
            ).model_dump(),
        )

        model = model_from_row(model_row)
        settings = thinking_settings(
            model_row,
            agent_settings.thinking_enabled,
            agent_settings.thinking_budget,
        )
        window = context_window(model)
        deps = AgentDeps(
            pool=get_pool(),
            workspace_id=workspace_id,
            user_id=user_id,
            model=model,
            model_settings=settings,
            # ~12% of the window per tool result, between 4k and 24k chars.
            max_result_chars=max(4_000, min(24_000, int(window * 4 * 0.12))),
        )
        dynamic = await build_dynamic_context(conn, workspace_id, ws_row, context_location)

        full_text = ""
        full_thinking = ""
        result = None
        async with agent.run_stream_events(
            user_message,
            model=model,
            model_settings=settings,
            conversation=conversation,
            deps=deps,
            instructions=dynamic,
            usage_limits=LIMITS,
        ) as events:
            async for event in events:
                if isinstance(event, PartStartEvent):
                    if isinstance(event.part, TextPart) and event.part.content:
                        full_text += event.part.content
                        yield SSEEvent(
                            SSEEventType.TEXT_DELTA,
                            TextDeltaEvent(content=event.part.content).model_dump(),
                        )
                    elif isinstance(event.part, ThinkingPart) and event.part.content:
                        full_thinking += event.part.content
                        yield SSEEvent(
                            SSEEventType.THINKING_DELTA,
                            ThinkingDeltaEvent(content=event.part.content).model_dump(),
                        )
                elif isinstance(event, PartDeltaEvent):
                    if isinstance(event.delta, TextPartDelta) and event.delta.content_delta:
                        full_text += event.delta.content_delta
                        yield SSEEvent(
                            SSEEventType.TEXT_DELTA,
                            TextDeltaEvent(content=event.delta.content_delta).model_dump(),
                        )
                    elif isinstance(event.delta, ThinkingPartDelta) and event.delta.content_delta:
                        full_thinking += event.delta.content_delta
                        yield SSEEvent(
                            SSEEventType.THINKING_DELTA,
                            ThinkingDeltaEvent(content=event.delta.content_delta).model_dump(),
                        )
                elif isinstance(event, FunctionToolCallEvent):
                    part = event.part
                    args = part.args_as_dict()
                    yield SSEEvent(
                        SSEEventType.STATUS,
                        StatusEvent(
                            text=_TOOL_STATUS.get(part.tool_name, "Working…"),
                        ).model_dump(),
                    )
                    yield SSEEvent(
                        SSEEventType.TOOL_CALL_START,
                        ToolCallStartEvent(
                            id=part.tool_call_id,
                            name=part.tool_name,
                            arguments=args,
                        ).model_dump(),
                    )
                    await repo.add_message(
                        session_id,
                        MessageRole.TOOL_CALL,
                        tool_name=part.tool_name,
                        tool_args=args,
                        tool_call_id=part.tool_call_id,
                    )
                elif isinstance(event, FunctionToolResultEvent):
                    part = event.part
                    output = {"output": part.model_response_str()}
                    yield SSEEvent(
                        SSEEventType.TOOL_CALL_RESULT,
                        ToolCallResultEvent(
                            id=part.tool_call_id,
                            name=part.tool_name,
                            result=output,
                        ).model_dump(),
                    )
                    await repo.add_message(
                        session_id,
                        MessageRole.TOOL_RESULT,
                        tool_name=part.tool_name,
                        tool_result=output,
                        tool_call_id=part.tool_call_id,
                    )
                elif isinstance(event, CompactionStartEvent):
                    yield SSEEvent(
                        SSEEventType.STATUS,
                        StatusEvent(
                            text="Summarizing earlier conversation…",
                        ).model_dump(),
                    )
                elif isinstance(event, AgentRunResultEvent):
                    result = event.result

        snapshot = _snapshot(result.conversation) if result else None
        msg_row = await repo.add_message(
            session_id,
            MessageRole.ASSISTANT,
            content=full_text,
            thinking=full_thinking or None,
            conversation=snapshot,
        )
        if result:
            usage = result.usage
            logger.info(
                "agent_turn_done",
                session_id=str(session_id),
                requests=usage.requests,
                tool_calls=usage.tool_calls,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
            )
        yield SSEEvent(
            SSEEventType.DONE,
            DoneEvent(
                session_id=str(session_id),
                message_id=str(msg_row["id"]),
                usage=TurnUsage(
                    requests=result.usage.requests,
                    tool_calls=result.usage.tool_calls,
                    input_tokens=result.usage.input_tokens,
                    output_tokens=result.usage.output_tokens,
                )
                if result
                else None,
            ).model_dump(),
        )

    except Exception as exc:
        logger.exception("agent_run_error", error=str(exc))
        yield _error(_friendly_error(exc, model_row["provider"]))
    finally:
        try:
            await repo.release_session(session_id)
        except Exception:
            logger.warning("failed_to_release_session", session_id=str(session_id))


def _snapshot(conversation: Conversation) -> str:
    """Serialize what the model will see next turn. The library keeps history from before
    a compaction for auditing; we drop it so saved chats stay small."""
    window = post_compaction_window(conversation.messages)
    if len(window) < len(conversation.messages):
        conversation = dataclasses.replace(conversation, messages=window, new_message_index=0)
    return ConversationTypeAdapter.dump_json(conversation).decode()


def _friendly_error(exc: Exception, provider: str) -> str:
    if reason := offline_reason(exc):
        return reason
    if isinstance(exc, ModelAuthenticationError):
        return "The AI provider rejected the API key. Check it in Settings > AI Models."
    if isinstance(exc, ModelConnectionError):
        return f"Can't reach {provider}. Is it running, and is the URL right?"
    if isinstance(exc, ModelRateLimitError):
        return f"{provider} is rate-limiting requests. Wait a moment and try again."
    if isinstance(exc, ModelContextWindowExceededError):
        return "This chat is too long for the model, even after summarizing. Start a new chat."
    if isinstance(exc, UsageLimitExceeded):
        return "Stopped: this question needed too many steps. Try a narrower question."
    return f"The AI request failed: {str(exc)[:200]}"


def _title(message: str) -> str:
    title = " ".join(message.split())
    return title if len(title) <= 60 else title[:57] + "..."
