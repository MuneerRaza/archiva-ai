"""Block user-supplied model URLs that point at internal networks (SSRF).

A user can enter any base URL for a model (Ollama, vLLM, OpenAI-compatible).
Without this check, the server could be made to call cloud metadata
(169.254.169.254), the database, or other private services and show
parts of the reply back to the user.

Private addresses are allowed when APP__ALLOW_PRIVATE_MODEL_URLS is true, which
is the default outside production so local Ollama keeps working.
"""

import asyncio
import ipaddress
import socket
from urllib.parse import urlsplit

from app.config import settings
from app.exceptions import ValidationError


def _private_allowed() -> bool:
    if settings.app.allow_private_model_urls is not None:
        return settings.app.allow_private_model_urls
    return not settings.app.is_production


def _is_internal(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    )


async def check_model_base_url(url: str | None) -> None:
    """Raise ValidationError if `url` is not a safe model endpoint.

    Empty means "use the provider default" and is always fine.
    """
    if not url:
        return

    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValidationError("Base URL must be an http(s) URL with a host")

    if _private_allowed():
        return

    host = parts.hostname
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(
            host,
            parts.port or (443 if parts.scheme == "https" else 80),
            type=socket.SOCK_STREAM,
        )
    except socket.gaierror:
        raise ValidationError(f"Cannot resolve host '{host}'") from None

    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if _is_internal(ip):
            raise ValidationError(
                "Base URL points to a private or internal address, which is not allowed"
            )
