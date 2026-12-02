---
description: Scaffold a new FastAPI microservice that satisfies every architecture rule
argument-hint: "<name>-service <port> </api/prefix>"
---
Create a new microservice: $ARGUMENTS

Copy the structure of `services/claims-service` (the most complete example) and adapt it. The
architecture checker (`python harness/arch_check.py`) must pass at the end. Checklist — every item
is enforced by a rule:

1. `services/<name>/` with `app/{__init__,main,config,db,models,schemas,routes}.py`, `clients.py` if it
   calls other services, `requirements.txt`, `Dockerfile` (copy and change the port), `CLAUDE.md`,
   `tests/conftest.py` (sets JWT_SECRET/INTERNAL_SERVICE_TOKEN/DATABASE_URL=sqlite://) and
   `tests/test_*.py`. (R2)
2. `app/main.py` builds the app with `insurehub_common.create_app`. (R2)
3. `APIRouter(prefix="/api/<prefix>")` exactly matching the registry. (R5)
4. Register it in `harness/services.json` (name, port, prefix, env, depends_on). (R1)
5. Add it to `gateway/src/config.js` `ROUTES` in the same format as the others. (R5)
6. Add a service block to `docker-compose.yml` with its own volume. (R5)
7. Add `services/<name>/app` to `sonar.sources` and `services/<name>/tests` to `sonar.tests`. (R5)
8. No imports from other services; talk to them over HTTP via `clients.py`. (R3)
9. Any `/internal` router must declare `dependencies=[Depends(require_internal_token)]`. (R7)
10. Update `AGENTS.md` (service table) and `docs/api-contracts.md`.

Finish with `npm run verify` and report the table.
