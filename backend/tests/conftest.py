"""Shared fixtures.

Database tests run against DATABASE__URL inside a transaction that is always
rolled back, so they leave no data behind. They are skipped if the database
can't be reached.
"""

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass

import asyncpg
import pytest

from app.config import settings


@pytest.fixture
async def db() -> AsyncIterator[asyncpg.Connection]:
    try:
        conn = await asyncpg.connect(settings.database.url, timeout=10)
    except (OSError, asyncpg.PostgresError) as e:
        pytest.skip(f"database not reachable: {e}")
    tx = conn.transaction()
    await tx.start()
    try:
        yield conn
    finally:
        await tx.rollback()
        await conn.close()


@dataclass
class Tenant:
    user_id: uuid.UUID
    org_id: uuid.UUID
    workspace_id: uuid.UUID
    folder_id: uuid.UUID
    file_id: uuid.UUID
    tag_id: uuid.UUID
    session_id: uuid.UUID
    model_id: uuid.UUID


async def make_tenant(conn: asyncpg.Connection, label: str) -> Tenant:
    user_id = await conn.fetchval(
        "INSERT INTO profiles (full_name) VALUES ($1) RETURNING id", f"test-{label}"
    )
    org_id = await conn.fetchval(
        "INSERT INTO organizations (name, owner_id) VALUES ($1, $2) RETURNING id",
        f"org-{label}", user_id,
    )
    workspace_id = await conn.fetchval(
        "INSERT INTO workspaces (org_id, name) VALUES ($1, $2) RETURNING id",
        org_id, f"ws-{label}",
    )
    folder_id = await conn.fetchval(
        "INSERT INTO folders (workspace_id, name, path) VALUES ($1, 'Docs', '/Docs') RETURNING id",
        workspace_id,
    )
    file_id = await conn.fetchval(
        """
        INSERT INTO files (workspace_id, folder_id, name, original_name, mime_type,
                           size_bytes, storage_key, uploaded_by)
        VALUES ($1, $2, 'a.txt', 'a.txt', 'text/plain', 1, $3, $4) RETURNING id
        """,
        workspace_id, folder_id, f"workspaces/{workspace_id}/files/x/a.txt", user_id,
    )
    tag_id = await conn.fetchval(
        "INSERT INTO tags (workspace_id, name) VALUES ($1, 'tag') RETURNING id", workspace_id
    )
    await conn.execute(
        "INSERT INTO file_tags (file_id, tag_id) VALUES ($1, $2)", file_id, tag_id
    )
    await conn.execute(
        "INSERT INTO processing_jobs (file_id, workspace_id) VALUES ($1, $2)",
        file_id, workspace_id,
    )
    session_id = await conn.fetchval(
        "INSERT INTO agent_sessions (workspace_id, user_id, title) VALUES ($1, $2, 'orig') RETURNING id",
        workspace_id, user_id,
    )
    model_id = await conn.fetchval(
        "INSERT INTO ai_models (org_id, label, provider, model) VALUES ($1, 'm', 'openai', 'gpt') RETURNING id",
        org_id,
    )
    return Tenant(user_id, org_id, workspace_id, folder_id, file_id, tag_id, session_id, model_id)


@pytest.fixture
async def tenants(db: asyncpg.Connection) -> tuple[Tenant, Tenant]:
    return await make_tenant(db, "a"), await make_tenant(db, "b")
