"""Shared HTTP clients for LLM providers — reuses TCP connections."""

import httpx

from app.logging import get_logger

logger = get_logger(__name__)

_clients: dict[str, httpx.AsyncClient] = {}

# Summaries on a local CPU model can take minutes. Connect stays short so a
# dead server fails fast. Need a different timeout for one call? Pass
# `timeout=` to that request; don't make a new shared client.
DEFAULT_TIMEOUT = httpx.Timeout(connect=10.0, read=300.0, write=30.0, pool=10.0)


def get_client(base_url: str) -> httpx.AsyncClient:
    """Get or create a shared httpx.AsyncClient for the given base URL."""
    if base_url not in _clients:
        _clients[base_url] = httpx.AsyncClient(
            timeout=DEFAULT_TIMEOUT,
            limits=httpx.Limits(
                max_connections=20,
                max_keepalive_connections=10,
            ),
        )
    return _clients[base_url]


async def close_all() -> None:
    """Close all shared HTTP clients. Called on application shutdown."""
    for url, client in _clients.items():
        try:
            await client.aclose()
        except Exception:
            logger.warning("failed_to_close_http_client", base_url=url)
    _clients.clear()
