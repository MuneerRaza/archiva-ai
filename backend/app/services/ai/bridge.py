"""Use a model running on the user's own computer from the hosted site.

The server can't reach `http://localhost:11434` on someone's laptop, but their
browser can. While an Archiva tab is open it keeps a WebSocket to /api/bridge.
Calls to a "local" model go through `BridgeTransport`: the HTTP request is
sent over that socket, the tab makes it against the local model (Ollama,
LM Studio, llama-server) and streams the response back. Everything above the
transport (pydantic-ai, the OpenAI client, streaming) works unchanged.

Messages, JSON:
  server -> tab  {"type": "request", "id", "method", "url", "headers", "body"}   body is base64
                 {"type": "cancel", "id"}
  tab -> server  {"type": "start", "id", "status", "headers"}
                 {"type": "chunk", "id", "data"}                                  data is base64
                 {"type": "end", "id"} or {"type": "error", "id", "message"}

The sockets live in this process, so run one backend instance (or sticky
sessions) for local models to work.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import time
import uuid
from collections import defaultdict
from typing import TYPE_CHECKING, Any

import httpx

from app.logging import get_logger

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

logger = get_logger(__name__)

OFFLINE_MESSAGE = (
    "Local model offline: open Archiva on the computer running the model and keep the tab open"
)
# After a tab disconnects (a reload, a flaky network), wait this long for it to come back.
RECONNECT_GRACE = 30.0
RECONNECT_WAIT = 10.0
FIRST_BYTE_TIMEOUT = 600.0  # local models can take minutes to start answering

# Only these request headers are passed on. The OpenAI client's own headers
# (x-stainless-*) would make the browser's CORS preflight fail on Ollama.
_PASS_HEADERS = {"content-type", "accept", "authorization"}
PLACEHOLDER_KEY = "local"


class LocalModelOffline(httpx.ConnectError):
    """No browser tab is connected to relay calls to this local model."""


def offline_reason(exc: BaseException) -> str | None:
    """OFFLINE_MESSAGE if a local model being offline caused this error."""
    seen: set[int] = set()
    cur: BaseException | None = exc
    while cur is not None and id(cur) not in seen:
        if isinstance(cur, LocalModelOffline):
            return OFFLINE_MESSAGE
        seen.add(id(cur))
        cur = cur.__cause__ or cur.__context__
    return None


class Tab:
    """One open browser tab that can reach the user's local models."""

    def __init__(self, ws: Any, user_id: str) -> None:
        self.ws = ws
        self.user_id = user_id
        self.pending: dict[str, asyncio.Queue[dict[str, Any]]] = {}
        self._send_lock = asyncio.Lock()

    async def send(self, message: dict[str, Any]) -> None:
        async with self._send_lock:
            await self.ws.send_json(message)

    def deliver(self, message: dict[str, Any]) -> None:
        queue = self.pending.get(str(message.get("id")))
        if queue is not None:
            queue.put_nowait(message)

    def fail_all(self, reason: str) -> None:
        for queue in self.pending.values():
            queue.put_nowait({"type": "error", "message": reason})
        self.pending.clear()


class BridgeHub:
    """Connected tabs, by organization (local models belong to an org)."""

    def __init__(self) -> None:
        self._tabs: dict[uuid.UUID, list[Tab]] = defaultdict(list)
        self._last_seen: dict[uuid.UUID, float] = {}

    def add(self, org_id: uuid.UUID, tab: Tab) -> None:
        self._tabs[org_id].append(tab)

    def remove(self, org_id: uuid.UUID, tab: Tab) -> None:
        tabs = self._tabs.get(org_id, [])
        if tab in tabs:
            tabs.remove(tab)
        self._last_seen[org_id] = time.monotonic()
        tab.fail_all("The browser tab running the local model closed")

    def connected(self, org_id: uuid.UUID) -> bool:
        return bool(self._tabs.get(org_id))

    async def pick(self, org_id: uuid.UUID) -> Tab | None:
        """The newest tab, waiting briefly if one just dropped (e.g. a reload)."""
        if tabs := self._tabs.get(org_id):
            return tabs[-1]
        last = self._last_seen.get(org_id)
        if last is None or time.monotonic() - last > RECONNECT_GRACE:
            return None
        deadline = time.monotonic() + RECONNECT_WAIT
        while time.monotonic() < deadline:
            await asyncio.sleep(0.5)
            if tabs := self._tabs.get(org_id):
                return tabs[-1]
        return None


hub = BridgeHub()


class _RelayedBody(httpx.AsyncByteStream):
    def __init__(self, tab: Tab, req_id: str, queue: asyncio.Queue[dict[str, Any]]) -> None:
        self._tab = tab
        self._id = req_id
        self._queue = queue
        self._done = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        while not self._done:
            msg = await asyncio.wait_for(self._queue.get(), timeout=FIRST_BYTE_TIMEOUT)
            kind = msg.get("type")
            if kind == "chunk":
                yield base64.b64decode(msg.get("data") or "")
            elif kind == "end":
                self._done = True
            else:
                self._done = True
                reason = msg.get("message") or "The local model stopped answering"
                raise httpx.ReadError(str(reason))

    async def aclose(self) -> None:
        self._tab.pending.pop(self._id, None)
        if not self._done:
            self._done = True
            with contextlib.suppress(Exception):
                await self._tab.send({"type": "cancel", "id": self._id})


class BridgeTransport(httpx.AsyncBaseTransport):
    """httpx transport that sends requests through the org's open browser tab."""

    def __init__(self, org_id: uuid.UUID) -> None:
        self._org_id = org_id

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        tab = await hub.pick(self._org_id)
        if tab is None:
            raise LocalModelOffline(OFFLINE_MESSAGE, request=request)

        headers = {
            k: v for k, v in request.headers.items()
            if k.lower() in _PASS_HEADERS and v != f"Bearer {PLACEHOLDER_KEY}"
        }
        req_id = uuid.uuid4().hex
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        tab.pending[req_id] = queue
        try:
            await tab.send({
                "type": "request",
                "id": req_id,
                "method": request.method,
                "url": str(request.url),
                "headers": headers,
                "body": base64.b64encode(await request.aread()).decode(),
            })
            first = await asyncio.wait_for(queue.get(), timeout=FIRST_BYTE_TIMEOUT)
        except Exception as exc:
            tab.pending.pop(req_id, None)
            if isinstance(exc, httpx.HTTPError):
                raise
            raise httpx.ConnectError(f"Local model request failed: {exc}", request=request) from exc

        if first.get("type") != "start":
            tab.pending.pop(req_id, None)
            raise httpx.ConnectError(
                str(first.get("message") or "The browser couldn't reach the local model"),
                request=request,
            )
        content_type = (first.get("headers") or {}).get("content-type", "application/json")
        return httpx.Response(
            status_code=int(first.get("status") or 502),
            headers={"content-type": content_type},
            stream=_RelayedBody(tab, req_id, queue),
            request=request,
        )


_clients: dict[uuid.UUID, httpx.AsyncClient] = {}


def bridge_client(org_id: uuid.UUID, timeout: httpx.Timeout) -> httpx.AsyncClient:
    """One httpx client per org whose requests go through its browser tab."""
    if org_id not in _clients:
        _clients[org_id] = httpx.AsyncClient(transport=BridgeTransport(org_id), timeout=timeout)
    return _clients[org_id]
