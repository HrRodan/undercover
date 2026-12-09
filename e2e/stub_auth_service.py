"""Offline Supabase Auth stand-in for Playwright E2E tests (port 8004)."""

import json
import time
from pathlib import Path
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from jwt.algorithms import RSAAlgorithm

DATA_HANDLERS_PATH = Path(__file__).resolve().parent.parent / "data" / "handlers.json"
DEFAULT_TEST_PASSWORD = "test-handler-password"
_KID = "stub-auth-key-1"

_PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_PUBLIC_KEY = _PRIVATE_KEY.public_key()
_JWK_DICT: dict[str, Any] = {
    **json.loads(RSAAlgorithm.to_jwk(_PUBLIC_KEY)),
    "kid": _KID,
    "use": "sig",
    "alg": "RS256",
}


def _load_handlers_by_email() -> dict[str, dict[str, Any]]:
    """Load seeded handlers keyed by lowercase email."""
    raw: list[dict[str, Any]] = json.loads(
        DATA_HANDLERS_PATH.read_text(encoding="utf-8")
    )
    return {str(h["email"]).lower(): h for h in raw}


def mint_token(email: str, *, ttl_seconds: int = 3600) -> str:
    """Sign an RS256 Supabase-compatible access token for email."""
    now = int(time.time())
    payload = {
        "aud": "authenticated",
        "exp": now + ttl_seconds,
        "iat": now,
        "sub": f"user-{email}",
        "email": email,
        "role": "authenticated",
    }
    return str(
        jwt.encode(
            payload,
            _PRIVATE_KEY,
            algorithm="RS256",
            headers={"kid": _KID},
        )
    )


app = FastAPI(title="UnderCover Stub Supabase Auth")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, str]:
    """Report stub auth service liveness."""
    return {"status": "ok"}


@app.get("/auth/v1/settings")
def auth_settings() -> dict[str, Any]:
    """Report Supabase auth settings with sign-up disabled."""
    return {"disable_signup": True, "external": {"email": True}}


@app.get("/auth/v1/.well-known/jwks.json")
def jwks() -> dict[str, Any]:
    """Serve the RSA public key used to verify access tokens."""
    return {"keys": [_JWK_DICT]}


@app.post("/auth/v1/token")
async def sign_in_token(request: Request) -> dict[str, Any]:
    """Issue a signed JWT session for valid handler email and password."""
    body: dict[str, Any] = await request.json()
    email = str(body.get("email") or "").strip().lower()
    password = str(body.get("password") or "")
    handlers = _load_handlers_by_email()
    handler = handlers.get(email)
    if handler is None or password != DEFAULT_TEST_PASSWORD:
        raise HTTPException(
            status_code=400,
            detail="Invalid login credentials",
        )
    token = mint_token(email)
    now = int(time.time())
    user = {
        "id": f"user-{handler['handler_id']}",
        "aud": "authenticated",
        "role": "authenticated",
        "email": handler["email"],
        "user_metadata": {"name": handler["name"]},
    }
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": 3600,
        "expires_at": now + 3600,
        "refresh_token": f"refresh-{handler['handler_id']}",
        "user": user,
    }


@app.get("/auth/v1/user")
def auth_user(request: Request) -> dict[str, Any]:
    """Return the authenticated user object for a valid Bearer JWT."""
    auth_header = request.headers.get("authorization", "")
    token = auth_header.removeprefix("Bearer ").strip()
    try:
        claims: dict[str, Any] = jwt.decode(
            token, _PUBLIC_KEY, algorithms=["RS256"], audience="authenticated"
        )
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Invalid token") from exc
    email = str(claims.get("email", "")).lower()
    handler = _load_handlers_by_email().get(email)
    if handler is None:
        raise HTTPException(status_code=401, detail="Unknown user")
    return {
        "id": f"user-{handler['handler_id']}",
        "aud": "authenticated",
        "role": "authenticated",
        "email": handler["email"],
        "user_metadata": {"name": handler["name"]},
    }


@app.post("/auth/v1/logout")
def auth_logout() -> dict[str, str]:
    """Accept logout requests cleanly."""
    return {"status": "signed_out"}
