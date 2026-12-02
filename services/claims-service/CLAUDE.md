# claims-service (port 8006, prefix /api/claims)

Owns claim filing and the review workflow.

- Workflow rules live ONLY in `app/workflow.py` (`TRANSITIONS`, `validate_decision`, …), raising
  `ClaimRuleError(code)`; routes map codes to 409 (state conflicts) or 422 (invalid input).
- Filing rules: policy must be ACTIVE and owned by the caller; claim type must match the policy
  category (`CLAIM_TYPES`); incident date within cover and not in the future; amount ≤ remaining
  cover (`remaining_cover` counts open claims at claimed value, approved/settled at approved value);
  life policies allow one live claim.
- Review: only admins can transition. SUBMITTED → UNDER_REVIEW → APPROVED → SETTLED, or REJECTED
  (reason required). Customers can WITHDRAW only while SUBMITTED.
- Every status change appends to `history` (status, timestamp, actor role, note).

Outbound: policy-service via `app/clients.py::PolicyClient` (user token forwarded). Tests use
`FakePolicies`.
