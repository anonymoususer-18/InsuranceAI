# payment-service (port 8005, prefix /api/payments)

Mock payment gateway that activates policies.

- **Never accept or store card data.** `app/gateway.py::looks_like_pan` rejects anything that looks
  like a PAN (13–19 digits) with `422 raw_card_data_not_accepted`. Only opaque tokens
  (`tok_*`), UPI ids and `bank_*` codes are allowed. Stored instrument is masked.
- Amount comes from policy-service (`policy.premium`) — `PaymentCreate`/`PaymentConfirm` forbid extra
  fields. At confirm time the amount is re-checked (`amount_mismatch`).
- Confirm is idempotent: a SUCCESS payment is returned unchanged, never charged twice.
- Mock rules: instrument containing `fail`/`decline` → FAILED `declined_by_issuer`; else SUCCESS.
  FAILED payments can be retried.
- After SUCCESS we call policy-service `/internal/.../activate`. If that fails, the payment stays
  SUCCESS with `policy_activated=false`; `POST /api/payments/{id}/sync` retries. Never roll back a
  captured payment because a downstream call failed.

Outbound: policy-service via `app/clients.py::PolicyClient` (user token for reads, internal token
for activate). Tests use `FakePolicies`.
