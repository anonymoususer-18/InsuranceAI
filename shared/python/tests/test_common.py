import json
import logging
from datetime import UTC, datetime, timedelta, timezone

import httpx
import pytest
from fastapi import APIRouter, Depends
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import Column, Integer, MetaData, Table, select

from insurehub_common import create_app
from insurehub_common.auth import (
    CurrentUser,
    create_access_token,
    get_current_user,
    require_admin,
    require_internal_token,
)
from insurehub_common.db import UTCDateTime, make_engine
from insurehub_common.http import ServiceClient, UpstreamError
from insurehub_common.observability import JsonFormatter, request_id_var
from insurehub_common.settings import CommonSettings, get_common_settings

# ---------------------------------------------------------------- settings


def test_secrets_are_required(monkeypatch):
    monkeypatch.delenv("JWT_SECRET")
    monkeypatch.delenv("INTERNAL_SERVICE_TOKEN")
    with pytest.raises(ValidationError):
        CommonSettings(_env_file=None)


def test_short_jwt_secret_rejected():
    with pytest.raises(ValidationError):
        CommonSettings(jwt_secret="short", _env_file=None)


@pytest.mark.parametrize("env", ["staging", "production"])
def test_dev_secrets_refused_outside_local(env):
    settings = CommonSettings(
        environment=env,
        jwt_secret="dev-only-change-me-jwt-secret-at-least-32-chars",
        internal_service_token="real-internal-token-123",
        _env_file=None,
    )
    with pytest.raises(RuntimeError, match="dev-only secrets"):
        settings.assert_safe_for_environment()


def test_real_secrets_accepted_in_production():
    CommonSettings(
        environment="production",
        jwt_secret="x" * 40,
        internal_service_token="y" * 20,
        _env_file=None,
    ).assert_safe_for_environment()


# ---------------------------------------------------------------- app factory + auth


def build_app(**kwargs):
    router = APIRouter()

    @router.get("/me")
    def me(user: CurrentUser = Depends(get_current_user)):
        return {"id": user.id, "admin": user.is_admin}

    @router.get("/admin", dependencies=[Depends(require_admin)])
    def admin():
        return {"ok": True}

    @router.get("/internal/x", dependencies=[Depends(require_internal_token)])
    def internal():
        return {"ok": True}

    @router.get("/boom")
    def boom():
        raise RuntimeError("secret stack detail")

    @router.get("/upstream")
    def upstream():
        raise UpstreamError("other-service", "unavailable")

    return create_app(
        service_name="test-service",
        version="0.0.1",
        settings=get_common_settings(),
        routers=[router],
        **kwargs,
    )


def bearer(role="customer", **kw):
    token = create_access_token(user_id="u1", email="u1@example.com", role=role, **kw)
    return {"Authorization": f"Bearer {token}"}


def test_auth_dependencies():
    client = TestClient(build_app())
    assert client.get("/me").status_code == 401
    assert client.get("/me", headers={"Authorization": "Basic abc"}).status_code == 401
    assert client.get("/me", headers=bearer()).json() == {"id": "u1", "admin": False}
    assert client.get("/admin", headers=bearer()).status_code == 403
    assert client.get("/admin", headers=bearer("admin")).status_code == 200


def test_token_signed_with_other_secret_rejected():
    other = get_common_settings().model_copy(update={"jwt_secret": "z" * 40})
    res = TestClient(build_app()).get("/me", headers=bearer(settings=other))
    assert res.status_code == 401
    assert res.json()["detail"] == "invalid_token"


def test_internal_token_guard():
    client = TestClient(build_app())
    assert client.get("/internal/x").status_code == 403
    assert client.get("/internal/x", headers={"X-Internal-Token": "nope"}).status_code == 403
    ok = client.get("/internal/x", headers={"X-Internal-Token": "test-only-internal-token"})
    assert ok.status_code == 200


def test_errors_never_leak_internals():
    client = TestClient(build_app(), raise_server_exceptions=False)
    res = client.get("/boom")
    assert res.status_code == 500
    assert res.json() == {"detail": "internal_error"}
    assert "secret stack detail" not in res.text
    up = client.get("/upstream")
    assert up.status_code == 502
    assert up.json() == {"detail": "upstream_unavailable", "upstream": "other-service"}


def test_health_reports_degraded():
    client = TestClient(build_app(health_check=lambda: False))
    res = client.get("/health")
    assert res.status_code == 503
    assert res.json()["status"] == "degraded"


def test_docs_can_be_disabled():
    settings = get_common_settings().model_copy(update={"enable_docs": False})
    app = create_app(service_name="s", version="1", settings=settings, routers=[])
    assert TestClient(app).get("/docs").status_code == 404


# ---------------------------------------------------------------- http client


def make_client(handler):
    return ServiceClient("svc", "http://svc", transport=httpx.MockTransport(handler))


def test_get_retries_once_then_succeeds_and_propagates_headers():
    calls = []

    def handler(request):
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(503)
        return httpx.Response(200, json={"ok": True})

    token = request_id_var.set("rid-42")
    try:
        res = make_client(handler).get("/x", token="tkn", internal_token="itk")
    finally:
        request_id_var.reset(token)
    assert res.json() == {"ok": True}
    assert len(calls) == 2
    assert calls[1].headers["x-request-id"] == "rid-42"
    assert calls[1].headers["authorization"] == "Bearer tkn"
    assert calls[1].headers["x-internal-token"] == "itk"


def test_post_is_not_retried():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(500)

    with pytest.raises(UpstreamError):
        make_client(handler).post("/x", json={})
    assert len(calls) == 1


def test_transport_errors_become_upstream_error():
    def handler(request):
        raise httpx.ConnectError("refused", request=request)

    client = make_client(handler)
    with pytest.raises(UpstreamError) as exc:
        client.get("/x")
    assert exc.value.service == "svc"
    client.close()


def test_4xx_is_returned_not_raised():
    res = make_client(lambda r: httpx.Response(404)).get("/x")
    assert res.status_code == 404


# ---------------------------------------------------------------- db + logging


def test_utc_datetime_roundtrip_on_sqlite():
    engine = make_engine("sqlite://")
    meta = MetaData()
    t = Table("t", meta, Column("id", Integer, primary_key=True), Column("at", UTCDateTime))
    meta.create_all(engine)
    ist = timezone(timedelta(hours=5, minutes=30))
    with engine.begin() as conn:
        conn.execute(t.insert().values(id=1, at=datetime(2026, 1, 1, 10, 0, tzinfo=ist)))
        conn.execute(t.insert().values(id=2, at=None))
        rows = dict(conn.execute(select(t.c.id, t.c.at)).all())
    assert rows[1] == datetime(2026, 1, 1, 4, 30, tzinfo=UTC)
    assert rows[1].tzinfo is UTC
    assert rows[2] is None


def test_utc_datetime_rejects_naive():
    engine = make_engine("sqlite://")
    meta = MetaData()
    t = Table("t", meta, Column("id", Integer, primary_key=True), Column("at", UTCDateTime))
    meta.create_all(engine)
    with pytest.raises(Exception, match="naive datetime"), engine.begin() as conn:
        conn.execute(t.insert().values(id=1, at=datetime(2026, 1, 1)))


def test_file_sqlite_creates_parent_dir(tmp_path):
    db = tmp_path / "nested" / "x.db"
    make_engine(f"sqlite:///{db}").connect().close()
    assert db.parent.exists()


def test_json_formatter_includes_request_id_and_extras():
    record = logging.LogRecord("insurehub", logging.INFO, __file__, 1, "hello", None, None)
    record.extra_fields = {"status": 200}
    token = request_id_var.set("rid-1")
    try:
        payload = json.loads(JsonFormatter("svc").format(record))
    finally:
        request_id_var.reset(token)
    assert payload["service"] == "svc"
    assert payload["request_id"] == "rid-1"
    assert payload["status"] == 200
