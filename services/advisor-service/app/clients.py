"""Read-only access to other services on behalf of the logged-in user (their JWT is forwarded,
so every downstream ownership rule still applies to anything the AI can see)."""

from functools import lru_cache
from typing import Any

from app.config import get_settings
from insurehub_common.http import ServiceClient, UpstreamError


class BackendError(Exception):
    """A downstream call returned a client error (e.g. validation). Message is safe to show."""

    def __init__(self, status: int, detail: Any) -> None:
        super().__init__(str(detail))
        self.status = status
        self.detail = detail


class Backend:
    def __init__(self, catalog: ServiceClient, quote: ServiceClient, policy: ServiceClient,
                 claims: ServiceClient) -> None:  # fmt: skip
        self.catalog = catalog
        self.quote = quote
        self.policy = policy
        self.claims = claims

    @staticmethod
    def _json(res, service: str) -> Any:
        if res.status_code >= 500:
            raise UpstreamError(service, f"status_{res.status_code}", res.status_code)
        body = res.json() if res.content else None
        if res.status_code >= 400:
            detail = (body.get("errors") or body.get("detail")) if isinstance(body, dict) else body
            raise BackendError(res.status_code, detail)
        return body

    def plans(self, category: str | None = None) -> list[dict[str, Any]]:
        params = {"category": category} if category else None
        return self._json(self.catalog.get("/api/catalog/plans", params=params), "catalog-service")

    def create_quote(self, category: str, details: dict[str, Any], token: str) -> dict[str, Any]:
        res = self.quote.post(
            "/api/quotes", token=token, json={"category": category, "details": details}
        )
        return self._json(res, "quote-service")

    def get_quote(self, quote_id: str, token: str) -> dict[str, Any]:
        return self._json(self.quote.get(f"/api/quotes/{quote_id}", token=token), "quote-service")

    def my_policies(self, token: str) -> list[dict[str, Any]]:
        return self._json(self.policy.get("/api/policies", token=token), "policy-service")

    def my_claims(self, token: str) -> list[dict[str, Any]]:
        return self._json(self.claims.get("/api/claims", token=token), "claims-service")


@lru_cache
def get_backend() -> Backend:
    s = get_settings()
    t = s.http_timeout_seconds
    return Backend(
        ServiceClient("catalog-service", s.catalog_service_url, t),
        ServiceClient("quote-service", s.quote_service_url, t),
        ServiceClient("policy-service", s.policy_service_url, t),
        ServiceClient("claims-service", s.claims_service_url, t),
    )
