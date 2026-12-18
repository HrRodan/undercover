"""Tests for AWS Lambda Mangum handler, static SPA serving, and NullPool config."""

import json
from pathlib import Path
from typing import Any, cast

import pytest
from mangum.types import LambdaContext
from sqlalchemy.pool import NullPool

from backend import db
from backend.main import handler
from backend.tests.auth_helpers import (
    DANA_EMAIL,
    auth_headers,
    install_fake_jwks,
    install_test_api_key,
)

_EMPTY_CONTEXT = cast(LambdaContext, {})


def _function_url_event(
    path: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Build a minimal AWS Lambda Function URL HTTP API v2 event payload."""
    return {
        "version": "2.0",
        "routeKey": "$default",
        "rawPath": path,
        "rawQueryString": "",
        "headers": {k.lower(): v for k, v in (headers or {}).items()},
        "requestContext": {
            "accountId": "anonymous",
            "apiId": "undercover-fn-url",
            "domainName": "example.lambda-url.us-east-1.on.aws",
            "domainPrefix": "example",
            "http": {
                "method": method,
                "path": path,
                "protocol": "HTTP/1.1",
                "sourceIp": "127.0.0.1",
                "userAgent": "pytest",
            },
            "requestId": "req-test-1",
            "routeKey": "$default",
            "stage": "$default",
            "time": "18/Dec/2026:00:00:00 +0000",
            "timeEpoch": 1797552000000,
        },
        "isBase64Encoded": False,
    }


def test_lambda_handler_health_and_static_dashboard_spa(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Mangum handler serves /api/health, static build files, SPA fallback, and 404s."""
    init_calls: list[bool] = []
    monkeypatch.setattr(db, "init_db", lambda *_a, **_kw: init_calls.append(True))

    # /api/health works without running lifespan or init_db
    health_res = handler(_function_url_event("/api/health"), _EMPTY_CONTEXT)
    assert health_res["statusCode"] == 200
    assert json.loads(health_res["body"]) == {"status": "ok"}
    assert init_calls == []

    # Without a dashboard build, / returns 404
    missing_dist = tmp_path / "missing_dist"
    monkeypatch.setenv("UNDERCOVER_DASHBOARD_DIST", str(missing_dist))
    missing_res = handler(_function_url_event("/"), _EMPTY_CONTEXT)
    assert missing_res["statusCode"] == 404

    # With a stand-in dashboard build, / and SPA routes serve index.html, assets serve
    dist_dir = tmp_path / "dist"
    (dist_dir / "assets").mkdir(parents=True)
    (dist_dir / "index.html").write_text(
        "<!doctype html><html><body>UnderCover Dashboard</body></html>",
        encoding="utf-8",
    )
    (dist_dir / "assets" / "app.js").write_text(
        "console.log('undercover');", encoding="utf-8"
    )
    monkeypatch.setenv("UNDERCOVER_DASHBOARD_DIST", str(dist_dir))

    root_res = handler(_function_url_event("/"), _EMPTY_CONTEXT)
    assert root_res["statusCode"] == 200
    assert "UnderCover Dashboard" in root_res["body"]

    spa_res = handler(_function_url_event("/scoreboard"), _EMPTY_CONTEXT)
    assert spa_res["statusCode"] == 200
    assert "UnderCover Dashboard" in spa_res["body"]

    asset_res = handler(_function_url_event("/assets/app.js"), _EMPTY_CONTEXT)
    assert asset_res["statusCode"] == 200
    assert "console.log('undercover')" in asset_res["body"]

    # Unknown /api/ paths still return JSON 404 even when dashboard build exists
    api_404 = handler(_function_url_event("/api/does-not-exist"), _EMPTY_CONTEXT)
    assert api_404["statusCode"] == 404
    assert json.loads(api_404["body"]) == {"detail": "Not Found"}


def test_lambda_mode_uses_nullpool_and_disables_prepared_statements(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With AWS_LAMBDA_FUNCTION_NAME set, use NullPool and prepare_threshold=None."""
    captured: list[dict[str, Any]] = []
    real_create_engine = db.create_engine

    class _FakeEngine:
        pool = NullPool(creator=cast(Any, lambda: None))

    def _spy_create_engine(url: str, **kwargs: Any) -> Any:
        captured.append({"url": url, **kwargs})
        return _FakeEngine()

    monkeypatch.setattr(db, "create_engine", _spy_create_engine)
    monkeypatch.setenv("UNDERCOVER_USE_DATABASE_URL", "1")
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://user:pass@pooler.supabase.test:6543/postgres",
    )
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "undercover-app")
    db._ENGINES.clear()
    try:
        engine = db.get_engine()
        assert isinstance(engine.pool, NullPool)
        assert len(captured) == 1
        assert captured[0]["poolclass"] is NullPool
        assert "pool_size" not in captured[0]
        assert captured[0]["connect_args"]["prepare_threshold"] is None
        assert captured[0]["connect_args"]["options"] == "-c search_path=undercover"

        # Outside Lambda, regular pooled engine is used without prepare_threshold=None
        monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)
        db.get_engine()
        assert len(captured) == 2
        assert captured[1]["pool_size"] == 4
        assert captured[1]["max_overflow"] == 0
        assert "prepare_threshold" not in captured[1]["connect_args"]
    finally:
        db._ENGINES.clear()
        monkeypatch.setattr(db, "create_engine", real_create_engine)


def test_lambda_handler_serves_claims_without_running_startup_seed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With AWS_LAMBDA_FUNCTION_NAME set, requests read DB without calling init_db."""
    db_file = tmp_path / "preseeded_lambda.db"
    monkeypatch.setenv("UNDERCOVER_DB_PATH", str(db_file))
    db.init_db()

    # Now enable Lambda mode and ensure init_db is NOT called on request
    install_fake_jwks(monkeypatch)
    install_test_api_key(monkeypatch)
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "undercover-app")
    init_calls: list[bool] = []
    monkeypatch.setattr(db, "init_db", lambda *_a, **_kw: init_calls.append(True))

    res = handler(
        _function_url_event("/api/claims", headers=auth_headers(DANA_EMAIL)),
        _EMPTY_CONTEXT,
    )
    assert res["statusCode"] == 200
    claims = json.loads(res["body"])
    assert len(claims) == 76
    assert init_calls == []
