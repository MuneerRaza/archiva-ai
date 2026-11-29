import json
import time
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from app import auth


def _keypair(kid: str) -> tuple[Any, dict[str, Any]]:
    private = ec.generate_private_key(ec.SECP256R1())
    public_jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(private.public_key()))
    public_jwk.update(kid=kid, alg="ES256", use="sig")
    return private, public_jwk


def _token(private: Any, kid: str, **overrides: Any) -> str:
    claims = {
        "sub": "user-1",
        "aud": auth.AUDIENCE,
        "iss": auth.ISSUER,
        "exp": int(time.time()) + 60,
    } | overrides
    return jwt.encode(claims, private, algorithm="ES256", headers={"kid": kid})


class FakeJWKS(auth.JWKSClient):
    """JWKS client whose 'remote' key set we control."""

    def __init__(self, keys: list[dict[str, Any]]) -> None:
        super().__init__(url="unused")
        self.remote = keys
        self.fetches = 0

    async def get_keys(self, *, force: bool = False) -> dict[str, Any]:
        if force or self._cache is None:
            self.fetches += 1
            self._cache = {"keys": list(self.remote)}
        return self._cache


async def test_valid_token() -> None:
    priv, pub = _keypair("k1")
    payload = await FakeJWKS([pub]).verify_token(_token(priv, "k1"))
    assert payload["sub"] == "user-1"


@pytest.mark.parametrize(
    "overrides",
    [{"aud": "anon"}, {"iss": "https://evil.example/auth/v1"}, {"exp": int(time.time()) - 10}],
)
async def test_bad_claims_rejected(overrides: dict[str, Any]) -> None:
    priv, pub = _keypair("k1")
    with pytest.raises(auth.JWTError):
        await FakeJWKS([pub]).verify_token(_token(priv, "k1", **overrides))


async def test_wrong_signature_rejected() -> None:
    _, pub = _keypair("k1")
    other_priv, _ = _keypair("k1")
    with pytest.raises(auth.JWTError):
        await FakeJWKS([pub]).verify_token(_token(other_priv, "k1"))


async def test_rotated_key_triggers_one_refetch() -> None:
    old_priv, old_pub = _keypair("old")
    new_priv, new_pub = _keypair("new")
    client = FakeJWKS([old_pub])
    await client.verify_token(_token(old_priv, "old"))

    client.remote = [old_pub, new_pub]  # Supabase rotates keys
    await client.verify_token(_token(new_priv, "new"))
    assert client.fetches == 2

    # Unknown kids right after don't trigger a refetch storm (30s cooldown)
    for _ in range(5):
        with pytest.raises(auth.JWTError):
            await client.verify_token(_token(new_priv, "random"))
    assert client.fetches == 2
