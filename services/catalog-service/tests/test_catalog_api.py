from app.db import SessionLocal
from app.seed import PLANS, seed
from tests.conftest import auth


def test_seed_is_idempotent(client):
    with SessionLocal() as db:
        assert seed(db) == 0  # startup already seeded


def test_categories_include_plan_counts(client):
    res = client.get("/api/catalog/categories")
    assert res.status_code == 200
    counts = {c["key"]: c["plan_count"] for c in res.json()}
    assert counts == {"health": 4, "life": 4, "motor": 4, "travel": 3}
    assert sum(counts.values()) == len(PLANS)


def test_list_insurers(client):
    names = [i["name"] for i in client.get("/api/catalog/insurers").json()]
    assert len(names) == 6
    assert names == sorted(names)


def test_filter_plans_by_category_embeds_insurer(client):
    plans = client.get("/api/catalog/plans", params={"category": "health"}).json()
    assert len(plans) == 4
    assert all(p["category"] == "health" for p in plans)
    assert all("claim_settlement_ratio" in p["insurer"] for p in plans)


def test_invalid_category_rejected(client):
    assert client.get("/api/catalog/plans", params={"category": "pets"}).status_code == 422


def test_search_is_parameterised(client):
    res = client.get("/api/catalog/plans", params={"q": "' OR 1=1 --"})
    assert res.status_code == 200
    assert res.json() == []
    names = {p["name"] for p in client.get("/api/catalog/plans", params={"q": "term"}).json()}
    assert names == {"Aegis Term Protect", "BlueRiver Smart Term"}


def test_get_plan_and_404(client):
    plan = client.get("/api/catalog/plans").json()[0]
    assert client.get(f"/api/catalog/plans/{plan['id']}").json()["name"] == plan["name"]
    assert client.get("/api/catalog/plans/nope").status_code == 404


def _new_plan(client):
    insurer = client.get("/api/catalog/insurers").json()[0]
    return {
        "insurer_id": insurer["id"],
        "category": "health",
        "name": "Test Plan",
        "base_rate": 500,
        "min_cover": 100000,
        "max_cover": 500000,
    }


def test_create_plan_requires_admin(client):
    body = _new_plan(client)
    assert client.post("/api/catalog/plans", json=body).status_code == 401
    assert client.post("/api/catalog/plans", json=body, headers=auth()).status_code == 403
    res = client.post("/api/catalog/plans", json=body, headers=auth("admin"))
    assert res.status_code == 201
    assert res.json()["insurer"]["id"] == body["insurer_id"]


def test_create_plan_validates_ranges_and_insurer(client):
    body = _new_plan(client)
    bad_range = {**body, "min_cover": 900000}
    assert (
        client.post("/api/catalog/plans", json=bad_range, headers=auth("admin")).status_code == 422
    )
    bad_insurer = {**body, "insurer_id": "missing"}
    res = client.post("/api/catalog/plans", json=bad_insurer, headers=auth("admin"))
    assert res.status_code == 422
    assert res.json()["detail"] == "unknown_insurer"


def test_deactivated_plan_hidden_from_listing(client):
    plan = client.get("/api/catalog/plans", params={"category": "travel"}).json()[0]
    res = client.patch(
        f"/api/catalog/plans/{plan['id']}", json={"is_active": False}, headers=auth("admin")
    )
    assert res.status_code == 200
    active = client.get("/api/catalog/plans", params={"category": "travel"}).json()
    assert plan["id"] not in [p["id"] for p in active]
    all_plans = client.get(
        "/api/catalog/plans", params={"category": "travel", "include_inactive": True}
    ).json()
    assert plan["id"] in [p["id"] for p in all_plans]
