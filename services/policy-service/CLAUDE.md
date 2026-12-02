# policy-service (port 8004, prefix /api/policies, internal /internal/policies)

Owns the policy lifecycle.

- Status rules live ONLY in `app/lifecycle.py` (`TRANSITIONS`, `assert_transition`). Routes must call
  `assert_transition` before changing `status`.
- `effective_status()` reports ACTIVE policies past `end_date` as EXPIRED at read time.
- Free-look: an ACTIVE policy can be cancelled within 15 days of activation (`FREE_LOOK_DAYS`).
- `PolicyCreate` has **no price fields** and `extra="forbid"`; the premium is copied from the quote
  offer fetched server-side (`app/clients.py::QuoteClient`, user token forwarded).
- Buying is idempotent per `(owner, offer_id)` while PENDING_PAYMENT.
- Life policies require a nominee.
- `/internal/policies/{id}/activate` is for payment-service only: guarded by
  `require_internal_token`, blocked by the gateway, idempotent for the same `payment_id`.

Consumers: payment-service (read + activate), claims-service (read), frontend.
Response fields they rely on: `id, owner_id, status, category, premium, cover_amount,
policy_number, start_date, end_date`.
