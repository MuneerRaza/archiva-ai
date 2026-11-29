import httpx

from app.services.llm import clients
from app.services.llm.ollama import OllamaProvider


async def test_connection_test_does_not_shrink_shared_timeout() -> None:
    base = "http://127.0.0.1:9"  # nothing listens here
    clients._clients.pop(base, None)
    provider = OllamaProvider(base_url=base, model="m")
    ok, _ = await provider.test_connection()
    assert not ok
    shared = clients.get_client(base)
    assert shared.timeout.read == clients.DEFAULT_TIMEOUT.read
    assert isinstance(shared.timeout, httpx.Timeout)
    await clients.close_all()
