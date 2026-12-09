"""Supabase Auth JWKS JWT verification and handler role dependencies."""

import threading
from typing import Annotated, Any

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend import db
from backend.config import get_backend_config
from backend.models import HandlerRecord
from backend.schemas import HandlerDetail

_BEARER_SCHEME = HTTPBearer(auto_error=False)
_ALLOWED_ALGORITHMS = ["RS256", "ES256", "EdDSA"]
_JWT_AUDIENCE = "authenticated"

_JWKS_LOCK = threading.Lock()
_JWKS_CLIENTS: dict[str, jwt.PyJWKClient] = {}


def reset_jwks_cache() -> None:
    """Clear cached PyJWKClient instances (used in tests)."""
    with _JWKS_LOCK:
        _JWKS_CLIENTS.clear()


def _get_jwk_client(supabase_url: str) -> jwt.PyJWKClient:
    """Return a cached PyJWKClient for the configured Supabase project URL."""
    jwks_url = f"{supabase_url}/auth/v1/.well-known/jwks.json"
    with _JWKS_LOCK:
        client = _JWKS_CLIENTS.get(jwks_url)
        if client is None:
            client = jwt.PyJWKClient(jwks_url, cache_keys=True, lifespan=300)
            _JWKS_CLIENTS[jwks_url] = client
        return client


def decode_access_token(token: str) -> dict[str, Any]:
    """Verify a Supabase JWT via JWKS and return its decoded claims."""
    supabase_url = get_backend_config().supabase_url
    if not supabase_url:
        raise HTTPException(
            status_code=401,
            detail="Authentication is not configured on the server.",
        )
    try:
        jwk_client = _get_jwk_client(supabase_url)
        signing_key = jwk_client.get_signing_key_from_jwt(token)
        decoded: dict[str, Any] = jwt.decode(
            token,
            signing_key.key,
            algorithms=_ALLOWED_ALGORITHMS,
            audience=_JWT_AUDIENCE,
        )
        return decoded
    except Exception as exc:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired sign-in session. Please sign in again.",
        ) from exc


def get_current_handler(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(_BEARER_SCHEME)
    ],
    session: Annotated[Session, Depends(db.get_session)],
) -> HandlerDetail:
    """Verify the Bearer JWT and return the matching claims handler profile."""
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=401,
            detail="Sign-in required to perform this action.",
        )
    claims = decode_access_token(credentials.credentials)
    email = str(claims.get("email") or "").strip().lower()
    if not email:
        raise HTTPException(
            status_code=401,
            detail="Sign-in token is missing a handler email address.",
        )
    handler = session.scalar(
        select(HandlerRecord).where(func.lower(HandlerRecord.email) == email)
    )
    if handler is None:
        raise HTTPException(
            status_code=401,
            detail=f"No claims handler account matches {email}.",
        )
    return HandlerDetail(
        handler_id=handler.handler_id,
        name=handler.name,
        role=handler.role,
        email=handler.email,
        can_approve_over_limit=bool(handler.can_approve_over_limit),
    )


def require_senior_handler(
    handler: Annotated[HandlerDetail, Depends(get_current_handler)],
) -> HandlerDetail:
    """Ensure the signed-in handler is authorized for over-limit and admin actions."""
    if not handler.can_approve_over_limit:
        raise HTTPException(
            status_code=403,
            detail=(
                f"{handler.name} ({handler.role}) cannot perform this action. "
                "Only handlers authorized to approve over-limit payouts may do so."
            ),
        )
    return handler


CurrentHandler = Annotated[HandlerDetail, Depends(get_current_handler)]
SeniorHandler = Annotated[HandlerDetail, Depends(require_senior_handler)]
