"""Repository for agent sessions and messages."""

import json
import uuid

import asyncpg

from app.models.agent import MessageRole
from app.repositories.base import BaseRepository

# Everything but the (large) conversation snapshot.
_MESSAGE_COLUMNS = (
    "id, session_id, role, content, tool_name, tool_args, tool_result, "
    "token_count, thinking, tool_call_id, created_at"
)


class AgentRepository(BaseRepository):

    # ----- Sessions -----

    async def create_session(
        self,
        workspace_id: uuid.UUID,
        user_id: str,
        title: str | None = None,
        context_location: dict | None = None,
    ) -> asyncpg.Record:
        return await self._conn.fetchrow(
            """
            INSERT INTO agent_sessions (workspace_id, user_id, title, context_location)
            VALUES ($1, $2::uuid, $3, $4::jsonb)
            RETURNING *
            """,
            workspace_id,
            user_id,
            title,
            json.dumps(context_location) if context_location else None,
        )

    async def get_session(
        self, session_id: uuid.UUID, workspace_id: uuid.UUID,
    ) -> asyncpg.Record | None:
        return await self._conn.fetchrow(
            """
            SELECT * FROM agent_sessions
            WHERE id = $1 AND workspace_id = $2
            """,
            session_id,
            workspace_id,
        )

    async def list_sessions(
        self,
        workspace_id: uuid.UUID,
        user_id: str,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[asyncpg.Record], int]:
        rows = await self._conn.fetch(
            """
            SELECT *, COUNT(*) OVER() AS _total
            FROM agent_sessions
            WHERE workspace_id = $1 AND user_id = $2::uuid
            ORDER BY updated_at DESC
            LIMIT $3 OFFSET $4
            """,
            workspace_id,
            user_id,
            limit,
            offset,
        )
        total = rows[0]["_total"] if rows else 0
        return rows, total

    async def update_session_title(
        self, session_id: uuid.UUID, workspace_id: uuid.UUID, title: str,
    ) -> asyncpg.Record | None:
        return await self._conn.fetchrow(
            """
            UPDATE agent_sessions SET title = $3
            WHERE id = $1 AND workspace_id = $2
            RETURNING *
            """,
            session_id,
            workspace_id,
            title,
        )

    async def claim_session(self, session_id: uuid.UUID, workspace_id: uuid.UUID) -> bool:
        """Mark a chat as answering. False if it doesn't exist or is already answering."""
        return await self._conn.fetchval(
            """
            UPDATE agent_sessions SET status = 'streaming', updated_at = NOW()
            WHERE id = $1 AND workspace_id = $2 AND status <> 'streaming'
            RETURNING TRUE
            """,
            session_id,
            workspace_id,
        ) or False

    async def release_session(self, session_id: uuid.UUID) -> None:
        await self._conn.execute(
            "UPDATE agent_sessions SET status = 'idle' WHERE id = $1", session_id,
        )

    async def get_latest_conversation(self, session_id: uuid.UUID) -> str | None:
        """The model's memory for the next turn: the newest saved conversation."""
        value = await self._conn.fetchval(
            """
            SELECT conversation FROM agent_messages
            WHERE session_id = $1 AND conversation IS NOT NULL
            ORDER BY created_at DESC LIMIT 1
            """,
            session_id,
        )
        if value is None:
            return None
        return value if isinstance(value, str) else json.dumps(value)

    async def delete_session(
        self, session_id: uuid.UUID, workspace_id: uuid.UUID,
    ) -> bool:
        result = await self._conn.execute(
            "DELETE FROM agent_sessions WHERE id = $1 AND workspace_id = $2",
            session_id,
            workspace_id,
        )
        return result == "DELETE 1"

    # ----- Messages -----

    async def add_message(
        self,
        session_id: uuid.UUID,
        role: MessageRole,
        content: str | None = None,
        tool_name: str | None = None,
        tool_args: dict | None = None,
        tool_result: dict | None = None,
        token_count: int | None = None,
        thinking: str | None = None,
        tool_call_id: str | None = None,
        conversation: str | None = None,
    ) -> asyncpg.Record:
        return await self._conn.fetchrow(
            f"""
            INSERT INTO agent_messages
                (session_id, role, content, tool_name, tool_args, tool_result,
                 token_count, thinking, tool_call_id, conversation)
            VALUES ($1, $2, $3, $4, $5::jsonb, $6::jsonb, $7, $8, $9, $10::jsonb)
            RETURNING {_MESSAGE_COLUMNS}
            """,
            session_id,
            role,
            content,
            tool_name,
            json.dumps(tool_args) if tool_args else None,
            json.dumps(tool_result) if tool_result else None,
            token_count,
            thinking,
            tool_call_id,
            conversation,
        )

    async def get_messages(
        self, session_id: uuid.UUID, limit: int = 200,
    ) -> list[asyncpg.Record]:
        """The newest `limit` messages, oldest first."""
        return await self._conn.fetch(
            f"""
            SELECT * FROM (
                SELECT {_MESSAGE_COLUMNS} FROM agent_messages
                WHERE session_id = $1
                ORDER BY created_at DESC
                LIMIT $2
            ) recent
            ORDER BY created_at ASC
            """,
            session_id,
            limit,
        )

    async def count_messages(self, session_id: uuid.UUID) -> int:
        return await self._conn.fetchval(
            "SELECT COUNT(*) FROM agent_messages WHERE session_id = $1",
            session_id,
        )

    async def delete_messages_after(
        self,
        session_id: uuid.UUID,
        after_message_id: uuid.UUID,
        *,
        inclusive: bool = False,
    ) -> int:
        """Delete messages in a session created after (or at) the reference.

        Args:
            inclusive: If True, also delete the referenced message itself.
        """
        ref = await self._conn.fetchrow(
            "SELECT created_at FROM agent_messages "
            "WHERE id = $1 AND session_id = $2",
            after_message_id, session_id,
        )
        if not ref:
            return 0
        op = ">=" if inclusive else ">"
        result = await self._conn.execute(
            f"DELETE FROM agent_messages WHERE session_id = $1 AND created_at {op} $2",
            session_id, ref["created_at"],
        )
        return int(result.split()[-1])
