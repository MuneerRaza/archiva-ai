"""Local models through the browser bridge, with a fake tab standing in for the browser."""

import asyncio
import base64
import json
import uuid

import httpx
import pytest
from pydantic_ai import Agent

from app.services.ai import bridge
from app.services.ai.bridge import (
    OFFLINE_MESSAGE,
    BridgeHub,
    BridgeTransport,
    LocalModelOffline,
    Tab,
    offline_reason,
)
from app.services.ai.models import model_from_row


class FakeBrowser:
    """Answers relayed requests the way the frontend does."""

    def __init__(self, reply: dict | None = None, chunks: list[bytes] | None = None) -> None:
        self.reply = reply
        self.chunks = chunks
        self.requests: list[dict] = []
        self.tab = Tab(self, user_id="u1")

    async def send_json(self, message: dict) -> None:
        if message["type"] != "request":
            return
        self.requests.append(message)
        asyncio.get_running_loop().call_soon(asyncio.ensure_future, self._answer(message["id"]))

    async def _answer(self, req_id: str) -> None:
        body = json.dumps(self.reply).encode() if self.reply is not None else b""
        parts = self.chunks if self.chunks is not None else [body]
        self.tab.deliver({"type": "start", "id": req_id, "status": 200,
                          "headers": {"content-type": "application/json"}})
        for part in parts:
            self.tab.deliver({"type": "chunk", "id": req_id, "data": base64.b64encode(part).decode()})
        self.tab.deliver({"type": "end", "id": req_id})


@pytest.fixture
def fresh_hub(monkeypatch):
    hub = BridgeHub()
    monkeypatch.setattr(bridge, "hub", hub)
    monkeypatch.setattr(bridge, "_clients", {})
    return hub


async def test_offline_without_a_tab(fresh_hub):
    client = httpx.AsyncClient(transport=BridgeTransport(uuid.uuid4()))
    with pytest.raises(LocalModelOffline) as err:
        await client.get("http://localhost:11434/v1/models")
    assert offline_reason(RuntimeError("wrapped")) is None
    wrapped = RuntimeError("Connection error.")
    wrapped.__cause__ = err.value
    assert offline_reason(wrapped) == OFFLINE_MESSAGE


async def test_request_is_relayed_and_streamed_back(fresh_hub):
    org = uuid.uuid4()
    browser = FakeBrowser(chunks=[b"data: one\n\n", b"data: two\n\n"])
    fresh_hub.add(org, browser.tab)
    client = httpx.AsyncClient(transport=BridgeTransport(org))

    resp = await client.post(
        "http://localhost:11434/v1/chat/completions",
        json={"x": 1},
        headers={"Authorization": "Bearer local", "X-Stainless-Lang": "python"},
    )

    assert resp.status_code == 200
    assert resp.text == "data: one\n\ndata: two\n\n"
    sent = browser.requests[0]
    assert sent["url"] == "http://localhost:11434/v1/chat/completions"
    assert json.loads(base64.b64decode(sent["body"])) == {"x": 1}
    # The placeholder key and the OpenAI client's own headers don't go to the browser.
    assert "authorization" not in sent["headers"]
    assert not any(k.startswith("x-stainless") for k in sent["headers"])
    assert not browser.tab.pending


async def test_closing_the_tab_fails_waiting_requests(fresh_hub):
    org = uuid.uuid4()
    silent = FakeBrowser()
    silent._answer = lambda req_id: asyncio.sleep(0)  # never answers
    fresh_hub.add(org, silent.tab)
    client = httpx.AsyncClient(transport=BridgeTransport(org))

    call = asyncio.create_task(client.get("http://localhost:11434/v1/models"))
    await asyncio.sleep(0.05)
    fresh_hub.remove(org, silent.tab)
    with pytest.raises(httpx.ConnectError, match="tab"):
        await call


async def test_agent_runs_on_a_local_model(fresh_hub):
    org = uuid.uuid4()
    browser = FakeBrowser(reply={
        "id": "c1",
        "object": "chat.completion",
        "created": 0,
        "model": "gemma",
        "choices": [{
            "index": 0,
            "finish_reason": "stop",
            "message": {"role": "assistant", "content": "Hello from your laptop"},
        }],
        "usage": {"prompt_tokens": 5, "completion_tokens": 4, "total_tokens": 9},
    })
    fresh_hub.add(org, browser.tab)
    row = {
        "provider": "local", "model": "gemma", "base_url": "http://localhost:11434",
        "api_key": None, "capabilities": [], "context_length": None, "org_id": org,
    }

    result = await Agent(model_from_row(row)).run("hi")

    assert result.output == "Hello from your laptop"
    assert browser.requests[0]["url"] == "http://localhost:11434/v1/chat/completions"
