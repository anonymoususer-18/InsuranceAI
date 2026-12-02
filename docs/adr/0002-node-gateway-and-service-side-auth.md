# ADR 0002 — Node.js gateway, auth verified in every service

**Status:** Accepted

## Context
The stack must use JavaScript, React and FastAPI. The SPA needs a single origin for its API.

## Decision
- An Express gateway (JavaScript) fronts all services under `/api/*`. It handles CORS, Helmet
  security headers, rate limiting (stricter on `/api/auth/login`), request IDs, and blocks any path
  containing `/internal`.
- Services do **not** trust the gateway: each verifies the JWT with the shared secret. This keeps a
  misrouted or direct request (e.g. inside the Docker network) from bypassing authorization.

## Consequences
- + JS requirement met at the edge; gateway is tiny and easy to test with supertest.
- + Zero-trust between hops.
- − JWT secret must be distributed to all services (env var `JWT_SECRET`). An asymmetric key (RS256)
  is the next step for production.
