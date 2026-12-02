import httpx
import pytest

from app.clients import Backend, BackendError
from insurehub_common.http import ServiceClient, UpstreamError


def backend_with(handler):
    def svc(name):
        return ServiceClient(name, "http://x", transport=httpx.MockTransport(handler))

    return Backend(svc("catalog-service"), svc("quote-service"), svc("policy-service"),
                   svc("claims-service"))  # fmt: skip


def test_calls_forward_token_and_paths():
    seen = []

    def handler(request):
        seen.append((request.method, request.url.path, request.headers.get("authorization")))
        if request.url.path == "/api/quotes" and request.method == "POST":
            return httpx.Response(201, json={"id": "q"})
        return httpx.Response(200, json=[])

    b = backend_with(handler)
    assert b.plans("health") == []
    assert b.create_quote("life", {"age": 30}, "tkn") == {"id": "q"}
    b.get_quote("q", "tkn")
    b.my_policies("tkn")
    b.my_claims("tkn")
    assert seen == [
        ("GET", "/api/catalog/plans", None),
        ("POST", "/api/quotes", "Bearer tkn"),
        ("GET", "/api/quotes/q", "Bearer tkn"),
        ("GET", "/api/policies", "Bearer tkn"),
        ("GET", "/api/claims", "Bearer tkn"),
    ]


def test_validation_errors_surface_as_backend_error():
    errors = [{"loc": ["details", "age"], "msg": "too small"}]
    b = backend_with(lambda r: httpx.Response(422, json={"detail": "validation_error",
                                                         "errors": errors}))  # fmt: skip
    with pytest.raises(BackendError) as exc:
        b.create_quote("life", {}, "t")
    assert exc.value.status == 422
    assert exc.value.detail == errors


def test_not_found_detail():
    b = backend_with(lambda r: httpx.Response(404, json={"detail": "quote_not_found"}))
    with pytest.raises(BackendError, match="quote_not_found"):
        b.get_quote("x", "t")


def test_server_errors_become_upstream_error():
    b = backend_with(lambda r: httpx.Response(503))
    with pytest.raises(UpstreamError):
        b.my_policies("t")
