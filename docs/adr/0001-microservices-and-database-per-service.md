# ADR 0001 — Six microservices, database per service

**Status:** Accepted

## Context
The project brief requires a microservice architecture with six services, built locally first.
Insurance marketplaces have clearly separable domains (identity, product catalog, pricing, policy
administration, payments, claims) with different change rates and scaling profiles — catalog and
quotes are read-heavy, payments and claims are write-heavy and audit-sensitive.

## Decision
- Split into: auth, catalog, quote, policy, payment, claims.
- Each owns its database (SQLite file locally; `DATABASE_URL` overrides).
- Synchronous HTTP between services through a typed client per callee (`clients.py`).
- Shared code is limited to infrastructure (`shared/python/insurehub_common`) — no domain models.

## Consequences
- + Services are independently testable, deployable and scannable.
- + A bug in one service's schema cannot corrupt another's data.
- − Cross-service consistency is eventual at best; e.g. payment success and policy activation are two
  writes. Mitigated by idempotent confirm + retryable internal activate.
- − More moving parts locally; mitigated by `npm run dev` and `docker compose`.
