"""JWT verification using Supabase JWKS endpoint (ECC P-256 / ES256)."""

from datetime import datetime, timedelta
from typing import Any

import httpx
import jwt

from app.config import settings
from app.logging import get_logger

logger = get_logger(__name__)

JWKS_URL = f"{settings.supabase.url}/auth/v1/.well-known/jwks.json"
ISSUER = f"{settings.supabase.url}/auth/v1"
AUDIENCE = "authenticated"
SUPPORTED_ALGORITHMS = ["ES256", "RS256"]
# Minimum gap between forced refetches on an unknown kid, so tokens with
# random kids can't make us hammer the JWKS endpoint.
FORCED_REFRESH_INTERVAL = timedelta(seconds=30)

# Raised for any invalid, expired or unverifiable token.
JWTError = jwt.PyJWTError


class JWKSClient:
    """Fetches and caches JWKS public keys from Supabase."""

    def __init__(self, url: str, ttl_seconds: int = 3600) -> None:
        self._url = url
        self._ttl_seconds = ttl_seconds
        self._cache: dict[str, Any] | None = None
        self._expires_at: datetime | None = None
        self._last_forced: datetime | None = None

    @property
    def _is_expired(self) -> bool:
        return self._expires_at is None or datetime.now() > self._expires_at

    async def get_keys(self, *, force: bool = False) -> dict[str, Any]:
        if not force and not self._is_expired and self._cache is not None:
            return self._cache

        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(self._url, timeout=10)
                response.raise_for_status()
                data = response.json()
        except (httpx.ConnectError, httpx.TimeoutException, httpx.HTTPStatusError) as exc:
            if self._cache is not None:
                logger.warning("jwks_fetch_failed_using_stale_cache", error=str(exc))
                return self._cache
            raise

        self._cache = data
        self._expires_at = datetime.now() + timedelta(seconds=self._ttl_seconds)
        logger.debug("jwks_refreshed", key_count=len(data.get("keys", [])))
        return data

    @staticmethod
    def _find_key(kid: str, jwks_data: dict[str, Any]) -> jwt.PyJWK | None:
        for key in jwks_data.get("keys", []):
            if key.get("kid") == kid:
                return jwt.PyJWK(key)
        return None

    async def _get_signing_key(self, kid: str) -> jwt.PyJWK:
        key = self._find_key(kid, await self.get_keys())
        if key is not None:
            return key
        # Unknown kid: Supabase may have rotated keys. Refetch once (rate-limited).
        now = datetime.now()
        if self._last_forced is None or now - self._last_forced > FORCED_REFRESH_INTERVAL:
            self._last_forced = now
            key = self._find_key(kid, await self.get_keys(force=True))
            if key is not None:
                return key
        raise jwt.InvalidKeyError(f"No key found for kid: {kid}")

    async def verify_token(self, token: str) -> dict[str, Any]:
        """Verify a JWT (signature, expiry, audience, issuer) and return its payload."""
        unverified_header = jwt.get_unverified_header(token)
        kid = unverified_header.get("kid")
        if not kid:
            raise jwt.InvalidTokenError("Token header missing 'kid'")

        signing_key = await self._get_signing_key(kid)

        payload: dict[str, Any] = jwt.decode(
            token,
            signing_key.key,
            algorithms=SUPPORTED_ALGORITHMS,
            audience=AUDIENCE,
            issuer=ISSUER,
        )
        return payload


jwks_client = JWKSClient(url=JWKS_URL)
