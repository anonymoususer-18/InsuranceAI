# catalog-service (port 8002, prefix /api/catalog)

Owns insurers, categories and plans. Read-mostly; writes are admin-only.

- Categories are fixed: `health`, `life`, `motor`, `travel` (`CATEGORIES` in `app/models.py`).
  Adding one also requires a pricer in quote-service and claim types in claims-service.
- `base_rate` meaning differs per category (documented in `CATEGORIES[...]["base_rate_unit"]`).
  quote-service depends on this meaning — do not change units silently.
- `app/seed.py` seeds **fictional** insurers on first start (idempotent). Never add real company names.
- Plan output embeds the insurer (`PlanOut.insurer`); quote-service relies on
  `insurer.{id,name,rating,claim_settlement_ratio,brand_color}` and plan
  `{id,name,base_rate,min_cover,max_cover,min_entry_age,max_entry_age,features,network_hospitals}`.
  Treat these fields as a public contract.
- Search uses SQLAlchemy bound parameters (`ilike`) — never build SQL strings.

Consumers: quote-service (`GET /api/catalog/plans?category=`), frontend.
