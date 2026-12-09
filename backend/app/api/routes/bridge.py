"""WebSocket an open Archiva tab keeps so the server can use the user's local
models through it. See app/services/ai/bridge.py for the protocol."""

import asyncio
import contextlib
import uuid

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.auth import jwks_client
from app.config import settings
from app.database import get_pool
from app.logging import get_logger
from app.repositories.workspace import WorkspaceRepository
from app.services.ai.bridge import OFFLINE_MESSAGE, Tab, hub
from app.services.processing.events import FileUploaded, event_bus

logger = get_logger(__name__)

router = APIRouter(tags=["bridge"])

AUTH_TIMEOUT = 10.0


@router.websocket("/bridge")
async def bridge_socket(ws: WebSocket) -> None:
    # Browsers send Origin on WebSockets; only our own site may open one.
    if ws.headers.get("origin") not in settings.backend.cors_origins:
        await ws.close(code=1008)
        return
    await ws.accept()

    # The first message carries the user's token (browsers can't set headers here).
    try:
        hello = await asyncio.wait_for(ws.receive_json(), timeout=AUTH_TIMEOUT)
        payload = await jwks_client.verify_token(str(hello.get("token") or ""))
        user_id = str(payload["sub"])
        async with get_pool().acquire() as conn:
            org_id = await WorkspaceRepository(conn).get_org_id_for_user(user_id)
    except Exception as exc:
        logger.info("bridge_auth_failed", error=str(exc)[:200])
        with contextlib.suppress(Exception):
            await ws.close(code=1008)
        return
    if not org_id:
        await ws.close(code=1008)
        return

    tab = Tab(ws, user_id)
    hub.add(org_id, tab)
    logger.info("bridge_connected", org_id=str(org_id))
    await ws.send_json({"type": "ready"})
    requeue = asyncio.create_task(_requeue_offline_files(org_id))
    try:
        while True:
            tab.deliver(await ws.receive_json())
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        hub.remove(org_id, tab)
        requeue.cancel()
        logger.info("bridge_disconnected", org_id=str(org_id))


async def _requeue_offline_files(org_id: uuid.UUID) -> None:
    """Process again the files whose last run failed because no tab was open."""
    try:
        async with get_pool().acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT f.id, f.workspace_id, f.storage_key, f.mime_type
                FROM (
                    SELECT DISTINCT ON (j.file_id)
                        j.file_id, j.error_message, j.steps::text AS steps
                    FROM processing_jobs j
                    JOIN files f ON f.id = j.file_id
                    JOIN workspaces w ON w.id = f.workspace_id
                    WHERE w.org_id = $1
                    ORDER BY j.file_id, j.created_at DESC
                ) last
                JOIN files f ON f.id = last.file_id
                WHERE last.error_message LIKE $2 OR last.steps LIKE $3
                """,
                org_id,
                f"{OFFLINE_MESSAGE[:20]}%",
                f"%{OFFLINE_MESSAGE[:20]}%",
            )
        for r in rows:
            await event_bus.emit(FileUploaded(
                file_id=r["id"],
                workspace_id=r["workspace_id"],
                storage_key=r["storage_key"],
                mime_type=r["mime_type"],
            ))
        if rows:
            logger.info("bridge_requeued_files", org_id=str(org_id), count=len(rows))
    except Exception as exc:
        logger.warning("bridge_requeue_failed", error=str(exc)[:200])
