from tests.conftest import auth, confirm, start_payment


def test_create_payment_takes_amount_from_policy(client):
    res = start_payment(client)
    assert res.status_code == 201
    body = res.json()
    assert body["amount"] == 11_800.0
    assert body["status"] == "CREATED"
    assert body["policy_number"] == "IH-HLT-2026-ABCD1234"


def test_amount_in_body_is_rejected(client):
    res = client.post(
        "/api/payments", json={"policy_id": "pol-1", "amount": 1}, headers=auth("alice")
    )
    assert res.status_code == 422


def test_create_payment_is_idempotent(client):
    first = start_payment(client).json()
    second = start_payment(client)
    assert second.status_code == 200
    assert second.json()["id"] == first["id"]


def test_cannot_pay_someone_elses_policy(client):
    assert start_payment(client, user="bob").status_code == 404
    assert start_payment(client, policy_id="missing").status_code == 404


def test_cannot_pay_non_pending_policy(client, policies):
    policies.policies["pol-1"]["status"] = "CANCELLED"
    res = start_payment(client)
    assert res.status_code == 409
    assert res.json()["detail"] == "policy_not_payable"


def test_successful_payment_activates_policy(client, policies):
    payment_id = start_payment(client).json()["id"]
    res = confirm(client, payment_id)
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "SUCCESS"
    assert body["policy_activated"] is True
    assert body["provider_ref"].startswith("TXN")
    assert policies.activations == [("pol-1", payment_id)]


def test_confirm_is_idempotent_no_double_charge(client, policies):
    payment_id = start_payment(client).json()["id"]
    first = confirm(client, payment_id).json()
    second = confirm(client, payment_id).json()
    assert first["provider_ref"] == second["provider_ref"]
    assert second["attempts"] == 1
    assert len(policies.activations) == 1


def test_declined_then_retry_succeeds(client):
    payment_id = start_payment(client).json()["id"]
    declined = confirm(client, payment_id, token="tok_visa_fail").json()
    assert declined["status"] == "FAILED"
    assert declined["failure_reason"] == "declined_by_issuer"
    assert declined["policy_activated"] is False
    # creating again returns the same (failed) payment for retry
    assert start_payment(client).json()["id"] == payment_id
    ok = confirm(client, payment_id, token="asha@okbank", method="upi").json()
    assert ok["status"] == "SUCCESS"
    assert ok["attempts"] == 2
    assert ok["instrument_masked"] == "as***@okbank"


def test_raw_card_number_refused_and_not_stored(client):
    payment_id = start_payment(client).json()["id"]
    res = confirm(client, payment_id, token="4111111111111111")
    assert res.status_code == 422
    assert res.json()["detail"] == "raw_card_data_not_accepted"
    stored = client.get(f"/api/payments/{payment_id}", headers=auth()).json()
    assert "4111" not in str(stored)
    assert stored["status"] == "CREATED"


def test_amount_mismatch_blocks_charge(client, policies):
    payment_id = start_payment(client).json()["id"]
    policies.policies["pol-1"]["premium"] = 99.0
    res = confirm(client, payment_id)
    assert res.status_code == 409
    assert res.json()["detail"] == "amount_mismatch"


def test_activation_outage_keeps_payment_and_sync_recovers(client, policies):
    payment_id = start_payment(client).json()["id"]
    policies.activation_down = True
    body = confirm(client, payment_id).json()
    assert body["status"] == "SUCCESS"
    assert body["policy_activated"] is False
    policies.activation_down = False
    synced = client.post(f"/api/payments/{payment_id}/sync", headers=auth()).json()
    assert synced["policy_activated"] is True
    assert policies.activations == [("pol-1", payment_id)]


def test_sync_requires_successful_payment(client):
    payment_id = start_payment(client).json()["id"]
    res = client.post(f"/api/payments/{payment_id}/sync", headers=auth())
    assert res.status_code == 409


def test_payments_are_private(client):
    payment_id = start_payment(client).json()["id"]
    assert client.get(f"/api/payments/{payment_id}", headers=auth("bob")).status_code == 404
    assert confirm(client, payment_id, user="bob").status_code == 404
    assert client.get("/api/payments", headers=auth("bob")).json() == []
    assert len(client.get("/api/payments", headers=auth("alice")).json()) == 1
