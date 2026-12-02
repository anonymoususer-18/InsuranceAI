from datetime import date, timedelta

import pytest

from tests.conftest import ADMIN, auth, file_claim, move


def test_file_claim(client):
    res = file_claim(client)
    assert res.status_code == 201
    body = res.json()
    assert body["status"] == "SUBMITTED"
    assert body["claim_number"].startswith("CLM-")
    assert body["policy_number"] == "IH-TST-pol-1"
    assert body["history"][0]["status"] == "SUBMITTED"


def test_claim_types_endpoint(client):
    types = {t["category"]: t["claim_types"] for t in client.get("/api/claims/types").json()}
    assert "theft" in types["motor"]


@pytest.mark.parametrize(
    ("overrides", "code", "detail"),
    [
        ({"policy_id": "missing"}, 404, "policy_not_found"),
        ({"policy_id": "pol-pending"}, 409, "policy_not_active"),
        ({"claim_type": "theft"}, 422, "claim_type_not_valid_for_policy"),
        ({"amount": 600_000}, 409, "exceeds_remaining_cover"),
        (
            {"incident_date": (date.today() + timedelta(days=1)).isoformat()},
            422,
            "incident_in_future",
        ),
        ({"incident_date": "2001-01-01"}, 422, "incident_outside_coverage"),
    ],
)
def test_filing_rules(client, overrides, code, detail):
    res = file_claim(client, **overrides)
    assert res.status_code == code
    assert res.json()["detail"] == detail


def test_cannot_claim_on_others_policy(client):
    assert file_claim(client, user="bob").status_code == 404


def test_remaining_cover_accounts_for_open_claims(client):
    assert file_claim(client, amount=300_000).status_code == 201
    res = file_claim(client, amount=250_000)
    assert res.status_code == 409
    assert file_claim(client, amount=200_000).status_code == 201


def test_life_policy_allows_one_live_claim(client):
    body = {"policy_id": "pol-life", "claim_type": "death", "amount": 10_000_000}
    first = file_claim(client, **body)
    assert first.status_code == 201
    assert file_claim(client, **body).json()["detail"] == "duplicate_claim"
    client.post(f"/api/claims/{first.json()['id']}/withdraw", headers=auth())
    assert file_claim(client, **body).status_code == 201


def test_full_review_flow_by_admin(client):
    claim_id = file_claim(client).json()["id"]
    assert move(client, claim_id, "APPROVED", approved_amount=1).status_code == 409
    assert move(client, claim_id, "UNDER_REVIEW").status_code == 200
    assert move(client, claim_id, "APPROVED").json()["detail"] == "approved_amount_required"
    res = move(client, claim_id, "APPROVED", approved_amount=100_000, note="Partial: consumables")
    assert res.json()["status"] == "APPROVED"
    assert res.json()["approved_amount"] == 100_000
    settled = move(client, claim_id, "SETTLED").json()
    assert settled["status"] == "SETTLED"
    assert [h["status"] for h in settled["history"]] == [
        "SUBMITTED",
        "UNDER_REVIEW",
        "APPROVED",
        "SETTLED",
    ]


def test_rejection_needs_reason(client):
    claim_id = file_claim(client).json()["id"]
    assert move(client, claim_id, "REJECTED").status_code == 422
    res = move(client, claim_id, "REJECTED", note="Not covered: cosmetic procedure")
    assert res.json()["decision_note"] == "Not covered: cosmetic procedure"


def test_customers_cannot_review(client):
    claim_id = file_claim(client).json()["id"]
    res = client.post(
        f"/api/claims/{claim_id}/transition", json={"status": "UNDER_REVIEW"}, headers=auth()
    )
    assert res.status_code == 403


def test_withdraw_only_by_owner_and_only_when_submitted(client):
    claim_id = file_claim(client).json()["id"]
    assert client.post(f"/api/claims/{claim_id}/withdraw", headers=auth("bob")).status_code == 404
    assert client.post(f"/api/claims/{claim_id}/withdraw", headers=ADMIN).status_code == 404
    move(client, claim_id, "UNDER_REVIEW")
    assert client.post(f"/api/claims/{claim_id}/withdraw", headers=auth()).status_code == 409


def test_listing_scopes_and_status_filter(client):
    file_claim(client)
    other = file_claim(client).json()["id"]
    move(client, other, "UNDER_REVIEW")
    assert len(client.get("/api/claims", headers=auth()).json()) == 2
    assert client.get("/api/claims", headers=auth("bob")).json() == []
    admin_all = client.get("/api/claims", params={"all_users": True}, headers=ADMIN).json()
    assert len(admin_all) == 2
    review = client.get(
        "/api/claims", params={"all_users": True, "status": "UNDER_REVIEW"}, headers=ADMIN
    ).json()
    assert [c["id"] for c in review] == [other]
