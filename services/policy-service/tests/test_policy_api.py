from datetime import timedelta

from app.db import SessionLocal
from app.models import Policy
from insurehub_common.utils import utcnow
from tests.conftest import INSURED, INTERNAL, auth, buy, make_quote


def activate(client, policy_id, payment_id="pay-1", headers=INTERNAL):
    return client.post(
        f"/internal/policies/{policy_id}/activate", json={"payment_id": payment_id}, headers=headers
    )


def test_buy_uses_server_side_price_and_forwards_token(client, quotes):
    res = buy(client)
    assert res.status_code == 201
    body = res.json()
    assert body["status"] == "PENDING_PAYMENT"
    assert body["premium"] == 11_800.0
    assert body["policy_number"].startswith("IH-HLT-")
    assert body["owner_id"] == "alice"
    assert quotes.tokens  # user token forwarded to quote-service
    assert quotes.tokens[0]


def test_price_fields_in_body_are_rejected(client):
    res = client.post(
        "/api/policies",
        json={"quote_id": "q-1", "offer_id": "offer-1", "insured": INSURED, "premium": 1},
        headers=auth(),
    )
    assert res.status_code == 422


def test_buy_is_idempotent_per_offer(client):
    first = buy(client)
    second = buy(client)
    assert second.status_code == 200
    assert first.json()["id"] == second.json()["id"]


def test_buy_requires_auth(client):
    res = client.post("/api/policies", json={"quote_id": "q-1", "offer_id": "offer-1"})
    assert res.status_code == 401


def test_unknown_quote_offer_and_expired(client, quotes):
    assert buy(client, quote_id="nope").status_code == 404
    assert buy(client, offer_id="other").json()["detail"] == "offer_not_in_quote"
    quotes.quotes["q-old"] = make_quote("q-old", expired=True)
    res = buy(client, quote_id="q-old")
    assert res.status_code == 409
    assert res.json()["detail"] == "quote_expired"


def test_life_policy_requires_nominee(client):
    res = buy(client, quote_id="q-life")
    assert res.status_code == 422
    assert res.json()["detail"] == "nominee_required_for_life"
    with_nominee = {**INSURED, "nominee_name": "Ravi Rao", "nominee_relation": "spouse"}
    assert buy(client, quote_id="q-life", insured=with_nominee).status_code == 201


def test_insured_validation(client):
    assert buy(client, insured={**INSURED, "phone": "123"}).status_code == 422
    assert buy(client, insured={**INSURED, "date_of_birth": "2999-01-01"}).status_code == 422


def test_other_users_cannot_see_policy(client):
    policy_id = buy(client).json()["id"]
    assert client.get(f"/api/policies/{policy_id}", headers=auth("bob")).status_code == 404
    assert client.get(f"/api/policies/{policy_id}", headers=auth("alice")).status_code == 200
    assert client.get(f"/api/policies/{policy_id}", headers=auth("x", "admin")).status_code == 200
    assert client.get("/api/policies", headers=auth("bob")).json() == []


def test_admin_can_list_all(client):
    buy(client, user="alice")
    buy(client, user="bob")
    admin = auth("root", "admin")
    assert len(client.get("/api/policies", params={"all_users": True}, headers=admin).json()) == 2
    customer_all = client.get("/api/policies", params={"all_users": True}, headers=auth("alice"))
    assert len(customer_all.json()) == 1


def test_internal_activate_requires_token(client):
    policy_id = buy(client).json()["id"]
    assert activate(client, policy_id, headers={}).status_code == 403
    assert activate(client, policy_id, headers={"X-Internal-Token": "wrong"}).status_code == 403
    assert activate(client, policy_id, headers=auth()).status_code == 403


def test_activate_sets_coverage_and_is_idempotent(client):
    policy_id = buy(client).json()["id"]
    res = activate(client, policy_id)
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ACTIVE"
    assert body["payment_id"] == "pay-1"
    assert body["within_free_look"] is True
    assert body["start_date"]
    assert body["end_date"]
    again = activate(client, policy_id)
    assert again.status_code == 200
    assert again.json()["activated_at"] == body["activated_at"]
    assert activate(client, policy_id, payment_id="pay-2").status_code == 409


def test_cannot_activate_cancelled(client):
    policy_id = buy(client).json()["id"]
    assert client.post(f"/api/policies/{policy_id}/cancel", headers=auth()).status_code == 200
    assert activate(client, policy_id).status_code == 409


def test_cancel_after_free_look_rejected(client):
    policy_id = buy(client).json()["id"]
    activate(client, policy_id)
    with SessionLocal() as db:
        db.get(Policy, policy_id).activated_at = utcnow() - timedelta(days=20)
        db.commit()
    res = client.post(f"/api/policies/{policy_id}/cancel", headers=auth())
    assert res.status_code == 409
    assert res.json()["detail"] == "free_look_period_over"


def test_cancel_within_free_look(client):
    policy_id = buy(client).json()["id"]
    activate(client, policy_id)
    res = client.post(f"/api/policies/{policy_id}/cancel", headers=auth())
    assert res.json()["status"] == "CANCELLED"
    assert client.post(f"/api/policies/{policy_id}/cancel", headers=auth()).status_code == 409


def test_expired_policy_reported_and_not_cancellable(client):
    policy_id = buy(client).json()["id"]
    activate(client, policy_id)
    with SessionLocal() as db:
        db.get(Policy, policy_id).end_date = utcnow() - timedelta(days=1)
        db.commit()
    assert client.get(f"/api/policies/{policy_id}", headers=auth()).json()["status"] == "EXPIRED"
    assert client.post(f"/api/policies/{policy_id}/cancel", headers=auth()).status_code == 409
