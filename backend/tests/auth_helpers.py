"""Offline RS256 JWT test helpers for backend auth testing."""

import time
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from backend import auth

_TEST_PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_TEST_PUBLIC_KEY = _TEST_PRIVATE_KEY.public_key()

DANA_EMAIL = "dana.whitfield@undercover.example"
MARCUS_EMAIL = "marcus.oyelaran@undercover.example"
PRIYA_EMAIL = "priya.raman@undercover.example"
LUKAS_EMAIL = "lukas.weber@undercover.example"
ELENA_EMAIL = "elena.kowalski@undercover.example"
TEST_API_KEY = "test-undercover-api-key-0123456789abcdef"


class _FakeSigningKey:
    """Minimal PyJWK-compatible object exposing .key for jwt.decode."""

    def __init__(self, key: Any) -> None:
        self.key = key


class _FakeJWKClient:
    """In-memory JWK client serving the test RSA public key without network."""

    def get_signing_key_from_jwt(self, _token: str) -> _FakeSigningKey:
        """Return the in-memory RSA public signing key."""
        return _FakeSigningKey(_TEST_PUBLIC_KEY)


def make_test_token(
    email: str = DANA_EMAIL,
    *,
    audience: str = "authenticated",
    ttl_seconds: int = 3600,
) -> str:
    """Mint a signed RS256 JWT for offline unit and API tests."""
    now = int(time.time())
    payload = {
        "aud": audience,
        "exp": now + ttl_seconds,
        "iat": now,
        "sub": f"test-{email}",
        "email": email,
    }
    return str(jwt.encode(payload, _TEST_PRIVATE_KEY, algorithm="RS256"))


def auth_headers(email: str = DANA_EMAIL) -> dict[str, str]:
    """Build an Authorization: Bearer header dictionary for email."""
    return {"Authorization": f"Bearer {make_test_token(email)}"}


def agent_headers(api_key: str = TEST_API_KEY) -> dict[str, str]:
    """Build an X-API-Key header dictionary for agent requests."""
    return {"X-API-Key": api_key}


def install_test_api_key(
    monkeypatch: pytest.MonkeyPatch, api_key: str = TEST_API_KEY
) -> str:
    """Configure UNDERCOVER_API_KEY for offline unit and API tests."""
    monkeypatch.setenv("UNDERCOVER_API_KEY", api_key)
    return api_key


def install_fake_jwks(monkeypatch: pytest.MonkeyPatch) -> None:
    """Wire backend.auth to verify against the in-memory RSA keypair."""
    auth.reset_jwks_cache()
    monkeypatch.setenv("VITE_SUPABASE_URL", "https://stub.supabase.test")
    monkeypatch.setattr(auth, "_get_jwk_client", lambda _url: _FakeJWKClient())
