"""Supabase Auth JWKS JWT verification, API key auth, and handler role dependencies."""

import secrets
import threading
from typing import Annotated, Any

import jwt
from fastapi import Depends, HTTPException, Request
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


def _resolve_handler_from_token(token: str, session: Session) -> HandlerDetail:
    """Decode a Bearer JWT and return the matching claims handler profile."""
    claims = decode_access_token(token)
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


def _has_valid_api_key(request: Request) -> bool:
    """Return True if X-API-Key matches UNDERCOVER_API_KEY in constant time."""
    expected = get_backend_config().api_key
    if not expected:
        return False
    provided = request.headers.get("X-API-Key", "")
    return secrets.compare_digest(provided, expected)


def _extract_bearer_token(request: Request) -> str | None:
    """Extract a Bearer token from the Authorization header, if present."""
    raw = request.headers.get("Authorization", "").strip()
    if not raw:
        return None
    scheme, _, token = raw.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


def require_agent_key(request: Request) -> None:
    """Require a valid X-API-Key header for agent-only backend routes."""
    if not _has_valid_api_key(request):
        raise HTTPException(
            status_code=401,
            detail="Valid X-API-Key header required.",
        )


def require_agent_or_handler(
    request: Request,
    session: Annotated[Session, Depends(db.get_session)],
) -> HandlerDetail | None:
    """Accept either a valid X-API-Key header or a signed-in handler Bearer JWT."""
    if _has_valid_api_key(request):
        return None
    token = _extract_bearer_token(request)
    if token is not None:
        return _resolve_handler_from_token(token, session)
    raise HTTPException(
        status_code=401,
        detail="Valid X-API-Key header or handler sign-in required.",
    )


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
    return _resolve_handler_from_token(credentials.credentials, session)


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
RequireAgentKey = Annotated[None, Depends(require_agent_key)]
AgentOrHandler = Annotated[HandlerDetail | None, Depends(require_agent_or_handler)]
