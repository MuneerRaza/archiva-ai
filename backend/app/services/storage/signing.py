"""HMAC-signed, expiring URLs for files served from local storage.

R2 has its own presigned URLs. This gives local storage the same property:
a link works only for a limited time and can't be forged or edited to point
at another file.
"""

import hashlib
import hmac
import secrets
import time

from app.config import settings


def _key() -> bytes:
    if settings.app.signing_secret:
        return settings.app.signing_secret.encode()
    if settings.supabase.secret_key:
        return hashlib.sha256(b"archiva-local-storage:" + settings.supabase.secret_key.encode()).digest()
    return _FALLBACK_KEY


# Used only when no secret is configured. Links then stop working on restart.
_FALLBACK_KEY = secrets.token_bytes(32)


def sign(storage_key: str, expires_at: int) -> str:
    msg = f"{storage_key}\n{expires_at}".encode()
    return hmac.new(_key(), msg, hashlib.sha256).hexdigest()


def make_query(storage_key: str, expires_in: int) -> str:
    expires_at = int(time.time()) + expires_in
    return f"expires={expires_at}&sig={sign(storage_key, expires_at)}"


def verify(storage_key: str, expires_at: int, sig: str) -> bool:
    if expires_at < int(time.time()):
        return False
    return hmac.compare_digest(sign(storage_key, expires_at), sig)
