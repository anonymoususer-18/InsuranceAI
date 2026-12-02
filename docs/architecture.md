# Architecture

## Context

InsureHub lets a customer compare insurance plans across insurers, buy one, pay, and later claim.
The domain splits into six bounded contexts, each a FastAPI microservice with its own database.

```mermaid
flowchart LR
  U[Browser<br/>React SPA] -->|/api/*| G[API Gateway<br/>Node/Express :8080]
  G --> A[auth :8001]
  G --> C[catalog :8002]
  G --> Q[quote :8003]
  G --> P[policy :8004]
  G --> PAY[payment :8005]
  G --> CL[claims :8006]
  Q -->|GET plans| C
  P -->|GET quote| Q
  PAY -->|GET policy / POST internal activate| P
  CL -->|GET policy| P
  A --- adb[(auth.db)]
  C --- cdb[(catalog.db)]
  Q --- qdb[(quote.db)]
  P --- pdb[(policy.db)]
  PAY --- paydb[(payment.db)]
  CL --- cldb[(claims.db)]
```

## Bounded contexts

| Service | Owns | Key rules |
|---------|------|-----------|
| auth | users, credentials, roles | PBKDF2-SHA256 password hashing, JWT HS256 issuing, admin bootstrap from env |
| catalog | insurers, categories, plans | Seeded with fictional insurers; admin-only plan creation |
| quote | quotes + quote offers | Pure pricing engine per category; quotes expire after 7 days; anonymous quoting allowed |
| policy | policies | Created only from a valid, unexpired quote offer; lifecycle state machine |
| payment | payments | Mock gateway; idempotent confirm; activates policy over `/internal` |
| claims | claims | Policy must be ACTIVE & owned; amount ≤ sum insured; review workflow |

## Main flow: buy a policy

```mermaid
sequenceDiagram
  participant UI as React SPA
  participant GW as Gateway
  participant Q as quote
  participant C as catalog
  participant P as policy
  participant PAY as payment
  UI->>GW: POST /api/quotes {category, details}
  GW->>Q: forward
  Q->>C: GET /api/catalog/plans?category=health
  Q-->>UI: quote_id + offers sorted by premium
  UI->>GW: POST /api/policies {quote_id, plan_id, insured…} (JWT)
  GW->>P: forward
  P->>Q: GET /api/quotes/{id} (server-side price)
  P-->>UI: policy PENDING_PAYMENT, amount
  UI->>GW: POST /api/payments {policy_id}
  PAY->>P: GET /api/policies/{id} (user JWT forwarded)
  UI->>GW: POST /api/payments/{id}/confirm {method}
  PAY->>P: POST /internal/policies/{id}/activate (X-Internal-Token)
  PAY-->>UI: SUCCESS, policy ACTIVE
```

## Cross-cutting

- **Auth:** every service validates the JWT itself (`insurehub_common.auth`). The gateway does not
  terminate auth — it does routing, CORS, rate limiting, security headers and blocks `/internal/*`.
- **Observability:** `X-Request-ID` is generated at the gateway (or accepted from the client),
  propagated to every downstream call by `ServiceClient`, and printed in JSON logs.
- **Resilience:** outbound calls use short timeouts (3 s) and one retry for idempotent GETs.
  A downstream failure becomes `502 upstream_unavailable` — never a hang or a 500 with a trace.
- **Data:** SQLite file per service locally; set `DATABASE_URL` for Postgres in other environments.

## Policy lifecycle

```
PENDING_PAYMENT ──pay──▶ ACTIVE ──expire──▶ EXPIRED
       │                   │
       └──cancel──▶ CANCELLED ◀──cancel──┘
```

## Claim workflow

```
SUBMITTED ──▶ UNDER_REVIEW ──▶ APPROVED ──▶ SETTLED
     │              │
     └──────────────┴──▶ REJECTED
```
