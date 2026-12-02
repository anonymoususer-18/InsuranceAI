# quote-service (port 8003, prefix /api/quotes)

Owns pricing. **The only place premiums are computed.**

- `app/pricing.py` is pure (no I/O). All money math in `Decimal`, rounded half-up to 2 dp by
  `money()`. GST 18% is applied on top of `base_premium`. Add a unit test with a hand-computed
  expected value for every formula change.
- Ineligibility is not an error: raise `Ineligible("human reason")`; the route puts it in
  `quote.ineligible` so the UI can explain why a plan is missing.
- `QuoteOffer` is an immutable snapshot (plan name, insurer, cover, premium, breakdown). policy-service
  buys from this snapshot — never re-read the catalog after quoting.
- Quotes expire after `QUOTE_TTL_DAYS` (7). Anonymous quotes are readable by id; owned quotes only by
  the owner/admin (404 otherwise — don't leak existence).
- Request schemas are a discriminated union on `category` in `app/schemas.py`.

Outbound: catalog-service via `app/clients.py::CatalogClient`. Tests replace it with `FakeCatalog`.
Consumers: policy-service (`GET /api/quotes/{id}` with the user's token), frontend.
