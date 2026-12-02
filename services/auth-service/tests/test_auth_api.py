import jwt
import pytest

from insurehub_common.auth import create_access_token
from insurehub_common.settings import get_common_settings
from tests.conftest import VALID_USER


def register(client, **overrides):
    return client.post("/api/auth/register", json={**VALID_USER, **overrides})


def test_register_returns_token_and_normalised_user(client):
    res = register(client)
    assert res.status_code == 201
    body = res.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["email"] == "asha@example.com"
    assert body["user"]["full_name"] == "Asha Rao"
    assert body["user"]["role"] == "customer"
    assert "password" not in str(body).lower()


def test_register_ignores_role_in_body(client):
    res = register(client, role="admin")
    assert res.json()["user"]["role"] == "customer"


def test_duplicate_email_is_rejected_case_insensitively(client):
    register(client)
    res = register(client, email="ASHA@example.com")
    assert res.status_code == 409
    assert res.json()["detail"] == "email_already_registered"


@pytest.mark.parametrize("password", ["short1!", "alllowercase1!", "NoDigits!!", "NoSymbol123"])
def test_weak_passwords_are_rejected(client, password):
    res = register(client, password=password)
    assert res.status_code == 422
    assert password not in res.text  # submitted secret is never echoed back


def test_invalid_phone_rejected(client):
    assert register(client, phone="12345").status_code == 422


def test_login_success_and_me(client):
    register(client)
    res = client.post(
        "/api/auth/login", json={"email": "asha@example.com", "password": VALID_USER["password"]}
    )
    assert res.status_code == 200
    token = res.json()["access_token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["email"] == "asha@example.com"


def test_login_wrong_password_and_unknown_user_give_same_error(client):
    register(client)
    wrong = client.post("/api/auth/login", json={"email": "asha@example.com", "password": "x"})
    unknown = client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "x"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json() == {"detail": "invalid_credentials"}


def test_me_requires_token(client):
    assert client.get("/api/auth/me").status_code == 401


def test_me_rejects_tampered_and_alg_none_tokens(client):
    good = register(client).json()["access_token"]
    tampered = good[:-2] + ("aa" if good[-2:] != "aa" else "bb")
    none_alg = jwt.encode({"sub": "x", "role": "admin", "exp": 9999999999}, None, algorithm="none")
    for token in (tampered, none_alg):
        res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert res.status_code == 401


def test_me_rejects_expired_token(client):
    settings = get_common_settings().model_copy(update={"jwt_expire_minutes": -1})
    token = create_access_token(user_id="u1", email="a@b.c", role="customer", settings=settings)
    res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 401
    assert res.json()["detail"] == "token_expired"


def test_admin_is_bootstrapped_from_env(client):
    res = client.post(
        "/api/auth/login", json={"email": "admin@example.com", "password": "Admin@12345"}
    )
    assert res.status_code == 200
    assert res.json()["user"]["role"] == "admin"


def test_health_and_request_id_echo(client):
    res = client.get("/health", headers={"X-Request-ID": "abc-123"})
    assert res.json() == {"status": "ok", "service": "auth-service"}
    assert res.headers["x-request-id"] == "abc-123"


def test_unsafe_request_id_is_replaced(client):
    res = client.get("/health", headers={"X-Request-ID": "bad id\nwith newline"})
    assert res.headers["x-request-id"] != "bad id\nwith newline"
