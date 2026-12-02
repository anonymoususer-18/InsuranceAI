"""Outbound calls owned by quote-service. Tests replace these via dependency_overrides."""

from functools import lru_cache
from typing import Any

from app.config import get_settings
from insurehub_common.http import ServiceClient, UpstreamError


class CatalogClient:
    def __init__(self, http: ServiceClient) -> None:
        self.http = http

    def active_plans(self, category: str) -> list[dict[str, Any]]:
        res = self.http.get("/api/catalog/plans", params={"category": category})
        if res.status_code != 200:
            raise UpstreamError("catalog-service", f"status_{res.status_code}", res.status_code)
        return res.json()


@lru_cache
def get_catalog_client() -> CatalogClient:
    s = get_settings()
    return CatalogClient(
        ServiceClient("catalog-service", s.catalog_service_url, s.http_timeout_seconds)
    )
