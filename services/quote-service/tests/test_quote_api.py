from datetime import timedelta

from app.clients import get_catalog_client
from app.db import SessionLocal
from app.main import app
from app.models import Quote
from insurehub_common.http import UpstreamError
from insurehub_common.utils import utcnow
from tests.conftest import HEALTH_REQUEST, auth


def test_health_quote_sorted_with_ineligible_reasons(client, catalog):
    res = client.post("/api/quotes", json=HEALTH_REQUEST)
    assert res.status_code == 201
    body = res.json()
    totals = [o["total_premium"] for o in body["offers"]]
    assert totals == sorted(totals)
    assert [o["plan_id"] for o in body["offers"]] == ["h-cheap", "h-pricey"]
    assert body["ineligible"][0]["plan_id"] == "h-senior"
    assert "at least 55" in body["ineligible"][0]["reason"]
    offer = body["offers"][0]
    assert offer["total_premium"] == round(offer["base_premium"] + offer["gst"], 2)
    assert body["expired"] is False
    assert catalog.calls == 1


def test_client_cannot_inject_price_fields(client):
    tampered = {**HEALTH_REQUEST, "offers": [{"total_premium": 1}]}
    res = client.post("/api/quotes", json=tampered)
    assert res.status_code == 201
    assert all(o["total_premium"] > 1 for o in res.json()["offers"])


def test_unknown_category_and_bad_details_rejected(client):
    assert client.post("/api/quotes", json={"category": "pet", "details": {}}).status_code == 422
    bad = {"category": "health", "details": {"member_ages": [], "sum_insured": 500000}}
    assert client.post("/api/quotes", json=bad).status_code == 422


def test_life_age_plus_term_validated_at_schema(client):
    body = {
        "category": "life",
        "details": {
            "age": 60,
            "cover_amount": 5_000_000,
            "term_years": 30,
            "annual_income": 900000,
        },
    }
    assert client.post("/api/quotes", json=body).status_code == 422


def test_motor_registration_format(client):
    body = {
        "category": "motor",
        "details": {
            "vehicle_value": 600000,
            "vehicle_age_years": 2,
            "engine_cc": 1200,
            "registration_number": "not-a-plate",
        },
    }
    assert client.post("/api/quotes", json=body).status_code == 422
    body["details"]["registration_number"] = "KA05MN4321"
    res = client.post("/api/quotes", json=body)
    assert res.status_code == 201
    assert len(res.json()["offers"]) == 1


def test_anonymous_quote_is_readable_by_id(client):
    quote_id = client.post("/api/quotes", json=HEALTH_REQUEST).json()["id"]
    assert client.get(f"/api/quotes/{quote_id}").status_code == 200


def test_owned_quote_is_private(client):
    quote_id = client.post("/api/quotes", json=HEALTH_REQUEST, headers=auth("alice")).json()["id"]
    assert client.get(f"/api/quotes/{quote_id}", headers=auth("alice")).status_code == 200
    assert client.get(f"/api/quotes/{quote_id}").status_code == 404
    assert client.get(f"/api/quotes/{quote_id}", headers=auth("mallory")).status_code == 404
    admin = auth("root", role="admin")
    assert client.get(f"/api/quotes/{quote_id}", headers=admin).status_code == 200


def test_my_quotes_lists_only_mine(client):
    client.post("/api/quotes", json=HEALTH_REQUEST, headers=auth("alice"))
    client.post("/api/quotes", json=HEALTH_REQUEST, headers=auth("bob"))
    mine = client.get("/api/quotes", headers=auth("alice")).json()
    assert len(mine) == 1
    assert mine[0]["offer_count"] == 2
    assert client.get("/api/quotes").status_code == 401


def test_expired_flag(client):
    quote_id = client.post("/api/quotes", json=HEALTH_REQUEST).json()["id"]
    with SessionLocal() as db:
        q = db.get(Quote, quote_id)
        q.expires_at = utcnow() - timedelta(seconds=1)
        db.commit()
    assert client.get(f"/api/quotes/{quote_id}").json()["expired"] is True


def test_catalog_outage_returns_502(client):
    class DownCatalog:
        def active_plans(self, category):
            raise UpstreamError("catalog-service", "unavailable")

    app.dependency_overrides[get_catalog_client] = DownCatalog
    res = client.post("/api/quotes", json=HEALTH_REQUEST)
    assert res.status_code == 502
    assert res.json() == {"detail": "upstream_unavailable", "upstream": "catalog-service"}
